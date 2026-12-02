using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

public sealed partial class TicketHistoryViewModel(ApiClient? api) : ViewModelBase
{
    public const int TicketHistoryLimit = 100;

    public ObservableCollection<TicketSummary> TicketResults { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowTicketHistoryEmpty))]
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

    internal void Clear()
    {
        Interlocked.Increment(ref _ticketHistoryRequest);
        MainViewModel.CancelRequest(ref _ticketHistoryCancellation);
        Interlocked.Increment(ref _ticketDetailRequest);
        MainViewModel.CancelRequest(ref _ticketDetailCancellation);

        TicketResults.Clear();
        TicketHistoryTitle = "Ticket history";
        TicketHistoryTotal = 0;
        TicketHistoryError = null;
        IsTicketHistoryLoading = false;
        CurrentTicket = null;
        TicketDetailError = null;
        IsTicketDetailLoading = false;
        OnPropertyChanged(nameof(ShowTicketHistoryEmpty));
    }

    internal async Task LoadAsync(string path, string title)
    {
        var request = Interlocked.Increment(ref _ticketHistoryRequest);
        MainViewModel.CancelRequest(ref _ticketHistoryCancellation);
        var cancellation = new CancellationTokenSource();
        _ticketHistoryCancellation = cancellation;

        TicketHistoryTitle = title;
        TicketResults.Clear();
        TicketHistoryTotal = 0;
        TicketHistoryError = null;
        IsTicketHistoryLoading = true;

        if (api is null)
        {
            TicketHistoryError = "The ticket API is not configured.";
            IsTicketHistoryLoading = false;
            _ticketHistoryCancellation = null;
            cancellation.Dispose();
            return;
        }

        try
        {
            var tickets = new List<TicketSummary>();
            var offset = 0;
            while (true)
            {
                var page = await api.GetAsync<ListResponse<TicketSummary>>(
                    $"{path}?limit={TicketHistoryLimit}&offset={offset}", cancellation.Token);
                if (request != Interlocked.Read(ref _ticketHistoryRequest) || cancellation.IsCancellationRequested)
                    return;

                tickets.AddRange(page.Items);
                offset += page.Items.Count;
                if (offset >= page.Total || page.Items.Count == 0)
                    break;
            }

            foreach (var ticket in tickets)
                TicketResults.Add(ticket);
            TicketHistoryTotal = tickets.Count;
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception)
        {
            if (request == Interlocked.Read(ref _ticketHistoryRequest))
            {
                TicketHistoryError = exception.Kind == ApiErrorKind.NotFound
                    ? "Ticket history is no longer available for this record."
                    : MainViewModel.GetRecordErrorMessage("ticket", exception);
            }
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

        var request = Interlocked.Increment(ref _ticketDetailRequest);
        MainViewModel.CancelRequest(ref _ticketDetailCancellation);
        var id = ticketId.Trim();
        CurrentTicket = null;
        TicketDetailError = null;
        IsTicketDetailLoading = true;

        if (api is null)
        {
            TicketDetailError = "The ticket API is not configured.";
            IsTicketDetailLoading = false;
            return;
        }

        var cancellation = new CancellationTokenSource();
        _ticketDetailCancellation = cancellation;
        try
        {
            var ticket = await api.GetAsync<TicketDetail>(
                $"tickets/{Uri.EscapeDataString(id)}",
                cancellation.Token);
            if (request != Interlocked.Read(ref _ticketDetailRequest) || cancellation.IsCancellationRequested)
                return;

            CurrentTicket = ticket;
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception)
        {
            if (request == Interlocked.Read(ref _ticketDetailRequest))
            {
                TicketDetailError = exception.Kind == ApiErrorKind.NotFound
                    ? $"Ticket {id} was not found."
                    : MainViewModel.GetRecordErrorMessage("ticket", exception);
            }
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
