"""PLAN: Fake game server implementing docs/protocol.md.

- A tiny deterministic combat so the env and training can be developed without the game.
- Same TCP + newline-delimited JSON transport as the mod.
"""
import copy
import json
import random
import socket
from typing import List, Tuple
import numpy as np

from sts2_rl.protocol import (
    ACTION_SPACE_SIZE,
    CombatState,
    END_TURN_ACTION,
    MAX_HAND_SIZE,
    decode_action,
)
from sts2_rl.scenarios import CARD_LIBRARY, ENCOUNTERS


class HeadlessCombatSimulator:
    """High-throughput pure-Python combat engine with powers, relics, and TCP server support."""

    def __init__(self, seed: int = None):
        self.rng = random.Random(seed)
        self.state: CombatState = None
        self.draw_pile: List = []
        self.discard_pile: List = []
        self.exhaust_pile: List = []
        self.relics: List[str] = []

    def reset(self, scenario: str = "random") -> CombatState:
        # Build a 14-card combat deck with Powers and multi-hit Attacks
        deck_names = (
            ["STRIKE"] * 4
            + ["DEFEND"] * 4
            + ["BASH", "CLEAVE", "IRON_WAVE", "POMMEL_STRIKE", "TWIN_STRIKE", "INFLAME", "METALLICIZE"]
        )
        self.draw_pile = [copy.deepcopy(CARD_LIBRARY[name]) for name in deck_names]
        self.rng.shuffle(self.draw_pile)
        self.discard_pile = []
        self.exhaust_pile = []
        self.relics = ["BURNING_BLOOD", "VAJRA", "ANCHOR"]

        if scenario == "random" or scenario not in ENCOUNTERS:
            scenario = self.rng.choice(list(ENCOUNTERS.keys()))
        enemies = ENCOUNTERS[scenario](self.rng)

        # Apply combat-start relics (Vajra: +1 Strength, Anchor: +10 Block)
        start_strength = 1 if "VAJRA" in self.relics else 0
        start_block = 10 if "ANCHOR" in self.relics else 0

        self.state = CombatState(
            hp=72,
            max_hp=80,
            block=start_block,
            energy=3,
            max_energy=3,
            turn=1,
            hand=[],
            draw_pile_count=len(self.draw_pile),
            discard_pile_count=0,
            enemies=enemies,
            player_powers={
                "strength": start_strength,
                "dexterity": 0,
                "vulnerable": 0,
                "weak": 0,
                "metallicize": 0,
                "demon_form": 0,
                "temp_strength_down": 0,
            },
        )
        self._draw_cards(5)
        self._update_playability()
        return self.state

    def get_action_mask(self) -> np.ndarray:
        mask = np.zeros(ACTION_SPACE_SIZE, dtype=bool)
        if self.state is None or self.state.done:
            mask[END_TURN_ACTION] = True
            return mask

        mask[END_TURN_ACTION] = True
        alive_targets = [i for i, e in enumerate(self.state.enemies) if e.hp > 0]

        for h_idx, card in enumerate(self.state.hand[:MAX_HAND_SIZE]):
            if card.cost > self.state.energy or not card.playable:
                continue
            if card.target_type == "ENEMY":
                for t_idx in alive_targets:
                    mask[t_idx * MAX_HAND_SIZE + h_idx] = True
            else:
                mask[h_idx] = True
        return mask

    def step(self, action_id: int) -> Tuple[CombatState, float, bool, dict]:
        if self.state.done:
            return self.state, 0.0, True, {"won": self.state.won}

        hp_before = self.state.hp
        cmd = decode_action(action_id)

        if cmd["type"] == "END_TURN":
            self._end_turn()
        elif cmd["type"] == "PLAY_CARD":
            self._play_card(cmd["hand_index"], cmd["target_index"])

        # Check terminal conditions
        if all(e.hp <= 0 for e in self.state.enemies):
            self.state.done = True
            self.state.won = True
            if "BURNING_BLOOD" in self.relics:
                self.state.hp = min(self.state.max_hp, self.state.hp + 6)
        elif self.state.hp <= 0:
            self.state.hp = 0
            self.state.done = True
            self.state.won = False

        hp_lost = max(0, hp_before - self.state.hp)
        reward = -0.015 * hp_lost
        if self.state.done:
            reward += 1.0 if self.state.won else -1.0

        self._update_playability()
        return self.state, reward, self.state.done, {"won": self.state.won}

    def _play_card(self, hand_idx: int, target_idx: int):
        if hand_idx >= len(self.state.hand):
            return
        card = self.state.hand[hand_idx]
        if card.cost > self.state.energy or not card.playable:
            return

        self.state.energy -= card.cost
        self.state.hand.pop(hand_idx)

        # Gremlin Nob enrage check on Skills
        if card.card_type == "SKILL":
            for enemy in self.state.enemies:
                if enemy.hp > 0 and enemy.enemy_id == "GREMLIN_NOB":
                    enemy.strength += 2

        # Block calculation (with Dexterity)
        if card.block > 0:
            total_block = max(0, card.block + self.state.player_powers.get("dexterity", 0))
            self.state.block += total_block

        # Damage calculation
        if card.damage > 0 or card.card_id == "BODY_SLAM":
            raw = self.state.block if card.card_id == "BODY_SLAM" else card.damage
            base_dmg = raw + self.state.player_powers.get("strength", 0)
            if self.state.player_powers.get("weak", 0) > 0:
                base_dmg = int(base_dmg * 0.75)

            hits = card.magic if card.card_id == "TWIN_STRIKE" else 1
            targets = (
                [e for e in self.state.enemies if e.hp > 0]
                if card.target_type == "ALL_ENEMIES"
                else ([self.state.enemies[target_idx]] if target_idx < len(self.state.enemies) else [])
            )
            for _ in range(hits):
                for enemy in targets:
                    if enemy.hp <= 0:
                        continue
                    dmg = int(base_dmg * 1.5) if enemy.vulnerable > 0 else base_dmg
                    self._deal_damage_to_enemy(enemy, max(0, dmg))
                    if card.card_id == "BASH":
                        enemy.vulnerable += card.magic

        # Special card effects & Powers
        if card.card_id in ("SHRUG_IT_OFF", "POMMEL_STRIKE"):
            self._draw_cards(card.magic)
        elif card.card_id == "FLEX":
            self.state.player_powers["strength"] += card.magic
            self.state.player_powers["temp_strength_down"] += card.magic
        elif card.card_id == "INFLAME":
            self.state.player_powers["strength"] += card.magic
        elif card.card_id == "METALLICIZE":
            self.state.player_powers["metallicize"] += card.magic
        elif card.card_id == "DEMON_FORM":
            self.state.player_powers["demon_form"] += card.magic

        # Powers leave combat; Attacks/Skills go to discard
        if card.card_type != "POWER":
            self.discard_pile.append(card)
        self.state.discard_pile_count = len(self.discard_pile)

    def _deal_damage_to_enemy(self, enemy, dmg: int):
        blocked = min(enemy.block, dmg)
        enemy.block -= blocked
        enemy.hp = max(0, enemy.hp - (dmg - blocked))

    def _end_turn(self):
        # End-of-turn player powers (Metallicize & Flex wear-off)
        if self.state.player_powers.get("metallicize", 0) > 0:
            self.state.block += self.state.player_powers["metallicize"]
        if self.state.player_powers.get("temp_strength_down", 0) > 0:
            self.state.player_powers["strength"] -= self.state.player_powers["temp_strength_down"]
            self.state.player_powers["temp_strength_down"] = 0

        self.discard_pile.extend(self.state.hand)
        self.state.hand.clear()

        # Enemy phase
        for enemy in self.state.enemies:
            if enemy.hp <= 0:
                continue
            enemy.block = 0
            if enemy.enemy_id == "CULTIST" and self.state.turn == 1:
                enemy.strength += 3
            elif enemy.intent_damage > 0:
                raw_dmg = enemy.intent_damage + enemy.strength
                if enemy.weak > 0:
                    raw_dmg = int(raw_dmg * 0.75)
                if self.state.player_powers.get("vulnerable", 0) > 0:
                    raw_dmg = int(raw_dmg * 1.5)
                for _ in range(enemy.intent_hits):
                    blocked = min(self.state.block, raw_dmg)
                    self.state.block -= blocked
                    self.state.hp -= max(0, raw_dmg - blocked)

            if enemy.intent_block > 0:
                enemy.block += enemy.intent_block

            enemy.vulnerable = max(0, enemy.vulnerable - 1)
            enemy.weak = max(0, enemy.weak - 1)

            # Next intent selection
            if enemy.enemy_id == "CULTIST":
                enemy.intent_damage = 6
                enemy.strength += 3
            elif self.rng.random() < 0.72:
                enemy.intent_damage = self.rng.randint(7, 13)
                enemy.intent_block = 0
            else:
                enemy.intent_damage = 0
                enemy.intent_block = 6
                enemy.strength += 2

        # Start next player turn
        self.state.turn += 1
        self.state.block = 0
        self.state.energy = self.state.max_energy
        if self.state.player_powers.get("demon_form", 0) > 0:
            self.state.player_powers["strength"] += self.state.player_powers["demon_form"]
        for k in ("vulnerable", "weak"):
            self.state.player_powers[k] = max(0, self.state.player_powers[k] - 1)
        self._draw_cards(5)

    def _draw_cards(self, count: int):
        for _ in range(count):
            if len(self.state.hand) >= MAX_HAND_SIZE:
                break
            if not self.draw_pile:
                if not self.discard_pile:
                    break
                self.draw_pile = self.discard_pile[:]
                self.discard_pile.clear()
                self.rng.shuffle(self.draw_pile)
            self.state.hand.append(self.draw_pile.pop())
        self.state.draw_pile_count = len(self.draw_pile)
        self.state.discard_pile_count = len(self.discard_pile)

    def _update_playability(self):
        for card in self.state.hand:
            card.playable = card.cost <= self.state.energy and card.card_type != "STATUS"


def run_tcp_server(host: str = "127.0.0.1", port: int = 8080):
    """Runs the simulator over TCP using newline-delimited JSON."""
    sim = HeadlessCombatSimulator()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(1)
        print(f"[MockServer] Listening on {host}:{port}...")

        while True:
            conn, addr = srv.accept()
            print(f"[MockServer] Connected by {addr}")
            with conn, conn.makefile("r") as reader:
                for line in reader:
                    msg = json.loads(line.strip())
                    if msg.get("cmd") == "RESET":
                        state = sim.reset(scenario=msg.get("scenario", "random"))
                        payload = {"state": json.loads(state.to_json()), "reward": 0.0, "done": False}
                    elif msg.get("cmd") == "STEP":
                        state, reward, done, _ = sim.step(int(msg["action_id"]))
                        payload = {"state": json.loads(state.to_json()), "reward": reward, "done": done}
                    else:
                        continue
                    conn.sendall((json.dumps(payload) + "\n").encode("utf-8"))


if __name__ == "__main__":
    run_tcp_server()