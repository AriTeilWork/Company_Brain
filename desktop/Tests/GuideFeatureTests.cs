using System.Net;
using System.Text;
using System.Text.Json;
using Avalonia.Controls;
using Avalonia.Controls.Documents;
using Avalonia.Media;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;
using CompanyBrain.Client.Views;

namespace CompanyBrain.Client.Tests;

[TestClass]
[DoNotParallelize]
public sealed class GuideFeatureTests
{
    [TestMethod]
    public void GuideLinksAllowOnlyInternalGuideRoutesAndExternalHttps()
    {
        Assert.IsTrue(GuideLinkTarget.TryParseInternal(
            "/api/v1/guides/GUIDE-103#after-hours", out var guideId, out var fragment, out var version));
        Assert.AreEqual("GUIDE-103", guideId);
        Assert.AreEqual("after-hours", fragment);
        Assert.IsNull(version);

        Assert.IsTrue(GuideLinkTarget.TryParseInternal(
            "/api/v1/guides/GUIDE-103?version=2.0%2B%20policy#after-hours", out guideId, out fragment, out version));
        Assert.AreEqual("GUIDE-103", guideId);
        Assert.AreEqual("after-hours", fragment);
        Assert.AreEqual("2.0+ policy", version);
        Assert.IsFalse(GuideLinkTarget.IsSupported("/api/v1/guides/GUIDE-103?version=2.0&version=3.0"));
        Assert.IsFalse(GuideLinkTarget.IsSupported("/api/v1/guides/GUIDE-103?version=%00"));

        Assert.IsTrue(GuideLinkTarget.TryParseLocalFragment("#pick%75p", out var localFragment));
        Assert.AreEqual("pickup", localFragment);
        Assert.IsFalse(GuideLinkTarget.IsSupported("#"));
        Assert.IsTrue(GuideLinkTarget.TryParseExternalHttps("https://support.example.com/guide", out _));
        Assert.IsFalse(GuideLinkTarget.IsSupported("http://support.example.com/guide"));
        Assert.IsFalse(GuideLinkTarget.IsSupported("file:///C:/private/guide.md"));
        Assert.IsFalse(GuideLinkTarget.IsSupported("/api/v1/guides/%2e%2e"));
        Assert.IsFalse(GuideLinkTarget.IsSupported("/local/source.md"));
    }

    [TestMethod]
    public void MarkdownRenderingRemovesFrontMatterAndFormatsContentSafely()
    {
        const string markdown = """
            ---
            title: Draft metadata
            ---
            # Loan policy

            Use **bold**, *italic*, and `code`.

            [local file](file:///C:/private/guide.md)
            """;

        var rendered = GuideMarkdownRenderer.Render(markdown, _ => { });

        Assert.IsTrue(rendered.Headings.TryGetValue("loan-policy", out var heading));
        var headingInlines = ((TextBlock)heading!).Inlines
            ?? throw new AssertFailedException("Expected inline heading content.");
        Assert.AreEqual("Loan policy", headingInlines.OfType<Run>().Single().Text);
        var paragraph = rendered.Content.Children.OfType<TextBlock>().ElementAt(1);
        var paragraphInlines = paragraph.Inlines
            ?? throw new AssertFailedException("Expected inline paragraph content.");
        Assert.IsTrue(paragraphInlines.OfType<Bold>().Any());
        Assert.IsTrue(paragraphInlines.OfType<Italic>().Any());
        Assert.IsFalse(paragraphInlines.OfType<InlineUIContainer>().Any());
        Assert.IsTrue(rendered.Content.Children.OfType<TextBlock>()
            .SelectMany(text => text.Inlines?.OfType<Run>() ?? [])
            .All(run => run.Text?.Contains("title: Draft metadata", StringComparison.Ordinal) != true));
    }

    [TestMethod]
    public void MarkdownHeadingAnchorsSkipSuffixesThatAreAlreadyUsed()
    {
        const string markdown = "## Setup\n\n## Setup-2\n\n## Setup\n\n## Setup-3\n\n## Setup";
        var rendered = GuideMarkdownRenderer.Render(markdown, _ => { });
        var headings = rendered.Content.Children.OfType<TextBlock>().ToArray();

        CollectionAssert.AreEqual(
            new[] { "setup", "setup-2", "setup-4", "setup-3", "setup-5" },
            headings.Select(heading => (string)heading.Tag!).ToArray());
        foreach (var heading in headings)
            Assert.AreSame(heading, rendered.Headings[(string)heading.Tag!]);
    }

    [TestMethod]
    public void MarkdownHeadingAnchorsIncludeAutolinksWithoutEnablingUnsupportedUrls()
    {
        const string markdown = "## Open <https://example.test/t> now\n\n## Mail <support@example.test> team";
        var rendered = GuideMarkdownRenderer.Render(markdown, _ => { });

        var https = (TextBlock)rendered.Headings["open-https-example-test-t-now"];
        var button = https.Inlines!.OfType<InlineUIContainer>().Single().Child as HyperlinkButton;
        Assert.AreEqual("https://example.test/t", button?.Tag);

        var mail = (TextBlock)rendered.Headings["mail-support-example-test-team"];
        Assert.IsFalse(mail.Inlines!.OfType<InlineUIContainer>().Any());
        Assert.IsTrue(mail.Inlines!.OfType<Run>().Any(run => run.Text == "support@example.test"));
    }

    [TestMethod]
    public async Task SearchingLoanOpensCurrentGuideAndInternalLinksPreserveFragments()
    {
        var requests = new List<string>();
        using var http = CreateHttp((request, _) =>
        {
            var path = request.RequestUri!.PathAndQuery;
            requests.Add(path);
            if (path.StartsWith("/api/v1/guides?", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    """{"items":[{"guide_id":"GUIDE-101","title":"Loan device policy","version":"2.0"}],"total":1,"limit":20,"offset":0}"""));
            }

            var guideId = path[(path.LastIndexOf('/') + 1)..];
            var detail = guideId == "GUIDE-103"
                ? GuideDetailJson("GUIDE-103", "After-hours support", "1.0", "# After-hours support\n\nCall the duty team.")
                : GuideDetailJson("GUIDE-101", "Loan device policy", "2.0",
                    "---\ntitle: Loan device policy\nversion: 2.0\n---\n# Loan device policy\n\n[After-hours](https://example.com)\n");
            return Task.FromResult(Json(HttpStatusCode.OK, detail));
        });
        var model = new MainViewModel(new ApiClient(http)) { GuideQuery = "loan" };

        await model.LoadGuidePageCommand.ExecuteAsync(null);
        await WaitUntilAsync(() => model.CurrentGuide?.GuideId == "GUIDE-101" && !model.IsGuideDetailLoading);

        Assert.AreEqual("2.0", model.CurrentGuide!.Version);
        Assert.AreEqual("GUIDE-101", model.SelectedGuide!.GuideId);
        Assert.IsTrue(requests.Any(path => path.StartsWith("/api/v1/guides?q=loan", StringComparison.Ordinal)));

        await model.OpenGuideLinkCommand.ExecuteAsync("/api/v1/guides/GUIDE-103#after-hours");

        Assert.AreEqual("GUIDE-103", model.CurrentGuide!.GuideId);
        Assert.AreEqual("after-hours", model.GuideHeadingFragment);
        Assert.IsTrue(requests.Contains("/api/v1/guides/GUIDE-103"));
    }

    [TestMethod]
    [DataRow("2.0", true)]
    [DataRow("4.0", false)]
    public async Task CitedGuideLinksRequireTheExactRevision(string returnedVersion, bool isExpectedVersion)
    {
        string? path = null;
        using var http = CreateHttp((request, _) =>
        {
            path = request.RequestUri!.PathAndQuery;
            return Task.FromResult(Json(HttpStatusCode.OK, GuideDetailJson(
                "GUIDE-101", "Loan device policy", returnedVersion, "## Pickup and return")));
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.OpenGuideLinkCommand.ExecuteAsync("/api/v1/guides/GUIDE-101?version=2.0#pickup-and-return");

        Assert.AreEqual("/api/v1/guides/GUIDE-101?version=2.0", path);
        if (isExpectedVersion)
        {
            Assert.AreEqual("2.0", model.CurrentGuide?.Version);
            Assert.AreEqual("pickup-and-return", model.GuideHeadingFragment);
            Assert.IsNull(model.GuideDetailError);
        }
        else
        {
            Assert.IsNull(model.CurrentGuide);
            Assert.IsNull(model.GuideHeadingFragment);
            Assert.AreEqual("The API returned a different guide revision.", model.GuideDetailError);
        }
    }

    [TestMethod]
    public async Task GuidePaginationKeepsTheSubmittedQueryWhenSearchTextIsEdited()
    {
        var requests = new List<string>();
        using var http = CreateHttp((request, _) =>
        {
            var path = request.RequestUri!.PathAndQuery;
            requests.Add(path);
            if (path.Contains("offset=0", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    """{"items":[{"guide_id":"GUIDE-101","title":"Loan device policy","version":"2.0"},{"guide_id":"GUIDE-102","title":"Spare device checklist","version":"1.0"}],"total":3,"limit":2,"offset":0}"""));
            }

            if (path.Contains("offset=2", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    """{"items":[{"guide_id":"GUIDE-103","title":"After-hours support","version":"1.0"}],"total":3,"limit":2,"offset":2}"""));
            }

            var guideId = path[(path.LastIndexOf('/') + 1)..];
            return Task.FromResult(Json(HttpStatusCode.OK,
                GuideDetailJson(guideId, "Guide", "1.0", "# Guide")));
        });
        var model = new MainViewModel(new ApiClient(http))
        {
            GuideQuery = "loan",
            GuidePageSize = 2,
        };

        await model.LoadGuidePageCommand.ExecuteAsync(null);

        Assert.AreEqual("1–2 of 3", model.GuidePageLabel);
        Assert.IsTrue(model.CanGoToNextGuidePage);
        model.GuideQuery = "mfa";
        model.NextGuidePageCommand.Execute(null);
        await WaitUntilAsync(() => !model.IsGuideSearchLoading
            && model.GuideOffset == 2 && model.GuideResults.Count == 1
            && model.GuideResults[0].GuideId == "GUIDE-103");

        Assert.AreEqual("3–3 of 3", model.GuidePageLabel);
        Assert.IsTrue(model.CanGoToPreviousGuidePage);
        Assert.IsFalse(model.CanGoToNextGuidePage);
        Assert.IsTrue(requests.Contains("/api/v1/guides?q=loan&limit=2&offset=2"));

        model.PreviousGuidePageCommand.Execute(null);
        await WaitUntilAsync(() => !model.IsGuideSearchLoading
            && model.GuideOffset == 0 && model.GuideResults.Count == 2);
        Assert.AreEqual(2, requests.Count(path => path == "/api/v1/guides?q=loan&limit=2&offset=0"));

        model.SearchGuidesCommand.Execute(null);
        await WaitUntilAsync(() => !model.IsGuideSearchLoading);
        Assert.IsTrue(requests.Contains("/api/v1/guides?q=mfa&limit=2&offset=0"));
    }

    [TestMethod]
    public async Task LateSearchResponseCannotReplaceNewerResults()
    {
        var oldRequestStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseOldResponse = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp((request, _) =>
        {
            if (request.RequestUri!.Query.Contains("q=older", StringComparison.Ordinal))
            {
                oldRequestStarted.SetResult();
                return releaseOldResponse.Task;
            }

            if (request.RequestUri.Query.Contains("q=newer", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    """{"items":[{"guide_id":"GUIDE-103","title":"After-hours support","version":"1.0"}],"total":1,"limit":20,"offset":0}"""));
            }

            return Task.FromResult(Json(HttpStatusCode.OK,
                GuideDetailJson("GUIDE-103", "After-hours support", "1.0", "# After-hours support")));
        });
        var model = new MainViewModel(new ApiClient(http)) { GuideQuery = "older" };

        var olderSearch = model.LoadGuidePageCommand.ExecuteAsync(null);
        await oldRequestStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        model.GuideQuery = "newer";
        await model.LoadGuidePageCommand.ExecuteAsync(null);
        releaseOldResponse.SetResult(Json(HttpStatusCode.OK,
            """{"items":[{"guide_id":"GUIDE-101","title":"Old policy","version":"1.0"}],"total":1,"limit":20,"offset":0}"""));
        await olderSearch;

        Assert.AreEqual("GUIDE-103", model.GuideResults.Single().GuideId);
        Assert.AreEqual(1, model.GuideTotal);
    }

    [TestMethod]
    public async Task LateGuideDetailCannotReplaceNewerSelection()
    {
        var oldDetailStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseOldDetail = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp((request, _) =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/GUIDE-101", StringComparison.Ordinal))
            {
                oldDetailStarted.SetResult();
                return releaseOldDetail.Task;
            }

            return Task.FromResult(Json(HttpStatusCode.OK,
                GuideDetailJson("GUIDE-103", "After-hours support", "1.0", "# After-hours support")));
        });
        var model = new MainViewModel(new ApiClient(http));

        var oldRequest = model.LoadGuideAsync("GUIDE-101");
        await oldDetailStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        await model.LoadGuideAsync("GUIDE-103", "after-hours");
        releaseOldDetail.SetResult(Json(HttpStatusCode.OK,
            GuideDetailJson("GUIDE-101", "Loan device policy", "2.0", "# Loan device policy")));
        await oldRequest;

        Assert.AreEqual("GUIDE-103", model.CurrentGuide!.GuideId);
        Assert.AreEqual("after-hours", model.GuideHeadingFragment);
        Assert.IsNull(model.GuideDetailError);
        Assert.IsFalse(model.IsGuideDetailLoading);
    }

    private static async Task WaitUntilAsync(Func<bool> condition)
    {
        var timeout = DateTime.UtcNow.AddSeconds(2);
        while (!condition() && DateTime.UtcNow < timeout)
            await Task.Delay(10);

        Assert.IsTrue(condition(), "The guide detail request did not complete in time.");
    }

    private static HttpClient CreateHttp(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> send) =>
        new(new StubHandler(send)) { BaseAddress = new Uri("https://guides.example/api/v1/") };

    private static HttpResponseMessage Json(HttpStatusCode status, string body) => new(status)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    private static string GuideDetailJson(string guideId, string title, string version, string markdown) =>
        JsonSerializer.Serialize(new
        {
            guide_id = guideId,
            title,
            version,
            markdown_body = markdown,
        });

    private sealed class StubHandler(
        Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> send) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken cancellationToken) => send(request, cancellationToken);
    }
}
