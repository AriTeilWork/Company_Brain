using Avalonia.Controls;
using Avalonia.Threading;

namespace CompanyBrain.Client.Views;

public partial class AskView : UserControl
{
    public AskView()
    {
        InitializeComponent();
        CitedTicketPanel.PropertyChanged += (_, change) =>
        {
            if (change.Property == IsVisibleProperty && CitedTicketPanel.IsVisible)
            {
                Dispatcher.UIThread.Post(() =>
                {
                    if (CitedTicketPanel.IsEffectivelyVisible)
                        CitedTicketPanel.BringIntoView();
                }, DispatcherPriority.Loaded);
            }
        };
    }
}
