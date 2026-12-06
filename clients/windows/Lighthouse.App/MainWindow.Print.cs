using System.Diagnostics;
using Lighthouse.Core;
using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

public sealed partial class MainWindow
{
    private async void OnPrint(object sender, Microsoft.UI.Xaml.RoutedEventArgs e) => await PrintSelectedAsync();

    /// <summary>Develop the selected photo and hand it to Windows' own print dialog (the shell's print action for a
    /// JPEG: choose the printer, paper and fit there).</summary>
    private async Task PrintSelectedAsync()
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count != 1) { ShowToast("Select the one photo to print.", InfoBarSeverity.Informational); return; }
        var path = Path.Combine(Path.GetTempPath(), PrintOptions.FileName(photos[0].ImgId));
        Busy.IsActive = true;
        try
        {
            var res = await _engine.CallAsync("export_images", PrintOptions.Arguments(photos[0].ImgId, path));
            if (res.IsError) { ShowToast("Could not prepare the print: " + res.Text, InfoBarSeverity.Error); return; }
            Process.Start(new ProcessStartInfo(path) { Verb = "print", UseShellExecute = true });
        }
        catch (Exception ex) when (ex is EngineException or System.ComponentModel.Win32Exception)
        {
            ShowToast("Could not print: " + ex.Message, InfoBarSeverity.Error);
        }
        finally { Busy.IsActive = false; }
    }
}
