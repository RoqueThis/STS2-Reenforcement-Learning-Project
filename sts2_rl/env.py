"""PLAN: Gymnasium environment for one Ironclad combat.

- reset(): sample a scenario, send start_combat, return the encoded observation.
- step(action): send the action, compute reward, detect combat end.
- Observation includes an action mask (for MaskablePPO / RLlib masking).
- Works against the real mod or tests/mock_server.py.
"""
