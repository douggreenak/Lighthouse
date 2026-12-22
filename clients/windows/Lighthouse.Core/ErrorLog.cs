namespace Lighthouse.Core;

/// <summary>The app's own error log: what went wrong in the app itself (not the engine, which writes engine-crash.log beside
/// the library), one entry at a time, so a report of "it closed" has something to send. Kept small: the oldest half goes when
/// it passes 512 KB.</summary>
public static class ErrorLog
{
    public static string File { get; set; } = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Lighthouse", "app-errors.log");

    private const int MaxBytes = 512 * 1024;
    private static readonly object Gate = new();

    public static void Write(string where, Exception? e)
    {
        try
        {
            lock (Gate)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(File)!);
                if (System.IO.File.Exists(File) && new FileInfo(File).Length > MaxBytes)
                {
                    var text = System.IO.File.ReadAllText(File);
                    System.IO.File.WriteAllText(File, text[(text.Length / 2)..]);
                }
                System.IO.File.AppendAllText(File, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss}  {where}\n    {(e?.ToString() ?? "no details").Replace("\n", "\n    ")}\n");
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* nowhere to write it: nothing more to do */ }
    }
}
