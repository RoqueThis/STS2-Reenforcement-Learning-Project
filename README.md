# STS2-Reenforcement-Learning-Project
A Slay The Spire 2 re-enforcement model that plays through the base game.

## Latest results

The headless run was stopped after 10 PPO iterations. On the same 100 Act 1
evaluation cases, PPO averaged **-0.004** reward, greedy **0.077**, and random
**-1.313**. PPO beat random but did not yet match greedy in this evaluation.

![PPO, greedy, and random reward comparison](results/act1-20261214/reward.png)

[Metrics](results/act1-20261214/metrics.json) |
[Checkpoint](results/act1-20261214/checkpoint/)

## Watch the checkpoint play

With Steam running and the game closed, deploy the bridge from Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\deploy.ps1
```

Enable the bridge mod in the game's settings, close the game, and start it
visibly:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\start.ps1 -Visible
```

In the dev container, from the repository root, run:

```bash
python -m sts2_rl.watch_live --host host.docker.internal
```

This plays one Act 1 fight using the published checkpoint and prints each
action. Use `--episodes 3` for more fights, `--delay 0.5` to change the pause
between actions, or `--encounter ENCOUNTER.VANTOM_BOSS` to select a fight.
For Python running on Windows, omit `--host`. Use `--help` for all options.
The runner connects to an already-running bridge; it does not switch an
existing headless game into visible mode. If interrupted mid-fight, restart
the game before starting a new fight.

## Headless Act 1 PPO

The trainer uses the real game through the mod, not the test simulator. With
Steam running, enable the Sts2RlBridge mod in the game settings, close the
game, then run on Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\deploy.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\start.ps1 -TimeScale 20
```

In the GPU dev container, rebuild after dependency changes and run:

```bash
python -m training.train_ppo --host host.docker.internal --iterations 600 --eval-interval 10 --episodes 100
```

Use `--help` for batch size, learning rate, GPU, output directory and other
options. Only one bridge client/game instance is used. A full run can take
many hours; the game, Steam, Docker, and this computer must remain running.
Battles can update modded game progress and Steam cloud data. A bridge error
stops training; after an interrupted fight, restart the game before retrying.
The installed game version may differ from the mod's originally tested version.

The callback records completed rollout rewards. Evaluation uses the same
100 seeded, round-robin Act 1 encounter cases for random, greedy and PPO,
including elites and bosses. Greedy estimates immediate damage for the
starting Strike and Bash, accounting for strength, weak, vulnerable and block;
otherwise it plays Defend or ends the turn. It is an approximation: the bridge
does not export all card damage modifiers. Random chooses uniformly among
legal actions. The reward is the change in player HP divided by maximum HP,
plus 1 for victory or minus 1 for defeat. Burning Blood healing is included.

Each new `results/run-*` directory contains tracked `metrics.json` and
`reward.png`, plus a single overwritten RLlib `checkpoint` saved at each
evaluation. Raw Ray logs remain local. The graph shows per-iteration rollout
rewards, deterministic PPO evaluation means and baseline means. A vertical line
marks the first *measured* PPO mean at or above greedy, if there is one; this
is not a guarantee of lasting improvement. Evaluation-boundary rollout
samples are included in the plotted rollout means but not used for training.

To re-evaluate a saved checkpoint, stop training first (the bridge accepts one
client), finish or restart any interrupted fight, and run:

```bash
python -m sts2_rl.eval_live --host host.docker.internal --checkpoint results/run-YYYYMMDD-HHMMSS/checkpoint --episodes 100
```

The encoded state is partial and uses a generic feature for non-starter cards;
strong performance or complete understanding of every encounter is not
guaranteed. See [protocol.md](docs/protocol.md) for bridge details.

## GPU development container

This container provides Python 3.11, CUDA-enabled PyTorch 2.5.1 (CUDA 12.4),
Ray RLlib 2.40.0, and Gymnasium 1.0.0. RLlib uses Gymnasium, the maintained
successor to Gym. The same image works with the RTX 3060 and RTX 4060; each
developer uses their own local GPU. The Windows game/mod and Linux training
container communicate through the bridge described above.

### Prerequisites on each Windows machine

1. Install a current [NVIDIA Windows GeForce driver](https://www.nvidia.com/Download/index.aspx)
   for your GPU. NVIDIA lists Windows driver **551.78** for
   [CUDA 12.4 Update 1](https://docs.nvidia.com/cuda/archive/12.4.1/cuda-toolkit-release-notes/index.html);
   528.33 is the CUDA 12.x minor-compatibility minimum, with
   [limitations](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html).
   Prefer the latest driver. Do **not** install an NVIDIA Linux driver inside WSL
   or the container: WSL exposes the Windows driver.
2. Use WSL 2 and update it from PowerShell with `wsl --update`. Check the
   distribution version with `wsl -l -v`.
3. Install and start [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/).
   Use Linux containers and the **WSL 2 based engine**, then enable your Ubuntu
   distribution under **Settings > Resources > WSL Integration** and apply.
   Docker Desktop handles GPU access; do not install a separate Linux NVIDIA
   driver or container toolkit for this Docker Desktop setup.
4. Install VS Code with the **WSL** and **Dev Containers** extensions. Keep the
   repository in the WSL filesystem, such as `~/projects/`, and open it in VS
   Code from WSL using `code .`.

The host Ubuntu version does not need to match the container's Debian version.
The PyTorch wheel supplies its CUDA runtime libraries; neither a host CUDA
Toolkit nor `nvcc` is required. The `CUDA Version` shown by `nvidia-smi` is the
driver's supported CUDA version, not necessarily the installed toolkit.
The shared `uv.lock` targets Linux x86-64 and pins the dependencies installed
into each developer's container; it does not share a virtual environment.

### Open and test

From the Ubuntu terminal, verify the host and Docker first:

```bash
nvidia-smi
docker version
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

The first Docker GPU test downloads the CUDA image. It should then display
your GPU. You do not need to run `uv sync` before these commands.

In VS Code, run **Dev Containers: Reopen in Container**. The first build
downloads several GB of dependencies. In the container terminal run:

```bash
python scripts/test_gpu.py
```

The script fails with a nonzero exit if CUDA is unavailable, a GPU matrix
operation fails, Ray cannot detect the GPU, or a small CartPole PPO training
iteration cannot run with its learner on CUDA. It is a smoke test, not a
performance benchmark. Ray and the small example may take a little while to
start; the game itself is not needed.

To change dependencies, edit `pyproject.toml`, run `uv lock` in the container,
and commit both `pyproject.toml` and `uv.lock`. Use **Dev Containers: Rebuild
Container** to install the updated lockfile. The build uses `uv sync --locked`
and fails if the lockfile is out of date.

### Troubleshooting

- If `nvidia-smi` fails in WSL, update the Windows NVIDIA driver and WSL before
  investigating Docker. On some WSL installations it is at
  `/usr/lib/wsl/lib/nvidia-smi`.
- If `docker version` fails in WSL, start Docker Desktop and enable WSL
  integration for the distribution. If the Docker GPU command fails, check the
  WSL 2 backend, Linux container mode, and driver. See
  [Docker's GPU guide](https://docs.docker.com/desktop/features/gpu/).
- If Docker reports **permission denied** connecting to `/var/run/docker.sock`,
  check the socket and your groups:

  ```bash
  docker context show
  ls -l /var/run/docker.sock
  id -nG
  ```

  If the context is `default`, the socket belongs to group `docker`, and your
  user is not in that group, add your user and start a shell with the new group:

  ```bash
  sudo usermod -aG docker "$USER"
  newgrp docker
  docker version
  ```

  On Ubuntu 26.04, if `newgrp` is not found, install it with
  `sudo apt install util-linux-extra` and retry `newgrp docker`. Alternatively,
  sign out of WSL and start a new login session after adding the group. Restart
  the VS Code WSL connection if it still uses the old group membership.
  **Docker group membership grants root-equivalent privileges** on the Docker
  host; only add trusted users. If the socket or context differs, investigate
  that configuration rather than changing the socket permissions.
- If the GPU is visible to Docker but PyTorch cannot use it, rebuild the
  container and check that `torch.version.cuda` prints `12.4`; see
  [NVIDIA's WSL guide](https://docs.nvidia.com/cuda/wsl-user-guide/index.html).
- If Ray runs out of shared memory or RAM, increase the resources available to
  WSL/Docker Desktop. The container requests 2 GiB of shared memory.
