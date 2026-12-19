using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

/// <summary>The client against a stand-in engine (fake_engine.py), so no real engine is needed.</summary>
public class EngineClientTests
{
    private static async Task<EngineClient> Start(params string[] extra)
    {
        var script = Path.Combine(AppContext.BaseDirectory, "fake_engine.py");
        foreach (var python in new[] { "python3", "python" })
        {
            try
            {
                var psi = new ProcessStartInfo(python);
                psi.ArgumentList.Add(script);
                foreach (var a in extra) psi.ArgumentList.Add(a);
                return await EngineClient.StartAsync(psi);
            }
            catch (Win32Exception) { }
        }
        throw new InvalidOperationException("no python3 or python on PATH");
    }

    [Fact]
    public async Task ArgumentsAndTextComeBack()
    {
        await using var e = await Start();
        var r = await e.CallAsync("echo", new JsonObject { ["imgid"] = 7, ["name"] = "café" });
        Assert.False(r.IsError);
        Assert.Equal(7, r.Json!["imgid"]!.GetValue<int>());
        Assert.Equal("café", r.Json!["name"]!.GetValue<string>());   // UTF-8 both ways
    }

    [Fact]
    public async Task ToolFailureIsAResultNotAnException()
    {
        await using var e = await Start();
        var r = await e.CallAsync("fail");
        Assert.True(r.IsError);
        Assert.Equal("it failed", r.Text);
    }

    [Fact]
    public async Task ProtocolErrorIsAnException()
    {
        await using var e = await Start();
        var ex = await Assert.ThrowsAsync<EngineException>(() => e.CallAsync("rpcerror"));
        Assert.Equal("bad call", ex.Message);
    }

    [Fact]
    public async Task ImageBytesAreDecoded()
    {
        await using var e = await Start();
        var bytes = (await e.CallAsync("image")).ImageBytes;
        Assert.NotNull(bytes);
        Assert.Equal(new byte[] { 0x89, 0x50, 0x4e, 0x47 }, bytes![..4]);
    }

    [Fact]
    public async Task ManyRequestsCanBeOutstandingAndFinishOutOfOrder()
    {
        await using var e = await Start();
        var slow = e.CallAsync("slow");
        var quick = await e.CallAsync("echo", new JsonObject { ["n"] = 1 });
        Assert.False(slow.IsCompleted, "the quick request should overtake the slow one");
        Assert.Equal(1, quick.Json!["n"]!.GetValue<int>());
        Assert.Equal("slow", (await slow).Text);
    }

    [Fact]
    public async Task OutstandingRequestsFailWhenTheEngineDies()
    {
        await using var e = await Start();
        var stopped = new TaskCompletionSource();
        e.Stopped += () => stopped.TrySetResult();
        var ex = await Assert.ThrowsAsync<EngineException>(() => e.CallAsync("die"));
        Assert.Equal("the engine stopped", ex.Message);
        await stopped.Task.WaitAsync(TimeSpan.FromSeconds(10));
        await Assert.ThrowsAsync<EngineException>(() => e.CallAsync("echo"));
    }

    [Fact]
    public async Task ALockedLibraryIsExplained()
    {
        var ex = await Assert.ThrowsAsync<EngineException>(() => Start("--lock"));
        Assert.Contains("already open", ex.Message);
    }

    [Fact]
    public async Task ReusingAnArgumentsObjectIsFine()
    {
        var args = new JsonObject { ["a"] = 1 };
        await using var e = await Start();
        Assert.False((await e.CallAsync("echo", args)).IsError);
        Assert.False((await e.CallAsync("echo", args)).IsError);   // the same object a second time
    }
}
