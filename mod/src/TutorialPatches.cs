using HarmonyLib;
using MegaCrit.Sts2.Core.Saves;

namespace Sts2RlBridge;

[HarmonyPatch(typeof(SaveManager), nameof(SaveManager.SeenFtue))]
public static class TutorialPatches
{
    public const string HarmonyId = "Sts2RlBridge.Tutorials";

    public static bool Prefix(ref bool __result)
    {
        __result = true;
        return false;
    }

    public static bool IsApplied()
    {
        var method = AccessTools.Method(typeof(SaveManager), nameof(SaveManager.SeenFtue));
        return Harmony.GetPatchInfo(method)?.Prefixes.Any(patch => patch.owner == HarmonyId) == true;
    }
}
