"""Lightweight HTTP-to-Arduino Serial Bridge for Raspberry Pi (Python 3.5.3+).

Runs on the Raspberry Pi 3B+ with zero external pip dependencies beyond pyserial.
Receives movement commands from the laptop server and forwards them to Arduino.
"""

from __future__ import print_function

import argparse
import glob
import json
import threading
import time

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from socketserver import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

try:
    import serial
except ImportError:
    serial = None


def detect_port(preferred):
    if preferred:
        return preferred
    candidates = (
        sorted(glob.glob("/dev/ttyACM*"))
        + sorted(glob.glob("/dev/ttyUSB*"))
        + sorted(glob.glob("/dev/rfcomm*"))
        + sorted(glob.glob("COM*"))
    )
    if candidates:
        return candidates[0]
    return "/dev/ttyACM0"


class ArduinoSerialBridge(object):
    def __init__(self, port, baud, mock=False):
        self.mock = bool(mock)
        self.port = detect_port(port) if not self.mock else "MOCK"
        self.baud = int(baud)
        self._lock = threading.Lock()
        self._busy = False
        self._done_seq = 0
        self._last_event = "READY"
        self._ser = None
        self._closing = False
        self._mock_timer = None

        if not self.mock:
            self._ser = serial.Serial(self.port, baudrate=self.baud, timeout=0.1)
            t = threading.Thread(target=self._read_loop)
            t.daemon = True
            t.start()
            time.sleep(2.0)

    def _read_loop(self):
        while not self._closing:
            try:
                raw = self._ser.readline()
                if raw:
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if line:
                        with self._lock:
                            self._last_event = line
                            if line == "DONE":
                                self._busy = False
                                self._done_seq += 1
            except Exception:
                if self._closing:
                    break
                time.sleep(0.05)

    def _mock_complete(self, ms_val):
        time.sleep(max(0.05, ms_val / 1000.0))
        with self._lock:
            if self._busy:
                self._busy = False
                self._done_seq += 1
                self._last_event = "DONE"

    def send_cmd(self, cmd):
        cmd = str(cmd).strip()
        if not cmd:
            return {"ok": False, "error": "Empty command"}

        with self._lock:
            if cmd == "S":
                self._busy = False
                self._last_event = "STOPPED"
            elif cmd.startswith("F:") or cmd.startswith("L:") or cmd.startswith("R:"):
                self._busy = True
                self._last_event = "RUNNING"

        if self.mock:
            if cmd.startswith("F:") or cmd.startswith("L:") or cmd.startswith("R:"):
                parts = cmd.split(":")
                ms_val = int(parts[1]) if len(parts) > 1 else 500
                t = threading.Thread(target=self._mock_complete, args=(ms_val,))
                t.daemon = True
                t.start()
            return {"ok": True, "cmd": cmd, "port": self.port}

        with self._lock:
            if self._ser and self._ser.is_open:
                self._ser.write((cmd + "\n").encode("ascii"))
                self._ser.flush()
        return {"ok": True, "cmd": cmd, "port": self.port}

    def status(self):
        with self._lock:
            return {
                "ok": True,
                "port": self.port,
                "mock": self.mock,
                "busy": self._busy,
                "done_seq": self._done_seq,
                "last_event": self._last_event,
            }

    def close(self):
        self.send_cmd("S")
        self._closing = True
        if self._ser and self._ser.is_open:
            self._ser.close()


def make_handler(bridge):
    class BridgeHandler(BaseHTTPRequestHandler):
        def _send_json(self, code, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health" or self.path == "/status":
                self._send_json(200, bridge.status())
            else:
                self._send_json(404, {"error": "Not found"})

        def do_POST(self):
            if self.path != "/cmd":
                self._send_json(404, {"error": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8", errors="ignore")
            try:
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}
            res = bridge.send_cmd(data.get("cmd", ""))
            self._send_json(200 if res.get("ok") else 400, res)

        def log_message(self, fmt, *args):
            return

    return BridgeHandler


def main():
    parser = argparse.ArgumentParser(description="Pi 3B+ HTTP-to-Arduino Motor Bridge")
    parser.add_argument("--port", default="", help="Serial port (default: auto-detect)")
    parser.add_argument("--baud", type=int, default=115200, help="Serial baud rate")
    parser.add_argument("--http-port", type=int, default=5001, help="HTTP listen port")
    parser.add_argument("--mock", action="store_true", help="Mock Arduino serial for testing")
    args = parser.parse_args()

    bridge = ArduinoSerialBridge(port=args.port, baud=args.baud, mock=args.mock)
    server = ThreadingHTTPServer(("0.0.0.0", args.http_port), make_handler(bridge))
    print("Pi Motor Bridge listening on 0.0.0.0:%d -> %s" % (args.http_port, bridge.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        bridge.close()
        server.server_close()


if __name__ == "__main__":
    main()
