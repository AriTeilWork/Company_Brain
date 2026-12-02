using Avalonia.Controls;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Views;

public partial class TicketHistoryPanel : UserControl
{
    public TicketHistoryPanel() => InitializeComponent();

    private void OnTicketClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (sender is Button { Tag: string ticketId } && DataContext is MainViewModel model)
            model.OpenTicketCommand.Execute(ticketId);
    }
}
