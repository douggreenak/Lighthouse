using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

public sealed class ProjectException(string message) : Exception(message);

/// <summary>A project: a small file the user saves where they like, with its library folder beside it.</summary>
public sealed record Project(string? Path, string Name, string ConfigDir, string? Remote = null)
{
    /// <summary>For a project on a network share the engine works on a copy on this disk, and the library on the share is `remote`.</summary>
    private static Project Placed(string file, string name, string library) =>
        ProjectSync.IsNetworkPath(file) ? new Project(file, name, ProjectSync.WorkDir(file), library) : new Project(file, name, library);

    public const string Extension = ".lighthouse";
    public const int Format = 1;

    /// <summary>The project file's path with the extension on it.</summary>
    public static string Normalize(string path)
    {
        path = System.IO.Path.GetFullPath(path);
        return path.EndsWith(Extension, StringComparison.OrdinalIgnoreCase) ? path : path + Extension;
    }

    private static string LibraryName(string path) => System.IO.Path.GetFileNameWithoutExtension(path) + ".library";

    /// <summary>Make a project file and its library folder; throws if one is already there.</summary>
    public static Project Create(string path, string? name = null)
    {
        path = Normalize(path);
        if (File.Exists(path)) throw new ProjectException($"{System.IO.Path.GetFileName(path)} already exists");
        var title = (name ?? System.IO.Path.GetFileNameWithoutExtension(path)).Trim();
        if (title.Length == 0) title = "Untitled";
        var library = LibraryName(path);
        var dir = System.IO.Path.GetDirectoryName(path)!;
        try
        {
            Directory.CreateDirectory(System.IO.Path.Combine(dir, library));
            File.WriteAllText(path, new JsonObject
            {
                ["lighthouse_project"] = Format, ["name"] = title,
                ["created"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds(), ["library"] = library,
            }.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (IOException e) { throw new ProjectException("Could not create the project: " + e.Message); }
        catch (UnauthorizedAccessException e) { throw new ProjectException("Could not create the project: " + e.Message); }
        return Placed(path, title, System.IO.Path.Combine(dir, library));
    }

    /// <summary>Read a project file; throws when it is missing or is not one.</summary>
    public static Project Load(string path)
    {
        path = System.IO.Path.GetFullPath(path);
        var file = System.IO.Path.GetFileName(path);
        JsonNode? node;
        try { node = JsonNode.Parse(ProjectSync.ReadText(path)); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException && ProjectSync.HasLocalCopy(path))
        {
            // its share is away: what was last open here can still be worked on
            return new Project(path, System.IO.Path.GetFileNameWithoutExtension(path), ProjectSync.WorkDir(path),
                               System.IO.Path.Combine(System.IO.Path.GetDirectoryName(path)!, LibraryName(path)));
        }
        catch (IOException e) { throw new ProjectException($"Could not open {file}: {e.Message}"); }
        catch (UnauthorizedAccessException e) { throw new ProjectException($"Could not open {file}: {e.Message}"); }
        catch (JsonException) { throw new ProjectException($"{file} is not a Lighthouse project"); }
        if (node is not JsonObject obj || obj["lighthouse_project"] is not JsonValue fv || !fv.TryGetValue<int>(out var format))
            throw new ProjectException($"{file} is not a Lighthouse project");
        if (format > Format) throw new ProjectException($"{file} was made by a newer Lighthouse");
        var library = obj["library"]?.GetValue<string>() is { Length: > 0 } l ? l : LibraryName(path);
        if (System.IO.Path.IsPathRooted(library) || library.Contains(':') || library.StartsWith('\\') || library.Replace('\\', '/').Split('/').Contains(".."))
            throw new ProjectException($"{file} names a library outside its folder");
        var name = obj["name"]?.GetValue<string>() is { Length: > 0 } n ? n : System.IO.Path.GetFileNameWithoutExtension(path);
        return Placed(path, name, System.IO.Path.Combine(System.IO.Path.GetDirectoryName(path)!, library));
    }
}

public sealed record RecentProject(string Path, string Name, long Opened);

/// <summary>The recent projects, newest first, kept in a JSON file apart from any project.</summary>
public sealed class RecentProjects(string store)
{
    public const int Max = 12;

    private List<RecentProject> Read()
    {
        try
        {
            var items = new List<RecentProject>();
            if (JsonNode.Parse(File.ReadAllText(store)) is JsonArray arr)
                foreach (var i in arr)
                    if (i?["path"]?.GetValue<string>() is { } p)
                        items.Add(new RecentProject(p, i["name"]?.GetValue<string>() ?? System.IO.Path.GetFileNameWithoutExtension(p),
                                                    i["opened"]?.GetValue<long>() ?? 0));
            return items;
        }
        catch (Exception e) when (e is IOException or JsonException or InvalidOperationException or FormatException or UnauthorizedAccessException)
        {
            return [];
        }
    }

    private void Write(List<RecentProject> items)
    {
        try
        {
            Directory.CreateDirectory(System.IO.Path.GetDirectoryName(store)!);
            var arr = new JsonArray();
            foreach (var i in items) arr.Add(new JsonObject { ["path"] = i.Path, ["name"] = i.Name, ["opened"] = i.Opened });
            File.WriteAllText(store, arr.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }    // a list that cannot be saved only costs the shortcut
    }

    public void Add(Project project)
    {
        if (project.Path is null) return;
        var items = Read().Where(i => i.Path != project.Path).ToList();
        items.Insert(0, new RecentProject(project.Path, project.Name, DateTimeOffset.UtcNow.ToUnixTimeSeconds()));
        Write(items.Take(Max).ToList());
    }

    public void Remove(string path) => Write(Read().Where(i => i.Path != path).ToList());

    /// <summary>Recent projects whose file still exists, newest first.</summary>
    public List<RecentProject> Items() => Read().Where(i => ProjectSync.HasLocalCopy(i.Path) || File.Exists(i.Path)).ToList();

    /// <summary>"just now", "5 minutes ago", "yesterday"...</summary>
    public static string Ago(long then, long? now = null)
    {
        var secs = Math.Max(0, (now ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds()) - then);
        if (secs < 60) return "just now";
        foreach (var (size, unit) in new[] { (86400L * 365, "year"), (86400L * 30, "month"), (86400L * 7, "week"), (86400L, "day"), (3600L, "hour"), (60L, "minute") })
            if (secs >= size)
            {
                var n = secs / size;
                if (unit == "day" && n == 1) return "yesterday";
                return $"{n} {unit}{(n == 1 ? "" : "s")} ago";
            }
        return "just now";
    }
}
