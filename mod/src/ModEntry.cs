using Godot;
using MegaCrit.Sts2.Core.Modding;

namespace Sts2RlBridge;

[ModInitializer(nameof(Initialize))]
public partial class ModEntry : Node
{
    public static void Initialize()
    {
        GD.Print("[Sts2RlBridge] Hello from the mod initializer.");
        if (System.Environment.GetEnvironmentVariable("STS2RL_ENABLED") != "1")
            return;

        if (Engine.GetMainLoop() is not SceneTree tree)
            throw new InvalidOperationException("Cannot start the bridge without a Godot scene tree.");

        var server = new BridgeServer();
        tree.Root.AddChild(server);
        server.Start();
    }
}
