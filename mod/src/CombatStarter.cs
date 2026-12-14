using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Acts;
using MegaCrit.Sts2.Core.Models.Characters;
using MegaCrit.Sts2.Core.Models.Encounters;
using MegaCrit.Sts2.Core.Multiplayer;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.Saves;

namespace Sts2RlBridge;

public sealed class CombatStarter
{
    private bool _started;
    private bool _mustRestart;
    private bool _replayValid;
    private bool _selectedEncounter;
    private readonly List<string> _replayStates = new();
    private readonly List<object> _replayActions = new();

    public Player? Player { get; private set; }
    public CombatState? State { get; private set; }
    public string? Seed { get; private set; }
    public string? Encounter { get; private set; }
    public string? Outcome { get; private set; }

    public static object GetEncounters() => new
    {
        type = "encounters",
        encounters = Act1Encounters().Select(encounter => new
        {
            id = encounter.Id.ToString(),
            category = encounter.RoomType == RoomType.Monster && encounter.IsWeak
                ? "weak"
                : encounter.RoomType.ToString().ToLowerInvariant(),
            monsters = encounter.AllPossibleMonsters.Select(monster => monster.Id.ToString()).ToArray()
        }).ToArray()
    };

    private static EncounterModel[] Act1Encounters() => ModelDb.Act<Overgrowth>().AllEncounters
        .OrderBy(encounter => encounter.Id.ToString(), StringComparer.Ordinal).ToArray();

    public async Task<object> StartAsync(string seed, string? encounterSelection = null)
    {
        if (string.IsNullOrWhiteSpace(seed) || seed.Length > 20)
            throw new ArgumentException("Seed must be 1 to 20 characters and cannot be all whitespace.");
        if (_mustRestart)
            throw new InvalidOperationException("The bridge is in an uncertain state. Restart the game.");

        var game = NGame.Instance ?? throw new InvalidOperationException("The game has not initialized.");
        await game.GameStartupComplete.WaitAsync(TimeSpan.FromSeconds(60));

        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(seed));
        EncounterModel encounter;
        if (encounterSelection is null)
        {
            encounter = (hash[0] % 3) switch
            {
                0 => ModelDb.Encounter<NibbitsWeak>(),
                1 => ModelDb.Encounter<ToadpolesWeak>(),
                _ => ModelDb.Encounter<FuzzyWurmCrawlerWeak>()
            };
        }
        else
        {
            var encounters = Act1Encounters();
            encounter = encounterSelection == "act1"
                ? encounters[hash[0] % encounters.Length]
                : encounters.FirstOrDefault(candidate => candidate.Id.ToString() == encounterSelection)
                    ?? throw new ArgumentException("Unknown Act 1 encounter. Use get_encounters to list valid IDs.");
        }
        encounter = encounter.ToMutable();

        if (_started)
        {
            if (Outcome is null)
                throw new InvalidOperationException("A battle is already active or failed to start. Restart the game if it failed.");
            try
            {
                await game.ReturnToMainMenu().WaitAsync(TimeSpan.FromSeconds(60));
            }
            catch
            {
                _mustRestart = true;
                throw;
            }
            if (RunManager.Instance.DebugOnlyGetState() is not null)
            {
                _mustRestart = true;
                throw new InvalidOperationException("The previous run was not cleaned up.");
            }
            CombatManager.Instance.CombatWon -= OnCombatWon;
            CombatManager.Instance.CombatEnded -= OnCombatEnded;
            Player = null;
            State = null;
            Outcome = null;
            _started = false;
        }
        else if (RunManager.Instance.DebugOnlyGetState() is not null)
        {
            throw new InvalidOperationException("A run is already active outside the bridge.");
        }

        var unlocks = SaveManager.Instance.GenerateUnlockStateFromProgress();
        var playerId = new NetSingleplayerGameService().NetId;
        var player = Player.CreateForNewRun<Ironclad>(unlocks, playerId);
        var acts = ActModel.GetDefaultList();
        var manager = CombatManager.Instance;
        var turnStarted = new TaskCompletionSource<CombatState>(TaskCreationOptions.RunContinuationsAsynchronously);
        void OnTurnStarted(CombatState state)
        {
            if (state.CurrentSide == CombatSide.Player)
                turnStarted.TrySetResult(state);
        }

        _started = true;
        _replayValid = false;
        _replayStates.Clear();
        _replayActions.Clear();
        Player = player;
        Seed = seed;
        Encounter = encounter.Id.ToString();
        _selectedEncounter = encounterSelection is not null;
        manager.CombatWon += OnCombatWon;
        manager.CombatEnded += OnCombatEnded;
        manager.TurnStarted += OnTurnStarted;
        try
        {
            await game.StartNewSingleplayerRun(
                player, false, acts, Array.Empty<ModifierModel>(), seed, GameMode.Standard, false)
                .WaitAsync(TimeSpan.FromSeconds(60));
            await RunManager.Instance.EnterRoomDebug(RoomType.Monster, model: encounter, showTransition: false)
                .WaitAsync(TimeSpan.FromSeconds(60));
            var state = await turnStarted.Task.WaitAsync(TimeSpan.FromSeconds(60));
            State = state;
            await ActionExecutor.WaitForDecisionAsync(this);
            var snapshot = StateExporter.Snapshot(this);
            _replayStates.Add(JsonSerializer.Serialize(snapshot));
            _replayValid = true;
            return snapshot;
        }
        finally
        {
            manager.TurnStarted -= OnTurnStarted;
        }
    }

    private void OnCombatWon(CombatRoom _) => Outcome = "combat_won";

    private void OnCombatEnded(CombatRoom _)
    {
        if (Outcome is null && Player?.Creature.IsDead == true)
            Outcome = "combat_lost";
    }

    public async Task<object> ExecuteAndRecordAsync(string type, int? cardIndex, int? targetIndex)
    {
        if (_mustRestart)
            throw new InvalidOperationException("The bridge is in an uncertain state. Restart the game.");
        try
        {
            var snapshot = await ActionExecutor.ExecuteAsync(this, type, cardIndex, targetIndex);
            if (_replayValid)
            {
                _replayActions.Add(new { type, card_index = cardIndex, target_index = targetIndex });
                _replayStates.Add(JsonSerializer.Serialize(snapshot));
            }
            return snapshot;
        }
        catch (InvalidActionException)
        {
            throw;
        }
        catch
        {
            _replayValid = false;
            if (_started && State is not null)
                _mustRestart = true;
            throw;
        }
    }

    public object GetReplay()
    {
        if (!_replayValid || Seed is null)
            throw new InvalidOperationException("No complete replay trace is available for this battle.");
        var trace = new Dictionary<string, object>
        {
            ["seed"] = Seed,
            ["states"] = _replayStates.ToArray(),
            ["actions"] = _replayActions.ToArray()
        };
        if (_selectedEncounter)
            trace["encounter"] = Encounter!;
        return new
        {
            type = "replay",
            format = 1,
            game_version = NGame.GetGameVersion(),
            trace
        };
    }
}
