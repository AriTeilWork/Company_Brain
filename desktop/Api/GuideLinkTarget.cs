using System;
using System.Linq;

namespace CompanyBrain.Client.Api;

public static class GuideLinkTarget
{
    private const string InternalGuidePrefix = "/api/v1/guides/";

    public static bool TryParseInternal(string value, out string guideId, out string? fragment)
    {
        guideId = string.Empty;
        fragment = null;
        if (!value.StartsWith(InternalGuidePrefix, StringComparison.Ordinal))
            return false;

        var target = value[InternalGuidePrefix.Length..];
        var fragmentIndex = target.IndexOf('#');
        if (fragmentIndex >= 0)
        {
            try
            {
                fragment = Uri.UnescapeDataString(target[(fragmentIndex + 1)..]);
                target = target[..fragmentIndex];
            }
            catch (UriFormatException)
            {
                return false;
            }
        }

        if (target.Length == 0 || target.Contains('/') || target.Contains('?'))
            return false;

        try
        {
            guideId = Uri.UnescapeDataString(target);
        }
        catch (UriFormatException)
        {
            return false;
        }

        return guideId.Length > 0
            && guideId != "."
            && guideId != ".."
            && guideId.All(character => char.IsLetterOrDigit(character) || character is '-' or '_');
    }

    public static bool TryParseExternalHttps(string value, out Uri? uri)
    {
        uri = null;
        if (!Uri.TryCreate(value, UriKind.Absolute, out var parsed)
            || parsed.Scheme != Uri.UriSchemeHttps
            || string.IsNullOrEmpty(parsed.Host)
            || !string.IsNullOrEmpty(parsed.UserInfo))
        {
            return false;
        }

        uri = parsed;
        return true;
    }

    public static bool TryParseLocalFragment(string value, out string fragment)
    {
        fragment = string.Empty;
        if (value.Length < 2 || value[0] != '#')
            return false;

        try
        {
            fragment = Uri.UnescapeDataString(value[1..]);
            return true;
        }
        catch (UriFormatException)
        {
            return false;
        }
    }

    public static bool IsSupported(string value) =>
        TryParseLocalFragment(value, out _)
        || TryParseInternal(value, out _, out _)
        || TryParseExternalHttps(value, out _);
}
