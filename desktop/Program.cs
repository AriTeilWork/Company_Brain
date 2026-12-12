using Avalonia;
using System;

namespace CompanyBrain.Client;

sealed class Program
{
    [STAThread]
    public static void Main(string[] args) => BuildAvaloniaApp()
        .StartWithClassicDesktopLifetime(args);

    public static AppBuilder BuildAvaloniaApp()
        => AppBuilder.Configure<App>()
            .UsePlatformDetect()
            .With(new X11PlatformOptions { WmClass = "io.github.ariteilwork.CompanyBrain" })
            .WithInterFont()
            .LogToTrace();
}
