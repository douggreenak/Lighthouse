using System.Collections.ObjectModel;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Composition.SystemBackdrops;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace Lighthouse;

public sealed partial class MainWindow : Window
{
    private readonly ObservableCollection<PhotoItem> _photos = [];
    private EngineClient? _engine;
    private string? _importDir;
    private string _configDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse");

    public MainWindow()
    {
        InitializeComponent();
        Title = "Lighthouse";
        SystemBackdrop = new MicaBackdrop();          // Windows 11; plain on 10
        ExtendsContentIntoTitleBar = true;
        SetTitleBar(AppTitleBar);
        PhotoGrid.ItemsSource = _photos;
        ParseArguments(Environment.GetCommandLineArgs().Skip(1).ToArray());
        Closed += async (_, _) => { if (_engine is not null) await _engine.DisposeAsync(); };
        // an error dialog needs a loaded window, so start once the content is up
        ((FrameworkElement)Content).Loaded += (_, _) => _ = StartAsync();
    }

    private void ParseArguments(string[] args)
    {
        for (var i = 0; i + 1 < args.Length; i++)
        {
            if (args[i] == "--configdir") _configDir = args[i + 1];
            else if (args[i] == "--import-dir") _importDir = args[i + 1];
        }
    }

    private async Task StartAsync()
    {
        Busy.IsActive = true;
        try
        {
            _engine = await EngineClient.StartAsync(_configDir);
            await RefreshAsync();
            if (_importDir is not null) await ImportAsync(_importDir);
        }
        catch (EngineException e)
        {
            await ShowErrorAsync(e.Message);
        }
        finally
        {
            Busy.IsActive = false;
        }
    }

    /// <summary>Reload the film rolls and select "All photos".</summary>
    private async Task RefreshAsync()
    {
        var rolls = (await _engine!.CallAsync("list_film_rolls")).Json as JsonArray ?? new JsonArray();
        Nav.MenuItems.Clear();
        var total = rolls.Sum(r => r?["images"]?.GetValue<int>() ?? 0);
        Nav.MenuItems.Add(RollItem("All photos", null, total));
        foreach (var r in rolls)
            Nav.MenuItems.Add(RollItem(r!["name"]!.GetValue<string>(), r["film_roll"]!.GetValue<int>(),
                                       r["images"]?.GetValue<int>() ?? 0));
        Nav.SelectedItem = Nav.MenuItems[0];
    }

    private static NavigationViewItem RollItem(string name, int? roll, int count) => new()
    {
        Content = name,
        Tag = roll,
        Icon = new SymbolIcon(roll is null ? Symbol.Pictures : Symbol.Folder),
        InfoBadge = new InfoBadge { Value = count },
    };

    private async void OnRollSelected(NavigationView sender, NavigationViewSelectionChangedEventArgs args)
    {
        if (_engine is null || args.SelectedItem is not NavigationViewItem item) return;
        var query = new JsonObject();
        if (item.Tag is int roll) query["film_roll"] = roll;
        try
        {
            var images = (await _engine.CallAsync("list_images", query)).Json as JsonArray ?? new JsonArray();
            _photos.Clear();
            foreach (var im in images) _photos.Add(new PhotoItem(im!));
            CountText.Text = $"{_photos.Count} photo{(_photos.Count == 1 ? "" : "s")}";
            EmptyState.Visibility = _photos.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            PhotoGrid.Visibility = _photos.Count == 0 ? Visibility.Collapsed : Visibility.Visible;
        }
        catch (EngineException e)
        {
            await ShowErrorAsync(e.Message);
        }
    }

    /// <summary>Thumbnails load as items scroll into view, not all at once.</summary>
    private void OnContainerChanging(ListViewBase sender, ContainerContentChangingEventArgs args)
    {
        if (args.InRecycleQueue || _engine is null || args.Item is not PhotoItem photo) return;
        _ = photo.LoadThumbnailAsync(_engine);
    }

    private async void OnImport(object sender, RoutedEventArgs e)
    {
        var picker = new FolderPicker { SuggestedStartLocation = PickerLocationId.PicturesLibrary };
        picker.FileTypeFilter.Add("*");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var folder = await picker.PickSingleFolderAsync();
        if (folder is not null) await ImportAsync(folder.Path);
    }

    private async Task ImportAsync(string folder)
    {
        if (_engine is null) return;
        Busy.IsActive = true;
        try
        {
            var r = await _engine.CallAsync("import_images",
                new JsonObject { ["folder"] = folder, ["recursive"] = true });
            if (r.IsError) await ShowErrorAsync(r.Text);
            await RefreshAsync();
        }
        catch (EngineException e)
        {
            await ShowErrorAsync(e.Message);
        }
        finally
        {
            Busy.IsActive = false;
        }
    }

    private async Task ShowErrorAsync(string message)
    {
        var dialog = new ContentDialog
        {
            Title = "Lighthouse",
            Content = message,
            CloseButtonText = "OK",
            XamlRoot = Content.XamlRoot,
        };
        await dialog.ShowAsync();
    }
}
