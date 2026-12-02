using System;
using System.Collections.ObjectModel;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

// Customer and device records (#48). Follows the same pattern as the guide
// screen: every load gets a request number, and a response is only applied
// if it still belongs to the newest request.
public partial class MainViewModel
{
    // The API allows at most 100 devices per page. A customer's laptops fit
    // on one page in the sample data; if there are more, the label says so.
    public const int CustomerDeviceLimit = 100;

    // ---------- Devices: exact device-ID lookup ----------

    [ObservableProperty]
    public partial string DeviceQuery { get; set; } = "LT-1042";

    public ObservableCollection<DeviceDetail> DeviceResults { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCurrentDevice), nameof(ShowDevicePrompt))]
    public partial DeviceDetail? CurrentDevice { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowDevicePrompt))]
    public partial bool IsDeviceLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasDeviceError), nameof(ShowDevicePrompt))]
    public partial string? DeviceError { get; set; }

    public bool HasCurrentDevice => CurrentDevice is not null;
    public bool HasDeviceError => DeviceError is not null;
    public bool ShowDevicePrompt => CurrentDevice is null && !IsDeviceLoading && DeviceError is null;

    private long _deviceRequest;
    private CancellationTokenSource? _deviceCancellation;

    [RelayCommand(AllowConcurrentExecutions = true)]
    private Task LookUpDevice() => LoadDeviceAsync(DeviceQuery);

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task OpenDevice(string? deviceId)
    {
        if (string.IsNullOrWhiteSpace(deviceId))
            return;

        Section = "Devices";
        Notice = null;
        DeviceQuery = deviceId;
        await LoadDeviceAsync(deviceId);
    }

    public async Task LoadDeviceAsync(string? deviceId)
    {
        CancelRequest(ref _deviceCancellation);
        DeviceTickets.Clear();
        var request = Interlocked.Increment(ref _deviceRequest);
        var id = deviceId?.Trim() ?? string.Empty;

        // Old details are cleared first, so a failed lookup never leaves the
        // previous device on screen as if it were the result.
        DeviceResults.Clear();
        CurrentDevice = null;
        DeviceError = null;
        IsDeviceLoading = false;

        if (id.Length == 0)
        {
            DeviceError = "Enter a device ID, for example LT-1042.";
            return;
        }

        if (IsDotSegment(id))
        {
            DeviceError = DeviceNotFoundMessage(id);
            return;
        }

        if (Api is null)
        {
            DeviceError = "The device API is not configured.";
            return;
        }

        var cancellation = new CancellationTokenSource();
        _deviceCancellation = cancellation;
        IsDeviceLoading = true;

        try
        {
            var device = await Api.GetAsync<DeviceDetail>(
                $"devices/{Uri.EscapeDataString(id)}", cancellation.Token);
            if (request != Interlocked.Read(ref _deviceRequest) || cancellation.IsCancellationRequested)
                return;

            DeviceResults.Add(device);
            CurrentDevice = device;
            _ = DeviceTickets.LoadAsync(
                $"devices/{Uri.EscapeDataString(id)}/tickets",
                $"Tickets for {device.DeviceId}");
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception) when (request == Interlocked.Read(ref _deviceRequest))
        {
            DeviceError = exception.Kind == ApiErrorKind.NotFound
                ? DeviceNotFoundMessage(id)
                : GetRecordErrorMessage("device", exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _deviceRequest))
            {
                _deviceCancellation = null;
                IsDeviceLoading = false;
            }

            cancellation.Dispose();
        }
    }

    // ---------- Customers: search, selection, detail and laptops ----------

    [ObservableProperty]
    public partial string CustomerQuery { get; set; } = string.Empty;

    public ObservableCollection<CustomerDetail> CustomerResults { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(
        nameof(ShowCustomerSearchEmpty),
        nameof(ShowCustomerSearchPrompt),
        nameof(CanGoToPreviousCustomerPage),
        nameof(CanGoToNextCustomerPage))]
    public partial bool IsCustomerSearchLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(
        nameof(ShowCustomerSearchEmpty),
        nameof(ShowCustomerSearchPrompt),
        nameof(HasCustomerSearchError))]
    public partial string? CustomerSearchError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerSearchEmpty), nameof(ShowCustomerSearchPrompt))]
    public partial bool HasSearchedCustomers { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToPreviousCustomerPage), nameof(CanGoToNextCustomerPage), nameof(CustomerPageLabel))]
    public partial int CustomerTotal { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToPreviousCustomerPage), nameof(CanGoToNextCustomerPage), nameof(CustomerPageLabel))]
    public partial int CustomerOffset { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanGoToNextCustomerPage), nameof(CustomerPageLabel))]
    public partial int CustomerPageSize { get; set; } = 20;

    [ObservableProperty]
    public partial CustomerDetail? SelectedCustomer { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCurrentCustomer), nameof(ShowCustomerDetailEmpty), nameof(ShowCustomerDevicesEmpty))]
    public partial CustomerDetail? CurrentCustomer { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerDetailEmpty))]
    public partial bool IsCustomerDetailLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerDetailEmpty), nameof(HasCustomerDetailError))]
    public partial string? CustomerDetailError { get; set; }

    public ObservableCollection<CustomerDevice> CustomerDevices { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerDevicesEmpty))]
    public partial bool IsCustomerDevicesLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerDevicesEmpty), nameof(HasCustomerDevicesError))]
    public partial string? CustomerDevicesError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CustomerDevicesLabel))]
    public partial int CustomerDeviceTotal { get; set; }

    public bool HasCustomerResults => CustomerResults.Count > 0;
    public bool ShowCustomerSearchEmpty =>
        HasSearchedCustomers && !IsCustomerSearchLoading && CustomerSearchError is null && CustomerResults.Count == 0;
    public bool ShowCustomerSearchPrompt =>
        !HasSearchedCustomers && !IsCustomerSearchLoading && CustomerSearchError is null && CustomerResults.Count == 0;
    public bool HasCustomerSearchError => CustomerSearchError is not null;
    public bool CanGoToPreviousCustomerPage => CustomerOffset > 0 && !IsCustomerSearchLoading;
    public bool CanGoToNextCustomerPage => CustomerOffset + CustomerPageSize < CustomerTotal && !IsCustomerSearchLoading;
    public string CustomerPageLabel => CustomerTotal == 0
        ? "0 results"
        : $"{CustomerOffset + 1}–{Math.Min(CustomerOffset + CustomerPageSize, CustomerTotal)} of {CustomerTotal}";

    public bool HasCurrentCustomer => CurrentCustomer is not null;
    public bool HasCustomerDetailError => CustomerDetailError is not null;
    public bool ShowCustomerDetailEmpty =>
        !IsCustomerDetailLoading && CustomerDetailError is null && CurrentCustomer is null;
    public bool HasCustomerDevicesError => CustomerDevicesError is not null;
    public bool ShowCustomerDevicesEmpty =>
        CurrentCustomer is not null && !IsCustomerDevicesLoading && CustomerDevicesError is null
        && CustomerDevices.Count == 0;
    public string CustomerDevicesLabel => CustomerDevices.Count < CustomerDeviceTotal
        ? $"Showing {CustomerDevices.Count} of {CustomerDeviceTotal} devices"
        : CustomerDeviceTotal == 1 ? "1 device" : $"{CustomerDeviceTotal} devices";

    private string _submittedCustomerQuery = string.Empty;
    private long _customerSearchRequest;
    private long _customerRequest;
    private CancellationTokenSource? _customerCancellation;

    partial void OnSelectedCustomerChanged(CustomerDetail? value)
    {
        if (value is not null && CurrentCustomer?.CustomerId != value.CustomerId)
            _ = LoadCustomerAsync(value.CustomerId);
    }

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task LoadCustomerPageAsync(string? pageQuery, CancellationToken cancellationToken)
    {
        var request = Interlocked.Increment(ref _customerSearchRequest);
        var query = pageQuery ?? CustomerQuery.Trim();
        _submittedCustomerQuery = query;
        HasSearchedCustomers = true;
        IsCustomerSearchLoading = true;
        CustomerSearchError = null;
        SelectedCustomer = null;
        ClearCustomerRecord();
        CustomerResults.Clear();
        CustomerTotal = 0;
        OnPropertyChanged(nameof(HasCustomerResults));

        if (Api is null)
        {
            CustomerSearchError = "The customer API is not configured.";
            IsCustomerSearchLoading = false;
            return;
        }

        var queryString = string.IsNullOrEmpty(query) ? string.Empty : $"q={Uri.EscapeDataString(query)}&";
        var path = $"customers?{queryString}limit={CustomerPageSize}&offset={CustomerOffset}";

        try
        {
            var response = await Api.GetAsync<ListResponse<CustomerDetail>>(path, cancellationToken);
            if (request != Interlocked.Read(ref _customerSearchRequest) || cancellationToken.IsCancellationRequested)
                return;

            CustomerResults.Clear();
            foreach (var customer in response.Items)
                CustomerResults.Add(customer);
            CustomerTotal = response.Total;
            CustomerOffset = response.Offset;
            CustomerPageSize = response.Limit;
            OnPropertyChanged(nameof(HasCustomerResults));

            if (CustomerResults.Count > 0)
                SelectedCustomer = CustomerResults[0];
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
        }
        catch (ApiException exception) when (request == Interlocked.Read(ref _customerSearchRequest))
        {
            CustomerSearchError = GetRecordErrorMessage("customer", exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _customerSearchRequest))
            {
                IsCustomerSearchLoading = false;
                OnPropertyChanged(nameof(CanGoToPreviousCustomerPage));
                OnPropertyChanged(nameof(CanGoToNextCustomerPage));
            }
        }
    }

    [RelayCommand]
    private void SearchCustomers()
    {
        CustomerOffset = 0;
        LoadCustomerPageCommand.Execute(null);
    }

    [RelayCommand]
    private void PreviousCustomerPage()
    {
        if (!CanGoToPreviousCustomerPage)
            return;
        CustomerOffset = Math.Max(0, CustomerOffset - CustomerPageSize);
        LoadCustomerPageCommand.Execute(_submittedCustomerQuery);
    }

    [RelayCommand]
    private void NextCustomerPage()
    {
        if (!CanGoToNextCustomerPage)
            return;
        CustomerOffset += CustomerPageSize;
        LoadCustomerPageCommand.Execute(_submittedCustomerQuery);
    }

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task OpenCustomer(string? customerId)
    {
        if (string.IsNullOrWhiteSpace(customerId))
            return;

        Section = "Customers";
        Notice = null;
        await LoadCustomerAsync(customerId);
    }

    public async Task LoadCustomerAsync(string? customerId)
    {
        ClearCustomerRecord();
        var request = Interlocked.Increment(ref _customerRequest);
        var id = customerId?.Trim() ?? string.Empty;

        // The highlighted search result must always match the record being
        // loaded. Opening another customer (for example from a device link)
        // clears a selection that belongs to the previous customer. Setting
        // null never starts a new load.
        if (SelectedCustomer is not null && SelectedCustomer.CustomerId != id)
            SelectedCustomer = null;

        if (id.Length == 0 || IsDotSegment(id))
        {
            CustomerDetailError = CustomerNotFoundMessage(id);
            return;
        }

        if (Api is null)
        {
            CustomerDetailError = "The customer API is not configured.";
            return;
        }

        var cancellation = new CancellationTokenSource();
        _customerCancellation = cancellation;
        IsCustomerDetailLoading = true;
        var escapedId = Uri.EscapeDataString(id);
        // Agreements load next to the laptops, so a failure in one list does
        // not hide the other.
        Task? agreementsLoad = null;

        try
        {
            var customer = await Api.GetAsync<CustomerDetail>($"customers/{escapedId}", cancellation.Token);
            if (request != Interlocked.Read(ref _customerRequest) || cancellation.IsCancellationRequested)
                return;

            CurrentCustomer = customer;
            SelectedCustomer = FindCustomer(customer.CustomerId);
            IsCustomerDetailLoading = false;
            agreementsLoad = LoadCustomerAgreementsAsync(customer.CustomerId);
            IsCustomerDevicesLoading = true;
            _ = CustomerTickets.LoadAsync(
                $"customers/{Uri.EscapeDataString(id)}/tickets",
                $"Tickets for {customer.OrganisationName}");

            var devices = await Api.GetAsync<ListResponse<CustomerDevice>>(
                $"customers/{escapedId}/devices?limit={CustomerDeviceLimit}&offset=0", cancellation.Token);
            if (request != Interlocked.Read(ref _customerRequest) || cancellation.IsCancellationRequested)
                return;

            foreach (var device in devices.Items)
                CustomerDevices.Add(device);
            CustomerDeviceTotal = devices.Total;
            OnPropertyChanged(nameof(CustomerDevicesLabel));
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception) when (request == Interlocked.Read(ref _customerRequest))
        {
            if (CurrentCustomer is null)
            {
                // Do not leave a result highlighted next to an error.
                SelectedCustomer = null;
                CustomerDetailError = exception.Kind == ApiErrorKind.NotFound
                    ? CustomerNotFoundMessage(id)
                    : GetRecordErrorMessage("customer", exception);
            }
            else
            {
                CustomerDevicesError = GetRecordErrorMessage("device", exception);
            }
        }
        finally
        {
            if (request == Interlocked.Read(ref _customerRequest))
            {
                _customerCancellation = null;
                IsCustomerDetailLoading = false;
                IsCustomerDevicesLoading = false;
                OnPropertyChanged(nameof(ShowCustomerDevicesEmpty));
            }

            cancellation.Dispose();
        }

        if (agreementsLoad is not null)
            await agreementsLoad;
    }

    // Cancels the running customer request and clears everything shown about
    // the previous customer. Incrementing the request number makes any late
    // response from the old request ignored.
    private void ClearCustomerRecord()
    {
        if (CancelRequest(ref _customerCancellation))
            Interlocked.Increment(ref _customerRequest);

        CustomerTickets.Clear();
        CurrentCustomer = null;
        CustomerDetailError = null;
        IsCustomerDetailLoading = false;
        CustomerDevices.Clear();
        CustomerDeviceTotal = 0;
        CustomerDevicesError = null;
        IsCustomerDevicesLoading = false;
        OnPropertyChanged(nameof(CustomerDevicesLabel));
        OnPropertyChanged(nameof(ShowCustomerDevicesEmpty));
        ClearCustomerAgreements();
    }

    private CustomerDetail? FindCustomer(string customerId)
    {
        foreach (var customer in CustomerResults)
        {
            if (customer.CustomerId == customerId)
                return customer;
        }

        return null;
    }

    internal static bool CancelRequest(ref CancellationTokenSource? field)
    {
        var cancellation = field;
        field = null;
        if (cancellation is null)
            return false;

        cancellation.Cancel();
        cancellation.Dispose();
        return true;
    }

    // "." and ".." would be resolved as URL path segments instead of IDs.
    private static bool IsDotSegment(string id) => id is "." or "..";

    private static string DeviceNotFoundMessage(string id) => $"No device with ID \"{id}\" was found.";

    private static string CustomerNotFoundMessage(string id) => id.Length == 0
        ? "No customer was selected."
        : $"No customer with ID \"{id}\" was found.";

    internal static string GetRecordErrorMessage(string record, ApiException exception) => exception.Kind switch
    {
        ApiErrorKind.Network => $"Cannot reach the {record} service. Check the API connection and try again.",
        ApiErrorKind.Timeout => $"The {record} request timed out. Try again.",
        ApiErrorKind.InvalidResponse => $"The {record} service returned an invalid response.",
        ApiErrorKind.Server => $"The {record} service encountered an error. Try again later.",
        _ => exception.Message,
    };
}
