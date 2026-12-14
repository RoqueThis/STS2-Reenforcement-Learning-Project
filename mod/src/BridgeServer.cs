using System.Collections.Concurrent;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Godot;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Saves;

namespace Sts2RlBridge;

public partial class BridgeServer : Node
{
    private const int ProtocolVersion = 1;
    private const int MaxRequestLength = 65536;
    private readonly ConcurrentQueue<Action> _mainThreadWork = new();
    private readonly CancellationTokenSource _shutdown = new();
    private readonly CombatStarter _combatStarter = new();
    private TcpListener? _listener;

    public void Start()
    {
        var addressText = System.Environment.GetEnvironmentVariable("STS2RL_BIND_ADDRESS") ?? "127.0.0.1";
        if (!IPAddress.TryParse(addressText, out var address))
            throw new InvalidOperationException("STS2RL_BIND_ADDRESS must be an IP address.");

        var portText = System.Environment.GetEnvironmentVariable("STS2RL_PORT") ?? "15600";
        if (!int.TryParse(portText, out var port) || port is < 1 or > 65535)
            throw new InvalidOperationException("STS2RL_PORT must be between 1 and 65535.");

        var token = System.Environment.GetEnvironmentVariable("STS2RL_TOKEN");
        if (!IPAddress.IsLoopback(address) && string.IsNullOrWhiteSpace(token))
            throw new InvalidOperationException("STS2RL_TOKEN is required for a non-loopback listener.");

        var speedText = System.Environment.GetEnvironmentVariable("STS2RL_TIME_SCALE") ?? "8";
        if (!double.TryParse(speedText, NumberStyles.Float, CultureInfo.InvariantCulture, out var speed) ||
            !double.IsFinite(speed) || speed is < 0.1 or > 20)
            throw new InvalidOperationException("STS2RL_TIME_SCALE must be between 0.1 and 20.");

        _listener = new TcpListener(address, port);
        _listener.Start();
        Engine.TimeScale = speed;
        GD.Print($"[Sts2RlBridge] Listening on {address}:{port}.");
        _ = ListenAsync(_listener, token, _shutdown.Token);
    }

    public override void _Process(double delta)
    {
        while (_mainThreadWork.TryDequeue(out var work))
            work();
    }

    public override void _ExitTree()
    {
        _shutdown.Cancel();
        _listener?.Stop();
    }

    private async Task ListenAsync(TcpListener listener, string? token, CancellationToken cancellationToken)
    {
        try
        {
            while (!cancellationToken.IsCancellationRequested)
            {
                using var client = await listener.AcceptTcpClientAsync(cancellationToken);
                try
                {
                    await HandleClientAsync(client, token, cancellationToken);
                }
                catch (IOException ex)
                {
                    GD.PushWarning($"[Sts2RlBridge] Client disconnected: {ex.Message}");
                }
                catch (SocketException ex)
                {
                    GD.PushWarning($"[Sts2RlBridge] Socket error: {ex.Message}");
                }
                catch (DecoderFallbackException ex)
                {
                    GD.PushWarning($"[Sts2RlBridge] Invalid client encoding: {ex.Message}");
                }
            }
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
        }
        catch (Exception ex)
        {
            GD.PushError($"[Sts2RlBridge] Listener stopped unexpectedly: {ex}");
            listener.Stop();
        }
    }

    private async Task HandleClientAsync(TcpClient client, string? token, CancellationToken cancellationToken)
    {
        using var stream = client.GetStream();
        using var reader = new StreamReader(stream, new UTF8Encoding(false, true), false, 1024, true);
        using var writer = new StreamWriter(stream, new UTF8Encoding(false), 1024, true) { AutoFlush = true };
        var authenticated = false;

        while (!cancellationToken.IsCancellationRequested)
        {
            var line = await ReadLineAsync(reader, cancellationToken);
            if (line is null)
                return;

            object response;
            var shutdownAfterReply = false;
            try
            {
                using var document = JsonDocument.Parse(line);
                var request = document.RootElement;
                if (request.ValueKind != JsonValueKind.Object ||
                    !request.TryGetProperty("type", out var type) ||
                    type.ValueKind != JsonValueKind.String)
                {
                    response = Error("Request must be an object with a string type.");
                }
                else if (!authenticated)
                {
                    if (type.GetString() != "hello" ||
                        !request.TryGetProperty("protocol_version", out var version) ||
                        version.ValueKind != JsonValueKind.Number ||
                        !version.TryGetInt32(out var value) || value != ProtocolVersion ||
                        !TokenMatches(request, token))
                    {
                        await writer.WriteLineAsync(JsonSerializer.Serialize(Error("Hello rejected.")));
                        return;
                    }

                    authenticated = true;
                    response = await OnMainThreadAsync(() => new
                    {
                        type = "hello_ok",
                        protocol_version = ProtocolVersion,
                        game_version = NGame.GetGameVersion()
                    }, cancellationToken);
                }
                else if (type.GetString() == "status")
                {
                    response = await OnMainThreadAsync(() =>
                    {
                        var ready = NGame.Instance?.GameStartupComplete.IsCompletedSuccessfully == true;
                        return new
                        {
                            type = "status_ok",
                            on_main_thread = NGame.IsMainThread(),
                            time_scale = Engine.TimeScale,
                            ready,
                            tutorials_suppressed = ready && TutorialPatches.IsApplied() &&
                                SaveManager.Instance.SeenFtue("sts2rl_tutorial_probe")
                        };
                    }, cancellationToken);
                }
                else if (type.GetString() == "start_combat")
                {
                    if (!request.TryGetProperty("seed", out var seed) || seed.ValueKind != JsonValueKind.String)
                        response = Error("start_combat requires a string seed.");
                    else if (request.TryGetProperty("encounter", out var encounter) &&
                        encounter.ValueKind != JsonValueKind.String)
                        response = Error("encounter must be a string.");
                    else
                        response = await OnMainThreadAsync(() => _combatStarter.StartAsync(
                            seed.GetString()!, encounter.ValueKind == JsonValueKind.Undefined ? null : encounter.GetString()),
                            cancellationToken);
                }
                else if (type.GetString() == "get_encounters")
                {
                    response = await OnMainThreadAsync(CombatStarter.GetEncounters, cancellationToken);
                }
                else if (type.GetString() == "get_state")
                {
                    response = await OnMainThreadAsync(() => StateExporter.Snapshot(_combatStarter), cancellationToken);
                }
                else if (type.GetString() == "get_replay")
                {
                    response = await OnMainThreadAsync(() => _combatStarter.GetReplay(), cancellationToken);
                }
                else if (type.GetString() == "shutdown")
                {
                    if (await OnMainThreadAsync(() => NGame.Instance is not null, cancellationToken))
                    {
                        response = new { type = "ok" };
                        shutdownAfterReply = true;
                    }
                    else
                        response = Error("The game has not initialized.");
                }
                else if (type.GetString() == "set_speed")
                {
                    if (request.TryGetProperty("skip_animations", out var skip) &&
                        skip.ValueKind != JsonValueKind.False)
                        response = Error("Skipping animations is not implemented.");
                    else if (!request.TryGetProperty("time_scale", out var scale) ||
                        scale.ValueKind != JsonValueKind.Number || !scale.TryGetDouble(out var value) ||
                        !double.IsFinite(value) || value is < 0.1 or > 20)
                        response = Error("time_scale must be a number between 0.1 and 20.");
                    else
                        response = await OnMainThreadAsync(() =>
                        {
                            Engine.TimeScale = value;
                            return new { type = "ok", time_scale = Engine.TimeScale };
                        }, cancellationToken);
                }
                else if (type.GetString() == "action")
                {
                    if (!request.TryGetProperty("action", out var action) || action.ValueKind != JsonValueKind.Object ||
                        !action.TryGetProperty("type", out var actionType) || actionType.ValueKind != JsonValueKind.String)
                        response = Error("action requires an object with a string type.");
                    else
                    {
                        var actionName = actionType.GetString()!;
                        var cardIndex = ReadOptionalIndex(action, "card_index");
                        var targetIndex = ReadOptionalIndex(action, "target_index");
                        response = await OnMainThreadAsync(
                            () => _combatStarter.ExecuteAndRecordAsync(actionName, cardIndex, targetIndex),
                            cancellationToken);
                    }
                }
                else
                {
                    response = Error("Unsupported request type.");
                }
            }
            catch (JsonException ex)
            {
                response = Error($"Invalid JSON: {ex.Message}");
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                GD.PushError($"[Sts2RlBridge] Request failed: {ex}");
                response = Error(ex.Message);
            }

            await writer.WriteLineAsync(JsonSerializer.Serialize(response));
            if (shutdownAfterReply)
            {
                _mainThreadWork.Enqueue(() =>
                {
                    if (NGame.Instance is { } game)
                        game.Quit();
                    else
                        GD.PushError("[Sts2RlBridge] Cannot shut down: game instance is unavailable.");
                });
                return;
            }
        }
    }

    private async Task<T> OnMainThreadAsync<T>(Func<T> callback, CancellationToken cancellationToken)
    {
        var completion = new TaskCompletionSource<T>(TaskCreationOptions.RunContinuationsAsynchronously);
        _mainThreadWork.Enqueue(() =>
        {
            try
            {
                completion.TrySetResult(callback());
            }
            catch (Exception ex)
            {
                completion.TrySetException(ex);
            }
        });
        return await completion.Task.WaitAsync(cancellationToken);
    }

    private async Task<T> OnMainThreadAsync<T>(Func<Task<T>> callback, CancellationToken cancellationToken)
    {
        var completion = new TaskCompletionSource<T>(TaskCreationOptions.RunContinuationsAsynchronously);
        _mainThreadWork.Enqueue(async () =>
        {
            try
            {
                completion.TrySetResult(await callback());
            }
            catch (Exception ex)
            {
                completion.TrySetException(ex);
            }
        });
        return await completion.Task.WaitAsync(cancellationToken);
    }

    private static async Task<string?> ReadLineAsync(StreamReader reader, CancellationToken cancellationToken)
    {
        var buffer = new char[1];
        var line = new StringBuilder();
        while (await reader.ReadAsync(buffer.AsMemory(), cancellationToken) != 0)
        {
            if (buffer[0] == '\n')
                return line.ToString().TrimEnd('\r');
            if (line.Length >= MaxRequestLength)
                throw new IOException("Request exceeds maximum length.");
            line.Append(buffer[0]);
        }

        if (line.Length != 0)
            throw new IOException("Connection closed before the request newline.");
        return null;
    }

    private static bool TokenMatches(JsonElement request, string? expected)
    {
        if (string.IsNullOrEmpty(expected))
            return true;
        if (!request.TryGetProperty("token", out var value) || value.ValueKind != JsonValueKind.String)
            return false;
        var actualBytes = Encoding.UTF8.GetBytes(value.GetString() ?? "");
        var expectedBytes = Encoding.UTF8.GetBytes(expected);
        return CryptographicOperations.FixedTimeEquals(actualBytes, expectedBytes);
    }

    private static int? ReadOptionalIndex(JsonElement action, string property)
    {
        if (!action.TryGetProperty(property, out var value) || value.ValueKind == JsonValueKind.Null)
            return null;
        if (value.ValueKind != JsonValueKind.Number || !value.TryGetInt32(out var index))
            throw new ArgumentException($"{property} must be an integer or null.");
        return index;
    }

    private static object Error(string message) => new { type = "error", message };
}
