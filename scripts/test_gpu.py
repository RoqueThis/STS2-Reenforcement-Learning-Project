"""Smoke-test CUDA, Gymnasium, and a single GPU-backed RLlib update."""

import sys

import gymnasium as gym
import ray
import torch
from ray.rllib.algorithms.ppo import PPOConfig
from ray.rllib.core import DEFAULT_MODULE_ID


def check_learner_device(learner):
    module = learner.module[DEFAULT_MODULE_ID]
    devices = {parameter.device.type for parameter in module.parameters()}
    if devices != {"cuda"}:
        raise RuntimeError(f"RLlib learner parameters are not all on CUDA: {devices}")
    print(f"RLlib learner parameter devices: {devices}", flush=True)


def main():
    print(f"PyTorch {torch.__version__}; CUDA build: {torch.version.cuda}", flush=True)
    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA is not available. Check the Windows NVIDIA driver, WSL 2, "
            "Docker GPU passthrough, and the troubleshooting steps in README.md."
        )

    print(f"GPU: {torch.cuda.get_device_name(0)}", flush=True)
    print(f"Compute capability: {torch.cuda.get_device_capability(0)}", flush=True)
    tensor = torch.ones((256, 256), device="cuda")
    result = tensor @ tensor
    torch.cuda.synchronize()
    if not torch.all(result == 256).item():
        raise RuntimeError("CUDA matrix multiplication returned an unexpected result")
    print("CUDA matrix multiplication: passed", flush=True)

    env = gym.make("CartPole-v1")
    try:
        observation, _ = env.reset(seed=0)
        observation, reward, terminated, truncated, _ = env.step(env.action_space.sample())
        print(f"Gymnasium step: observation shape {observation.shape}, reward {reward}", flush=True)
    finally:
        env.close()

    algorithm = None
    try:
        ray.init(include_dashboard=False)
        print(f"Ray resources: {ray.cluster_resources()}", flush=True)
        if ray.cluster_resources().get("GPU", 0) < 1:
            raise RuntimeError("Ray did not detect a GPU")

        config = (
            PPOConfig()
            .environment("CartPole-v1")
            .framework("torch")
            .env_runners(num_env_runners=0)
            .learners(num_learners=0, num_gpus_per_learner=1)
            .training(train_batch_size_per_learner=256, minibatch_size=128, num_epochs=1)
        )
        algorithm = config.build()
        algorithm.learner_group.foreach_learner(check_learner_device)
        training_result = algorithm.train()
        if training_result.get("training_iteration") != 1:
            raise RuntimeError("RLlib did not complete its first training iteration")
        print("RLlib PPO training iteration: passed", flush=True)
    finally:
        if algorithm is not None:
            algorithm.stop()
        ray.shutdown()

    print("GPU and RL stack smoke test passed.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Smoke test failed: {exc}", file=sys.stderr)
        raise
