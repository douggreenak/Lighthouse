using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class DevelopTests
{
    private static JsonNode Op(JsonArray stack, string op) =>
        stack.Select(e => e!).Single(e => e["operation"]!.GetValue<string>() == op);

    [Fact]
    public void TableIsConsistent()
    {
        Assert.Equal(92, DevelopTable.All.Length);
        Assert.Equal(DevelopTable.All.Length, DevelopTable.All.Select(p => p.Key).Distinct().Count());
        foreach (var p in DevelopTable.All)
            Assert.True(p.Lo < p.Hi && p.Lo <= p.Neutral && p.Neutral <= p.Hi, p.Key);
    }

    [Fact]
    public void NeutralValuesMakeNoStack() => Assert.Empty(DevelopTable.StackFor(DevelopTable.NeutralValues()));

    [Fact]
    public void WholeModuleIsSentWhenOneSliderMoves()
    {
        var v = DevelopTable.NeutralValues();
        v["exposure.exposure"] = 0.5;
        v["shadhi.shadows"] = 30;
        var st = DevelopTable.StackFor(v);
        Assert.Equal(new HashSet<string> { "exposure", "shadhi" }, DevelopTable.OpsOn(st));
        var ps = Op(st, "shadhi")["params"]!;
        Assert.Equal(0.0, ps["highlights"]!.GetValue<double>());
        Assert.Equal(30.0, ps["shadows"]!.GetValue<double>());
    }

    [Fact]
    public void EngineValueIsSliderTimesFactor()
    {
        var v = DevelopTable.NeutralValues();
        v["colorbalancergb.contrast"] = 50;
        Assert.Equal(0.5, Op(DevelopTable.StackFor(v), "colorbalancergb")["params"]!["contrast"]!.GetValue<double>(), 9);
        v = DevelopTable.NeutralValues();
        v["exposure.black"] = 100;
        Assert.Equal(-0.1, Op(DevelopTable.StackFor(v), "exposure")["params"]!["black"]!.GetValue<double>(), 9);
    }

    [Fact]
    public void NonZeroNeutralDoesNotSwitchTheModuleOn()
    {
        var v = DevelopTable.NeutralValues();
        Assert.Equal(6500, v["channelmixerrgb.rel_temperature"]);
        Assert.Empty(DevelopTable.StackFor(v));
        v["channelmixerrgb.rel_temperature"] = 5000;
        var ps = (JsonObject)Op(DevelopTable.StackFor(v), "channelmixerrgb")["params"]!;
        Assert.Equal("DT_ILLUMINANT_D", ps["illuminant"]!.GetValue<string>());
        Assert.Equal(5000.0, ps["rel_temperature"]!.GetValue<double>());
    }

    [Fact]
    public void LightroomsAbsoluteTemperatureIsSetAsGivenAndASliderTakesOverFromIt()
    {
        var v = DevelopTable.NeutralValues();
        v[DevelopTable.AbsTemperature] = 5200;
        var stack = DevelopTable.StackFor(v);
        var ps = (JsonObject)Op(stack, "channelmixerrgb")["params"]!;
        Assert.Equal(5200.0, ps["temperature"]!.GetValue<double>());
        Assert.False(ps.ContainsKey("rel_temperature"));
        v["channelmixerrgb.rel_temperature"] = 7000;
        stack = DevelopTable.StackFor(v);
        Assert.Single(stack);
        Assert.Equal(7000.0, ((JsonObject)Op(stack, "channelmixerrgb")["params"]!)["rel_temperature"]!.GetValue<double>());
    }

    [Fact]
    public void TheVignetteDoesNotAlsoDrainTheColour()
    {
        var v = DevelopTable.NeutralValues();
        v["vignette.brightness"] = -50;
        Assert.Equal(0.0, ((JsonObject)Op(DevelopTable.StackFor(v), "vignette")["params"]!)["saturation"]!.GetValue<double>());
    }

    [Fact]
    public void ResettingASliderSwitchesItsModuleOff()
    {
        var back = DevelopTable.StackFor(DevelopTable.NeutralValues(), new HashSet<string> { "exposure", "shadhi" });
        Assert.Equal(new HashSet<string> { "exposure", "shadhi" }, DevelopTable.OpsOff(back));
        Assert.Empty(DevelopTable.OpsOn(back));
        Assert.All(back.Select(e => e!), e => Assert.Equal(2, ((JsonObject)e).Count));
    }

    [Fact]
    public void HistoryReadsBackAsSliderValues()
    {
        var hist = JsonNode.Parse("""
        [
          {"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":1.25}},
          {"operation":"shadhi","enabled":false,"multi_priority":0,"fields":{"shadows":50.0,"highlights":-50.0}},
          {"operation":"colorbalancergb","enabled":true,"multi_priority":1,"fields":{"vibrance":0.9}},
          {"operation":"colorbalancergb","enabled":true,"multi_priority":0,"fields":{"contrast":0.25}},
          {"operation":"channelmixerrgb","enabled":true,"multi_priority":0,
           "fields":{"temperature":4000.0,"illuminant":"DT_ILLUMINANT_CUSTOM"}},
          {"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":0.75}}
        ]
        """);
        var r = DevelopTable.ValuesFromHistory(hist);
        Assert.Equal(0.75, r["exposure.exposure"]);          // the last entry wins
        Assert.Equal(0.0, r["shadhi.shadows"]);              // a disabled module is neutral
        Assert.Equal(0.0, r["colorbalancergb.vibrance"]);    // other instances are ignored
        Assert.Equal(25.0, r["colorbalancergb.contrast"], 9); // engine value / factor
        Assert.Equal(6500.0, r["channelmixerrgb.rel_temperature"]); // not ours
        Assert.Equal(DevelopTable.All.Length, r.Count);
    }

    [Fact]
    public void SectionKnowsWhenItIsEdited()
    {
        var basic = DevelopTable.Sections.Single(s => s.Id == "basic");
        var v = DevelopTable.NeutralValues();
        Assert.False(DevelopTable.IsEdited(basic, v));
        v["exposure.exposure"] = 1;
        Assert.True(DevelopTable.IsEdited(basic, v));
    }

    [Theory]
    [InlineData("exposure.exposure", 0.5, "+0.50 EV")]
    [InlineData("exposure.exposure", -1.0, "-1.00 EV")]
    [InlineData("colorbalancergb.contrast", 0, "+0")]
    [InlineData("channelmixerrgb.rel_temperature", 6500, "6500 K")]
    public void ValuesAreShownLikeTheOtherClients(string key, double value, string shown) =>
        Assert.Equal(shown, DevelopTable.All.Single(p => p.Key == key).Show(value));
}
