using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

public partial class MainViewModel
{
    public const int CustomerAgreementLimit = 100;

    public ObservableCollection<AgreementSummary> CustomerAgreements { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerAgreementsEmpty))]
    public partial bool IsCustomerAgreementsLoading { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ShowCustomerAgreementsEmpty), nameof(HasCustomerAgreementsError))]
    public partial string? CustomerAgreementsError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsOpeningAgreementPdf), nameof(OpeningAgreementPdfText))]
    public partial string? OpeningAgreementId { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAgreementPdfError))]
    public partial string? AgreementPdfError { get; set; }

    public bool HasCustomerAgreementsError => CustomerAgreementsError is not null;
    public bool ShowCustomerAgreementsEmpty =>
        CurrentCustomer is not null && !IsCustomerAgreementsLoading && CustomerAgreementsError is null
        && CustomerAgreements.Count == 0;
    public bool IsOpeningAgreementPdf => OpeningAgreementId is not null;
    public string OpeningAgreementPdfText => $"Opening the PDF for {OpeningAgreementId}…";
    public bool HasAgreementPdfError => AgreementPdfError is not null;

    public Func<FileInfo, Task<bool>>? OpenFile { get; set; }

    public AgreementDocumentStore DocumentStore { get; set; } = new();

    private long _agreementsRequest;
    private CancellationTokenSource? _agreementsCancellation;
    private long _agreementPdfRequest;
    private CancellationTokenSource? _agreementPdfCancellation;
    private AgreementSummary? _failedAgreement;

    private async Task LoadCustomerAgreementsAsync(string customerId)
    {
        CancelAgreementsRequest();
        var request = Interlocked.Increment(ref _agreementsRequest);
        CustomerAgreements.Clear();
        CustomerAgreementsError = null;

        if (Api is null)
        {
            CustomerAgreementsError = "The agreement API is not configured.";
            return;
        }

        var cancellation = new CancellationTokenSource();
        _agreementsCancellation = cancellation;
        IsCustomerAgreementsLoading = true;

        bool IsCurrent() =>
            request == Interlocked.Read(ref _agreementsRequest) && !cancellation.IsCancellationRequested
            && CurrentCustomer?.CustomerId == customerId;

        try
        {
            var path = $"customers/{Uri.EscapeDataString(customerId)}/agreements?limit={CustomerAgreementLimit}";
            var agreements = new List<AgreementSummary>();
            var offset = 0;
            while (true)
            {
                var page = await Api.GetAsync<ListResponse<AgreementSummary>>($"{path}&offset={offset}", cancellation.Token);
                if (!IsCurrent())
                    return;

                foreach (var agreement in page.Items)
                {
                    if (agreement.CustomerId == customerId)
                        agreements.Add(agreement);
                }

                offset += page.Items.Count;
                if (offset >= page.Total || page.Items.Count == 0)
                    break;
            }

            foreach (var agreement in agreements)
                CustomerAgreements.Add(agreement);
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        catch (ApiException exception)
        {
            if (IsCurrent())
                CustomerAgreementsError = GetRecordErrorMessage("agreement", exception);
        }
        finally
        {
            if (request == Interlocked.Read(ref _agreementsRequest))
            {
                _agreementsCancellation = null;
                IsCustomerAgreementsLoading = false;
                OnPropertyChanged(nameof(ShowCustomerAgreementsEmpty));
            }

            cancellation.Dispose();
        }
    }

    [RelayCommand(AllowConcurrentExecutions = true)]
    private Task RetryCustomerAgreements() =>
        CurrentCustomer is { } customer ? LoadCustomerAgreementsAsync(customer.CustomerId) : Task.CompletedTask;

    [RelayCommand(AllowConcurrentExecutions = true)]
    private Task OpenAgreementPdf(AgreementSummary? agreement) =>
        agreement is null ? Task.CompletedTask : OpenAgreementPdfAsync(agreement);

    [RelayCommand(AllowConcurrentExecutions = true)]
    private Task RetryAgreementPdf() =>
        _failedAgreement is { } agreement ? OpenAgreementPdfAsync(agreement) : Task.CompletedTask;

    public async Task OpenAgreementPdfAsync(AgreementSummary agreement)
    {
        CancelAgreementPdfRequest();
        var request = Interlocked.Increment(ref _agreementPdfRequest);
        AgreementPdfError = null;
        _failedAgreement = null;

        if (CurrentCustomer?.CustomerId != agreement.CustomerId || !CustomerAgreements.Contains(agreement))
            return;

        if (Api is null || OpenFile is null)
        {
            FailAgreementPdf(agreement, "opening PDFs is not available in this window.");
            return;
        }

        var cancellation = new CancellationTokenSource();
        _agreementPdfCancellation = cancellation;
        OpeningAgreementId = agreement.AgreementId;

        bool IsCurrent() =>
            request == Interlocked.Read(ref _agreementPdfRequest) && !cancellation.IsCancellationRequested
            && CurrentCustomer?.CustomerId == agreement.CustomerId;

        try
        {
            var failure = await DownloadAndOpenAgreementPdfAsync(agreement.AgreementId, cancellation.Token);
            if (failure is not null && IsCurrent())
                FailAgreementPdf(agreement, failure);
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        finally
        {
            if (request == Interlocked.Read(ref _agreementPdfRequest))
            {
                _agreementPdfCancellation = null;
                OpeningAgreementId = null;
            }

            cancellation.Dispose();
        }
    }

    private async Task<string?> DownloadAndOpenAgreementPdfAsync(string agreementId, CancellationToken cancellationToken)
    {
        if (Api is null || OpenFile is not { } openFile)
            return "opening PDFs is not available in this window.";

        try
        {
            var content = await Api.GetBytesAsync(
                $"agreements/{Uri.EscapeDataString(agreementId)}/pdf", "application/pdf", cancellationToken);
            cancellationToken.ThrowIfCancellationRequested();
            if (!LooksLikePdf(content))
                return "the service did not return a PDF document.";

            var file = DocumentStore.Save(agreementId, content);
            return await openFile(file) ? null : "no PDF viewer could open the document.";
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception exception)
        {
            return exception switch
            {
                ApiException { Kind: ApiErrorKind.NotFound } => "the PDF was not found.",
                ApiException apiError => GetRecordErrorMessage("agreement document", apiError),
                IOException or UnauthorizedAccessException => $"the PDF could not be saved: {exception.Message}",
                _ => $"the PDF viewer failed: {exception.Message}",
            };
        }
    }

    private void FailAgreementPdf(AgreementSummary agreement, string reason)
    {
        _failedAgreement = agreement;
        AgreementPdfError = $"Could not open {agreement.AgreementId}: {reason}";
    }

    private static bool LooksLikePdf(byte[] content) =>
        content.Length >= 5 && content[0] == '%' && content[1] == 'P' && content[2] == 'D'
        && content[3] == 'F' && content[4] == '-';

    private void ClearCustomerAgreements()
    {
        CancelAgreementsRequest();
        CustomerAgreements.Clear();
        CustomerAgreementsError = null;
        IsCustomerAgreementsLoading = false;
        OnPropertyChanged(nameof(ShowCustomerAgreementsEmpty));

        CancelAgreementPdfRequest();
        AgreementPdfError = null;
        _failedAgreement = null;
        OpeningAgreementId = null;
    }

    private void CancelAgreementsRequest()
    {
        if (CancelRequest(ref _agreementsCancellation))
            Interlocked.Increment(ref _agreementsRequest);
    }

    private void CancelAgreementPdfRequest()
    {
        if (CancelRequest(ref _agreementPdfCancellation))
            Interlocked.Increment(ref _agreementPdfRequest);
    }
}
