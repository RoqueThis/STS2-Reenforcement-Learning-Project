"""PLAN: Gymnasium environment for one Ironclad combat.

- reset(): sample a scenario, send start_combat, return the encoded observation.
- step(action): send the action, compute reward, detect combat end.
- Observation includes an action mask (for MaskablePPO / RLlib masking).
- Works against the real mod or tests/mock_server.py.
"""
import gymnasium as gym
from gymnasium import spaces
import numpy as np
from sts2_rl.protocol import ACTION_SPACE_SIZE, MAX_HAND_SIZE, END_TURN_ACTION
from sts2_rl.encoder import OBS_DIM, encode_state
from sts2_rl.client import STS2SocketClient
from tests.mock_server import HeadlessCombatSimulator


class STS2CombatEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, scenario: str = "random", use_socket: bool = False, host: str = "127.0.0.1", port: int = 8080, seed: int = None):
        super().__init__()
        self.scenario = scenario
        self.use_socket = use_socket
        self.last_state = None

        if self.use_socket:
            self.client = STS2SocketClient(host=host, port=port)
            self.sim = None
        else:
            self.sim = HeadlessCombatSimulator(seed=seed)
            self.client = None

        self.observation_space = spaces.Box(low=-2.0, high=5.0, shape=(OBS_DIM,), dtype=np.float32)
        self.action_space = spaces.Discrete(ACTION_SPACE_SIZE)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        if self.use_socket:
            self.last_state = self.client.reset(scenario=self.scenario)
        else:
            if seed is not None:
                self.sim.rng.seed(seed)
            self.last_state = self.sim.reset(scenario=self.scenario)
        return encode_state(self.last_state), {}

    def step(self, action: int):
        if self.use_socket:
            self.last_state, reward, done = self.client.step(int(action))
            info = {"won": self.last_state.won}
        else:
            self.last_state, reward, done, info = self.sim.step(int(action))
        return encode_state(self.last_state), float(reward), done, False, info

    def action_masks(self) -> np.ndarray:
        if not self.use_socket:
            return self.sim.get_action_mask()

        # Compute action mask directly from CombatState when running over TCP
        mask = np.zeros(ACTION_SPACE_SIZE, dtype=bool)
        mask[END_TURN_ACTION] = True
        if self.last_state is None or self.last_state.done:
            return mask

        alive_targets = [i for i, e in enumerate(self.last_state.enemies) if e.hp > 0]
        for h_idx, card in enumerate(self.last_state.hand[:MAX_HAND_SIZE]):
            if card.cost > self.last_state.energy or not card.playable:
                continue
            if card.target_type == "ENEMY":
                for t_idx in alive_targets:
                    mask[t_idx * MAX_HAND_SIZE + h_idx] = True
            else:
                mask[h_idx] = True
        return mask

    def close(self):
        if self.client:
            self.client.close()