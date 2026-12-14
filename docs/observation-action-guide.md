# Connecting observations and actions

This guide shows how to turn the bridge's JSON combat state into a fixed-size
Gymnasium observation and send a discrete action back. The example below is
illustrative and does not use the same features as the training environment in
`sts2_rl/env.py`. The complete wire contract is in [protocol.md](./protocol.md).

## 1. Start the bridge

On Windows, with Steam running and the game closed, from the Windows repository
root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\deploy.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\mod\start.ps1
```

Expect `Bridge listening on 127.0.0.1:15600`. The mod suppresses tutorials
while the bridge is enabled, without changing the saved tutorial preference.
The game can still update modded progress and Steam cloud data during battles.

Run the Python example below in the existing dev container, where Gymnasium and
NumPy are installed. On the tested Docker Desktop setup the host is
`host.docker.internal`; for Python running directly on Windows use
`127.0.0.1` instead. For other network setups see [protocol.md](./protocol.md).
The bridge serves one connection at a time, and traffic is plaintext. If
`STS2RL_TOKEN` is configured, pass it in the first `hello` request.

## 2. Understand the observation

`start_combat`, `get_state`, and successful `action` requests return a JSON
`state`. Its `phase` is `player_turn`, `waiting`, `combat_won`, or
`combat_lost`. During a player turn, `legal_actions` contains the exact action
objects the bridge will accept. Card indices address the current `hand` array;
target indices address the current `enemies` array. Both can change after
**every** action, so rebuild the mask from the latest state.

The raw state also includes:

| Field | Information |
| --- | --- |
| `player` | HP, maximum HP, block, energy, statuses, relics, potions |
| `hand` | Card ID, cost, upgrade, type, keywords, targets, playability |
| `enemies` | Monster ID, HP, block, alive flag, move, statuses, intents |
| `deck`, `draw_pile`, `discard_pile`, `exhaust_pile` | Card IDs, in game order |
| `turn`, `seed`, `encounter` | Battle context |

Draw-pile order is privileged information. The JSON is not every internal
engine or RNG field. The bridge does **not** create a Gymnasium space for you.

### Example fixed-size layout

Choose capacities for a training run, freeze them, and reject overflow rather
than silently dropping cards or enemies. The example uses 20 hand slots and
10 enemy slots; these are **adapter limits**, not guarantees about the game.
It uses `int32` arrays and zero-padding. `present` distinguishes an empty slot.

| Observation key | Shape | Features |
| --- | --- | --- |
| `player` | `(5,)` | HP, max HP, block, energy, turn |
| `hand` | `(20, 6)` | present, card ID index, cost, upgraded, playable, needs target |
| `enemies` | `(10, 6)` | present, monster ID index, HP, max HP, block, alive |
| `action_mask` | `(221,)` | 1 for a legal action, 0 otherwise |

This is deliberately a **partial** observation: it omits statuses, enemy
intents, card keywords, deck/piles, relics, and encounter ID. Extend the layout
with padded arrays, length/presence masks, and ID vocabularies before relying on
those features. Missing information can make the observation insufficient for
the decision; an action mask does not replace the missing state.

Reserve vocabulary index 0 for padding. Use stable, versioned mappings for card,
monster, status, move, relic, and other IDs; save them with model checkpoints
and use the same mapping for training, evaluation, and inference. Do not assign
new indices in order of observation during training. The example uses only the
three starter card IDs and the installed Act 1 monster roster. It fails on an
unknown ID; collect and freeze a broader vocabulary before training, including
cards added by enemies and summoned monsters. Also validate all capacities
against the encounters you intend to use.

## 3. Connect the action space

For `H = 20` hand slots and `E = 10` enemy slots, the example uses
`gymnasium.spaces.Discrete(1 + H * (E + 1))`:

- Index `0`: end turn.
- Index `1 + card_index * (E + 1)`: play that card without a target.
- Index `1 + card_index * (E + 1) + target_index + 1`: play it against that
  enemy.

Populate a mask and a matching index-to-action lookup **only** from the current
`legal_actions`. The space includes slots that are not legal in a given state;
`Discrete` does not enforce the mask automatically. Your policy must exclude
masked actions, for example by masking logits before sampling. Reject an
invalid or stale index rather than replacing it with a different action.

After choosing an allowed index, send
`{"type":"action","action":<the matching legal action object>}`. The response
is the next decision state or a terminal state. `combat_won` and `combat_lost`
are terminated episodes. `waiting` is not a terminal state: poll `get_state`
until a decision or terminal state, with a timeout. If an action times out or
fails unexpectedly, its execution is uncertain: restart the game rather than
retrying it blindly.

## 4. Run a one-action smoke test

Save the following as `bridge_smoke.py` **in your dev container**, then run
`python bridge_smoke.py`. It starts a seeded Act 1 battle, checks the spaces,
plays the first legal action as a smoke test, prints the result, and shuts down
the game. This fixed choice is not an RL policy. If it fails before shutdown,
restart the game before retrying.

```python
import json
import os
import socket
import time

import gymnasium as gym
import numpy as np

HOST = os.environ.get("STS2RL_HOST", "host.docker.internal")
PORT = int(os.environ.get("STS2RL_PORT", "15600"))
H, E = 20, 10
N_ACTIONS = 1 + H * (E + 1)
I32 = np.iinfo(np.int32)

observation_space = gym.spaces.Dict({
    "player": gym.spaces.Box(I32.min, I32.max, shape=(5,), dtype=np.int32),
    "hand": gym.spaces.Box(I32.min, I32.max, shape=(H, 6), dtype=np.int32),
    "enemies": gym.spaces.Box(I32.min, I32.max, shape=(E, 6), dtype=np.int32),
    "action_mask": gym.spaces.MultiBinary(N_ACTIONS),
})
action_space = gym.spaces.Discrete(N_ACTIONS)


def vocabulary(ids):
    return {name: index + 1 for index, name in enumerate(sorted(set(ids)))}


def lookup(vocab, value):
    if value not in vocab:
        raise ValueError(f"Unknown ID {value!r}; extend and freeze the vocabulary")
    return vocab[value]


def encode(state, card_vocab, monster_vocab):
    if state["type"] != "state":
        raise ValueError(f"Expected state, got {state['type']!r}")
    cards, enemies = state["hand"], state["enemies"]
    if len(cards) > H or len(enemies) > E:
        raise ValueError("Hand or enemy capacity exceeded")

    player = state["player"]
    player_features = np.array([
        player["hp"], player["max_hp"], player["block"],
        player["energy"], state["turn"],
    ], dtype=np.int32)
    hand = np.zeros((H, 6), dtype=np.int32)
    for i, card in enumerate(cards):
        hand[i] = [
            1, lookup(card_vocab, card["id"]), card["cost"],
            int(card["upgraded"]), int(card["playable"]), int(card["needs_target"]),
        ]
    enemy_features = np.zeros((E, 6), dtype=np.int32)
    for i, enemy in enumerate(enemies):
        enemy_features[i] = [
            1, lookup(monster_vocab, enemy["id"]), enemy["hp"],
            enemy["max_hp"], enemy["block"], int(enemy["alive"]),
        ]

    mask = np.zeros(N_ACTIONS, dtype=np.int8)
    actions = {}
    for action in state["legal_actions"]:
        if action["type"] == "end_turn":
            index = 0
        elif action["type"] == "play_card":
            card = action["card_index"]
            target = action.get("target_index")
            if not isinstance(card, int) or isinstance(card, bool) or not 0 <= card < len(cards):
                raise ValueError("Invalid card index in legal_actions")
            if target is not None and (
                not isinstance(target, int) or isinstance(target, bool)
                or not 0 <= target < len(enemies)
            ):
                raise ValueError("Invalid target index in legal_actions")
            index = 1 + card * (E + 1) + (0 if target is None else target + 1)
        else:
            raise ValueError(f"Unsupported action type: {action['type']!r}")
        if index in actions:
            raise ValueError(f"Duplicate action index: {index}")
        mask[index] = 1
        actions[index] = action

    observation = {
        "player": player_features,
        "hand": hand,
        "enemies": enemy_features,
        "action_mask": mask,
    }
    if not observation_space.contains(observation):
        raise ValueError("Encoded observation does not match observation_space")
    return observation, actions


with socket.create_connection((HOST, PORT), timeout=10) as sock:
    sock.settimeout(120)
    with sock.makefile("rwb") as stream:
        def request(message):
            stream.write((json.dumps(message) + "\n").encode("utf-8"))
            stream.flush()
            line = stream.readline()
            if not line:
                raise ConnectionError("Bridge disconnected")
            response = json.loads(line)
            if response["type"] == "error":
                raise RuntimeError(response["message"])
            return response

        hello = {"type": "hello", "protocol_version": 1}
        if os.environ.get("STS2RL_TOKEN"):
            hello["token"] = os.environ["STS2RL_TOKEN"]
        if request(hello)["type"] != "hello_ok":
            raise RuntimeError("Unexpected handshake response")
        for _ in range(90):
            status = request({"type": "status"})
            if status["ready"]:
                break
            time.sleep(1)
        else:
            raise TimeoutError("Game did not finish starting")
        if not status["tutorials_suppressed"]:
            raise RuntimeError("Tutorial suppression is not active")

        roster = request({"type": "get_encounters"})
        monster_vocab = vocabulary(
            monster for encounter in roster["encounters"]
            for monster in encounter["monsters"]
        )
        card_vocab = vocabulary([
            "CARD.STRIKE_IRONCLAD", "CARD.DEFEND_IRONCLAD", "CARD.BASH",
        ])
        state = request({"type": "start_combat", "seed": "TEST3", "encounter": "act1"})
        if state["phase"] != "player_turn":
            raise RuntimeError(f"Unexpected initial phase: {state['phase']}")
        observation, actions = encode(state, card_vocab, monster_vocab)
        print("Observation valid:", observation_space.contains(observation))
        print("Action space size:", action_space.n)
        print("Legal actions:", int(observation["action_mask"].sum()))
        if not actions:
            raise RuntimeError("No legal actions at player turn")

        selected = next(iter(actions))  # A fixed smoke-test choice, not a policy.
        if not action_space.contains(selected) or observation["action_mask"][selected] != 1:
            raise ValueError("Illegal action index")
        next_state = request({"type": "action", "action": actions[selected]})
        next_observation, _ = encode(next_state, card_vocab, monster_vocab)
        print("Next phase:", next_state["phase"])
        print("Next observation valid:", observation_space.contains(next_observation))
        if request({"type": "shutdown"})["type"] != "ok":
            raise RuntimeError("Shutdown was not acknowledged")
```

Expected output includes `Observation valid: True`, `Action space size: 221`,
a positive legal-action count, `Next phase: ...`, and
`Next observation valid: True`.

## 5. Turn the example into an environment

1. In `reset`, start a battle after the previous one has ended, encode its
   returned state, and return `(observation, info)`. Use a new seed or a chosen
   encounter as desired. A running battle cannot be reset via `start_combat`.
2. Keep the current index-to-action lookup alongside the current observation.
   In `step`, check the selected integer against the current mask, send the
   corresponding object, encode the response, and replace the lookup.
3. Return Gymnasium's `(observation, reward, terminated, truncated, info)`.
   Define and document the reward separately; it is not supplied by the bridge.
   Set `terminated` for `combat_won` or `combat_lost`, and `truncated` only for
   an explicit time/step limit. Do not hide connection or protocol errors as
   normal terminal states.
4. Ensure your training framework actually consumes `action_mask`; placing it
   in the observation alone does not enforce it. For RLlib or MaskablePPO,
   consult the masking interface for the specific framework/version.
5. Test `observation_space.contains(observation)` at reset and every step,
   and test legal/illegal actions, targeted/untargeted cards, overflow, unknown
   IDs, wins, losses, and reconnect failure. Do not change the vocabulary or
   action numbering between collection and inference.
