"""Laptop transport for pi_gpio_bridge.py over a single OpenSSH session."""
import queue
import re
import subprocess
import threading

from hal.gpio_driver import GpioRobotDriver


class SshGpioDriver(GpioRobotDriver):
    def __init__(self, host, live=False, **kwargs):
        if not re.fullmatch(r"[\w.]+@[\w][\w.-]*", host):
            raise ValueError("Supply --pi-ssh pi@hostname or pi@IP")
        self._command = ["ssh", "-T", "-o", "ConnectTimeout=10",
                         "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
                         "-o", "TCPKeepAlive=yes", host,
                         "python3", "-u", "pi_gpio_bridge.py"]
        if live:
            self._command.append("--live")
        self._live = live
        self._active = None
        self._failed = False
        self._quit = threading.Event()
        self._responses = queue.Queue()
        super().__init__(**kwargs)
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _setup_devices(self, stack, pin_factory):
        process = subprocess.Popen(self._command, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, text=True, bufsize=1)
        stack.callback(self._disconnect)
        self._process = process

        def reader():
            try:
                for line in process.stdout:
                    self._responses.put(line.strip())
            finally:
                self._responses.put(None)

        threading.Thread(target=reader, daemon=True).start()
        self._expect("LIVE" if self._live else "DRY", 90)
        print("Pi GPIO: " + ("LIVE" if self._live else "DRY RUN (no motor outputs)"))

    def _disconnect(self):
        self._quit.set()
        proc = self._process
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()

    def _expect(self, expected, timeout):
        try:
            response = self._responses.get(timeout=timeout)
        except queue.Empty:
            response = None
        if response != expected:
            raise ConnectionError("Pi bridge unavailable. Check SSH and restart the app.")

    def _send(self, command):
        if self._failed:
            raise ConnectionError("SSH session lost. Restart the app.")
        try:
            self._process.stdin.write(command + "\n")
            self._process.stdin.flush()
            self._expect("OK", 1.5)
        except OSError:
            self._failed = True
            self._active = None
            self._generation += 1
            self._state.update(motor_pwm=0, target_node=None, escort_mode="SSH disconnected")
            self._process.kill()
            raise

    def _off(self):
        self._active = None
        if not self._failed:
            self._send("stop")
            self._state.update(motor_pwm=0, escort_mode="Stopped")

    def _drive(self, direction, pwm):
        command = f"{direction} {pwm}"
        self._send(command)
        self._active = command
        label = direction.title() if self._live else "Dry run: " + direction
        self._state.update(motor_pwm=pwm, escort_mode=label)

    def _heartbeat(self):
        idle_ticks = 0
        while not self._quit.wait(0.12):
            with self._lock:
                if self._failed:
                    return
                if self._active:
                    idle_ticks = 0
                    try:
                        self._send(self._active)
                    except OSError:
                        return
                else:
                    idle_ticks += 1
                    # Keep the SSH session and Pi Wi-Fi radio warm during idle pauses.
                    if idle_ticks >= 40:
                        idle_ticks = 0
                        try:
                            self._send("stop")
                        except OSError:
                            return
