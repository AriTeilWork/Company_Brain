using System.Net;
using System.Text;
using System.Text.Json;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Tests;

[TestClass]
public sealed class AskFeatureTests
{
    private const string FirstJob = "ae31be19-aac1-4f4d-8be3-71a7d716daa2";
    private const string SecondJob = "38b4214e-a772-449e-985b-ec8b9b065257";
    private const string PollToken = "poll-token_1";

    [TestMethod]
    public async Task SubmitsQuestionAndPollsWithJobTokenUntilAnswered()
    {
        var polls = 0;
        using var http = CreateHttp(async (request, _) =>
        {
            if (request.Method == HttpMethod.Post)
            {
                Assert.AreEqual("/api/v1/ask", request.RequestUri!.AbsolutePath);
                Assert.IsNull(request.Headers.Authorization);
                using var payload = JsonDocument.Parse(await request.Content!.ReadAsStringAsync());
                Assert.AreEqual("Do we have a loan device?", payload.RootElement.GetProperty("question").GetString());
                return Accepted(FirstJob);
            }

            Assert.AreEqual(HttpMethod.Get, request.Method);
            Assert.AreEqual($"/api/v1/ask/{FirstJob}", request.RequestUri!.AbsolutePath);
            Assert.AreEqual("Bearer", request.Headers.Authorization?.Scheme);
            Assert.AreEqual(PollToken, request.Headers.Authorization?.Parameter);
            return ++polls switch
            {
                1 => Result(FirstJob, "queued"),
                2 => Result(FirstJob, "running"),
                _ => Answered(FirstJob, "Check availability."),
            };
        });
        var model = CreateModel(http, "  Do we have a loan device?  ");

        await model.SubmitAskCommand.ExecuteAsync(null).WaitAsync(TimeSpan.FromSeconds(5));

        Assert.AreEqual(3, polls);
        Assert.AreEqual("Check availability.", model.AskAnswer);
        Assert.AreEqual("GUIDE-101 · v2.0 · Pickup", model.AskSources.Single().Label);
        Assert.IsFalse(model.IsAskPending);
        Assert.IsNull(model.AskError);
    }

    [TestMethod]
    [DataRow(true)]
    [DataRow(false)]
    public async Task ReplacingQuestionOrLeavingScreenIgnoresLatePoll(bool replace)
    {
        var pollStarted = new TaskCompletionSource<CancellationToken>(TaskCreationOptions.RunContinuationsAsynchronously);
        var lateResponse = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        var submissions = 0;
        using var http = CreateHttp((request, token) =>
        {
            if (request.Method == HttpMethod.Post)
                return Task.FromResult(Accepted(++submissions == 1 ? FirstJob : SecondJob));

            if (request.RequestUri!.AbsolutePath.EndsWith(FirstJob, StringComparison.Ordinal))
            {
                pollStarted.SetResult(token);
                return lateResponse.Task;
            }

            return Task.FromResult(Answered(SecondJob, "New answer."));
        });
        var model = CreateModel(http, "Original question");
        var original = model.SubmitAskCommand.ExecuteAsync(null);
        var originalPoll = await pollStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        Assert.IsTrue(model.IsAskPending);

        if (replace)
        {
            model.Question = "Next question";
            await model.SubmitAskCommand.ExecuteAsync(null);
        }
        else
        {
            model.NavigateCommand.Execute("Guides");
        }

        Assert.IsTrue(originalPoll.IsCancellationRequested);
        lateResponse.SetResult(Answered(FirstJob, "Outdated answer."));
        await original.WaitAsync(TimeSpan.FromSeconds(2));

        Assert.AreEqual(replace ? "New answer." : null, model.AskAnswer);
        Assert.IsFalse(model.IsAskPending);
        Assert.IsNull(model.AskError);
    }

    [TestMethod]
    public async Task ANewQuestionClearsThePreviousAnswerAndCitationsImmediately()
    {
        var nextSubmission = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        var submissions = 0;
        using var http = CreateHttp((request, _) => request.Method == HttpMethod.Post
            ? ++submissions == 1 ? Task.FromResult(Accepted(FirstJob)) : nextSubmission.Task
            : Task.FromResult(Answered(FirstJob, "Previous answer.")));
        var model = CreateModel(http, "First question");
        await model.SubmitAskCommand.ExecuteAsync(null);
        Assert.IsTrue(model.HasAskAnswer);

        model.Question = "Second question";
        var second = model.SubmitAskCommand.ExecuteAsync(null);

        Assert.IsTrue(model.IsAskPending);
        Assert.IsNull(model.AskAnswer);
        Assert.AreEqual(0, model.AskSources.Count);
        model.NavigateCommand.Execute("Customers");
        nextSubmission.SetResult(Accepted(SecondJob));
        await second.WaitAsync(TimeSpan.FromSeconds(2));
    }

    [TestMethod]
    public async Task AgreementCitationOpensTheOriginalPdfAndShowsItsPage()
    {
        using var http = CreateHttp((request, _) =>
        {
            if (request.Method == HttpMethod.Post)
                return Task.FromResult(Accepted(FirstJob));

            if (request.RequestUri!.AbsolutePath == $"/api/v1/ask/{FirstJob}")
            {
                return Task.FromResult(Json($$"""
                    {"job_id":"{{FirstJob}}","status":"answered","answer":"A loan is included.",
                    "sources":[{"kind":"agreement","source_id":"AGR-002","page_number":3,
                    "source_url":"/api/v1/agreements/AGR-002/pdf#page=3"}]}
                    """));
            }

            Assert.AreEqual("/api/v1/agreements/AGR-002/pdf", request.RequestUri.PathAndQuery);
            Assert.IsNull(request.Headers.Authorization);
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                { Content = new ByteArrayContent(Encoding.ASCII.GetBytes("%PDF-1.7\n% cited agreement")) });
        });
        var folder = Directory.CreateTempSubdirectory("company-brain-ask-");
        try
        {
            var model = CreateModel(http, "What does the agreement cover?");
            model.DocumentStore = new AgreementDocumentStore(folder.FullName);
            FileInfo? opened = null;
            model.OpenFile = file =>
            {
                opened = file;
                return Task.FromResult(true);
            };
            await model.SubmitAskCommand.ExecuteAsync(null);
            var citation = model.AskSources.Single();
            Assert.AreEqual("AGR-002 · page 3", citation.Label);

            await model.OpenAskCitationCommand.ExecuteAsync(citation);

            Assert.IsNotNull(opened);
            Assert.AreEqual("%PDF-1.7\n% cited agreement", await File.ReadAllTextAsync(opened.FullName));
            Assert.AreEqual("Ask", model.Section);
            Assert.IsNull(model.AskSourceError);
        }
        finally
        {
            folder.Delete(recursive: true);
        }
    }

    [TestMethod]
    [DataRow("inference_timeout", "The question timed out. Try again.")]
    [DataRow("model_unavailable", "The worker's model is unavailable. Try again when the worker is ready.")]
    public async Task WorkerFailureOffersRetryWithTheOriginalQuestion(string code, string message)
    {
        var submissions = 0;
        using var http = CreateHttp(async (request, _) =>
        {
            if (request.Method == HttpMethod.Post)
            {
                using var payload = JsonDocument.Parse(await request.Content!.ReadAsStringAsync());
                Assert.AreEqual("Can we arrange a loan?", payload.RootElement.GetProperty("question").GetString());
                return Accepted(++submissions == 1 ? FirstJob : SecondJob);
            }

            return submissions == 1
                ? Json($$"""{"job_id":"{{FirstJob}}","status":"failed","error_code":"{{code}}"}""")
                : Answered(SecondJob, "A loan is included.");
        });
        var model = CreateModel(http, "Can we arrange a loan?");
        await model.SubmitAskCommand.ExecuteAsync(null);
        Assert.AreEqual(message, model.AskError);
        Assert.IsFalse(model.IsAskPending);
        model.Question = "An unsent edit";

        await model.RetryAskCommand.ExecuteAsync(null);

        Assert.AreEqual("Can we arrange a loan?", model.Question);
        Assert.AreEqual("A loan is included.", model.AskAnswer);
        Assert.IsNull(model.AskError);
    }

    private static MainViewModel CreateModel(HttpClient http, string question) =>
        new(new ApiClient(http)) { Section = "Ask", Question = question };

    private static HttpResponseMessage Accepted(string id) =>
        Json($$"""{"job_id":"{{id}}","poll_token":"{{PollToken}}"}""", HttpStatusCode.Accepted);

    private static HttpResponseMessage Result(string id, string status) =>
        Json($$"""{"job_id":"{{id}}","status":"{{status}}"}""");

    private static HttpResponseMessage Answered(string id, string answer) =>
        Json($$"""
            {"job_id":"{{id}}","status":"answered","answer":"{{answer}}",
            "sources":[{"kind":"guide","source_id":"GUIDE-101","version":"2.0","heading":"Pickup",
            "source_url":"/api/v1/guides/GUIDE-101?version=2.0#pickup"}]}
            """);

    private static HttpResponseMessage Json(string content, HttpStatusCode status = HttpStatusCode.OK) => new(status)
    {
        Content = new StringContent(content, Encoding.UTF8, "application/json"),
    };

    private static HttpClient CreateHttp(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> send) =>
        new(new StubHandler(send)) { BaseAddress = new Uri(ApiSettings.DefaultBaseUrl) };

    private sealed class StubHandler(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> send)
        : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            send(request, cancellationToken);
    }
}
