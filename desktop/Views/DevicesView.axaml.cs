using Avalonia.Controls;
using Avalonia.Input;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Views;

public partial class DevicesView : UserControl
{
    public DevicesView() => InitializeComponent();

    private void OnSearchKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || DataContext is not MainViewModel model)
            return;

        model.LookUpDeviceCommand.Execute(null);
        e.Handled = true;
    }
}
