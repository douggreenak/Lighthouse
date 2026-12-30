using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

/// <summary>AI Denoise: the window that asks, and the bar that shows how far it is while the photos stay usable. The engine
/// makes a new, clean raw stacked with the old one; the photo itself is not changed.</summary>
public sealed partial class MainWindow
{
    private DenoiseRun? _denoising;
    private bool _denoiseDownload;

    private async void OnDenoiseMenu(object sender, RoutedEventArgs e) =>
        await (_editor is not null ? AskDenoiseAsync([_editor.Photo]) : WithSelection(AskDenoiseAsync));

    public async Task AskDenoiseAsync(IReadOnlyList<PhotoItem> photos)
    {
        if (_engine is null) return;
        if (_denoising is not null) { ShowToast("Photos are already being denoised.", InfoBarSeverity.Informational); return; }
        var raws = photos.Where(p => DenoiseRun.IsRaw(p.Path)).ToList();
        if (raws.Count == 0) { ShowToast("AI Denoise works on raw photos.", InfoBarSeverity.Informational); return; }
        bool have;
        try
        {
            var r = await _engine.CallAsync("list_ai_models");
            if (r.IsError || r.Json is not JsonArray models) { ShowToast("AI Denoise is not available: " + r.Text, InfoBarSeverity.Warning); return; }
            have = models.Any(m => m?["id"]?.GetValue<string>() == DenoiseRun.Model && m["status"]?.GetValue<string>() == "downloaded");
        }
        catch (EngineException e) { ShowToast("AI Denoise is not available: " + e.Message, InfoBarSeverity.Warning); return; }

        var body = new StackPanel { Spacing = 12, Width = 420 };
        void Say(string text) => body.Children.Add(new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Opacity = 0.75 });
        Say($"Makes a clean copy of {(raws.Count == 1 ? "this photo" : $"each of the {raws.Count} photos")}, with the same edits, and stacks it with the original. "
            + "This takes from half a minute to a few minutes for each photo; you can go on working.");
        var skipped = photos.Count - raws.Count;
        if (skipped > 0) Say($"{skipped} of the photos you picked {(skipped == 1 ? "is" : "are")} not raw and will be left out.");
        if (!have) Say("The first time, a 55 MB model is downloaded from GitHub. It runs on this computer: your photos are not sent anywhere.");
        var amount = new Slider { Minimum = 10, Maximum = 100, StepFrequency = 5, Value = int.TryParse(Prefs.GetString("denoise.amount", "100"), out var was) ? was : 100 };
        amount.Header = $"Amount: {(int)amount.Value}%";
        amount.ValueChanged += (_, e) => amount.Header = $"Amount: {(int)e.NewValue}%";
        body.Children.Add(amount);
        var dialog = new ContentDialog
        {
            Title = "AI Denoise", Content = body, XamlRoot = Content.XamlRoot, DefaultButton = ContentDialogButton.Primary,
            PrimaryButtonText = have ? "Denoise" : "Download and denoise", CloseButtonText = "Cancel",
        };
        if (await dialog.ShowInTurnAsync() != ContentDialogResult.Primary || _denoising is not null) return;
        Prefs.Set("denoise.amount", ((int)amount.Value).ToString());
        await DenoiseAsync(raws.Select(p => p.ImgId).ToList(), amount.Value, have);
    }

    private async void OnEnlargeMenu(object sender, RoutedEventArgs e) =>
        await (_editor is not null ? AskEnlargeAsync([_editor.Photo]) : WithSelection(AskEnlargeAsync));

    /// <summary>Super Resolution: a copy twice as wide and twice as high.</summary>
    public async Task AskEnlargeAsync(IReadOnlyList<PhotoItem> photos)
    {
        if (_engine is null || photos.Count == 0) return;
        if (_denoising is not null) { ShowToast("Photos are already being worked on.", InfoBarSeverity.Informational); return; }
        bool have;
        try
        {
            var r = await _engine.CallAsync("list_ai_models");
            if (r.IsError || r.Json is not JsonArray models) { ShowToast("Super Resolution is not available: " + r.Text, InfoBarSeverity.Warning); return; }
            have = models.Any(m => m?["id"]?.GetValue<string>() == DenoiseRun.EnlargeModel && m["status"]?.GetValue<string>() == "downloaded");
        }
        catch (EngineException e) { ShowToast("Super Resolution is not available: " + e.Message, InfoBarSeverity.Warning); return; }

        var body = new StackPanel { Spacing = 12, Width = 420 };
        void Say(string text) => body.Children.Add(new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Opacity = 0.75 });
        Say($"Makes a copy of {(photos.Count == 1 ? "this photo" : $"each of the {photos.Count} photos")} twice as wide and twice as high, edits included, and stacks it with the original. "
            + "This can take several minutes for each photo; you can go on working.");
        if (!have) Say("The first time, a 55 MB model is downloaded from GitHub. It runs on this computer: your photos are not sent anywhere.");
        var dialog = new ContentDialog
        {
            Title = "Super Resolution", Content = body, XamlRoot = Content.XamlRoot, DefaultButton = ContentDialogButton.Primary,
            PrimaryButtonText = have ? "Enlarge" : "Download and enlarge", CloseButtonText = "Cancel",
        };
        if (await dialog.ShowInTurnAsync() != ContentDialogResult.Primary || _denoising is not null) return;
        await DenoiseAsync(photos.Select(p => p.ImgId).ToList(), null, have);
    }

    /// <summary>A null amount enlarges instead of denoising.</summary>
    private async Task DenoiseAsync(IReadOnlyList<int> ids, double? amount, bool have)
    {
        if (_engine is not { } engine) return;
        var enlarge = amount is null;
        var (tool, model) = enlarge ? ("enlarge_photo", DenoiseRun.EnlargeModel) : ("denoise_photo", DenoiseRun.Model);
        var run = _denoising = new DenoiseRun(ids.Count, enlarge);
        DenoiseBar.Visibility = Visibility.Visible;
        ShowDenoise();

        async Task<JsonNode> Ask(JsonObject args)
        {
            var r = await engine.CallAsync(tool, args);
            return !r.IsError && r.Json is { } now ? now : throw new EngineException(r.Text);
        }

        try
        {
            if (!have)
            {
                _denoiseDownload = true;
                DenoiseStop.IsEnabled = false;
                DenoiseDownloading(0);
                var d = await engine.CallAsync("download_ai_model", new JsonObject { ["model"] = model });
                _denoiseDownload = false;
                if (d.IsError) { ShowToast("Could not download the model: " + d.Text, InfoBarSeverity.Error); return; }
                ShowDenoise();
            }
            foreach (var id in ids)
            {
                if (run.Over) break;
                try
                {
                    var args = new JsonObject { ["imgid"] = id };
                    if (amount is { } how) args["amount"] = how;
                    var now = await Ask(args);
                    while (now["state"]?.GetValue<string>() == "running")
                    {
                        await Task.Delay(500);
                        now = await Ask(new JsonObject { ["action"] = run.Cancelled ? "stop" : "status" });
                        run.Fraction = now["progress"]?.GetValue<double>() ?? 1;
                        ShowDenoise();
                    }
                    if (now["state"]?.GetValue<string>() == "done")
                    {
                        run.Finished(now["imgid"]!.GetValue<int>());
                        await RefreshAsync();
                        await LoadPhotosAsync();
                    }
                }
                catch (EngineException e)
                {
                    run.WentWrong(e.Message);
                    if (!ReferenceEquals(_engine, engine)) return;      // the project was closed, or its engine is gone
                }
            }
        }
        catch (EngineException e) { ShowToast("Could not download the model: " + e.Message, InfoBarSeverity.Error); return; }
        finally
        {
            _denoising = null;
            _denoiseDownload = false;
            DenoiseBar.Visibility = Visibility.Collapsed;
        }
        ShowToast(run.Summary(), run.Failed == 0 ? InfoBarSeverity.Success : run.Made.Count == 0 ? InfoBarSeverity.Error : InfoBarSeverity.Warning);
        if (run.Made.Count == 0) return;
        var open = new Button { Content = "Open" };
        open.Click += (_, _) =>
        {
            Toast.IsOpen = false;
            if (_photos.FirstOrDefault(p => p.ImgId == run.Made[^1]) is not { } made) return;
            if (_editor is not null) CloseEditor();
            OpenEditor(made);
        };
        Toast.ActionButton = open;
        KeepToastLonger();
    }

    private void DenoiseDownloading(double fraction)
    {
        if (!_denoiseDownload) return;
        (DenoiseText.Text, DenoiseProgress.Value) = ($"Downloading the model, {(int)(fraction * 100)}%", fraction);
    }

    private void ShowDenoise()
    {
        if (_denoising is not { Cancelled: false } run) return;
        (DenoiseText.Text, DenoiseProgress.Value) = run.Progress();
        DenoiseStop.IsEnabled = true;
    }

    private void OnStopDenoise(object sender, RoutedEventArgs e)
    {
        if (_denoising is null) return;
        _denoising.Cancelled = true;
        DenoiseText.Text = "Stopping…";
        DenoiseStop.IsEnabled = false;
    }
}
