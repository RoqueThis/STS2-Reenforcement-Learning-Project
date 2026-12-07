"""PLAN: Socket client for the bridge.

- Connects to host.docker.internal:<port> (configurable), sends hello, checks versions.
- Methods: start_combat(), send_action(), set_speed(), close().
- Timeouts and reconnect handling.
"""
