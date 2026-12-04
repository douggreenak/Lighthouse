using Microsoft.Data.Sqlite;

namespace Lighthouse.Core;

/// <summary>Restore the library database from one of its backups (made by the engine's backup_library).</summary>
public static class LibraryRestore
{
    public sealed class RestoreException(string message) : Exception(message);

    /// <summary>The number of photos in a backup; throws when it is not a sound library.</summary>
    public static long Check(string path)
    {
        try
        {
            using var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = path, Mode = SqliteOpenMode.ReadOnly, Pooling = false }.ToString());
            db.Open();
            using var quick = db.CreateCommand();
            quick.CommandText = "PRAGMA quick_check";
            if ((quick.ExecuteScalar() as string) != "ok") throw new RestoreException("That backup is damaged.");
            using var count = db.CreateCommand();
            count.CommandText = "SELECT COUNT(*) FROM images";
            return (long)(count.ExecuteScalar() ?? 0L);
        }
        catch (SqliteException e)
        {
            throw new RestoreException($"That is not a Lighthouse library backup ({e.Message}).");
        }
    }

    /// <summary>Replace <paramref name="library"/> with <paramref name="backup"/>, keeping the one it replaces as
    /// library-before-restore-*.db beside the backups. The engine must not be running. Returns the kept copy.</summary>
    public static string Restore(string library, string backup)
    {
        Check(backup);
        var folder = Path.Combine(Path.GetDirectoryName(library)!, "backups");
        Directory.CreateDirectory(folder);
        var kept = Path.Combine(folder, $"library-before-restore-{DateTime.Now:yyyyMMdd-HHmmss}.db");
        if (File.Exists(library)) File.Copy(library, kept, true);
        foreach (var ext in new[] { "-wal", "-shm" })
            if (File.Exists(library + ext)) File.Delete(library + ext);
        var tmp = library + ".restoring";
        File.Copy(backup, tmp, true);
        File.Move(tmp, library, true);
        return kept;
    }
}
