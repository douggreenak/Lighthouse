using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

/// <summary>Check for updates and install them without leaving the app.</summary>
public sealed partial class MainWindow
{
    private bool _updating;

    private async void OnCheckUpdates(object sender, RoutedEventArgs e) => await CheckForUpdatesAsync(silent: false);

    private async Task CheckForUpdatesAsync(bool silent)
    {
        if (_updating) return;
        _updating = true;
        try
        {
            var rel = await Updater.CheckAsync(Updater.Current());
            if (rel is null)
            {
                if (!silent) ShowToast($"Lighthouse {Updater.Current()} is the newest version.", InfoBarSeverity.Success);
                return;
            }
            var notes = rel.Notes.Length > 1500 ? rel.Notes[..1500] + "…" : rel.Notes;
            var ask = new ContentDialog
            {
                Title = $"Lighthouse {rel.Version} is available",
                PrimaryButtonText = "Update and restart", CloseButtonText = "Later", XamlRoot = Content.XamlRoot,
                Content = new ScrollViewer
                {
                    MaxHeight = 320,
                    Content = new TextBlock
                    {
                        TextWrapping = TextWrapping.Wrap,
                        Text = $"You have {Updater.Current()}. The full package is {rel.Size / 1048576} MB; Lighthouse downloads only the files that changed when it can, and checks what it gets before installing. Your photos and library are not touched.\n\n{notes}",
                    },
                },
            };
            if (await ask.ShowAsync() != ContentDialogResult.Primary) return;

            var bar = new ProgressBar { Minimum = 0, Maximum = 1, Width = 360 };
            var progress = new ContentDialog { Title = "Downloading the update…", Content = bar, XamlRoot = Content.XamlRoot };
            var cts = new CancellationTokenSource();
            progress.CloseButtonText = "Cancel";
            progress.CloseButtonClick += (_, _) => cts.Cancel();
            var work = Path.Combine(Path.GetTempPath(), "lighthouse-update");
            string zip;
            var shown = progress.ShowAsync();
            try
            {
                var install = AppContext.BaseDirectory.TrimEnd('\\', '/');
                var prog = new Progress<double>(p => bar.Value = p);
                // only the files that changed, when the package allows it; the whole package otherwise
                var delta = await Updater.DownloadDeltaAsync(rel, install, work, prog, cts.Token);
                if (delta is not null)
                {
                    if (_engine is not null) await _engine.DisposeAsync();
                    Updater.StageFolder(delta, install, "Lighthouse.exe", Environment.ProcessId, work);
                }
                else
                {
                    bar.Value = 0;
                    zip = await Updater.DownloadAsync(rel, work, prog, cts.Token);
                    if (_engine is not null) await _engine.DisposeAsync();
                    Updater.Stage(zip, install, "Lighthouse.exe", Environment.ProcessId, work);
                }
            }
            catch (OperationCanceledException) { return; }
            finally { progress.Hide(); }
            Application.Current.Exit();
        }
        catch (Exception ex) when (ex is HttpRequestException or IOException or InvalidDataException or System.Text.Json.JsonException or InvalidOperationException)
        {
            if (!silent) await ShowErrorAsync("Could not update: " + ex.Message);
        }
        finally { _updating = false; }
    }
}
