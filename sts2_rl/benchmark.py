"""Reproducible random and greedy baselines on the real game bridge."""

import numpy as np


def evaluation_cases(env, count, seed):
    roster = env.client.request({"type": "get_encounters"}, "encounters")["encounters"]
    encounters = sorted(item["id"] for item in roster)
    if not encounters:
        raise RuntimeError("The bridge returned an empty Act 1 roster")
    return [{"game_seed": f"E{seed}_{i}", "encounter": encounters[i % len(encounters)]}
            for i in range(count)]


def greedy_action(env):
    state = env.state
    player_powers = {p["id"]: p["amount"] for p in state["player"]["statuses"]}
    strength = player_powers.get("POWER.STRENGTH_POWER", 0)
    weak = player_powers.get("POWER.WEAK_POWER", 0) > 0
    best = None
    for index, action in env.actions.items():
        if action["type"] != "play_card":
            continue
        card = state["hand"][action["card_index"]]
        base_damage = {"CARD.STRIKE_IRONCLAD": 6, "CARD.BASH": 8}.get(card["id"], 0)
        damage = max(0, base_damage + strength) if base_damage else 0
        if weak:
            damage = int(damage * 0.75)
        target = action.get("target_index")
        if target is not None and damage:
            enemy = state["enemies"][target]
            powers = {p["id"]: p["amount"] for p in enemy["statuses"]}
            if powers.get("POWER.VULNERABLE_POWER", 0) > 0:
                damage = int(damage * 1.5)
            damage = max(0, damage - enemy["block"])
        block = 5 if card["id"] == "CARD.DEFEND_IRONCLAD" else 0
        rank = (damage > 0, damage, block, -index)
        if best is None or rank > best[0]:
            best = (rank, index)
    return best[1] if best and (best[0][1] > 0 or best[0][2] > 0) else 0


def evaluate(env, cases, policy, seed=0, progress=None, on_progress=None):
    rng = np.random.default_rng(seed)
    rewards, wins = [], 0
    for case in cases:
        obs, _ = env.reset(options=case)
        done, total = False, 0.0
        while not done:
            if policy == "random":
                action = int(rng.choice(list(env.actions)))
            elif policy == "greedy":
                action = greedy_action(env)
            else:
                action = int(policy(obs))
            obs, reward, done, truncated, info = env.step(action)
            if truncated:
                raise RuntimeError("Evaluation was truncated")
            total += reward
        rewards.append(total)
        wins += int(info["won"])
        if len(rewards) % 10 == 0 or len(rewards) == len(cases):
            if progress:
                print(f"{progress}: {len(rewards)}/{len(cases)} episodes", flush=True)
            if on_progress:
                on_progress({"episodes": len(rewards), "mean_reward": float(np.mean(rewards)),
                             "std_reward": float(np.std(rewards)), "wins": wins,
                             "rewards": list(rewards)})
    return {"episodes": len(rewards), "mean_reward": float(np.mean(rewards)),
            "std_reward": float(np.std(rewards)), "wins": wins, "rewards": rewards}
