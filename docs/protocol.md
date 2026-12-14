# Bridge protocol

The Windows mod serves protocol version `1` over newline-delimited UTF-8 JSON.
The Python RL stack connects through `sts2_rl/client.py`; see the
[observation/action guide](./observation-action-guide.md) for a transport
example and the [README](../README.md) for training.

## Run and test

With Steam running and the game closed, from the Windows repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\deploy.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\start.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\test-bridge.ps1 -Shutdown
```

The launcher defaults to headless mode at time scale 8 and prints the game PID
and listening port. The test waits for startup, verifies main-thread dispatch,
speed control, invalid requests, card plays and turn ends, wins and losses,
reset after both outcomes, three encounters and deterministic replay. It prints
the replay file path under `mod\replays\`, then asks the game to quit. The test
plays a fixed rule-based sequence; it is not an RL agent. The game may update
modded profile/progress files and Steam cloud data during these runs.

To test the Act 1 roster instead, start the bridge and run:

The `-Act1` and `-Encounter` examples in this section require an extended
local version of `test-bridge.ps1` that is not included in this snapshot.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\test-bridge.ps1 -Act1 -Shutdown
```

This checks encounter selection and replay, then ends turns until Ironclad
loses to each listed encounter. It also plays cards against an elite and a boss
and replays the boss battle. It can take much longer than the default test.

To run and record a single selected boss fight instead, start the bridge and
run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\test-bridge.ps1 -Encounter 'ENCOUNTER.VANTOM_BOSS' -Seed TEST1 -Shutdown
```

The fixed test policy plays the battle to a win or loss, checks its replay, and
prints the saved replay path. Use `-Encounter act1` to choose from the full
roster by seed.

To watch that recorded battle, use the path printed by the test:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\start.ps1 -Visible
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\test-bridge.ps1 -ReplayPath 'C:\path\to\the\printed\replay.json' -Shutdown
```

Visible mode defaults to time scale 1. Replay re-executes recorded actions and
checks every returned state, rather than playing a video. It requires the same
game version and fails explicitly if a state diverges; deterministic behavior
across different game versions or machines is not guaranteed. Opening and
watching the game window is a manual visual check.

The log is `%APPDATA%\SlayTheSpire2\logs\godot.log`. A direct launch needs
`SteamAppId=2868840` and `SteamGameId=2868840`; `start.ps1` sets these for the
launched game. `-TimeScale` changes the default speed, and `-Port` selects a
different listener port. Close an existing game before starting or deploying.

## Transport and configuration

- Set `STS2RL_ENABLED=1` in the game environment to enable the bridge. Without
  it, the mod does not listen or change the game's time scale.
- While the bridge is enabled, tutorial checks are suppressed in memory. The
  mod does not change the saved tutorial preference; normal launches retain it.
- The default address is `127.0.0.1:15600`; `STS2RL_BIND_ADDRESS` and
  `STS2RL_PORT` override it. The launcher deliberately binds loopback.
- On the tested Docker Desktop installation the container reached the Windows
  loopback listener at `host.docker.internal:15600`; other Docker/network
  configurations may need separate setup.
- `STS2RL_TOKEN` is optional on loopback and required for non-loopback binds.
  When set, every connection must provide it in `hello`. Traffic is **plaintext**,
  not TLS; do not expose the port to untrusted networks.
- One client is served at a time. Send one JSON object followed by a newline,
  and read one response line before sending another. Requests are limited to
  65,536 characters. No input or response includes a potion action.

For example, after starting a fresh bridge, run this in the dev container using
its existing Python interpreter and standard library:

```bash
python - <<'PY'
import json
import socket
import time

with socket.create_connection(("host.docker.internal", 15600), timeout=10) as sock:
    sock.settimeout(120)
    with sock.makefile("rwb") as stream:
        def request(message):
            stream.write((json.dumps(message) + "\n").encode())
            stream.flush()
            line = stream.readline()
            if not line:
                raise ConnectionError("bridge disconnected")
            response = json.loads(line)
            if response["type"] == "error":
                raise RuntimeError(response["message"])
            return response

        print(request({"type": "hello", "protocol_version": 1}))
        for _ in range(90):
            if request({"type": "status"})["ready"]:
                break
            time.sleep(1)
        else:
            raise TimeoutError("game did not finish starting")
        state = request({"type": "start_combat", "seed": "TEST3"})
        print(state)
        action = state["legal_actions"][0]
        print(request({"type": "action", "action": action}))
PY
```

This example leaves the battle in progress. To save an evaluation replay from
your own client, request `get_replay` and save its entire response as JSON;
copy the file to Windows before using the visible replay command if necessary.

## Requests

The first request must be `{"type":"hello","protocol_version":1}`. Add
`"token":"..."` when configured. The response is `hello_ok` with
`protocol_version` and `game_version`; invalid handshakes are rejected and the
connection closes. Subsequent requests:

- `{"type":"status"}`: `status_ok` with `ready`, `on_main_thread`, and
  `time_scale`. Wait until `ready` is true before starting. Once ready,
  `tutorials_suppressed` confirms the bridge's tutorial patch is active.
- `{"type":"start_combat","seed":"TEST1"}`: start a new single-player
  Ironclad starter-deck battle and return `state`. Seed is a string of 1–20
  characters and cannot be all whitespace. By default it selects among Nibbits,
  Toadpoles, and Fuzzy Wurm/Crawler weak encounters, and seeds the game. A finished bridge battle
  is cleaned up before the next start. Starting while a battle is active is
  rejected; if initialization fails, restart the game before retrying.
- `{"type":"get_encounters"}`: list the installed game's Act 1 (Overgrowth)
  encounters as objects with `id`, `category` (`weak`, `monster`, `elite`, or
  `boss`), and possible `monsters`. A single encounter can contain multiple
  enemies or vary its composition.
- To choose a listed encounter, add its exact ID, e.g.
  `{"type":"start_combat","seed":"TEST1","encounter":"ENCOUNTER.VANTOM_BOSS"}`.
  Use `"encounter":"act1"` instead to select from the complete Act 1 roster
  deterministically from the seed. Omitting `encounter` retains the original
  three-encounter selection. The chosen encounter is saved in new replay traces;
  old replay files remain supported.
- `{"type":"get_state"}`: return the current `state`.
- `{"type":"action","action":{"type":"play_card","card_index":0,"target_index":0}}`:
  play a card at the given hand index against the given enemy index. For a card
  without a target, omit `target_index` or use `null`.
- `{"type":"action","action":{"type":"end_turn"}}`: end the player turn.
  Actions return the next decision state or a terminal state.
- `{"type":"set_speed","time_scale":8}`: set Godot's time scale from 0.1
  through 20 and return `ok`. `skip_animations:true` is not implemented and
  is rejected; speedup uses the engine time scale, not animation patches.
- `{"type":"get_replay"}`: return a `replay` object containing version,
  seed, actions, and the initial and subsequent JSON states. Save the **entire
  response** as a UTF-8 `.json` file for `test-bridge.ps1 -ReplayPath`. A
  failed action other than an invalid argument invalidates the trace.
- `{"type":"shutdown"}`: acknowledge with `ok` and quit the game.

Bad requests return `{"type":"error","message":"..."}`. If a valid action
times out or fails unexpectedly, do not assume whether it executed; restart the
game before continuing.

## State

`state` has `phase` (`player_turn`, `waiting`, `combat_won`, or
`combat_lost`), `seed`, `encounter`, and `turn`. It also includes:

- `player`: HP, maximum HP, block, energy, statuses, relic IDs, and potion IDs.
- `deck`, `draw_pile`, `discard_pile`, and `exhaust_pile`: card IDs in game
  order. The draw pile is exposed, so this is privileged training information.
- `hand`: IDs, cost, upgrade flag, card type, keywords, target type, valid
  enemy indices, and playability.
- `enemies`: IDs, HP, maximum HP, block, alive flag, move ID, statuses, and
  intents including attack damage and hit count where applicable.
- `legal_actions`: action objects accepted by the action request. Indices
  refer to the current snapshot and can change after every action.

This is the currently exported combat state, not every internal engine or RNG
field. Battles start with the standard Ironclad starter cards and no potion use.
