using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Views;

public partial class CustomersView : UserControl
{
    public CustomersView() => InitializeComponent();

    private void OnSearchKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || DataContext is not MainViewModel model)
            return;

        model.SearchCustomersCommand.Execute(null);
        e.Handled = true;
    }

    // The device links live inside an item template, where the data context is
    // the device row. The device ID travels in Tag, and the command is taken
    // from this view's own MainViewModel.
    private void OnDeviceLinkClick(object? sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string deviceId } && DataContext is MainViewModel model)
            model.OpenDeviceCommand.Execute(deviceId);
    }

    // Each Open PDF button carries its own agreement row in Tag, so the PDF
    // that opens always belongs to the row that was clicked.
    private void OnOpenAgreementPdfClick(object? sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: AgreementSummary agreement } && DataContext is MainViewModel model)
            model.OpenAgreementPdfCommand.Execute(agreement);
    }
}
