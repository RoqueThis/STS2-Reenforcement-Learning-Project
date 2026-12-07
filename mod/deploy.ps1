# PLAN: Build the mod and copy it into the game's mods folder.
# 1. Read STS2_GAME_DIR from mod/local.props (or the environment).
# 2. Warn and stop if the game process is running (the DLL is locked).
# 3. Run `dotnet build -c Release`.
# 4. Copy Sts2RlBridge.dll and Sts2RlBridge.json to <game>\mods\Sts2RlBridge\.
# 5. Print the game log path to tail.
