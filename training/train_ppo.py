"""PLAN: RLlib PPO training entry point.

- Registers the env and an action-masking model.
- Config: ports of the running game instances, scenario settings, checkpoint dir.
- Logs win rate and average HP lost.
"""
import argparse
import time
import torch
from sb3_contrib import MaskablePPO
from sb3_contrib.common.wrappers import ActionMasker
from sts2_rl.env import STS2CombatEnv


def mask_fn(env):
    return env.unwrapped.action_masks()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Train against live game socket instead of headless sim")
    parser.add_argument("--timesteps", type=int, default=200_000, help="Total training timesteps")
    parser.add_argument("--save-path", type=str, default="sts2_combat_ppo", help="Output model path (without .zip)")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Training on device: {device} | Live socket: {args.live}")

    base_env = STS2CombatEnv(use_socket=args.live)
    env = ActionMasker(base_env, mask_fn)

    if not args.live:
        t0 = time.perf_counter()
        obs, _ = env.reset()
        for _ in range(10_000):
            mask = mask_fn(env)
            legal_actions = [i for i, valid in enumerate(mask) if valid]
            obs, _, terminated, truncated, _ = env.step(legal_actions[0])
            if terminated or truncated:
                obs, _ = env.reset()
        dt = time.perf_counter() - t0
        print(f"Headless simulator speed: {10_000 / dt:,.0f} steps/sec")

    model = MaskablePPO(
        "MlpPolicy",
        env,
        verbose=1,
        device=device,
        learning_rate=3e-4,
        n_steps=2048,
        batch_size=256,
        policy_kwargs=dict(net_arch=[256, 256]),
    )
    model.learn(total_timesteps=args.timesteps)
    model.save(args.save_path)
    print(f"Saved trained model to {args.save_path}.zip")
    env.close()