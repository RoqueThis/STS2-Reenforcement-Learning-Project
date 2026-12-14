# Mod notes

Running notes on what we learn from decompiling `sts2.dll`. Do NOT paste decompiled
code here; record class/method names, hook points and gotchas only.

## Game build
- Target game version: 0.114.0 (from the installed game's `release_info.json`; manifest minimum matches).
- Log file location: `%APPDATA%\SlayTheSpire2\logs\godot.log` (verified; mod initializer line found).
- The installed v0.114.0 game reached the main menu and loaded the mod with `--headless`, `SteamAppId=2868840`, and `SteamGameId=2868840` set in the launch environment. A direct launch without the Steam app ID failed Steam initialization.
- Headless battles reached Ironclad's play phase with five strikes, four defends, one bash, and no potions. `TEST1`, `TEST3`, and `TEST14` completed against three distinct weak encounters; both wins and losses and resets after each were exercised.
- A `TEST1` action/state trace matched both a second headless execution and a visible execution on this game build. Watching the visible window remains a manual check.
- `Overgrowth.AllEncounters` lists 22 Act 1 encounters in v0.114.0, including three elites and three bosses. Each was started and played through to a loss headlessly; Vantom was also exercised with card plays and replayed.
- On v0.115.0, the Act 1 bridge test completed all 22 encounters headlessly, including card plays against an elite and a boss and a boss replay.

## Hook points (verified against v0.114.0)
- [x] Player turn started: `MegaCrit.Sts2.Core.Combat.CombatManager.SetupPlayerTurn`; `MegaCrit.Sts2.Core.Combat.CombatStateTracker.OnTurnStarted`.
- [x] Play a card and target handling: `MegaCrit.Sts2.Core.GameActions.PlayCardAction.ExecuteAction`; `PlayCardAction.Target`; `PlayCardAction.TargetId`.
- [x] End turn: `MegaCrit.Sts2.Core.GameActions.EndPlayerTurnAction.ExecuteAction`; `MegaCrit.Sts2.Core.Combat.CombatManager.EndPlayerTurnPhaseOneInternal`; `CombatManager.EndPlayerTurnPhaseTwoInternal`.
- [x] Combat ended (win / loss): `MegaCrit.Sts2.Core.Combat.CombatManager.CheckWinCondition`; `CombatManager.EndCombatInternal`; `CombatManager.LoseCombat`; `MegaCrit.Sts2.Core.Rooms.CombatRoom.OnCombatEnded`.
- [x] Create combat: `MegaCrit.Sts2.Core.DevConsole.ConsoleCommands.FightConsoleCmd.TryParseFightArgs`; `FightConsoleCmd.Process`; `MegaCrit.Sts2.Core.Rooms.CombatRoom` constructor; `MegaCrit.Sts2.Core.Entities.Players.Player.CreateForNewRun`; `MegaCrit.Sts2.Core.Runs.RunState.CreateForNewRun`; `MegaCrit.Sts2.Core.Runs.RunManager.SetUpNewSingleplayer`; `CardConsoleCmd.Process`; `RelicConsoleCmd.Process`.
- [x] Animation / delay waits to skip: `MegaCrit.Sts2.Core.Nodes.GodotExtensions.TweenHelper.FastForwardToCompletion`; `TweenHelper.AwaitFinished`; `TweenWait`.
- [x] Run code on Godot's main thread: `Godot.GodotObject.CallDeferred`; `Godot.Node.CallThreadSafe`; `Godot.GodotSynchronizationContext.Post`.

## Gotchas
- `FightConsoleCmd.FightArgs` exposes an encounter ID and RNG seed; custom pre-combat deck/relic setup still needs validation.
- `CombatManager.SetupPlayerTurn`, `EndPlayerTurnPhaseOneInternal`, `EndPlayerTurnPhaseTwoInternal`, and `EndCombatInternal` are non-public hooks.
- The bridge uses `NGame.StartNewSingleplayerRun`, `RunManager.EnterRoomDebug`, `CardModel.TryManualPlay`, and `ActionQueueSynchronizer.RequestEnqueue` for `EndPlayerTurnAction`; it does not skip animations with Harmony.
- While the bridge is enabled, a Harmony prefix on `SaveManager.SeenFtue` suppresses tutorial checks without changing the saved FTUE preference.
