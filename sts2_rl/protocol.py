"""PLAN: Python mirror of docs/protocol.md.

- PROTOCOL_VERSION constant (must match the mod).
- Typed dicts/dataclasses for the state and action messages.
- Helpers to encode/decode newline-delimited JSON.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional
import json

# Fixed discrete action space size:
# Actions 0..9: Play card at hand index 0..9 (targeting enemy 0 if targeted)
# Actions 10..19: Play card at hand index 0..9 targeting enemy 1
# Actions 20..29: Play card at hand index 0..9 targeting enemy 2
# Action 30: End Turn
MAX_HAND_SIZE = 10
MAX_ENEMIES = 3
END_TURN_ACTION = MAX_HAND_SIZE * MAX_ENEMIES  # 30
ACTION_SPACE_SIZE = END_TURN_ACTION + 1       # 31


@dataclass
class CardState:
    card_id: str
    cost: int
    card_type: str          # "ATTACK", "SKILL", "POWER", "STATUS", "CURSE"
    target_type: str        # "ENEMY", "ALL_ENEMIES", "SELF", "NONE"
    damage: int = 0
    block: int = 0
    magic: int = 0
    playable: bool = True


@dataclass
class EnemyState:
    enemy_id: str
    hp: int
    max_hp: int
    block: int
    intent_damage: int
    intent_hits: int
    intent_block: int
    vulnerable: int = 0
    weak: int = 0
    strength: int = 0


@dataclass
class CombatState:
    hp: int
    max_hp: int
    block: int
    energy: int
    max_energy: int
    turn: int
    hand: List[CardState] = field(default_factory=list)
    draw_pile_count: int = 0
    discard_pile_count: int = 0
    enemies: List[EnemyState] = field(default_factory=list)
    player_powers: Dict[str, int] = field(default_factory=dict)
    done: bool = False
    won: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @staticmethod
    def from_json(raw: str) -> "CombatState":
        data = json.loads(raw)
        data["hand"] = [CardState(**c) for c in data.get("hand", [])]
        data["enemies"] = [EnemyState(**e) for e in data.get("enemies", [])]
        return CombatState(**data)


def decode_action(action_id: int) -> Dict[str, Any]:
    """Converts discrete integer action ID into a structured command."""
    if action_id == END_TURN_ACTION:
        return {"type": "END_TURN"}
    target_idx = action_id // MAX_HAND_SIZE
    hand_idx = action_id % MAX_HAND_SIZE
    return {"type": "PLAY_CARD", "hand_index": hand_idx, "target_index": target_idx}