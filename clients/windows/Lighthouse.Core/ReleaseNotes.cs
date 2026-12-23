using System.Text.RegularExpressions;

namespace Lighthouse.Core;

/// <summary>Release notes for the update window: markdown made readable, and cut where the install steps start (the user is
/// already running the app).</summary>
public static class ReleaseNotes
{
    public static string Plain(string text, int limit = 900)
    {
        var lines = new List<string>();
        foreach (var line in (text ?? "").Replace("\r", "").Split('\n'))
        {
            var s = line.Trim();
            if (Regex.IsMatch(s, @"^#{1,6}\s*(install|how to install)", RegexOptions.IgnoreCase)) break;
            s = Regex.Replace(s, @"^#{1,6}\s*", "");
            if (s.Equals("what's new", StringComparison.OrdinalIgnoreCase)) continue;
            s = Regex.Replace(s, @"^[-*]\s+", "\u2022 ");
            s = Regex.Replace(s, @"\*\*([^*]+)\*\*", "$1");
            s = Regex.Replace(s, "`([^`]*)`", "$1");
            if (s.Length == 0 && (lines.Count == 0 || lines[^1].Length == 0)) continue;
            // an indented line is the rest of the item above
            if (s.Length > 0 && line.StartsWith(' ') && lines.Count > 0 && lines[^1].Length > 0 && !s.StartsWith('\u2022')) { lines[^1] += " " + s; continue; }
            lines.Add(s);
        }
        var joined = string.Join("\n", lines).Trim();
        return joined.Length > limit ? joined[..limit] + "\u2026" : joined;
    }
}
