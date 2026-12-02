using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Threading;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Views;

public partial class TicketHistoryPanel : UserControl
{
    public TicketHistoryPanel() => InitializeComponent();

    private async void OnTicketClick(object? sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string ticketId } || DataContext is not TicketHistoryViewModel model)
            return;

        var opening = model.OpenTicketCommand.ExecuteAsync(ticketId);
        await opening;
        Dispatcher.UIThread.Post(() =>
        {
            if (!IsEffectivelyVisible || DataContext != model || model.OpenTicketCommand.ExecutionTask != opening)
                return;

            if (model.CurrentTicket?.TicketId == ticketId && TicketDetailCard.IsEffectivelyVisible)
                TicketDetailCard.BringIntoView();
            else if (TicketDetailFailure.IsEffectivelyVisible)
                TicketDetailFailure.BringIntoView();
        }, DispatcherPriority.Loaded);
    }
}
