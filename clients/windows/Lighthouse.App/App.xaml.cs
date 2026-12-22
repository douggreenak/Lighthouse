using Microsoft.UI.Xaml;

namespace Lighthouse;

public partial class App : Application
{
    private Window? _window;

    public App()
    {
        InitializeComponent();
        UnhandledException += (_, e) => Lighthouse.Core.ErrorLog.Write("Unhandled error in the app", e.Exception);
        AppDomain.CurrentDomain.UnhandledException += (_, e) => Lighthouse.Core.ErrorLog.Write("Unhandled error", e.ExceptionObject as Exception);
        TaskScheduler.UnobservedTaskException += (_, e) => Lighthouse.Core.ErrorLog.Write("Error in a background task", e.Exception);
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _window = new MainWindow();
        _window.Activate();
    }
}
