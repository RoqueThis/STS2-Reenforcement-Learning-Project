"""PLAN: Fight variety for each episode.

- Sample an Ironclad deck, relics, max HP, enemy group and seed.
- Difficulty curriculum (easy fights first).
- Pure Python; the mod only applies what it is given.
"""
from dataclasses import dataclass, field
from typing import Dict, List
from sts2_rl.protocol import CardState, EnemyState


@dataclass
class RelicConfig:
    relic_id: str
    description: str


# Expanded card library (Attacks, Skills, Powers, Statuses)
CARD_LIBRARY: Dict[str, CardState] = {
    # Attacks
    "STRIKE": CardState("STRIKE", cost=1, card_type="ATTACK", target_type="ENEMY", damage=6),
    "BASH": CardState("BASH", cost=2, card_type="ATTACK", target_type="ENEMY", damage=8, magic=2),
    "CLEAVE": CardState("CLEAVE", cost=1, card_type="ATTACK", target_type="ALL_ENEMIES", damage=8),
    "IRON_WAVE": CardState("IRON_WAVE", cost=1, card_type="ATTACK", target_type="ENEMY", damage=5, block=5),
    "POMMEL_STRIKE": CardState("POMMEL_STRIKE", cost=1, card_type="ATTACK", target_type="ENEMY", damage=9, magic=1),
    "TWIN_STRIKE": CardState("TWIN_STRIKE", cost=1, card_type="ATTACK", target_type="ENEMY", damage=5, magic=2),
    "BODY_SLAM": CardState("BODY_SLAM", cost=1, card_type="ATTACK", target_type="ENEMY", damage=0),
    # Skills
    "DEFEND": CardState("DEFEND", cost=1, card_type="SKILL", target_type="SELF", block=5),
    "SHRUG_IT_OFF": CardState("SHRUG_IT_OFF", cost=1, card_type="SKILL", target_type="SELF", block=8, magic=1),
    "TRUE_GRIT": CardState("TRUE_GRIT", cost=1, card_type="SKILL", target_type="SELF", block=7),
    "FLEX": CardState("FLEX", cost=0, card_type="SKILL", target_type="SELF", magic=2),
    # Powers (stay active for the rest of combat)
    "INFLAME": CardState("INFLAME", cost=1, card_type="POWER", target_type="SELF", magic=2),
    "METALLICIZE": CardState("METALLICIZE", cost=1, card_type="POWER", target_type="SELF", magic=3),
    "DEMON_FORM": CardState("DEMON_FORM", cost=3, card_type="POWER", target_type="SELF", magic=2),
    # Status / Junk
    "WOUND": CardState("WOUND", cost=99, card_type="STATUS", target_type="NONE", playable=False),
}

STARTER_RELICS = ["BURNING_BLOOD", "VAJRA", "ANCHOR"]

ENCOUNTERS = {
    "jaw_worm": lambda rng: [
        EnemyState("JAW_WORM", hp=rng.randint(40, 46), max_hp=46, block=0, intent_damage=11, intent_hits=1, intent_block=0)
    ],
    "double_louse": lambda rng: [
        EnemyState("RED_LOUSE", hp=rng.randint(11, 15), max_hp=15, block=0, intent_damage=6, intent_hits=1, intent_block=0),
        EnemyState("GREEN_LOUSE", hp=rng.randint(12, 16), max_hp=16, block=0, intent_damage=5, intent_hits=1, intent_block=0),
    ],
    "cultist": lambda rng: [
        EnemyState("CULTIST", hp=rng.randint(48, 54), max_hp=54, block=0, intent_damage=0, intent_hits=1, intent_block=0, strength=0)
    ],
    "gremlin_nob_lite": lambda rng: [
        EnemyState("GREMLIN_NOB", hp=rng.randint(78, 85), max_hp=85, block=0, intent_damage=14, intent_hits=1, intent_block=0)
    ],
}