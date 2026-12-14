"""Gymnasium environment backed by a running, headless STS2 bridge."""

import os
import gymnasium as gym
from gymnasium import spaces
import numpy as np

from sts2_rl.client import STS2SocketClient
from sts2_rl.encoder import OBS_DIM, encode_state
from sts2_rl.protocol import ACTION_SPACE_SIZE


class STS2CombatEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, config=None):
        config = config or {}
        self.client = STS2SocketClient(
            host=config.get("host", "127.0.0.1"), port=config.get("port", 15600),
            token=config.get("token") or os.environ.get("STS2RL_TOKEN"),
        )
        self.encounter = config.get("encounter", "act1")
        self.reuse_initial_reset = config.get("reuse_initial_reset", False)
        self.state = None
        self.actions = {}
        self.steps = 0
        self.observation_space = spaces.Dict({
            "observations": spaces.Box(-np.inf, np.inf, shape=(OBS_DIM,), dtype=np.float32),
            "action_mask": spaces.Box(0, 1, shape=(ACTION_SPACE_SIZE,), dtype=np.float32),
        })
        self.action_space = spaces.Discrete(ACTION_SPACE_SIZE)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if self.state is not None and self.state["phase"] not in ("combat_won", "combat_lost"):
            if self.reuse_initial_reset and self.steps == 0:
                obs, self.actions = encode_state(self.state)
                return obs, {"encounter": self.state["encounter"], "seed": self.state["seed"]}
            raise RuntimeError("Cannot reset an active combat")
        if self.client.sock is None:
            self.client.connect()
        game_seed = (options or {}).get("game_seed")
        if game_seed is None:
            game_seed = str(int(self.np_random.integers(0, 2**63)))
        else:
            game_seed = str(game_seed)
        encounter = (options or {}).get("encounter", self.encounter)
        self.state = self.client.start_combat(game_seed, encounter)
        self.steps = 0
        if self.state["phase"] != "player_turn":
            raise RuntimeError(f"Unexpected initial phase: {self.state['phase']}")
        obs, self.actions = encode_state(self.state)
        return obs, {"encounter": self.state["encounter"], "seed": game_seed}

    def step(self, action):
        if not self.action_space.contains(action) or int(action) not in self.actions:
            raise ValueError(f"Illegal or stale action: {action}")
        previous_hp = self.state["player"]["hp"]
        self.state = self.client.action(self.actions[int(action)])
        self.steps += 1
        phase = self.state["phase"]
        if phase not in ("player_turn", "combat_won", "combat_lost"):
            raise RuntimeError(f"Unexpected bridge phase: {phase}")
        terminated = phase in ("combat_won", "combat_lost")
        reward = (self.state["player"]["hp"] - previous_hp) / self.state["player"]["max_hp"]
        if terminated:
            reward += 1 if phase == "combat_won" else -1
        obs, self.actions = encode_state(self.state)
        return obs, float(reward), terminated, False, {
            "won": phase == "combat_won", "encounter": self.state["encounter"],
            "player_hp": self.state["player"]["hp"],
        }

    def close(self):
        self.client.close()
