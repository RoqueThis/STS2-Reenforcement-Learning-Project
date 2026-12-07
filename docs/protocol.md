# Bridge protocol (PLAN)

Contract between the C# mod (server, Windows) and the Python env (client, container).
Change only through PRs; bump `PROTOCOL_VERSION` in both `sts2_rl/protocol.py`
and `mod/src/BridgeServer.cs`.

## Transport
- TCP on localhost, newline-delimited JSON (one message per line).
- Container connects to `host.docker.internal:<port>`. Default port 15600; one port per game instance.
- Strict request/response: client sends one message, server answers with one message.

## Messages (client -> server)
- `hello` `{protocol_version}` -> `hello_ok` `{protocol_version, game_version}`
- `start_combat` `{seed, character: "Ironclad", deck: [card ids], relics: [ids], max_hp, enemies: [ids]}`
  -> `state`
- `action` `{type: "play_card"|"end_turn"|"use_potion", card_index?, target_index?, potion_index?}`
  -> `state`
- `set_speed` `{time_scale, skip_animations}` -> `ok`
- `shutdown` -> `ok`

## `state` message (server -> client)
- `phase`: `player_turn` | `combat_won` | `combat_lost` | `error`
- `player`: hp, max_hp, block, energy, statuses
- `hand`: list of `{id, cost, upgraded, playable, needs_target}`
- `draw_pile`, `discard_pile`, `exhaust_pile`: lists of card ids
- `enemies`: list of `{id, hp, max_hp, block, intent, intent_damage, intent_hits, statuses}`
- `legal_actions`: list of action dicts (same shape as the `action` message)
- `turn`: turn counter

## Open questions (fill in from the decompile)
- Exact card/enemy/relic id strings used by the game.
- Whether potions are in scope.
