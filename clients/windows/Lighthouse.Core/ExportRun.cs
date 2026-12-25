namespace Lighthouse.Core;

/// <summary>An export on its way: which photos went wrong, when to give up, and what to say at the end.</summary>
public sealed class ExportRun(int total, string folder)
{
    /// <summary>This many failures one after the other: a full disk or a folder that is gone, not a bad photo.</summary>
    private const int GiveUp = 3;

    private int _inARow;
    public int Total => total;
    public string Folder => folder;
    public int Done { get; private set; }
    public int Failed { get; private set; }
    public string Reason { get; private set; } = "";
    /// <summary>By the person; the photo being exported is finished.</summary>
    public bool Cancelled { get; set; }

    public int Tried => Done + Failed;
    public bool Over => Cancelled || _inARow >= GiveUp || Tried >= total;

    public void Exported() { Done++; _inARow = 0; }

    public void WentWrong(string reason)
    {
        Failed++;
        _inARow++;
        if (Reason.Length == 0) Reason = reason;
    }

    /// <summary>What to say, and whether there is anything in the folder to show.</summary>
    public (string Text, bool AnyDone) Summary()
    {
        var name = folder.TrimEnd('\\', '/');
        name = name[(name.LastIndexOfAny(['\\', '/']) + 1)..];
        if (Done == 0 && Failed > 0) return ($"Export failed: {Reason}", false);
        if (Cancelled && Tried < total) return ($"Export stopped after {Done} of {total} photos", Done > 0);
        if (Failed > 0) return ($"Exported {Done} of {total} photos to {name}. The first problem: {Reason}", true);
        return ($"Exported {Done} photo{(Done == 1 ? "" : "s")} to {name}", true);
    }

    /// <summary>For the bar, over all the exports that are running.</summary>
    public static (string Text, double Fraction) Progress(IReadOnlyCollection<ExportRun> runs)
    {
        var (all, tried) = (runs.Sum(r => r.Total), runs.Sum(r => r.Tried));
        return ($"Exporting {Math.Min(tried + 1, all)} of {all}", all > 0 ? (double)tried / all : 0);
    }
}
