using Avalonia.Controls;

namespace CompanyBrain.Client.Views;

public partial class TicketDetailPanel : UserControl
{
    public TicketDetailPanel() => InitializeComponent();

    internal void BringResultIntoView()
    {
        if (TicketDetailCard.IsEffectivelyVisible)
            TicketDetailCard.BringIntoView();
        else if (TicketDetailFailure.IsEffectivelyVisible)
            TicketDetailFailure.BringIntoView();
    }
}
