import argparse
import time
import numpy as np
from sb3_contrib import MaskablePPO
from sts2_rl.env import STS2CombatEnv


def run_live_evaluation(model_path: str | None, episodes: int, step_delay: float):
    env = STS2CombatEnv(use_socket=True)
    model = None

    if model_path:
        print(f"Loading MaskablePPO model from {model_path}...")
        model = MaskablePPO.load(model_path, env=env)
    else:
        print("No --model-path provided; running valid random actions to test live bridge.")

    try:
        for ep in range(1, episodes + 1):
            obs, info = env.reset()
            done = False
            ep_reward = 0.0
            steps = 0

            print(f"\n--- Starting Live Episode {ep}/{episodes} ---")
            while not done:
                mask = env.action_masks()
                legal_actions = np.flatnonzero(mask)

                if len(legal_actions) == 0:
                    raise RuntimeError("Action mask returned zero legal actions.")

                if model is not None:
                    action, _ = model.predict(obs, action_masks=mask, deterministic=True)
                    action = int(action)
                else:
                    action = int(np.random.choice(legal_actions))

                obs, reward, terminated, truncated, info = env.step(action)
                ep_reward += float(reward)
                steps += 1
                done = terminated or truncated

                if step_delay > 0:
                    time.sleep(step_delay)

            print(f"Episode {ep} finished in {steps} steps | Total reward: {ep_reward:.2f}")
    finally:
        env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate MaskablePPO against live Slay the Spire 2")
    parser.add_argument(
        "--model-path",
        type=str,
        default=None,
        help="Path to trained .zip checkpoint (e.g. sts2_combat_ppo.zip). Omit for random legal actions.",
    )
    parser.add_argument("--episodes", type=int, default=3, help="Number of live combat episodes to run")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.25,
        help="Optional pause in seconds between actions so you can watch card animations",
    )
    args = parser.parse_args()

    run_live_evaluation(model_path=args.model_path, episodes=args.episodes, step_delay=args.delay)