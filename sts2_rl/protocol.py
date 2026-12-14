"""Stable discrete action encoding for the bridge's legal actions."""

from dataclasses import asdict, dataclass, field
import json

MAX_HAND_SIZE = 20
MAX_ENEMIES = 10
ACTION_SPACE_SIZE = 1 + MAX_HAND_SIZE * (MAX_ENEMIES + 1)
END_TURN_ACTION = MAX_HAND_SIZE * MAX_ENEMIES


@dataclass
class CardState:
    card_id: str
    cost: int
    card_type: str
    target_type: str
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
    hand: list[CardState] = field(default_factory=list)
    draw_pile_count: int = 0
    discard_pile_count: int = 0
    enemies: list[EnemyState] = field(default_factory=list)
    player_powers: dict[str, int] = field(default_factory=dict)
    done: bool = False
    won: bool = False

    def to_json(self):
        return json.dumps(asdict(self))

    @staticmethod
    def from_json(raw):
        data = json.loads(raw)
        data["hand"] = [CardState(**card) for card in data.get("hand", [])]
        data["enemies"] = [EnemyState(**enemy) for enemy in data.get("enemies", [])]
        return CombatState(**data)


def decode_action(action_id):
    if action_id == END_TURN_ACTION:
        return {"type": "END_TURN"}
    return {"type": "PLAY_CARD", "hand_index": action_id % MAX_HAND_SIZE,
            "target_index": action_id // MAX_HAND_SIZE}


def action_index(action, hand_size, enemy_count):
    if action["type"] == "end_turn":
        return 0
    if action["type"] != "play_card":
        raise ValueError(f"Unsupported action: {action['type']}")
    card, target = action["card_index"], action.get("target_index")
    if type(card) is not int or not 0 <= card < min(hand_size, MAX_HAND_SIZE):
        raise ValueError(f"Invalid card index: {card}")
    if target is not None and (type(target) is not int or not 0 <= target < min(enemy_count, MAX_ENEMIES)):
        raise ValueError(f"Invalid target index: {target}")
    return 1 + card * (MAX_ENEMIES + 1) + (0 if target is None else target + 1)
