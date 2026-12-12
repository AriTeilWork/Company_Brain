using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using CompanyBrain.Client.Api;

namespace CompanyBrain.Client.ViewModels;

public partial class MainViewModel
{
    private static readonly TimeSpan AskPollInterval = TimeSpan.FromSeconds(1);
    private static readonly TimeSpan AskTimeout = TimeSpan.FromMinutes(5);
    private CancellationTokenSource? _askCancellation;
    private CancellationTokenSource? _askCitationCancellation;
    private string? _submittedQuestion;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SubmitAskCommand))]
    public partial string Question { get; set; } = string.Empty;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsAskPending))]
    public partial string? AskProgress { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAskAnswer))]
    public partial string? AskAnswer { get; set; }

    [ObservableProperty]
    public partial bool HasInsufficientAskEvidence { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAskError))]
    public partial string? AskError { get; set; }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAskSourceError))]
    public partial string? AskSourceError { get; set; }

    [ObservableProperty]
    public partial IReadOnlyList<AskCitation> AskSources { get; set; } = [];

    [ObservableProperty]
    public partial bool ShowAskTicket { get; set; }

    public bool IsAskPending => AskProgress is not null;
    public bool HasAskAnswer => AskAnswer is not null;
    public bool HasAskError => AskError is not null;
    public bool HasAskSourceError => AskSourceError is not null;

    private bool CanSubmitAsk() => !string.IsNullOrWhiteSpace(Question);

    [RelayCommand(CanExecute = nameof(CanSubmitAsk), AllowConcurrentExecutions = true)]
    private Task SubmitAskAsync() => SendAskAsync(Question.Trim());

    [RelayCommand(AllowConcurrentExecutions = true)]
    private Task RetryAskAsync()
    {
        if (_submittedQuestion is not { } question || !HasAskError)
            return Task.CompletedTask;

        Question = question;
        return SendAskAsync(question);
    }

    partial void OnSectionChanged(string value)
    {
        if (value != "Ask")
            CancelAskActivity();
    }

    internal void CancelAskActivity()
    {
        CancelRequest(ref _askCancellation);
        CancelRequest(ref _askCitationCancellation);
        ShowAskTicket = false;
        AskTicket.Clear();
        AskProgress = null;
    }

    private async Task SendAskAsync(string question)
    {
        CancelAskActivity();
        _submittedQuestion = question;
        AskAnswer = null;
        AskSources = [];
        HasInsufficientAskEvidence = false;
        AskError = null;
        AskSourceError = null;

        if (Api is null)
        {
            AskError = "The Ask API is not configured.";
            return;
        }

        using var cancellation = new CancellationTokenSource(AskTimeout);
        _askCancellation = cancellation;
        var token = cancellation.Token;
        AskProgress = "Submitting your question…";
        try
        {
            var job = await Api.SubmitAskAsync(question, token);
            token.ThrowIfCancellationRequested();
            if (job.JobId == Guid.Empty || string.IsNullOrWhiteSpace(job.PollToken)
                || job.PollToken.Any(character => char.IsWhiteSpace(character) || char.IsControl(character)))
            {
                throw InvalidAskResponse();
            }

            AskProgress = "Waiting for a worker…";
            while (true)
            {
                var result = await Api.PollAskAsync(job.JobId, job.PollToken, token);
                token.ThrowIfCancellationRequested();
                if (result.JobId != job.JobId)
                    throw InvalidAskResponse();

                if (result.Status is "queued" or "running")
                {
                    AskProgress = result.Status == "queued" ? "Waiting for a worker…" : "Preparing an answer…";
                    await Task.Delay(AskPollInterval, token);
                    continue;
                }

                ApplyAskResult(result);
                break;
            }
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested)
        {
            if (ReferenceEquals(_askCancellation, cancellation))
                AskError = "The question timed out. Try again.";
        }
        catch (ApiException exception)
        {
            if (ReferenceEquals(_askCancellation, cancellation))
                AskError = GetAskError(exception);
        }
        finally
        {
            if (ReferenceEquals(_askCancellation, cancellation))
            {
                _askCancellation = null;
                AskProgress = null;
            }
        }
    }

    private void ApplyAskResult(AskResult result)
    {
        switch (result.Status)
        {
            case "answered" when !string.IsNullOrWhiteSpace(result.Answer)
                                 && result.Sources is { Count: > 0 } sources
                                 && sources.All(source => source is not null
                                     && !string.IsNullOrWhiteSpace(source.SourceId)
                                     && !string.IsNullOrWhiteSpace(source.SourceUrl)
                                     && !string.IsNullOrWhiteSpace(source.Kind)):
                AskSources = sources;
                AskAnswer = result.Answer;
                break;
            case "insufficient_evidence":
                HasInsufficientAskEvidence = true;
                break;
            case "failed":
                AskError = result.ErrorCode switch
                {
                    "model_unavailable" => "The worker's model is unavailable. Try again when the worker is ready.",
                    "inference_timeout" or "job_timeout" or "lease_expired" => "The question timed out. Try again.",
                    "invalid_model_output" => "The worker returned an invalid answer. Try again.",
                    _ => "The worker could not answer the question. Try again.",
                };
                break;
            default:
                throw InvalidAskResponse();
        }
    }

    private static ApiException InvalidAskResponse() =>
        new(ApiErrorKind.InvalidResponse, "The Ask API returned an invalid response.");

    private static string GetAskError(ApiException exception) => exception switch
    {
        { StatusCode: HttpStatusCode.ServiceUnavailable, Detail: { ValueKind: JsonValueKind.String } detail }
            when detail.GetString() == "Ask is disabled" => "Ask is disabled on this server.",
        { StatusCode: HttpStatusCode.ServiceUnavailable } => "The Ask service is unavailable. Try again.",
        { StatusCode: HttpStatusCode.Unauthorized } => "The server rejected access to this question. Try again.",
        { Kind: ApiErrorKind.NotFound } => "This question is no longer available. Try again.",
        { Kind: ApiErrorKind.Validation } => "Enter a question of 1–4,000 characters and try again.",
        { Kind: ApiErrorKind.Network } => "Cannot reach the Ask API. Check the connection and try again.",
        { Kind: ApiErrorKind.Timeout } => "The Ask API request timed out. Try again.",
        { Kind: ApiErrorKind.InvalidResponse } => "The Ask API returned an invalid response. Try again.",
        _ => "The Ask request failed. Try again.",
    };

    [RelayCommand(AllowConcurrentExecutions = true)]
    private async Task OpenAskCitationAsync(AskCitation? citation)
    {
        if (!IsAsk || citation is null || !AskSources.Contains(citation) || !citation.CanOpen)
            return;

        CancelRequest(ref _askCitationCancellation);
        AskSourceError = null;
        if (citation.Kind == "ticket")
        {
            var id = citation.SourceId;
            if (IsDotSegment(id) || id != id.Trim() || citation.SourceUrl != $"/api/v1/tickets/{Uri.EscapeDataString(id)}")
            {
                AskSourceError = "The cited ticket link is invalid.";
                return;
            }

            ShowAskTicket = true;
            await AskTicket.OpenTicketCommand.ExecuteAsync(id);
            return;
        }

        if (citation.Kind == "guide")
        {
            if (!GuideLinkTarget.TryParseInternal(citation.SourceUrl, out var guideId, out var fragment, out var version)
                || guideId != citation.SourceId || string.IsNullOrWhiteSpace(version)
                || (citation.Version is not null && version != citation.Version))
            {
                AskSourceError = "The cited guide link is invalid.";
                return;
            }

            Navigate("Guides");
            await LoadGuideAsync(guideId, citation.HeadingAnchor ?? fragment, version);
            return;
        }

        using var cancellation = new CancellationTokenSource();
        _askCitationCancellation = cancellation;
        try
        {
            var failure = await DownloadAndOpenAgreementPdfAsync(citation.SourceId, cancellation.Token);
            if (failure is not null && ReferenceEquals(_askCitationCancellation, cancellation))
                AskSourceError = $"Could not open {citation.SourceId}: {failure}";
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
        }
        finally
        {
            if (ReferenceEquals(_askCitationCancellation, cancellation))
                _askCitationCancellation = null;
        }
    }
}
