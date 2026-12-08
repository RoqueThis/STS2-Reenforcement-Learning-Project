using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.MonsterMoves.Intents;

namespace Sts2RlBridge;

public static class StateExporter
{
    public static object Snapshot(CombatStarter combat)
    {
        var player = combat.Player ?? throw new InvalidOperationException("No battle has been started.");
        var state = combat.State ?? throw new InvalidOperationException("Combat is not ready.");
        var playerState = player.PlayerCombatState ?? throw new InvalidOperationException("Player combat state is unavailable.");
        var enemies = state.Enemies.ToArray();
        var canAct = ActionExecutor.IsDecisionPoint(combat);
        var legalActions = new List<object>();
        var hand = new List<object>();

        for (var index = 0; index < playerState.Hand.Cards.Count; index++)
        {
            var card = playerState.Hand.Cards[index];
            var validTargets = new List<int>();
            var canPlayWithoutTarget = canAct && card.CanPlayTargeting(null);
            if (canPlayWithoutTarget)
                legalActions.Add(new { type = "play_card", card_index = index, target_index = (int?)null });

            for (var targetIndex = 0; targetIndex < enemies.Length; targetIndex++)
            {
                if (canAct && card.CanPlayTargeting(enemies[targetIndex]))
                {
                    validTargets.Add(targetIndex);
                    legalActions.Add(new { type = "play_card", card_index = index, target_index = (int?)targetIndex });
                }
            }

            hand.Add(new
            {
                id = card.Id.ToString(),
                cost = card.EnergyCost.GetResolved(),
                upgraded = card.IsUpgraded,
                card_type = card.Type.ToString(),
                keywords = card.Keywords.Select(keyword => keyword.ToString()).OrderBy(keyword => keyword).ToArray(),
                playable = canPlayWithoutTarget || validTargets.Count != 0,
                needs_target = !canPlayWithoutTarget && validTargets.Count != 0,
                target_type = card.TargetType.ToString(),
                valid_targets = validTargets
            });
        }

        if (canAct)
            legalActions.Add(new { type = "end_turn" });

        return new
        {
            type = "state",
            phase = combat.Outcome ?? (canAct ? "player_turn" : "waiting"),
            seed = combat.Seed,
            encounter = combat.Encounter,
            turn = playerState.TurnNumber,
            player = new
            {
                hp = player.Creature.CurrentHp,
                max_hp = player.Creature.MaxHp,
                block = player.Creature.Block,
                energy = playerState.Energy,
                statuses = Statuses(player.Creature),
                relics = player.Relics.Select(relic => relic.Id.ToString()).ToArray(),
                potions = player.Potions.Select(potion => potion.Id.ToString()).ToArray()
            },
            deck = player.Deck.Cards.Select(card => card.Id.ToString()).ToArray(),
            hand,
            draw_pile = playerState.DrawPile.Cards.Select(card => card.Id.ToString()).ToArray(),
            discard_pile = playerState.DiscardPile.Cards.Select(card => card.Id.ToString()).ToArray(),
            exhaust_pile = playerState.ExhaustPile.Cards.Select(card => card.Id.ToString()).ToArray(),
            enemies = enemies.Select(enemy => Enemy(enemy, player.Creature)).ToArray(),
            legal_actions = legalActions
        };
    }

    private static object[] Statuses(Creature creature) =>
        creature.Powers.Select(power => (object)new { id = power.Id.ToString(), amount = power.Amount }).ToArray();

    private static object Enemy(Creature enemy, Creature player)
    {
        var intents = enemy.Monster?.NextMove.Intents.Select(intent => new
        {
            type = intent.IntentType.ToString(),
            damage = intent is AttackIntent attack ? (int?)attack.GetSingleDamage(new[] { player }, enemy) : null,
            hits = intent is AttackIntent attackIntent ? (int?)attackIntent.Repeats : null
        }).ToArray();
        return new
        {
            id = enemy.ModelId.ToString(),
            hp = enemy.CurrentHp,
            max_hp = enemy.MaxHp,
            block = enemy.Block,
            alive = enemy.IsAlive,
            move = enemy.Monster?.NextMove.Id,
            statuses = Statuses(enemy),
            intents
        };
    }
}
