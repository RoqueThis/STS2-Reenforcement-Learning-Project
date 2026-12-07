// PLAN: Serialize the current combat into the `state` JSON message.
// - Player, hand, piles, enemies (with intents), statuses, turn counter, phase.
// - Builds legal_actions (playable cards x valid targets, end_turn).
// - Signals BridgeServer when the player's turn starts or combat ends.
