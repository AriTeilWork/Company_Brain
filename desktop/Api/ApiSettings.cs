using System;
using System.Linq;
using System.Net.Http;
using System.Reflection;
using System.Security.Cryptography.X509Certificates;

namespace CompanyBrain.Client.Api;

public sealed class ApiSettings
{
    public const string EnvironmentVariable = "COMPANY_BRAIN_API_BASE_URL";
    public const string CaFileEnvironmentVariable = "COMPANY_BRAIN_API_CA_FILE";
    public static string DefaultBaseUrl { get; } = ReadMetadata("CompanyBrainApiBaseUrl")
        ?? "http://127.0.0.1:8000/api/v1/";
    private static readonly string? DefaultCaCertificate = ReadMetadata("CompanyBrainApiCaCertificate");
    private readonly string? _caFile;

    public Uri BaseAddress { get; }

    public ApiSettings(string baseUrl, string? caFile = null)
    {
        if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var address)
            || (address.Scheme != Uri.UriSchemeHttp && address.Scheme != Uri.UriSchemeHttps)
            || !string.IsNullOrEmpty(address.UserInfo)
            || !string.IsNullOrEmpty(address.Query)
            || !string.IsNullOrEmpty(address.Fragment))
        {
            throw new ArgumentException(
                $"{EnvironmentVariable} must be an absolute HTTP(S) URL without credentials, a query, or a fragment.",
                nameof(baseUrl));
        }

        if (!string.IsNullOrWhiteSpace(caFile))
        {
            if (address.Scheme != Uri.UriSchemeHttps)
                throw new ArgumentException($"{CaFileEnvironmentVariable} requires an HTTPS API URL.", nameof(caFile));

            _caFile = caFile;
        }

        BaseAddress = new Uri(address.AbsoluteUri.TrimEnd('/') + "/");
    }

    public static ApiSettings FromEnvironment() =>
        new(Environment.GetEnvironmentVariable(EnvironmentVariable) ?? DefaultBaseUrl,
            Environment.GetEnvironmentVariable(CaFileEnvironmentVariable));

    public HttpClient CreateHttpClient()
    {
        var ca = LoadCaCertificate();
        var handler = new SocketsHttpHandler { PooledConnectionLifetime = TimeSpan.FromMinutes(2) };
        if (ca is not null)
        {
            handler.SslOptions.CertificateChainPolicy = new X509ChainPolicy
            {
                TrustMode = X509ChainTrustMode.CustomRootTrust,
                CustomTrustStore = { ca },
                RevocationMode = X509RevocationMode.NoCheck,
            };
        }

        return new HttpClient(handler)
        {
            BaseAddress = BaseAddress,
            Timeout = TimeSpan.FromSeconds(30),
        };
    }

    private X509Certificate2? LoadCaCertificate()
    {
        if (_caFile is not null)
            return X509CertificateLoader.LoadCertificateFromFile(_caFile);

        if (DefaultCaCertificate is null || BaseAddress != new Uri(DefaultBaseUrl.TrimEnd('/') + "/"))
            return null;

        return X509CertificateLoader.LoadCertificate(Convert.FromBase64String(DefaultCaCertificate));
    }

    private static string? ReadMetadata(string key) => typeof(ApiSettings).Assembly
        .GetCustomAttributes<AssemblyMetadataAttribute>()
        .FirstOrDefault(attribute => attribute.Key == key)?.Value;
}
