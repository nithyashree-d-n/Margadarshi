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
        self._hb_thread = None
        super().__init__(**kwargs)
        self._start_heartbeat()

    def _start_heartbeat(self):
        if self._hb_thread is None or not self._hb_thread.is_alive():
            self._hb_thread = threading.Thread(target=self._heartbeat, daemon=True)
            self._hb_thread.start()

    def _launch_process(self):
        process = subprocess.Popen(self._command, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, text=True, bufsize=1)
        self._process = process
        self._responses = queue.Queue()

        def reader():
            try:
                for line in process.stdout:
                    self._responses.put(line.strip())
            finally:
                self._responses.put(None)

        threading.Thread(target=reader, daemon=True).start()
        self._expect("LIVE" if self._live else "DRY", 90)

    def _setup_devices(self, stack, pin_factory):
        stack.callback(self._disconnect)
        self._launch_process()
        print("Pi GPIO: " + ("LIVE" if self._live else "DRY RUN (no motor outputs)"))

    def _reconnect(self):
        with self._lock:
            if not self._failed or self._closed:
                return
            proc = getattr(self, "_process", None)
            if proc is not None:
                for stream in (proc.stdin, proc.stdout):
                    try:
                        stream.close()
                    except OSError:
                        pass
                try:
                    proc.kill()
                    proc.wait(timeout=1)
                except Exception:
                    pass
            try:
                self._launch_process()
            except Exception as exc:
                self._failed = True
                self._state.update(motor_pwm=0, target_node=None, escort_mode="SSH disconnected")
                raise ConnectionError(f"Pi bridge unavailable: {exc}") from exc
            self._failed = False
            self._active = None
            self._state.update(motor_pwm=0, escort_mode="Idle")
            self._start_heartbeat()

    def manual_drive(self, direction, duration_ms=400, pwm=None):
        if self._failed and direction.strip().lower() != "stop":
            self._reconnect()
        return super().manual_drive(direction, duration_ms=duration_ms, pwm=pwm)

    def move_segment(self, segment, stop_event=None):
        if self._failed:
            self._reconnect()
        return super().move_segment(segment, stop_event=stop_event)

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

    def _send(self, command, timeout=2.5):
        if self._failed:
            raise ConnectionError("SSH session lost. Restart the app.")
        try:
            self._process.stdin.write(command + "\n")
            self._process.stdin.flush()
            self._expect("OK", timeout)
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

    def _brake(self, duration_ms=None):
        import config
        brake_ms = config.TURN_BRAKE_MS if duration_ms is None else max(0, int(duration_ms))
        self._active = None
        if self._failed:
            return
        if brake_ms <= 0:
            self._off()
            return
        self._send(f"brake {brake_ms}", timeout=max(2.5, brake_ms / 1000.0 + 1.5))
        self._state.update(motor_pwm=0, escort_mode="Stopped")

    def _drive(self, direction, pwm):
        command = f"{direction} {pwm}"
        self._send(command)
        self._active = command
        label = direction.title() if self._live else "Dry run: " + direction
        self._state.update(motor_pwm=pwm, escort_mode=label)

    def _run_timed_turn(self, direction, ms, pwm, generation, stop_event, *,
                        start_heading, delta, target_heading):
        """Delegate pivot turn timing + active L298N braking to the Pi to eliminate Wi-Fi jitter."""
        import config
        import time

        brake_ms = max(0, int(config.TURN_BRAKE_MS))
        while True:
            with self._lock:
                if generation != self._generation or (stop_event and stop_event.is_set()):
                    return False
                if not self._blocked():
                    self._active = None
                    label = f"Turn {direction.title()}" if self._live else f"Dry run: turn {direction}"
                    self._state.update(motor_pwm=pwm, escort_mode=label)
                    timeout = max(2.5, (ms + brake_ms) / 1000.0 + 2.0)
                    try:
                        self._send(f"turn {direction} {int(pwm)} {int(ms)} {brake_ms}", timeout=timeout)
                    finally:
                        self._state.update(motor_pwm=0, escort_mode="Stopped")
                    return generation == self._generation and not (stop_event and stop_event.is_set())
            time.sleep(0.02)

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
                    if idle_ticks >= 25:
                        idle_ticks = 0
                        try:
                            self._send("stop")
                        except OSError:
                            return
