using System;
using System.Collections.Generic;

namespace CompanyBrain.Client.Api;

public sealed record AskQuestion(string Question);

public sealed record AskSubmission(Guid JobId, string PollToken);

public sealed record AskResult(
    Guid JobId,
    string Status,
    string? Answer,
    IReadOnlyList<AskCitation>? Sources,
    string? ErrorCode);

public sealed record AskCitation(
    string Kind,
    string SourceId,
    string SourceUrl,
    string? Version,
    string? Heading,
    string? HeadingAnchor,
    int? PageNumber,
    string? SourceTimestamp)
{
    public bool CanOpen => Kind is "guide" or "agreement" or "ticket";

    public string Label => Kind switch
    {
        "guide" when Heading is { Length: > 0 } => $"{SourceId} · v{Version} · {Heading}",
        "guide" => $"{SourceId} · v{Version}",
        "agreement" => $"{SourceId} · page {PageNumber}",
        _ when SourceTimestamp is { Length: > 0 } => $"{SourceId} · {SourceTimestamp}",
        _ => SourceId,
    };
}
