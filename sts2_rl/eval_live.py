"""Evaluate a saved RLlib checkpoint against matched greedy and random baselines."""

import argparse
import json
from pathlib import Path

from ray.rllib.policy.policy import Policy

from sts2_rl.benchmark import evaluate, evaluation_cases
from sts2_rl.env import STS2CombatEnv
from training.train_ppo import register_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=15600)
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.episodes < 1:
        parser.error("--episodes must be positive")
    register_model()
    checkpoint = Path(args.checkpoint) / "policies" / "default_policy"
    policy = Policy.from_checkpoint(str(checkpoint))
    env = STS2CombatEnv({"host": args.host, "port": args.port})
    try:
        env.client.connect()
        cases = evaluation_cases(env, args.episodes, args.seed)
        result = {name: evaluate(env, cases, policy, args.seed) for name, policy in (
            ("random", "random"), ("greedy", "greedy"),
            ("ppo", lambda obs: policy.compute_single_action(obs, explore=False)[0]),
        )}
        print(json.dumps(result, indent=2))
    finally:
        env.close()


if __name__ == "__main__":
    main()
