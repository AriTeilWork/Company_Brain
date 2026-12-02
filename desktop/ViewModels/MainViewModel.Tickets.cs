using System;
using System.Collections.ObjectModel;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

public partial class MainViewModel
{
    public const int TicketHistoryLimit = 100;

    public ObservableCollection<TicketSummary> TicketResults { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasTicketResults), nameof(ShowTicketHistoryEmpty))]
    public partial bool IsTicketHistoryLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasTicketHistoryError), nameof(ShowTicketHistoryEmpty))]
    public partial string? TicketHistoryError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TicketHistoryCountLabel))]
    public partial int TicketHistoryTotal { get; set; }

    [ObservableProperty]
    public partial string TicketHistoryTitle { get; set; } = "Ticket history";

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCurrentTicket), nameof(ShowTicketDetailPrompt))]
    public partial TicketDetail? CurrentTicket { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowTicketDetailPrompt))]
    public partial bool IsTicketDetailLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasTicketDetailError), nameof(ShowTicketDetailPrompt))]
    public partial string? TicketDetailError { get; set; }

    public bool HasTicketResults => TicketResults.Count > 0;
    public bool HasTicketHistoryError => TicketHistoryError is not null;
    public bool ShowTicketHistoryEmpty =>
        !IsTicketHistoryLoading && TicketHistoryError is null && TicketResults.Count == 0;
    public string TicketHistoryCountLabel => TicketHistoryTotal == 1
        ? "1 ticket"
        : $"{TicketHistoryTotal} tickets";

    public bool HasCurrentTicket => CurrentTicket is not null;
    public bool HasTicketDetailError => TicketDetailError is not null;
    public bool ShowTicketDetailPrompt =>
        !IsTicketDetailLoading && TicketDetailError is null && CurrentTicket is null;

    private long _ticketHistoryRequest;
    private CancellationTokenSource? _ticketHistoryCancellation;
    private long _ticketDetailRequest;
    private CancellationTokenSource? _ticketDetailCancellation;

    private void ClearTicketState()
    {
        CancelRequest(ref _ticketHistoryCancellation);
        Interlocked.Increment(ref _ticketHistoryRequest);
        CancelRequest(ref _ticketDetailCancellation);
        Interlocked.Increment(ref _ticketDetailRequest);

        TicketResults.Clear();
        TicketHistoryTotal = 0;
        TicketHistoryError = null;
        IsTicketHistoryLoading = false;
        CurrentTicket = null;
        TicketDetailError = null;
        IsTicketDetailLoading = false;
        OnPropertyChanged(nameof(HasTicketResults));
        OnPropertyChanged(nameof(TicketHistoryCountLabel));
        OnPropertyChanged(nameof(ShowTicketHistoryEmpty));
        OnPropertyChanged(nameof(ShowTicketDetailPrompt));
    }

    private async Task LoadTicketHistoryAsync(string path, string title)
    {
        CancelRequest(ref _ticketHistoryCancellation);
        var request = Interlocked.Increment(ref _ticketHistoryRequest);
        var cancellation = new CancellationTokenSource();
        _ticketHistoryCancellation = cancellation;

        TicketHistoryTitle = title;
        TicketResults.Clear();
        TicketHistoryTotal = 0;
        TicketHistoryError = null;
        IsTicketHistoryLoading = true;
        OnPropertyChanged(nameof(HasTicketResults));
        OnPropertyChanged(nameof(TicketHistoryCountLabel));

        if (Api is null)
        {
            TicketHistoryError = "The ticket API is not configured.";
            IsTicketHistoryLoading = false;
            _ticketHistoryCancellation = null;
            cancellation.Dispose();
            return;
        }

        try
        {
            var response = await Api.GetAsync<TicketListResponse>(
                $"{path}?limit={TicketHistoryLimit}&offset=0",
                cancellation.Token);
            if (request != Interlocked.Read(ref _ticketHistoryRequest) || cancellation.IsCancellationRequested)
                return;

            foreach (var ticket in response.Items)
                TicketResults.Add(ticket);
            TicketHistoryTotal = response.Total;
            OnPropertyChanged(nameof(HasTicketResults));
            OnPropertyChanged(nameof(TicketHistoryCountLabel));
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception) when (request == Interlocked.Read(ref _ticketHistoryRequest))
        {
            TicketHistoryError = exception.Kind == ApiErrorKind.NotFound
                ? "Ticket history is no longer available for this record."
                : GetRecordErrorMessage("ticket", exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _ticketHistoryRequest))
            {
                _ticketHistoryCancellation = null;
                IsTicketHistoryLoading = false;
            }

            cancellation.Dispose();
        }
    }

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task OpenTicket(string? ticketId)
    {
        if (string.IsNullOrWhiteSpace(ticketId))
            return;

        CancelRequest(ref _ticketDetailCancellation);
        var request = Interlocked.Increment(ref _ticketDetailRequest);
        var id = ticketId.Trim();
        CurrentTicket = null;
        TicketDetailError = null;
        IsTicketDetailLoading = true;

        if (Api is null)
        {
            TicketDetailError = "The ticket API is not configured.";
            IsTicketDetailLoading = false;
            return;
        }

        var cancellation = new CancellationTokenSource();
        _ticketDetailCancellation = cancellation;
        try
        {
            var ticket = await Api.GetAsync<TicketDetail>(
                $"tickets/{Uri.EscapeDataString(id)}",
                cancellation.Token);
            if (request != Interlocked.Read(ref _ticketDetailRequest) || cancellation.IsCancellationRequested)
                return;

            CurrentTicket = ticket;
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception) when (request == Interlocked.Read(ref _ticketDetailRequest))
        {
            TicketDetailError = exception.Kind == ApiErrorKind.NotFound
                ? $"Ticket {id} was not found."
                : GetRecordErrorMessage("ticket", exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _ticketDetailRequest))
            {
                _ticketDetailCancellation = null;
                IsTicketDetailLoading = false;
            }

            cancellation.Dispose();
        }
    }
}
