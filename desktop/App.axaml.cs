using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Avalonia.Platform.Storage;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;
using CompanyBrain.Client.Views;

namespace CompanyBrain.Client;

public partial class App : Application
{
    public override void Initialize()
    {
        AvaloniaXamlLoader.Load(this);
    }

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            var httpClient = ApiSettings.FromEnvironment().CreateHttpClient();
            var api = new ApiClient(httpClient);
            var model = new MainViewModel(api);
            var window = new MainWindow { DataContext = model };
            model.OpenFile = file => window.Launcher.LaunchFileInfoAsync(file);
            desktop.Exit += (_, _) =>
            {
                model.CancelAskActivity();
                httpClient.Dispose();
                model.DocumentStore.DeleteAll();
            };
            desktop.MainWindow = window;
        }

        base.OnFrameworkInitializationCompleted();
    }
}
