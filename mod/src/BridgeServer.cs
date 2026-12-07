// PLAN: Localhost TCP server (newline-delimited JSON), see docs/protocol.md.
// - Accepts one client; handles hello/start_combat/action/set_speed/shutdown.
// - Checks PROTOCOL_VERSION on hello.
// - Hands requests to the game's main thread (ActionExecutor/CombatStarter) and
//   waits for the next decision point before replying with a `state` message.
