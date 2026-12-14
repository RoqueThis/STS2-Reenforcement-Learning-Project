"""PLAN: Turn a `state` message into model inputs.

- Card/enemy/status id vocabularies and feature vectors (fixed-size, padded).
- Build the action list and action mask from legal_actions.
- Map a chosen action index back to an `action` message.
"""
import numpy as np
from sts2_rl.protocol import CombatState, MAX_HAND_SIZE, MAX_ENEMIES
from sts2_rl.scenarios import CARD_LIBRARY

CARD_VOCAB = {name: idx + 1 for idx, name in enumerate(CARD_LIBRARY.keys())}
CARD_VOCAB["NONE"] = 0

# Observation vector layout:
# [0..6]: Player stats (hp_norm, block_norm, energy_norm, turn_norm, draw_norm, discard_norm, strength_norm)
# [7..66]: 10 hand slots * 6 features (card_id_norm, cost_norm, dmg_norm, block_norm, is_targeted, playable)
# [67..84]: 3 enemy slots * 6 features (alive, hp_norm, block_norm, intent_dmg_norm, vulnerable_norm, strength_norm)
OBS_DIM = 7 + (MAX_HAND_SIZE * 6) + (MAX_ENEMIES * 6)  # 85


def encode_state(state: CombatState) -> np.ndarray:
    obs = np.zeros(OBS_DIM, dtype=np.float32)

    # Player features
    obs[0] = state.hp / max(1, state.max_hp)
    obs[1] = min(state.block, 50) / 50.0
    obs[2] = state.energy / max(1, state.max_energy)
    obs[3] = min(state.turn, 20) / 20.0
    obs[4] = min(state.draw_pile_count, 30) / 30.0
    obs[5] = min(state.discard_pile_count, 30) / 30.0
    obs[6] = state.player_powers.get("strength", 0) / 10.0

    # Hand features
    offset = 7
    for i, card in enumerate(state.hand[:MAX_HAND_SIZE]):
        idx = offset + i * 6
        obs[idx + 0] = CARD_VOCAB.get(card.card_id, 0) / 20.0
        obs[idx + 1] = card.cost / 4.0
        obs[idx + 2] = card.damage / 25.0
        obs[idx + 3] = card.block / 25.0
        obs[idx + 4] = 1.0 if card.target_type == "ENEMY" else 0.0
        obs[idx + 5] = 1.0 if card.playable else 0.0

    # Enemy features
    offset = 7 + MAX_HAND_SIZE * 6
    for i, enemy in enumerate(state.enemies[:MAX_ENEMIES]):
        idx = offset + i * 6
        obs[idx + 0] = 1.0 if enemy.hp > 0 else 0.0
        obs[idx + 1] = enemy.hp / max(1, enemy.max_hp)
        obs[idx + 2] = min(enemy.block, 50) / 50.0
        obs[idx + 3] = (enemy.intent_damage * enemy.intent_hits) / 30.0
        obs[idx + 4] = min(enemy.vulnerable, 5) / 5.0
        obs[idx + 5] = enemy.strength / 10.0

    return obs