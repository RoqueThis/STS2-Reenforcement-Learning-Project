"""Train masked RLlib PPO on the real headless game bridge."""

import argparse
from datetime import datetime
import json
from pathlib import Path

import numpy as np
import torch
from ray.rllib.algorithms.callbacks import DefaultCallbacks
from ray.rllib.algorithms.ppo import PPOConfig
from ray.rllib.models import ModelCatalog
from ray.rllib.models.torch.fcnet import FullyConnectedNetwork
from ray.rllib.models.torch.torch_modelv2 import TorchModelV2
from torch import nn

from sts2_rl.benchmark import evaluate, evaluation_cases
from sts2_rl.env import STS2CombatEnv

EVALUATION = {"pending": None, "cases": None, "results": [], "rewards": []}


class MaskedActorCritic(TorchModelV2, nn.Module):
    def __init__(self, obs_space, action_space, num_outputs, model_config, name):
        TorchModelV2.__init__(self, obs_space, action_space, num_outputs, model_config, name)
        nn.Module.__init__(self)
        original = getattr(obs_space, "original_space", obs_space)
        self.network = FullyConnectedNetwork(
            original["observations"], action_space, num_outputs, model_config, name + "_network"
        )

    def forward(self, input_dict, state, seq_lens):
        obs = input_dict["obs"]
        logits, state = self.network({"obs": obs["observations"]}, state, seq_lens)
        mask = torch.clamp(torch.log(obs["action_mask"]), min=-1e9)
        return logits + mask, state

    def value_function(self):
        return self.network.value_function()


def register_model():
    ModelCatalog.register_custom_model("sts2_masked_actor_critic", MaskedActorCritic)


class RewardCallback(DefaultCallbacks):
    def on_episode_end(self, *, base_env, policies, episode, env_index, **kwargs):
        info = episode.last_info_for()
        if info is None or "won" not in info:
            raise RuntimeError("Completed episode is missing its win outcome")
        episode.custom_metrics["win"] = float(info["won"])
        EVALUATION["rewards"].append(float(episode.total_reward))
        iteration = EVALUATION["pending"]
        if iteration is not None:
            EVALUATION["pending"] = None
            env = base_env.get_sub_environments()[env_index]
            policy = policies["default_policy"]
            result = evaluate(
                env, EVALUATION["cases"],
                lambda obs: policy.compute_single_action(obs, explore=False)[0],
                progress=f"PPO evaluation {iteration}",
            )
            result["iteration"] = iteration
            EVALUATION["results"].append(result)
            print(f"Evaluation at iteration {iteration}: {result['mean_reward']:.3f}", flush=True)


def write_metrics(output, data):
    path = output / "metrics.json"
    temporary = output / "metrics.json.tmp"
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def save_results(output, data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    write_metrics(output, data)
    fig, ax = plt.subplots(figsize=(10, 6))
    points = data["iterations"]
    ax.plot([p["iteration"] for p in points], [p["train_reward_mean"] for p in points],
            label="PPO rollout mean", color="tab:blue", alpha=0.65)
    evaluations = data["evaluations"]
    if evaluations:
        ax.plot([e["iteration"] for e in evaluations], [e["mean_reward"] for e in evaluations],
                marker="o", color="tab:green", label="PPO evaluation mean")
    for label, color in (("greedy", "tab:orange"), ("random", "tab:gray")):
        baseline = data["baselines"][label]
        ax.axhline(baseline["mean_reward"], linestyle="--", color=color,
                   label=f"{label.title()} mean ({baseline['episodes']} episodes)")
    crossings = [e for e in evaluations if e["mean_reward"] >= data["baselines"]["greedy"]["mean_reward"]]
    if crossings:
        first = crossings[0]
        ax.axvline(first["iteration"], color="green", alpha=0.5,
                   label=f"First measured greedy match: {first['iteration']}")
    ax.set(xlabel="PPO iteration", ylabel="Mean episode reward",
           title="Act 1: headless Ironclad starting deck")
    ax.grid(alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(output / "reward.png")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=15600)
    parser.add_argument("--iterations", type=int, default=600)
    parser.add_argument("--eval-interval", type=int, default=10)
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--minibatch-size", type=int, default=64)
    parser.add_argument("--sgd-epochs", type=int, default=5)
    parser.add_argument("--learning-rate", type=float, default=0.0003)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--gpu", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--output", default=None, help="New results directory")
    args = parser.parse_args()
    if min(args.iterations, args.eval_interval, args.episodes, args.batch_size,
           args.minibatch_size, args.sgd_epochs) <= 0 or args.minibatch_size > args.batch_size:
        parser.error("Counts must be positive and minibatch size cannot exceed batch size")
    if args.gpu == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA was requested but is unavailable")
    use_gpu = torch.cuda.is_available() and args.gpu != "cpu"
    output = Path(args.output or f"results/run-{datetime.now():%Y%m%d-%H%M%S}").resolve()
    output.mkdir(parents=True, exist_ok=False)
    env_config = {"host": args.host, "port": args.port}
    print(f"Results: {output}; device: {'cuda' if use_gpu else 'cpu'}", flush=True)
    data = {"config": vars(args), "status": "baselines", "game_version": None,
            "cases": [], "baselines": {}, "iterations": [], "evaluations": []}
    write_metrics(output, data)

    env = STS2CombatEnv(env_config)
    try:
        env.client.connect()
        data["game_version"] = env.client.game_version
        cases = evaluation_cases(env, args.episodes, args.seed)
        data["cases"] = cases
        write_metrics(output, data)
        for name in ("random", "greedy"):
            print(f"Evaluating {name}: {args.episodes} episodes", flush=True)
            def save_baseline(stats):
                data["baselines"][name] = stats
                write_metrics(output, data)
            data["baselines"][name] = evaluate(env, cases, name, args.seed, progress=name,
                                                on_progress=save_baseline)
            write_metrics(output, data)
            print(f"{name} mean reward: {data['baselines'][name]['mean_reward']:.3f}", flush=True)
    except Exception as exc:
        data.update(status="failed", error=str(exc))
        write_metrics(output, data)
        raise
    finally:
        env.close()
    data["status"] = "training"
    save_results(output, data)
    EVALUATION.update(pending=None, cases=cases, results=[], rewards=[])
    register_model()
    config = (PPOConfig()
              .api_stack(enable_rl_module_and_learner=False, enable_env_runner_and_connector_v2=False)
              .environment(STS2CombatEnv, env_config={**env_config, "reuse_initial_reset": True},
                           disable_env_checking=True)
              .framework("torch")
              .resources(num_gpus=int(use_gpu))
              .env_runners(num_env_runners=0, rollout_fragment_length=min(args.batch_size, 32))
              .training(train_batch_size=args.batch_size, minibatch_size=args.minibatch_size,
                        num_epochs=args.sgd_epochs, lr=args.learning_rate,
                        model={"custom_model": "sts2_masked_actor_critic", "fcnet_hiddens": [128, 128]})
              .callbacks(RewardCallback)
              .debugging(seed=args.seed))
    algo = None
    try:
        algo = config.build()
        for iteration in range(1, args.iterations + 1):
            EVALUATION["rewards"] = []
            result = algo.train()
            if iteration % args.eval_interval == 0 or iteration == args.iterations:
                EVALUATION["pending"] = iteration
                while EVALUATION["pending"] is not None:
                    algo.env_runner.sample()
            rewards = EVALUATION["rewards"]
            mean = float(np.mean(rewards)) if rewards else None
            data["iterations"].append({"iteration": iteration,
                                       "train_reward_mean": mean,
                                       "rollout_rewards": rewards,
                                       "timesteps_total": result["timesteps_total"]})
            data["evaluations"] = list(EVALUATION["results"])
            save_results(output, data)
            if iteration % args.eval_interval == 0 or iteration == args.iterations:
                algo.save(str(output / "checkpoint"))
            print(f"Iteration {iteration}: reward={mean}, steps={result['timesteps_total']}", flush=True)
        data["status"] = "completed"
        write_metrics(output, data)
    except Exception as exc:
        data.update(status="failed", error=str(exc))
        write_metrics(output, data)
        raise
    finally:
        if algo is not None:
            algo.stop()


if __name__ == "__main__":
    main()
