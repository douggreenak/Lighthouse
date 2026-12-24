using Microsoft.UI.Xaml;

namespace Lighthouse;

public partial class App : Application
{
    private Window? _window;

    public App()
    {
        InitializeComponent();
        UnhandledException += (_, e) =>
        {
            Lighthouse.Core.ErrorLog.Write("Unhandled error in the app", e.Exception);
            // one button that failed is no reason to close the window over somebody's work
            e.Handled = true;
            try { (_window as MainWindow)?.ShowToast("Something went wrong: " + e.Message, Microsoft.UI.Xaml.Controls.InfoBarSeverity.Error); }
            catch (Exception) { /* the window is not up yet or is going away */ }
        };
        AppDomain.CurrentDomain.UnhandledException += (_, e) => Lighthouse.Core.ErrorLog.Write("Unhandled error", e.ExceptionObject as Exception);
        TaskScheduler.UnobservedTaskException += (_, e) => Lighthouse.Core.ErrorLog.Write("Error in a background task", e.Exception);
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _window = new MainWindow();
        _window.Activate();
    }
}
