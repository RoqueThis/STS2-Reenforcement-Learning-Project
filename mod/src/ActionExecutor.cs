using System.Diagnostics;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.GameActions;
using MegaCrit.Sts2.Core.Runs;

namespace Sts2RlBridge;

public sealed class InvalidActionException : ArgumentException
{
    public InvalidActionException(string message) : base(message) { }
}

public static class ActionExecutor
{
    public static async Task<object> ExecuteAsync(CombatStarter combat, string type, int? cardIndex, int? targetIndex)
    {
        var player = combat.Player ?? throw new InvalidOperationException("No battle has been started.");
        var state = combat.State ?? throw new InvalidOperationException("Combat is not ready.");
        var playerState = player.PlayerCombatState ?? throw new InvalidOperationException("Player combat state is unavailable.");
        if (!IsDecisionPoint(combat))
            throw new InvalidActionException("The player is not able to act.");

        var manager = RunManager.Instance;
        var previousTurn = playerState.TurnNumber;
        if (type == "play_card")
        {
            if (cardIndex is null || cardIndex < 0 || cardIndex >= playerState.Hand.Cards.Count)
                throw new InvalidActionException("card_index is outside the current hand.");
            var card = playerState.Hand.Cards[cardIndex.Value];
            if (targetIndex is not null && (targetIndex < 0 || targetIndex >= state.Enemies.Count))
                throw new InvalidActionException("target_index is outside the current enemy list.");
            var target = targetIndex is null ? null : state.Enemies[targetIndex.Value];
            if (!card.CanPlayTargeting(target))
                throw new InvalidActionException("The card cannot be played with this target.");

            var enqueued = new TaskCompletionSource<GameAction>(TaskCreationOptions.RunContinuationsAsynchronously);
            void OnEnqueued(GameAction action)
            {
                if (action is PlayCardAction)
                    enqueued.TrySetResult(action);
            }
            manager.ActionQueueSet.ActionEnqueued += OnEnqueued;
            try
            {
                if (!card.TryManualPlay(target))
                    throw new InvalidOperationException("The game rejected the card play.");
                var action = await enqueued.Task.WaitAsync(TimeSpan.FromSeconds(30));
                await action.CompletionTask.WaitAsync(TimeSpan.FromSeconds(60));
            }
            finally
            {
                manager.ActionQueueSet.ActionEnqueued -= OnEnqueued;
            }
        }
        else if (type == "end_turn")
        {
            var action = new EndPlayerTurnAction(player, previousTurn);
            manager.ActionQueueSynchronizer.RequestEnqueue(action);
            await action.CompletionTask.WaitAsync(TimeSpan.FromSeconds(60));
        }
        else
        {
            throw new InvalidActionException("Action type must be play_card or end_turn.");
        }

        await WaitForDecisionAsync(combat, type == "end_turn" ? previousTurn : null);
        return StateExporter.Snapshot(combat);
    }

    public static bool IsDecisionPoint(CombatStarter combat)
    {
        var player = combat.Player;
        var state = combat.State;
        return combat.Outcome is null && player?.PlayerCombatState?.Phase == PlayerTurnPhase.Play &&
            state is not null && state.Enemies.Any(enemy => enemy.IsAlive) &&
            !CombatManager.Instance.IsPlayerReadyToEndTurn(player) &&
            !RunManager.Instance.ActionExecutor.IsRunning;
    }

    public static async Task WaitForDecisionAsync(CombatStarter combat, int? afterTurn = null)
    {
        var timeout = Stopwatch.StartNew();
        while (combat.Outcome is null)
        {
            if (IsDecisionPoint(combat) &&
                (afterTurn is null || combat.Player!.PlayerCombatState!.TurnNumber > afterTurn))
                break;
            if (timeout.Elapsed > TimeSpan.FromSeconds(60))
                throw new TimeoutException("Timed out waiting for the next combat decision.");
            await Task.Delay(50);
        }
    }
}
