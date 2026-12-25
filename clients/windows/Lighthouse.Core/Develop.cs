using System.Globalization;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>
/// One develop slider and the engine module parameter it drives. The value the slider
/// shows is in UI units; the engine field is value * Factor + Offset. Neutral is the UI value
/// that means "no edit": a module whose sliders all sit at neutral is left out of the
/// stack, or switched off if it was on before.
/// </summary>
public sealed record DevParam(
    string Label, string Op, string Field, double Lo, double Hi, double Step,
    double Neutral, double Factor, string Unit, int Decimals, bool Signed, double Offset = 0.0)
{
    public string Key => $"{Op}.{Field}";

    /// <summary>What the slider does, in a sentence: its tool-tip.</summary>
    public string Hint => $"{(DevelopTable.Hints.TryGetValue(Key, out var h) ? h : Label)}. Double-click the name to reset it to {Show(Neutral)}.";

    public string Show(double value)
    {
        var text = value.ToString("F" + Decimals, CultureInfo.InvariantCulture);
        if (Signed && !text.StartsWith('-')) text = "+" + text;
        return text + Unit;
    }

    public bool IsNeutral(double value) => Math.Abs(value - Neutral) <= (Hi - Lo) * 1e-6;
}

/// <summary>A labelled run of sliders inside a section; Title is null for an unlabelled one.</summary>
public sealed record DevGroup(string? Title, DevParam[] Params);

public sealed record DevSection(string Id, string Title, DevGroup[] Groups)
{
    public IEnumerable<DevParam> Params => Groups.SelectMany(g => g.Params);
}

public static partial class DevelopTable
{
    /// <summary>Sliders that have no row: another one moves them (see `Combined`).</summary>
    public static HashSet<string> Hidden => Combined.Values.Select(c => c.Partner).ToHashSet();

    /// <summary>The partner of slider `key` and its new value when the slider goes from `old` to `value`, or null. Moving a
    /// combined slider moves its partner by a share of the movement; putting it in the middle puts the partner back too.</summary>
    public static (string Key, double Value)? Follow(string key, double old, double value, IReadOnlyDictionary<string, double> values,
                                                     IReadOnlyDictionary<string, (string Partner, double Share)>? table = null)
    {
        if (!(table ?? Combined).TryGetValue(key, out var pair)) return null;
        var mine = All.First(p => p.Key == key);
        var other = All.First(p => p.Key == pair.Partner);
        if (mine.IsNeutral(value)) return (pair.Partner, other.Neutral);
        var have = values.TryGetValue(pair.Partner, out var v) ? v : other.Neutral;
        return (pair.Partner, Math.Clamp(have + (value - old) * pair.Share, other.Lo, other.Hi));
    }

    // not field initializers: Sections is in the generated half of this class, and the
    // order in which the two halves' initializers run is undefined
    private static DevParam[]? _all;
    private static string[]? _ops;

    public static DevParam[] All => _all ??= Sections.SelectMany(s => s.Params).ToArray();

    private static string[] Ops => _ops ??= All.Select(p => p.Op).Distinct().ToArray();

    public static Dictionary<string, double> NeutralValues() => All.ToDictionary(p => p.Key, p => p.Neutral);

    /// <summary>
    /// Slider values from the engine's get_history output. The last entry of a module
    /// wins; a module that is absent, disabled or not ours reads as neutral.
    /// </summary>
    public static Dictionary<string, double> ValuesFromHistory(JsonNode? history)
    {
        var values = NeutralValues();
        var state = new Dictionary<string, JsonNode>();
        foreach (var item in history as JsonArray ?? new JsonArray())
        {
            if (item is null) continue;
            var priority = item["multi_priority"] is JsonValue pv && pv.TryGetValue<int>(out var n) ? n : 0;
            if (priority == 0 && item["operation"] is JsonValue ov && ov.TryGetValue<string>(out var op))
                state[op] = item;
        }
        foreach (var p in All)
        {
            if (!state.TryGetValue(p.Op, out var item)) continue;
            if (!(item["enabled"] is JsonValue ev && ev.TryGetValue<bool>(out var on) && on)) continue;
            var fields = item["fields"] as JsonObject;
            if (fields is null) continue;
            if (Fixed.TryGetValue(p.Op, out var want) &&
                want.Any(kv => !(fields[kv.Key] is JsonValue fv && fv.TryGetValue<string>(out var s) && s == kv.Value)))
                continue;
            if (fields[p.Field] is JsonValue v && v.TryGetValue<double>(out var d))
                values[p.Key] = (d - p.Offset) / p.Factor;
        }
        return values;
    }

    /// <summary>
    /// The stack that makes the image match <paramref name="values"/>. A module with every
    /// slider at neutral is left out, or switched off if it was on before (activeOps).
    /// </summary>
    public static JsonArray StackFor(IReadOnlyDictionary<string, double> values,
                                     IReadOnlySet<string>? activeOps = null)
    {
        var stack = new JsonArray();
        foreach (var op in Ops)
        {
            var mine = All.Where(p => p.Op == op).ToArray();
            double Value(DevParam p) => values.TryGetValue(p.Key, out var v) ? v : p.Neutral;
            if (mine.Any(p => !p.IsNeutral(Value(p))))
            {
                var ps = new JsonObject();
                if (Fixed.TryGetValue(op, out var fixedFields))
                    foreach (var kv in fixedFields) ps[kv.Key] = kv.Value;
                if (Extra.TryGetValue(op, out var extraFields))
                    foreach (var kv in extraFields) ps[kv.Key] = kv.Value;
                foreach (var p in mine) ps[p.Field] = Value(p) * p.Factor + p.Offset;
                stack.Add(new JsonObject { ["operation"] = op, ["params"] = ps });
            }
            else if (activeOps?.Contains(op) == true)
            {
                stack.Add(new JsonObject { ["operation"] = op, ["enabled"] = false });
            }
        }
        if (values.TryGetValue(AbsTemperature, out var abs)
            && values.GetValueOrDefault("channelmixerrgb.rel_temperature", 6500) == 6500)
        {
            for (var i = stack.Count - 1; i >= 0; i--)
                if (stack[i]!["operation"]!.GetValue<string>() == "channelmixerrgb") stack.RemoveAt(i);
            var ps = new JsonObject();
            if (Fixed.TryGetValue("channelmixerrgb", out var fixedFields))
                foreach (var kv in fixedFields) ps[kv.Key] = kv.Value;
            ps["temperature"] = abs;
            if (values.GetValueOrDefault("channelmixerrgb.rel_tint") is var tint && tint != 0) ps["rel_tint"] = tint;
            stack.Add(new JsonObject { ["operation"] = "channelmixerrgb", ["params"] = ps });
        }
        return stack;
    }

    /// <summary>Lightroom's Temperature is a white balance in absolute Kelvin, not a shift from the picture as shot like
    /// the Temp slider: an import carries it under this key (no slider has it) and <see cref="StackFor"/> sets the daylight
    /// temperature as given.</summary>
    public const string AbsTemperature = "channelmixerrgb.temperature";

    public static bool IsEdited(DevSection section, IReadOnlyDictionary<string, double> values) =>
        // reads other than its neutral: a raw file starts with a hair of black offset of its own
        section.Params.Any(p => Math.Abs((values.TryGetValue(p.Key, out var v) ? v : p.Neutral) - p.Neutral) >= 0.5 * Math.Pow(10, -p.Decimals));

    /// <summary>Modules a stack leaves switched on.</summary>
    public static HashSet<string> OpsOn(JsonArray stack) =>
        stack.Select(e => e!).Where(e => e["enabled"]?.GetValue<bool>() ?? true)
             .Select(e => e["operation"]!.GetValue<string>()).ToHashSet();

    /// <summary>Modules a stack switches off.</summary>
    public static HashSet<string> OpsOff(JsonArray stack) =>
        stack.Select(e => e!).Where(e => !(e["enabled"]?.GetValue<bool>() ?? true))
             .Select(e => e["operation"]!.GetValue<string>()).ToHashSet();
}
