// PLAN: Mod entry point.
// - [ModInitializer] method called by the game's mod loader.
// - Applies Harmony patches (SpeedPatches, hooks in StateExporter/ActionExecutor).
// - Starts BridgeServer on a background thread (port from env var STS2RL_PORT, default 15600).
// - Logs a startup line so we can confirm the mod loaded.
