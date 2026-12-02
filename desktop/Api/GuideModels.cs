using System.Collections.Generic;

namespace CompanyBrain.Client.Api;

public sealed record GuideSummary(string GuideId, string Title, string Version);

public sealed record GuideSearchResponse(
    IReadOnlyList<GuideSummary> Items,
    int Total,
    int Limit,
    int Offset);

public sealed record GuideDetail(
    string GuideId,
    string Title,
    string Version,
    string MarkdownBody);
