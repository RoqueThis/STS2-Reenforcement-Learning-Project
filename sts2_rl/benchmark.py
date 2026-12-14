import argparse
import numpy as np
from sb3_contrib import MaskablePPO
from sts2_rl.env import STS2CombatEnv


def detect_win(info: dict, ep_reward: float) -> bool:
    """Checks common info flags for combat victory, falling back to positive terminal reward."""
    for key in ("win", "won", "victory", "is_win", "combat_won"):
        if key in info:
            return bool(info[key])
    if "outcome" in info:
        return str(info["outcome"]).lower() in {"win", "victory"}
    return ep_reward > 0.0


def evaluate_agent(env: STS2CombatEnv, model: MaskablePPO | None, episodes: int, base_seed: int) -> dict:
    wins = 0
    rewards = []
    lengths = []
    final_hps = []

    for ep in range(episodes):
        obs, info = env.reset(seed=base_seed + ep)
        done = False
        ep_reward = 0.0
        steps = 0

        while not done:
            mask = env.action_masks()
            legal_actions = np.flatnonzero(mask)
            if len(legal_actions) == 0:
                raise RuntimeError(f"No legal actions available on episode {ep}, step {steps}.")

            if model is not None:
                action, _ = model.predict(obs, action_masks=mask, deterministic=True)
                action = int(action)
            else:
                action = int(np.random.choice(legal_actions))

            obs, reward, terminated, truncated, info = env.step(action)
            ep_reward += float(reward)
            steps += 1
            done = terminated or truncated

        if detect_win(info, ep_reward):
            wins += 1
        rewards.append(ep_reward)
        lengths.append(steps)
        if "player_hp" in info:
            final_hps.append(float(info["player_hp"]))

    return {
        "win_rate": (wins / episodes) * 100.0,
        "wins": wins,
        "episodes": episodes,
        "mean_reward": float(np.mean(rewards)),
        "std_reward": float(np.std(rewards)),
        "mean_steps": float(np.mean(lengths)),
        "mean_hp": float(np.mean(final_hps)) if final_hps else None,
    }


def main():
    parser = argparse.ArgumentParser(description="Compare random valid actions vs. trained MaskablePPO")
    parser.add_argument("--model-path", type=str, default="sts2_combat_ppo.zip", help="Path to trained .zip model")
    parser.add_argument("--episodes", type=int, default=200, help="Number of evaluation episodes per policy")
    parser.add_argument("--seed", type=int, default=42, help="Starting seed for matched comparisons")
    parser.add_argument("--live", action="store_true", help="Evaluate on live game socket instead of headless sim")
    args = parser.parse_args()

    env = STS2CombatEnv(use_socket=args.live)
    try:
        print(f"Loading trained policy from {args.model_path}...")
        model = MaskablePPO.load(args.model_path, env=env)

        print(f"Running {args.episodes} episodes for Random Policy (masked)...")
        random_stats = evaluate_agent(env, model=None, episodes=args.episodes, base_seed=args.seed)

        print(f"Running {args.episodes} episodes for Trained PPO Policy...")
        ppo_stats = evaluate_agent(env, model=model, episodes=args.episodes, base_seed=args.seed)

        print("\n=== Policy Comparison Results ===")
        header = f"{'Metric':<18} | {'Random (Masked)':<18} | {'Trained PPO':<18} | {'Delta':<12}"
        print(header)
        print("-" * len(header))

        wr_delta = ppo_stats["win_rate"] - random_stats["win_rate"]
        print(
            f"{'Win Rate':<18} | "
            f"{random_stats['win_rate']:>6.1f}% ({random_stats['wins']}/{args.episodes}) | "
            f"{ppo_stats['win_rate']:>6.1f}% ({ppo_stats['wins']}/{args.episodes}) | "
            f"{wr_delta:>+6.1f}%"
        )

        rew_delta = ppo_stats["mean_reward"] - random_stats["mean_reward"]
        print(
            f"{'Mean Reward':<18} | "
            f"{random_stats['mean_reward']:>6.2f} ± {random_stats['std_reward']:<6.2f} | "
            f"{ppo_stats['mean_reward']:>6.2f} ± {ppo_stats['std_reward']:<6.2f} | "
            f"{rew_delta:>+6.2f}"
        )

        step_delta = ppo_stats["mean_steps"] - random_stats["mean_steps"]
        print(
            f"{'Avg Steps/Combat':<18} | "
            f"{random_stats['mean_steps']:>17.1f} | "
            f"{ppo_stats['mean_steps']:>17.1f} | "
            f"{step_delta:>+6.1f}"
        )

        if random_stats["mean_hp"] is not None and ppo_stats["mean_hp"] is not None:
            hp_delta = ppo_stats["mean_hp"] - random_stats["mean_hp"]
            print(
                f"{'Avg Ending HP':<18} | "
                f"{random_stats['mean_hp']:>17.1f} | "
                f"{ppo_stats['mean_hp']:>17.1f} | "
                f"{hp_delta:>+6.1f}"
            )
    finally:
        env.close()


if __name__ == "__main__":
    main()