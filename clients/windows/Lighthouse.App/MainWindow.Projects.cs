using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace Lighthouse;

/// <summary>The welcome screen and projects: a file saved where the user likes, its library beside it.</summary>
public sealed partial class MainWindow
{
    private readonly RecentProjects _recents = new(Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "recent-projects.json"));
    private bool _projectOpen;

    private async Task BeginAsync()
    {
        if (_projectPath is not null && !_showWelcome)
        {
            try
            {
                var project = Project.Load(_projectPath);
                _configDir = project.ConfigDir; _configGiven = true;
                _project = project;
                await PrepareShareAsync(project);
                _recents.Add(project);
                Title = project.Name; TitleBarText.Text = project.Name;
            }
            catch (ProjectException e) { ShowWelcome(e.Message); return; }
        }
        if (_configGiven && !_showWelcome) { _projectOpen = true; await StartAsync(); }
        else
        {
            if (_showWelcome && _screenshot is not null) SeedRecentsForScreenshot();
            ShowWelcome();
            if (_screenshot is not null) _ = TakeScreenshotAsync(_screenshot, 2);
        }
    }

    /// <summary>For a screenshot run: a few projects in a scratch folder, so the list has something to show.</summary>
    private void SeedRecentsForScreenshot()
    {
        var dir = Directory.CreateTempSubdirectory("lh-welcome").FullName;
        foreach (var name in new[] { "Wedding - Sam & Alex", "Iceland, August", "Street 2026" })
            _recents.Add(Project.Create(Path.Combine(dir, name)));
    }

    private void ShowWelcome(string? problem = null)
    {
        Title = "Lighthouse";
        TitleBarText.Text = "Lighthouse";
        BuildRecentList();
        Welcome.Visibility = Visibility.Visible;
        if (problem is not null) ShowToast(problem, InfoBarSeverity.Error);
    }

    private void BuildRecentList()
    {
        RecentList.Children.Clear();
        var items = _recents.Items();
        var legacy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse");
        if (File.Exists(Path.Combine(legacy, "library.db")) && !items.Any(i => string.Equals(i.Path, legacy, StringComparison.OrdinalIgnoreCase)))
            RecentList.Children.Add(Row("Previous library", legacy, null, async () => await OpenProjectAsync(new Project(null, "Previous library", legacy))));
        foreach (var item in items)
        {
            var i = item;
            RecentList.Children.Add(Row(i.Name, $"{i.Path} · {RecentProjects.Ago(i.Opened)}", i.Path, async () => await OpenPathAsync(i.Path)));
        }
        RecentPanel.Visibility = RecentList.Children.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private Button Row(string title, string subtitle, string? removable, Func<Task> open)
    {
        var text = new StackPanel { Spacing = 2 };
        text.Children.Add(new TextBlock { Text = title, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"] });
        text.Children.Add(new TextBlock
        {
            Text = subtitle, TextTrimming = TextTrimming.CharacterEllipsis,
            Style = (Style)Application.Current.Resources["CaptionTextBlockStyle"],
            Foreground = (Microsoft.UI.Xaml.Media.Brush)Application.Current.Resources["TextFillColorSecondaryBrush"],
        });
        var grid = new Grid { ColumnSpacing = 8 };
        grid.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        grid.Children.Add(text);
        if (removable is not null)
        {
            var remove = new Button { Content = new SymbolIcon(Symbol.Delete), Style = (Style)Application.Current.Resources["QuietButton"],
                                      VerticalAlignment = VerticalAlignment.Center };
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(remove, $"Remove {title} from recent projects");
            ToolTipService.SetToolTip(remove, "Remove from this list (the project stays on disk)");
            remove.Click += (_, _) => { _recents.Remove(removable); BuildRecentList(); };
            Grid.SetColumn(remove, 1);
            grid.Children.Add(remove);
        }
        var row = new Button
        {
            Content = grid, HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
            Padding = new Thickness(16, 12, 12, 12), CornerRadius = (CornerRadius)Application.Current.Resources["CardRadius"],
            Background = (Microsoft.UI.Xaml.Media.Brush)Application.Current.Resources["CardBackgroundFillColorDefaultBrush"],
        };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(row, $"Open {title}");
        row.Click += async (_, _) => await open();
        return row;
    }

    private async void OnNewProject(object sender, RoutedEventArgs e)
    {
        var picker = new FileSavePicker { SuggestedStartLocation = PickerLocationId.DocumentsLibrary, SuggestedFileName = "Untitled" };
        picker.FileTypeChoices.Add("Lighthouse project", [Project.Extension]);
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var file = await picker.PickSaveFileAsync();
        if (file is null) return;
        try
        {
            // the picker has already made an empty file at the chosen place; the project replaces it
            if (File.Exists(file.Path) && new FileInfo(file.Path).Length == 0) File.Delete(file.Path);
            await OpenProjectAsync(Project.Create(file.Path));
        }
        catch (ProjectException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
    }

    private async void OnOpenProject(object sender, RoutedEventArgs e)
    {
        var picker = new FileOpenPicker { SuggestedStartLocation = PickerLocationId.DocumentsLibrary };
        picker.FileTypeFilter.Add(Project.Extension);
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var file = await picker.PickSingleFileAsync();
        if (file is not null) await OpenPathAsync(file.Path);
    }

    private async Task OpenPathAsync(string path)
    {
        try { await OpenProjectAsync(Project.Load(path)); }
        catch (ProjectException ex)
        {
            ShowToast(ex.Message, InfoBarSeverity.Error);
            if (!ProjectSync.HasLocalCopy(path) && !File.Exists(path)) { _recents.Remove(path); BuildRecentList(); }
        }
    }

    private async Task OpenProjectAsync(Project project)
    {
        if (_projectOpen) return;
        _projectOpen = true;
        _configDir = project.ConfigDir;
        _project = project;
        if (!await PrepareShareAsync(project)) { _projectOpen = false; _project = null; return; }
        _recents.Add(project);
        Title = project.Name;
        TitleBarText.Text = project.Name;
        Welcome.Visibility = Visibility.Collapsed;
        await StartAsync();
    }

    private Project? _project;

    /// <summary>A project on a network share is worked on from a copy on this disk: bring that copy up to date first.</summary>
    private async Task<bool> PrepareShareAsync(Project project)
    {
        if (project.Remote is null) return true;
        ShowToast("Opening the project from the network share…", InfoBarSeverity.Informational);
        try
        {
            var note = await Task.Run(() => ProjectSync.Prepare(project, text => DispatcherQueue.TryEnqueue(() => ShowToast(text, InfoBarSeverity.Informational))));
            if (note is not null)
                await new ContentDialog { Title = "Project changed on the share", XamlRoot = Content.XamlRoot, CloseButtonText = "OK",
                    Content = new TextBlock { Text = note, TextWrapping = TextWrapping.Wrap } }.ShowInTurnAsync();
            return true;
        }
        catch (ProjectException e) { ShowWelcome(e.Message); return false; }
    }

    /// <summary>After the engine is gone: the working copy goes back to the share.</summary>
    private async Task PushToShareAsync()
    {
        if (_project is not { Remote: not null } p) return;
        ShowToast("Saving the project to the network share…", InfoBarSeverity.Informational);
        var ok = await Task.Run(() => ProjectSync.Push(p));
        ShowToast(ok ? "Project saved to the network share." : "Not saved to the network share: it is away or was changed there. The copy on this computer is kept and sorted out when the project is opened again.",
                  ok ? InfoBarSeverity.Success : InfoBarSeverity.Warning);
    }

    private async void OnCloseProject(object sender, RoutedEventArgs e) => await CloseProjectAsync();

    /// <summary>Back to the welcome screen: the engine stops and the library is emptied from view.</summary>
    private async Task CloseProjectAsync()
    {
        if (!_projectOpen) return;
        if (_editor is not null) { await _editor.FlushAsync(); CloseEditor(); }
        foreach (var run in _exports) run.Cancelled = true;       // before their engine goes
        _watchTimer?.Stop();
        _watched = null;
        WatchItem.IsChecked = false;
        if (_engine is { } engine) { _engine = null; await engine.DisposeAsync(); }
        ForgetFolders();
        await PushToShareAsync();
        _photos.Clear();
        _seenThumbs.Clear(); _seenPictures.Clear();      // another project numbers its photos from 1 too
        _thumbTodo.Clear(); _thumbsDone.Clear();
        // all that names photos by id would act on the next project's photos
        _cullUndo.Clear();
        _syncGroup = [];
        AutoSyncItem.IsChecked = false;
        _lastOpened = _previousPhoto = null;
        Nav.MenuItems.Clear();
        _projectOpen = false;
        _roll = null; _tag = null;
        ShowWelcome();
    }
}
