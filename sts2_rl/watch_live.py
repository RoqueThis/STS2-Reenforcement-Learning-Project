"""Play visible Act 1 fights with a saved RLlib PPO policy."""

import argparse
import math
from pathlib import Path
import time

from ray.rllib.policy.policy import Policy

from sts2_rl.env import STS2CombatEnv
from training.train_ppo import register_model

DEFAULT_CHECKPOINT = (
    Path(__file__).resolve().parent.parent / "results" / "act1-20261214" / "checkpoint"
)


def describe_action(state, action):
    if action["type"] == "end_turn":
        return "End turn"
    card = state["hand"][action["card_index"]]["id"]
    target = action.get("target_index")
    if target is None:
        return f"Play {card}"
    return f"Play {card} on {state['enemies'][target]['id']} (target {target})"


def play(policy, env, episodes, seed, delay):
    for episode in range(episodes):
        obs, info = env.reset(seed=seed + episode)
        print(
            f"\nFight {episode + 1}/{episodes}: {info['encounter']} (seed {info['seed']})",
            flush=True,
        )
        total_reward = 0.0
        terminated = truncated = False
        while not (terminated or truncated):
            action = int(policy.compute_single_action(obs, explore=False)[0])
            print(f"Turn {env.state['turn']}: {describe_action(env.state, env.actions[action])}", flush=True)
            if delay:
                time.sleep(delay)
            obs, reward, terminated, truncated, info = env.step(action)
            total_reward += reward
        outcome = "truncated" if truncated else ("won" if info["won"] else "lost")
        print(f"Fight {outcome}: reward {total_reward:.3f}, HP {info['player_hp']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=15600)
    parser.add_argument("--encounter", default="act1", help="act1 or an exact encounter ID")
    parser.add_argument("--episodes", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds to pause before each action")
    args = parser.parse_args()
    if args.episodes < 1 or args.seed < 0 or not 1 <= args.port <= 65535:
        parser.error("Episodes must be positive, seed nonnegative, and port between 1 and 65535")
    if not math.isfinite(args.delay) or args.delay < 0:
        parser.error("Delay must be a nonnegative finite number")
    checkpoint = args.checkpoint / "policies" / "default_policy"
    if not (checkpoint / "policy_state.pkl").is_file():
        parser.error(f"Policy checkpoint not found: {checkpoint}")

    register_model()
    policy = Policy.from_checkpoint(str(checkpoint))
    env = STS2CombatEnv({"host": args.host, "port": args.port, "encounter": args.encounter})
    try:
        play(policy, env, args.episodes, args.seed, args.delay)
    finally:
        env.close()


if __name__ == "__main__":
    main()
