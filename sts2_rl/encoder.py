"""Encode bridge snapshots and the exact legal-action mask."""

import numpy as np

from sts2_rl.protocol import ACTION_SPACE_SIZE, MAX_ENEMIES, MAX_HAND_SIZE, action_index

CARD_IDS = {"CARD.STRIKE_IRONCLAD": 1, "CARD.DEFEND_IRONCLAD": 2, "CARD.BASH": 3}
OBS_DIM = 11 + MAX_HAND_SIZE * 5 + MAX_ENEMIES * 7


def encode_state(state):
    hand, enemies = state["hand"], state["enemies"]
    if len(hand) > MAX_HAND_SIZE or len(enemies) > MAX_ENEMIES:
        raise ValueError("Bridge state exceeds hand or enemy capacity")
    player = state["player"]
    statuses = {s["id"]: s["amount"] for s in player["statuses"]}
    features = [
        player["hp"] / 100, player["max_hp"] / 100, player["block"] / 100,
        player["energy"] / 10, state["turn"] / 50,
        len(state["draw_pile"]) / 30, len(state["discard_pile"]) / 30,
        statuses.get("POWER.STRENGTH_POWER", 0) / 10,
        statuses.get("POWER.DEXTERITY_POWER", 0) / 10,
        statuses.get("POWER.WEAK_POWER", 0) / 10,
        statuses.get("POWER.VULNERABLE_POWER", 0) / 10,
    ]
    for i in range(MAX_HAND_SIZE):
        if i < len(hand):
            card = hand[i]
            features.extend([1, CARD_IDS.get(card["id"], 4) / 4, card["cost"] / 10,
                             int(card["playable"]), int(card["needs_target"])])
        else:
            features.extend([0] * 5)
    for i in range(MAX_ENEMIES):
        if i < len(enemies):
            enemy = enemies[i]
            powers = {s["id"]: s["amount"] for s in enemy["statuses"]}
            damage = sum((x["damage"] or 0) * (x["hits"] or 0) for x in (enemy["intents"] or []))
            features.extend([1, int(enemy["alive"]), enemy["hp"] / 500, enemy["max_hp"] / 500,
                             enemy["block"] / 100, damage / 100,
                             powers.get("POWER.VULNERABLE_POWER", 0) / 10])
        else:
            features.extend([0] * 7)
    mask = np.zeros(ACTION_SPACE_SIZE, dtype=np.float32)
    actions = {}
    for action in state["legal_actions"]:
        index = action_index(action, len(hand), len(enemies))
        if index in actions:
            raise ValueError(f"Duplicate action index {index}")
        mask[index] = 1
        actions[index] = action
    if state["phase"] == "player_turn" and not actions:
        raise ValueError("Decision state has no legal actions")
    return {"observations": np.asarray(features, dtype=np.float32), "action_mask": mask}, actions
