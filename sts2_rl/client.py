"""PLAN: Socket client for the bridge.

- Connects to host.docker.internal:<port> (configurable), sends hello, checks versions.
- Methods: start_combat(), send_action(), set_speed(), close().
- Timeouts and reconnect handling.
"""
import json
import socket
from typing import Tuple
from sts2_rl.protocol import CardState, CombatState, EnemyState


class STS2SocketClient:
    """Newline-delimited JSON TCP client for connecting to mock_server or the live STS2 mod."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8080, timeout: float = 10.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock: socket.socket = None
        self.reader = None

    def connect(self):
        if self.sock is not None:
            self.close()
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.reader = self.sock.makefile("r", encoding="utf-8")

    def reset(self, scenario: str = "random") -> CombatState:
        if self.sock is None:
            self.connect()
        resp = self._send_recv({"cmd": "RESET", "scenario": scenario})
        return self._parse_state(resp["state"])

    def step(self, action_id: int) -> Tuple[CombatState, float, bool]:
        resp = self._send_recv({"cmd": "STEP", "action_id": int(action_id)})
        return self._parse_state(resp["state"]), float(resp["reward"]), bool(resp["done"])

    def _send_recv(self, payload: dict) -> dict:
        raw = json.dumps(payload) + "\n"
        self.sock.sendall(raw.encode("utf-8"))
        line = self.reader.readline()
        if not line:
            raise ConnectionError("STS2 server closed the TCP connection.")
        return json.loads(line)

    @staticmethod
    def _parse_state(data: dict) -> CombatState:
        data["hand"] = [CardState(**c) for c in data.get("hand", [])]
        data["enemies"] = [EnemyState(**e) for e in data.get("enemies", [])]
        return CombatState(**data)

    def close(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        if self.sock:
            self.sock.close()
            self.sock = None