using System;
using System.Collections.Generic;
using System.Globalization;

namespace CompanyBrain.Client.Api;

public sealed record TicketSummary(
    string TicketId,
    string CustomerId,
    string? DeviceId,
    DateTimeOffset OpenedAt,
    string Title,
    string Status)
{
    public string OpenedAtUtcDisplay =>
        OpenedAt.ToUniversalTime().ToString("yyyy-MM-dd HH:mm 'UTC'", CultureInfo.InvariantCulture);
}

public sealed record TicketListResponse(
    IReadOnlyList<TicketSummary> Items,
    int Total,
    int Limit,
    int Offset);

public sealed record TicketDetail(
    string TicketId,
    string CustomerId,
    string? DeviceId,
    DateTimeOffset OpenedAt,
    string Title,
    string Status,
    string Description,
    string? Resolution)
{
    public bool HasDevice => DeviceId is not null;
    public string DeviceLabel => DeviceId ?? "No associated laptop";
    public string ResolutionLabel => Resolution ?? "Unresolved";
    public string OpenedAtUtcDisplay =>
        OpenedAt.ToUniversalTime().ToString("yyyy-MM-dd HH:mm 'UTC'", CultureInfo.InvariantCulture);
}
