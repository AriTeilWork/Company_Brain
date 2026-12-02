using System;

namespace CompanyBrain.Client.Api;

public sealed record CustomerDetail(
    string CustomerId,
    string OrganisationName,
    string SupportEmail,
    string Site);

public sealed record DeviceCustomer(string CustomerId, string OrganisationName);

public sealed record DeviceDetail(
    string DeviceId,
    string Manufacturer,
    string Model,
    string SerialNumber,
    string OperatingSystem,
    string Site,
    string Status,
    DeviceCustomer Customer)
{
    public string DisplayName => $"{Manufacturer} {Model}";
}

public sealed record CustomerDevice(
    string DeviceId,
    string Manufacturer,
    string Model,
    string SerialNumber,
    string OperatingSystem,
    string Site,
    string Status)
{
    public string DisplayName => $"{Manufacturer} {Model}";
}

public sealed record AgreementSummary(
    string AgreementId,
    string CustomerId,
    string Title,
    string SupportPlan,
    DateOnly ValidFrom,
    DateOnly ValidUntil,
    string PdfUrl)
{
    // Both dates are inclusive, as in the source agreement index.
    public string ValidityPeriod => $"{ValidFrom:yyyy-MM-dd} – {ValidUntil:yyyy-MM-dd}";
}
