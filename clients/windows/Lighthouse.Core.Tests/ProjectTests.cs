using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class ProjectTests
{
    private static string Temp() => Directory.CreateTempSubdirectory("lhproj").FullName;

    [Fact]
    public void CreateMakesTheFileAndItsLibraryBesideIt()
    {
        var d = Temp();
        var p = Project.Create(Path.Combine(d, "Holiday"));
        Assert.EndsWith("Holiday.lighthouse", p.Path);
        Assert.True(File.Exists(p.Path));
        Assert.True(Directory.Exists(p.ConfigDir));
        Assert.EndsWith("Holiday.library", p.ConfigDir);
        Assert.Equal("Holiday", p.Name);
        Assert.Throws<ProjectException>(() => Project.Create(p.Path!));
        var q = Project.Load(p.Path!);
        Assert.Equal(p.ConfigDir, q.ConfigDir);
        Assert.Equal("Wedding, June", Project.Load(Project.Create(Path.Combine(d, "x"), "Wedding, June").Path!).Name);
    }

    [Theory]
    [InlineData("{\"nope\": 1}")]
    [InlineData("not json")]
    [InlineData("{\"lighthouse_project\": 99}")]
    [InlineData("{\"lighthouse_project\": 1, \"library\": \"../elsewhere\"}")]
    [InlineData("{\"lighthouse_project\": 1, \"library\": \"C:\\\\Windows\"}")]
    public void RejectsWhatIsNotAProject(string content)
    {
        var f = Path.Combine(Temp(), "bad.lighthouse");
        File.WriteAllText(f, content);
        Assert.Throws<ProjectException>(() => Project.Load(f));
        Assert.Throws<ProjectException>(() => Project.Load(Path.Combine(Temp(), "missing.lighthouse")));
    }

    [Fact]
    public void RecentsKeepNewestFirstAndDropMissingFiles()
    {
        var d = Temp();
        var r = new RecentProjects(Path.Combine(d, "cfg", "recent.json"));
        Assert.Empty(r.Items());
        var a = Project.Create(Path.Combine(d, "a"));
        var b = Project.Create(Path.Combine(d, "b"));
        r.Add(a); r.Add(b); r.Add(a);
        Assert.Equal(["a", "b"], r.Items().Select(i => i.Name));
        File.Delete(b.Path!);
        Assert.Equal(["a"], r.Items().Select(i => i.Name));
        r.Remove(a.Path!);
        Assert.Empty(r.Items());
        File.WriteAllText(Path.Combine(d, "cfg", "recent.json"), "garbage");
        Assert.Empty(r.Items());
        for (var i = 0; i < RecentProjects.Max + 4; i++) r.Add(Project.Create(Path.Combine(d, "p" + i)));
        Assert.Equal(RecentProjects.Max, new RecentProjects(Path.Combine(d, "cfg", "recent.json")).Items().Count);
    }

    [Fact]
    public void AgoReadsNaturally()
    {
        Assert.Equal("just now", RecentProjects.Ago(100, 130));
        Assert.Equal("5 minutes ago", RecentProjects.Ago(0, 300));
        Assert.Equal("1 hour ago", RecentProjects.Ago(0, 3600));
        Assert.Equal("yesterday", RecentProjects.Ago(0, 86400));
        Assert.Equal("3 days ago", RecentProjects.Ago(0, 86400 * 3));
    }
}
