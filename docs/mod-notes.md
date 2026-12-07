# Mod notes (PLAN)

Running notes on what we learn from decompiling `sts2.dll`. Do NOT paste decompiled
code here; record class/method names, hook points and gotchas only.

## Game build
- Target game version: TBD (record it here and keep the manifest's `min_game_version` in sync).
- Log file location: TBD.

## Hook points to find
- [ ] Player turn started
- [ ] Play a card (method + target handling)
- [ ] End turn
- [ ] Combat ended (win / loss)
- [ ] Create a combat with a chosen encounter/deck/relics (or a dev-console command that does it)
- [ ] Animation / delay waits to skip
- [ ] How to run code on Godot's main thread

## Gotchas
- (add as discovered)
