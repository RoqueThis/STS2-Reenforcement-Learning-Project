"""Client for the newline-delimited JSON game bridge."""

import json
import socket
import time


class STS2SocketClient:
    def __init__(self, host="127.0.0.1", port=15600, token=None, timeout=120):
        self.host, self.port, self.token, self.timeout = host, port, token, timeout
        self.sock = None
        self.reader = None
        self.game_version = None

    def connect(self):
        if self.sock is not None:
            raise RuntimeError("Bridge is already connected")
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.reader = self.sock.makefile("r", encoding="utf-8")
        hello = {"type": "hello", "protocol_version": 1}
        if self.token:
            hello["token"] = self.token
        try:
            self.game_version = self.request(hello, "hello_ok")["game_version"]
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                status = self.request({"type": "status"}, "status_ok")
                if status["ready"]:
                    if not status["tutorials_suppressed"]:
                        raise RuntimeError("Bridge tutorial suppression is not active")
                    return
                time.sleep(1)
            raise TimeoutError("Game did not become ready")
        except Exception:
            self.close()
            raise

    def request(self, message, expected):
        if self.sock is None or self.reader is None:
            raise RuntimeError("Bridge is not connected")
        self.sock.sendall((json.dumps(message) + "\n").encode("utf-8"))
        line = self.reader.readline()
        if not line:
            raise ConnectionError("Bridge closed the connection")
        response = json.loads(line)
        if response.get("type") == "error":
            raise RuntimeError(f"Bridge error: {response.get('message')}")
        if response.get("type") != expected:
            raise RuntimeError(f"Expected {expected}, received {response.get('type')}")
        return response

    def start_combat(self, seed, encounter="act1"):
        return self.request({"type": "start_combat", "seed": seed, "encounter": encounter}, "state")

    def action(self, action):
        return self.request({"type": "action", "action": action}, "state")

    def close(self):
        if self.reader is not None:
            self.reader.close()
            self.reader = None
        if self.sock is not None:
            self.sock.close()
            self.sock = None
