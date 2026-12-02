using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

public sealed record DevicePreview(
    string Id, string Model, string Status, string SerialNumber,
    string OperatingSystem, string Site, string? TicketId, string TicketSummary)
{
    public bool HasTicket => TicketId is not null;
}

public partial class MainViewModel : ViewModelBase
{
    public ApiClient? Api { get; }

    public IReadOnlyList<DevicePreview> Devices { get; } =
    [
        new("LT-1042", "Dell Latitude 5450", "In use", "DL5450-8821",
            "Windows 11 Pro", "Central Office", "TCK-2041", "Won’t start (Open)"),
        new("LT-1028", "Lenovo ThinkPad T14", "Spare", "LNT14-6314",
            "Windows 11 Pro", "Central Office", null, "No open tickets")
    ];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsDevices), nameof(IsCustomers), nameof(IsGuides), nameof(IsAsk))]
    public partial string Section { get; set; } = "Devices";

    [ObservableProperty]
    public partial DevicePreview SelectedDevice { get; set; }

    [ObservableProperty]
    public partial string DeviceQuery { get; set; } = "LT-1042";

    [ObservableProperty]
    public partial string GuideQuery { get; set; } = "loan";

    public ObservableCollection<GuideSummary> GuideResults { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(
        nameof(ShowGuideSearchEmpty),
        nameof(ShowGuideSearchPrompt),
        nameof(CanGoToPreviousGuidePage),
        nameof(CanGoToNextGuidePage))]
    public partial bool IsGuideSearchLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(
        nameof(ShowGuideSearchEmpty),
        nameof(ShowGuideSearchPrompt),
        nameof(HasGuideSearchError))]
    public partial string? GuideSearchError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowGuideSearchEmpty), nameof(ShowGuideSearchPrompt))]
    public partial bool HasSearchedGuides { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToPreviousGuidePage), nameof(CanGoToNextGuidePage), nameof(GuidePageLabel))]
    public partial int GuideTotal { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToPreviousGuidePage), nameof(CanGoToNextGuidePage), nameof(GuidePageLabel))]
    public partial int GuideOffset { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToNextGuidePage), nameof(GuidePageLabel))]
    public partial int GuidePageSize { get; set; } = 20;

    [ObservableProperty]
    public partial GuideSummary? SelectedGuide { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCurrentGuide), nameof(ShowGuideDetailEmpty))]
    public partial GuideDetail? CurrentGuide { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowGuideDetailEmpty))]
    public partial bool IsGuideDetailLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowGuideDetailEmpty), nameof(HasGuideDetailError))]
    public partial string? GuideDetailError { get; set; }

    [ObservableProperty]
    public partial string? GuideHeadingFragment { get; set; }

    [ObservableProperty]
    public partial string Question { get; set; } = "Does LT-1042 qualify for a loan laptop on Friday evening?";

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasNotice))]
    public partial string? Notice { get; set; }

    public bool IsDevices => Section == "Devices";
    public bool IsCustomers => Section == "Customers";
    public bool IsGuides => Section == "Guides";
    public bool IsAsk => Section == "Ask";
    public bool HasNotice => !string.IsNullOrEmpty(Notice);
    public bool HasGuideResults => GuideResults.Count > 0;
    public bool ShowGuideSearchEmpty =>
        HasSearchedGuides && !IsGuideSearchLoading && GuideSearchError is null && GuideResults.Count == 0;
    public bool ShowGuideSearchPrompt =>
        !HasSearchedGuides && !IsGuideSearchLoading && GuideSearchError is null && GuideResults.Count == 0;
    public bool HasGuideSearchError => GuideSearchError is not null;
    public bool CanGoToPreviousGuidePage => GuideOffset > 0 && !IsGuideSearchLoading;
    public bool CanGoToNextGuidePage => GuideOffset + GuidePageSize < GuideTotal && !IsGuideSearchLoading;
    public string GuidePageLabel => GuideTotal == 0
        ? "0 results"
        : $"{GuideOffset + 1}–{Math.Min(GuideOffset + GuidePageSize, GuideTotal)} of {GuideTotal}";
    public bool HasCurrentGuide => CurrentGuide is not null;
    public bool HasGuideDetailError => GuideDetailError is not null;
    public bool ShowGuideDetailEmpty =>
        !IsGuideDetailLoading && GuideDetailError is null && CurrentGuide is null;

    private string _submittedGuideQuery = string.Empty;
    private long _guideSearchRequest;
    private long _guideDetailRequest;
    private CancellationTokenSource? _guideDetailCancellation;

    public MainViewModel() => SelectedDevice = Devices[0];

    public MainViewModel(ApiClient api) : this() => Api = api;

    partial void OnSelectedGuideChanged(GuideSummary? value)
    {
        if (value is not null && CurrentGuide?.GuideId != value.GuideId)
            _ = LoadGuideAsync(value.GuideId);
    }

    [RelayCommand]
    private void Navigate(string? section)
    {
        if (section is not ("Devices" or "Customers" or "Guides" or "Ask")) return;
        Section = section;
        Notice = null;
    }

    [RelayCommand]
    private void Placeholder(string? action) => Notice = action switch
    {
        "PDF" => "Agreement PDF · document preview placeholder.",
        "Tickets" => "TCK-2041 · Won’t start · Open. Ticket details are a placeholder.",
        "Ask" => "This preview shows a sample answer and sample sources.",
        _ => "This is a visual preview. Search is a placeholder."
    };

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task LoadGuidePageAsync(string? pageQuery, CancellationToken cancellationToken)
    {
        var request = Interlocked.Increment(ref _guideSearchRequest);
        var query = pageQuery ?? GuideQuery.Trim();
        _submittedGuideQuery = query;
        HasSearchedGuides = true;
        IsGuideSearchLoading = true;
        GuideSearchError = null;
        CancelGuideDetailRequest();
        SelectedGuide = null;
        CurrentGuide = null;
        GuideHeadingFragment = null;
        IsGuideDetailLoading = false;
        GuideDetailError = null;
        GuideResults.Clear();
        GuideTotal = 0;
        OnPropertyChanged(nameof(HasGuideResults));

        if (Api is null)
        {
            GuideSearchError = "The guide API is not configured.";
            IsGuideSearchLoading = false;
            return;
        }

        var queryString = string.IsNullOrEmpty(query) ? string.Empty : $"q={Uri.EscapeDataString(query)}&";
        var path = $"guides?{queryString}limit={GuidePageSize}&offset={GuideOffset}";

        try
        {
            var response = await Api.GetAsync<GuideSearchResponse>(path, cancellationToken);
            if (request != Interlocked.Read(ref _guideSearchRequest) || cancellationToken.IsCancellationRequested)
                return;

            SelectedGuide = null;
            CurrentGuide = null;
            GuideHeadingFragment = null;
            GuideResults.Clear();
            foreach (var guide in response.Items)
                GuideResults.Add(guide);
            GuideTotal = response.Total;
            GuideOffset = response.Offset;
            GuidePageSize = response.Limit;
            OnPropertyChanged(nameof(HasGuideResults));

            if (GuideResults.Count > 0)
                SelectedGuide = GuideResults[0];
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
        }
        catch (ApiException exception)
        {
            if (request == Interlocked.Read(ref _guideSearchRequest))
                GuideSearchError = GetGuideErrorMessage(exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _guideSearchRequest))
            {
                IsGuideSearchLoading = false;
                OnPropertyChanged(nameof(CanGoToPreviousGuidePage));
                OnPropertyChanged(nameof(CanGoToNextGuidePage));
            }
        }
    }

    [RelayCommand]
    private void SearchGuides()
    {
        GuideOffset = 0;
        LoadGuidePageCommand.Execute(null);
    }

    [RelayCommand]
    private void PreviousGuidePage()
    {
        if (!CanGoToPreviousGuidePage)
            return;
        GuideOffset = Math.Max(0, GuideOffset - GuidePageSize);
        LoadGuidePageCommand.Execute(_submittedGuideQuery);
    }

    [RelayCommand]
    private void NextGuidePage()
    {
        if (!CanGoToNextGuidePage)
            return;
        GuideOffset += GuidePageSize;
        LoadGuidePageCommand.Execute(_submittedGuideQuery);
    }

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task OpenGuideLinkAsync(string? link)
    {
        if (link is null || !GuideLinkTarget.TryParseInternal(link, out var guideId, out var fragment))
            return;
        await LoadGuideAsync(guideId, fragment);
    }

    public async Task LoadGuideAsync(string guideId, string? fragment = null)
    {
        CancelGuideDetailRequest();
        var cancellation = new CancellationTokenSource();
        _guideDetailCancellation = cancellation;
        var request = Interlocked.Increment(ref _guideDetailRequest);
        IsGuideDetailLoading = true;
        GuideDetailError = null;
        CurrentGuide = null;
        GuideHeadingFragment = null;

        if (Api is null)
        {
            GuideDetailError = "The guide API is not configured.";
            IsGuideDetailLoading = false;
            _guideDetailCancellation = null;
            cancellation.Dispose();
            return;
        }

        try
        {
            var detail = await Api.GetAsync<GuideDetail>(
                $"guides/{Uri.EscapeDataString(guideId)}",
                cancellation.Token);
            if (request != Interlocked.Read(ref _guideDetailRequest) || cancellation.IsCancellationRequested)
                return;

            CurrentGuide = detail;
            SelectedGuide = FindGuide(detail.GuideId);
            GuideHeadingFragment = fragment;
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception)
        {
            if (request == Interlocked.Read(ref _guideDetailRequest))
                GuideDetailError = exception.Kind == ApiErrorKind.NotFound
                    ? "This guide is no longer available as a current published guide."
                    : GetGuideErrorMessage(exception);
        }
        catch (Exception exception)
        {
            if (request == Interlocked.Read(ref _guideDetailRequest))
                GuideDetailError = $"Unable to open the guide: {exception.Message}";
        }
        finally
        {
            cancellation.Dispose();
            if (request == Interlocked.Read(ref _guideDetailRequest))
            {
                _guideDetailCancellation = null;
                IsGuideDetailLoading = false;
            }
        }
    }

    public void ReportGuideLinkError(string message) => GuideDetailError = message;

    private void CancelGuideDetailRequest()
    {
        var cancellation = _guideDetailCancellation;
        _guideDetailCancellation = null;
        if (cancellation is null)
            return;

        Interlocked.Increment(ref _guideDetailRequest);
        cancellation.Cancel();
        cancellation.Dispose();
    }

    private GuideSummary? FindGuide(string guideId)
    {
        foreach (var guide in GuideResults)
        {
            if (guide.GuideId == guideId)
                return guide;
        }

        return null;
    }

    private static string GetGuideErrorMessage(ApiException exception) => exception.Kind switch
    {
        ApiErrorKind.Network => "Cannot reach the guide service. Check the API connection and try again.",
        ApiErrorKind.Timeout => "The guide request timed out. Try again.",
        ApiErrorKind.InvalidResponse => "The guide service returned an invalid response.",
        ApiErrorKind.Server => "The guide service encountered an error. Try again later.",
        _ => exception.Message,
    };

    [RelayCommand]
    private void DismissNotice() => Notice = null;
}
