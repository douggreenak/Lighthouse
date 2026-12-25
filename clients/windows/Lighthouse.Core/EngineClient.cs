using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>The engine reported an error or could not be reached.</summary>
public sealed class EngineException(string message) : Exception(message);

/// <summary>What the viewer needs of an engine: lets tests stand in for the process.</summary>
public interface IEngine
{
    Task<ToolResult> CallAsync(string tool, JsonObject? arguments = null);

    /// <summary>Say what the open photo's sliders are at, for a tablet that is watching. Nothing comes back.</summary>
    void Live(JsonObject parameters) { }
}

/// <summary>One tool result: JSON text, or an image.</summary>
public sealed class ToolResult
{
    private readonly JsonNode? _block;

    public ToolResult(JsonNode? raw)
    {
        IsError = raw?["isError"]?.GetValue<bool>() ?? false;
        Cancelled = raw?["cancelled"]?.GetValue<bool>() ?? false;
        _block = (raw?["content"] as JsonArray)?.FirstOrDefault();
        Place = Numbers(raw?["place"], 6);
        PhotoSize = Numbers(raw?["photo"], 2);
    }

    private static int[]? Numbers(JsonNode? n, int count) =>
        n is JsonArray a && a.Count == count ? a.Select(v => v!.GetValue<int>()).ToArray() : null;

    /// <summary>For a preview of a part: x, y, width, height of the part and the whole's size, in the drawing's pixels.</summary>
    public int[]? Place { get; }

    /// <summary>The size the photo has at 100%, turned and cropped as it was drawn.</summary>
    public int[]? PhotoSize { get; }

    public bool IsError { get; }

    /// <summary>The engine skipped this request because a newer one superseded it.</summary>
    public bool Cancelled { get; }

    public string Text => _block?["text"]?.GetValue<string>() ?? "";

    public JsonNode? Json => JsonNode.Parse(Text);

    public byte[]? ImageBytes =>
        _block?["type"]?.GetValue<string>() == "image" ? Convert.FromBase64String(_block["data"]!.GetValue<string>()) : null;
}

/// <summary>
/// Connection to the Lighthouse engine process (JSON-RPC 2.0, one message per line over
/// stdio). The engine answers in order, but a client may queue many requests, so every
/// call returns a Task and a reader loop matches replies to them by id.
/// </summary>
public sealed class EngineClient : IAsyncDisposable, IEngine
{
    private readonly Process _proc;
    private readonly ConcurrentDictionary<int, TaskCompletionSource<JsonNode?>> _pending = new();
    private readonly ConcurrentQueue<string> _errLines = new();
    private readonly object _writeLock = new();
    private readonly Task _reader;
    private readonly Task _errReader;
    private int _nextId;
    private volatile bool _closed;
    private volatile bool _disposing;
    private string? _crashLog;

    /// <summary>How the engine ended, once <see cref="Stopped"/> has been raised: its exit status and last words.</summary>
    public string DeathReason { get; private set; } = "";

    /// <summary>The sentence for an engine that ended: the exit status (a crash shows as a code like 0xC0000005), then what it
    /// wrote on its error stream.</summary>
    public static string DescribeDeath(int? exitCode, string tail)
    {
        var how = exitCode is null ? "The engine stopped answering."
            : exitCode < 0 || exitCode > 0xFFFF ? $"The engine crashed (exit code 0x{(uint)exitCode.Value:X8})."
            : $"The engine exited with status {exitCode}.";
        var rest = string.Join("\n", tail.Split('\n').Where(l => !string.IsNullOrWhiteSpace(l)));
        return rest.Length == 0 ? how : how + "\n\n" + rest;
    }

    private void RecordDeath()
    {
        int? code = null;
        try { if (_proc.WaitForExit(3000)) code = _proc.ExitCode; } catch (InvalidOperationException) { }
        _errReader.Wait(TimeSpan.FromSeconds(3));          // the last lines on stderr (a crash's trace) are still arriving
        var tail = string.Join("\n", _errLines);
        DeathReason = DescribeDeath(code, tail.Length > 6000 ? tail[^6000..] : tail);
        if (_crashLog is null) return;
        try { File.AppendAllText(_crashLog, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss}  {DeathReason.Replace("\n", "\n    ")}\n"); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private EngineClient(Process proc)
    {
        _proc = proc;
        _errReader = Task.Run(ReadErrors);
        _reader = Task.Run(ReadLoop);
    }

    /// <summary>$LIGHTHOUSE_ENGINE, then next to the app, then an engine folder (or an install tree's bin) beside it.</summary>
    public static string? FindEngine(string appDir)
    {
        var env = Environment.GetEnvironmentVariable("LIGHTHOUSE_ENGINE");
        if (!string.IsNullOrEmpty(env)) return env;
        foreach (var rel in new[] { ".", "engine", Path.Combine("engine", "bin"), Path.Combine("..", "engine") })
            foreach (var name in new[] { "lighthouse-engine.exe", "lighthouse-engine" })
            {
                var path = Path.GetFullPath(Path.Combine(appDir, rel, name));
                if (File.Exists(path)) return path;
            }
        return null;
    }

    /// <summary>Start the engine on a library in <paramref name="configDir"/>.</summary>
    public static Task<EngineClient> StartAsync(string configDir, string? binary = null, string? appDir = null)
    {
        binary ??= FindEngine(appDir ?? AppContext.BaseDirectory)
            ?? throw new EngineException("lighthouse-engine was not found; set LIGHTHOUSE_ENGINE");
        Directory.CreateDirectory(configDir);
        var psi = new ProcessStartInfo(binary);
        foreach (var a in new[] { "--core", "--configdir", configDir, "--cachedir", Path.Combine(configDir, "cache") })
            psi.ArgumentList.Add(a);
        // OpenCL compiles every GPU program on the first start of a library (94 s measured on this
        // client's first Windows PC), and the previews are not GPU bound, so it stays off unless asked for.
        if (Environment.GetEnvironmentVariable("LIGHTHOUSE_OPENCL") != "1") psi.ArgumentList.Add("--disable-opencl");
        // OpenMP threads that finish early spin, waiting for the next job. Measured on Linux and a Mac: a thumbnail cost
        // 140-220 ms of CPU against 50-65 ms when the threads sleep, and took no longer (a fifth less on the Mac).
        if (Environment.GetEnvironmentVariable("OMP_WAIT_POLICY") is null) psi.Environment["OMP_WAIT_POLICY"] = "passive";
        return StartAsync(psi, Path.Combine(configDir, "engine-crash.log"));
    }

    /// <summary>Start any process that speaks the protocol (the tests use a stand-in).</summary>
    public static async Task<EngineClient> StartAsync(ProcessStartInfo psi, string? crashLog = null)
    {
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardInput = psi.RedirectStandardOutput = psi.RedirectStandardError = true;
        psi.StandardInputEncoding = new UTF8Encoding(false);
        psi.StandardOutputEncoding = new UTF8Encoding(false);
        psi.StandardErrorEncoding = new UTF8Encoding(false);
        var proc = Process.Start(psi) ?? throw new EngineException("the engine could not be started");
        proc.StandardInput.NewLine = "\n";
        var client = new EngineClient(proc) { _crashLog = crashLog };
        try
        {
            await client.RequestAsync("initialize", new JsonObject { ["capabilities"] = new JsonObject { ["lighthouse"] = new JsonObject { ["changes"] = true, ["progress"] = true } } }).WaitAsync(TimeSpan.FromSeconds(60)).ConfigureAwait(false);
        }
        catch (Exception e) when (e is EngineException or TimeoutException)
        {
            var why = await client.ExplainAsync(e.Message).ConfigureAwait(false);
            await client.DisposeAsync().ConfigureAwait(false);
            throw new EngineException(why);
        }
        return client;
    }

    /// <summary>The engine's own last words in plain terms, or <paramref name="fallback"/>.</summary>
    private async Task<string> ExplainAsync(string fallback)
    {
        await Task.WhenAny(Task.WhenAll(_reader, _errReader), Task.Delay(2000)).ConfigureAwait(false);
        var text = string.Join("\n", _errLines.Where(l => !string.IsNullOrWhiteSpace(l)));
        if (text.Contains("lock", StringComparison.OrdinalIgnoreCase))
            return "The library is already open in another Lighthouse window or program. Close it and try again.";
        return text.Length > 0 ? text[^Math.Min(400, text.Length)..] : fallback;
    }

    public Task<JsonNode?> RequestAsync(string method, JsonNode? parameters)
    {
        var tcs = new TaskCompletionSource<JsonNode?>(TaskCreationOptions.RunContinuationsAsynchronously);
        if (_closed)
        {
            tcs.SetException(new EngineException("the engine is not running"));
            return tcs.Task;
        }
        var id = Interlocked.Increment(ref _nextId);
        _pending[id] = tcs;
        var line = new JsonObject { ["jsonrpc"] = "2.0", ["id"] = id, ["method"] = method, ["params"] = parameters }
            .ToJsonString();
        try
        {
            lock (_writeLock)
            {
                _proc.StandardInput.Write(line + "\n");
                _proc.StandardInput.Flush();
            }
        }
        catch (Exception e) when (e is IOException or InvalidOperationException or ObjectDisposedException)
        {
            _pending.TryRemove(id, out _);
            tcs.TrySetException(new EngineException("the engine stopped"));
        }
        return tcs.Task;
    }

    /// <summary>Run a tool. A tool that fails comes back as a result with IsError set.</summary>
    public async Task<ToolResult> CallAsync(string tool, JsonObject? arguments = null)
    {
        var raw = await RequestAsync("tools/call",
            new JsonObject { ["name"] = tool, ["arguments"] = arguments?.DeepClone() ?? new JsonObject() }).ConfigureAwait(false);
        return new ToolResult(raw);
    }

    public void Live(JsonObject parameters)
    {
        if (_closed) return;
        var line = new JsonObject { ["jsonrpc"] = "2.0", ["method"] = "lighthouse/live", ["params"] = parameters }.ToJsonString();
        try
        {
            lock (_writeLock)
            {
                _proc.StandardInput.Write(line + "\n");
                _proc.StandardInput.Flush();
            }
        }
        catch (Exception e) when (e is IOException or InvalidOperationException or ObjectDisposedException) { }
    }

    /// <summary>A tablet is moving the sliders or has opened a photo: { imgid, values | open | reload }. Raised on a background thread.</summary>
    public event Action<JsonObject>? Tablet;

    /// <summary>The library changed: what kinds of state ("images", "ratings", "labels", "tags", "rolls", "styles", "history", or "external" for another process's edit). Raised on a background thread.</summary>
    public event Action<string[]>? Changed;

    /// <summary>How far a long job has got: its name (import_images) and a fraction from 0 to 1. Raised on a background thread.</summary>
    public event Action<string, double>? Progress;

    /// <summary>The engine ended on its own (a crash), not because the client closed it. Raised once, on a background thread.</summary>
    public event Action? Stopped;

    private async Task ReadLoop()
    {
        try
        {
            string? line;
            while ((line = await _proc.StandardOutput.ReadLineAsync().ConfigureAwait(false)) != null)
            {
                JsonNode? msg;
                try { msg = JsonNode.Parse(line); }
                catch (JsonException) { continue; }
                if (msg?["method"]?.GetValue<string>() == "notifications/lighthouse/changed")
                {
                    var what = (msg["params"]?["what"] as JsonArray)?.Select(w => w?.GetValue<string>() ?? "").ToArray() ?? [];
                    try { Changed?.Invoke(what); } catch { /* a bad listener must not stop the replies */ }
                    continue;
                }
                if (msg?["method"]?.GetValue<string>() == "notifications/lighthouse/live")
                {
                    if (msg["params"] is JsonObject live) try { Tablet?.Invoke((JsonObject)live.DeepClone()); } catch { /* a bad listener must not stop the replies */ }
                    continue;
                }
                if (msg?["method"]?.GetValue<string>() == "notifications/lighthouse/progress")
                {
                    try { Progress?.Invoke(msg["params"]?["what"]?.GetValue<string>() ?? "", msg["params"]?["progress"]?.GetValue<double>() ?? 0); } catch { /* a bad listener must not stop the replies */ }
                    continue;
                }
                if (msg?["id"] is not JsonValue idv || !idv.TryGetValue<int>(out var id)) continue;
                if (!_pending.TryRemove(id, out var tcs)) continue;
                if (msg["error"] is JsonNode err)
                    tcs.TrySetException(new EngineException(err["message"]?.GetValue<string>() ?? "error"));
                else
                    tcs.TrySetResult(msg["result"]?.DeepClone());
            }
        }
        catch (Exception e) when (e is IOException or ObjectDisposedException) { }
        _closed = true;
        foreach (var id in _pending.Keys)
            if (_pending.TryRemove(id, out var tcs))
                tcs.TrySetException(new EngineException("the engine stopped"));
        if (!_disposing)
        {
            RecordDeath();
            try { Stopped?.Invoke(); } catch { /* a bad listener must not hide the end of the reader */ }
        }
    }

    private async Task ReadErrors()
    {
        try
        {
            string? line;
            while ((line = await _proc.StandardError.ReadLineAsync().ConfigureAwait(false)) != null)
            {
                _errLines.Enqueue(line);
                while (_errLines.Count > 20) _errLines.TryDequeue(out _);
            }
        }
        catch (IOException) { }
    }

    public async ValueTask DisposeAsync()
    {
        _disposing = true;
        _closed = true;
        try { _proc.StandardInput.Close(); } catch (IOException) { }
        if (!_proc.WaitForExit(5000))
        {
            try { _proc.Kill(true); } catch (InvalidOperationException) { }
        }
        await Task.WhenAny(_reader, Task.Delay(1000)).ConfigureAwait(false);
        _proc.Dispose();
    }
}
