using System.Net;
using System.Text;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Tests;

[TestClass]
[DoNotParallelize]
public sealed class AgreementFeatureTests
{
    private const string WestQuay =
        """{"customer_id":"CUST-002","organisation_name":"West Quay Accounting","support_email":"it@westquay.example","site":"Central Office"}""";
    private const string Birchline =
        """{"customer_id":"CUST-001","organisation_name":"Birchline Design Studio","support_email":"it@birchline.example","site":"Studio Office"}""";
    private const string AgreementB =
        """{"agreement_id":"AGR-002-2026B","customer_id":"CUST-002","title":"Premium IT support","support_plan":"Premium","valid_from":"2026-10-01","valid_until":"2027-09-30","pdf_url":"/api/v1/agreements/AGR-002-2026B/pdf"}""";
    private const string AgreementA =
        """{"agreement_id":"AGR-002-2026A","customer_id":"CUST-002","title":"Business IT support","support_plan":"Business","valid_from":"2026-01-01","valid_until":"2026-09-30","pdf_url":"/api/v1/agreements/AGR-002-2026A/pdf"}""";

    private string _documents = null!;

    [TestInitialize]
    public void CreateDocumentFolder() =>
        _documents = Path.Combine(Path.GetTempPath(), "CompanyBrainTests", Guid.NewGuid().ToString("N"));

    [TestCleanup]
    public void DeleteDocumentFolder()
    {
        if (Directory.Exists(_documents))
            Directory.Delete(_documents, recursive: true);
    }

    [TestMethod]
    public async Task WestQuayShowsBothAgreementsWithTheirSourcePeriods()
    {
        using var http = CreateHttp(SampleApi);
        var model = CreateModel(http, _ => Task.FromResult(true));

        await model.LoadCustomerAsync("CUST-002");

        CollectionAssert.AreEqual(
            new[] { "AGR-002-2026B", "AGR-002-2026A" },
            model.CustomerAgreements.Select(agreement => agreement.AgreementId).ToArray());
        var older = model.CustomerAgreements[1];
        Assert.AreEqual("Business IT support", older.Title);
        Assert.AreEqual("Business", older.SupportPlan);
        Assert.AreEqual(new DateOnly(2026, 1, 1), older.ValidFrom);
        Assert.AreEqual(new DateOnly(2026, 9, 30), older.ValidUntil);
        Assert.AreEqual("2026-01-01 – 2026-09-30", older.ValidityPeriod);
        Assert.AreEqual("2026-10-01 – 2027-09-30", model.CustomerAgreements[0].ValidityPeriod);
        Assert.IsFalse(model.ShowCustomerAgreementsEmpty);
        Assert.AreEqual(4, model.CustomerDevices.Count);
    }

    [TestMethod]
    [DataRow(false)]
    [DataRow(true)]
    public async Task OlderAgreementOnTheSecondPageCanBeOpened(bool failSecondPage)
    {
        var pageSize = MainViewModel.CustomerAgreementLimit;
        var total = pageSize + 1;
        var firstPage = string.Join(",", Enumerable.Range(1, pageSize).Select(index =>
            AgreementB.Replace("AGR-002-2026B", $"AGR-{index:D3}", StringComparison.Ordinal)));
        var opened = new List<FileInfo>();
        using var http = CreateHttp(request => request.RequestUri!.PathAndQuery switch
        {
            var path when path == $"/api/v1/customers/CUST-002/agreements?limit={pageSize}&offset=0" =>
                Task.FromResult(Json(HttpStatusCode.OK,
                    $$"""{"items":[{{firstPage}}],"total":{{total}},"limit":{{pageSize}},"offset":0}""")),
            var path when path == $"/api/v1/customers/CUST-002/agreements?limit={pageSize}&offset={pageSize}" =>
                Task.FromResult(failSecondPage
                    ? Json(HttpStatusCode.InternalServerError, """{"detail":"boom"}""")
                    : Json(HttpStatusCode.OK,
                        $$"""{"items":[{{AgreementA}}],"total":{{total}},"limit":{{pageSize}},"offset":{{pageSize}}}""")),
            _ => SampleApi(request),
        });
        var model = CreateModel(http, file =>
        {
            opened.Add(file);
            return Task.FromResult(true);
        });

        await model.LoadCustomerAsync("CUST-002");
        if (failSecondPage)
        {
            Assert.IsTrue(model.HasCustomerAgreementsError);
            Assert.AreEqual(0, model.CustomerAgreements.Count);
            Assert.AreEqual(4, model.CustomerDevices.Count);
            failSecondPage = false;
            await model.RetryCustomerAgreementsCommand.ExecuteAsync(null);
        }

        Assert.IsNull(model.CustomerAgreementsError);
        Assert.AreEqual(total, model.CustomerAgreements.Count);
        var older = model.CustomerAgreements[^1];
        Assert.AreEqual("AGR-002-2026A", older.AgreementId);
        await model.OpenAgreementPdfCommand.ExecuteAsync(older);
        CollectionAssert.AreEqual(Pdf(older.AgreementId), File.ReadAllBytes(opened.Single().FullName));
    }

    [TestMethod]
    public async Task EachOpenPdfActionOpensItsOwnDocument()
    {
        var opened = new List<FileInfo>();
        using var http = CreateHttp(SampleApi);
        var model = CreateModel(http, file =>
        {
            opened.Add(file);
            return Task.FromResult(true);
        });
        await model.LoadCustomerAsync("CUST-002");

        await model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[1]);
        await model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[0]);

        Assert.AreEqual(2, opened.Count);
        CollectionAssert.AreEqual(Pdf("AGR-002-2026A"), File.ReadAllBytes(opened[0].FullName));
        CollectionAssert.AreEqual(Pdf("AGR-002-2026B"), File.ReadAllBytes(opened[1].FullName));
        StringAssert.StartsWith(opened[0].Name, "AGR-002-2026A-");
        Assert.AreEqual(".pdf", opened[0].Extension);
        Assert.AreEqual(Path.GetFullPath(_documents), opened[0].Directory!.Parent!.FullName);
        Assert.AreEqual(opened[0].DirectoryName, opened[1].DirectoryName);
        Assert.IsNull(model.AgreementPdfError);
        Assert.IsFalse(model.IsOpeningAgreementPdf);
    }

    [TestMethod]
    public async Task SwitchingCustomerDuringDownloadNeverOpensTheOldDocument()
    {
        var started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var release = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        var opened = 0;
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/pdf", StringComparison.Ordinal))
            {
                started.TrySetResult();
                return release.Task;
            }

            return SampleApi(request);
        });
        var model = CreateModel(http, _ =>
        {
            opened++;
            return Task.FromResult(true);
        });
        await model.LoadCustomerAsync("CUST-002");

        var opening = model.OpenAgreementPdfAsync(model.CustomerAgreements[0]);
        await started.Task.WaitAsync(TimeSpan.FromSeconds(2));
        Assert.AreEqual("AGR-002-2026B", model.OpeningAgreementId);
        await model.LoadCustomerAsync("CUST-001");
        release.SetResult(PdfResponse("AGR-002-2026B"));
        await opening;

        Assert.AreEqual(0, opened);
        Assert.AreEqual("CUST-001", model.CurrentCustomer!.CustomerId);
        Assert.IsNull(model.OpeningAgreementId);
        Assert.IsNull(model.AgreementPdfError);
        Assert.IsFalse(Directory.Exists(_documents) && Directory.EnumerateFiles(_documents, "*", SearchOption.AllDirectories).Any());
    }

    [TestMethod]
    public async Task ViewerFailureAfterSwitchDoesNotEscapeTheCommand()
    {
        var started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var viewer = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp(SampleApi);
        var model = CreateModel(http, _ =>
        {
            started.SetResult();
            return viewer.Task;
        });
        await model.LoadCustomerAsync("CUST-002");

        var opening = model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[0]);
        await started.Task.WaitAsync(TimeSpan.FromSeconds(2));
        await model.LoadCustomerAsync("CUST-001");
        viewer.SetException(new InvalidOperationException("no launcher"));
        await opening;

        Assert.AreEqual("CUST-001", model.CurrentCustomer!.CustomerId);
        Assert.IsNull(model.AgreementPdfError);
        Assert.IsFalse(model.IsOpeningAgreementPdf);
    }

    [TestMethod]
    public async Task ARowThatIsNotOnScreenIsNotDownloaded()
    {
        var pdfRequests = 0;
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/pdf", StringComparison.Ordinal))
                pdfRequests++;
            return SampleApi(request);
        });
        var model = CreateModel(http, _ => Task.FromResult(true));
        await model.LoadCustomerAsync("CUST-002");
        var oldRow = model.CustomerAgreements[0];
        await model.LoadCustomerAsync("CUST-001");

        await model.OpenAgreementPdfAsync(oldRow);

        Assert.AreEqual(0, pdfRequests);
        Assert.IsNull(model.AgreementPdfError);
    }

    [TestMethod]
    public async Task FailedDownloadShowsAnErrorAndRetryOpensTheSameAgreement()
    {
        var failNext = true;
        var opened = new List<FileInfo>();
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/pdf", StringComparison.Ordinal) && failNext)
            {
                failNext = false;
                return Task.FromResult(Json(HttpStatusCode.InternalServerError, """{"detail":"boom"}"""));
            }

            return SampleApi(request);
        });
        var model = CreateModel(http, file =>
        {
            opened.Add(file);
            return Task.FromResult(true);
        });
        await model.LoadCustomerAsync("CUST-002");

        await model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[1]);

        Assert.AreEqual(
            "Could not open AGR-002-2026A: The agreement document service encountered an error. Try again later.",
            model.AgreementPdfError);
        Assert.AreEqual(0, opened.Count);
        Assert.AreEqual("CUST-002", model.CurrentCustomer!.CustomerId);
        Assert.AreEqual(2, model.CustomerAgreements.Count);

        await model.RetryAgreementPdfCommand.ExecuteAsync(null);

        Assert.IsNull(model.AgreementPdfError);
        CollectionAssert.AreEqual(Pdf("AGR-002-2026A"), File.ReadAllBytes(opened.Single().FullName));
    }

    [TestMethod]
    [DataRow("not-pdf", "Could not open AGR-002-2026B: the service did not return a PDF document.")]
    [DataRow("missing", "Could not open AGR-002-2026B: the PDF was not found.")]
    [DataRow("viewer", "Could not open AGR-002-2026B: no PDF viewer could open the document.")]
    [DataRow("viewer-throws", "Could not open AGR-002-2026B: the PDF viewer failed: no launcher")]
    public async Task OpenFailuresAreReportedAndLeaveTheScreenUsable(string failure, string message)
    {
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/pdf", StringComparison.Ordinal))
            {
                if (failure == "not-pdf")
                    return Task.FromResult(Json(HttpStatusCode.OK, """{"not":"a pdf"}"""));
                if (failure == "missing")
                    return Task.FromResult(Json(HttpStatusCode.NotFound, """{"detail":"Agreement not found"}"""));
            }

            return SampleApi(request);
        });
        var model = CreateModel(http, _ => failure switch
        {
            "viewer" => Task.FromResult(false),
            "viewer-throws" => throw new InvalidOperationException("no launcher"),
            _ => Task.FromResult(true),
        });
        await model.LoadCustomerAsync("CUST-002");

        await model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[0]);

        Assert.AreEqual(message, model.AgreementPdfError);
        Assert.IsTrue(model.HasAgreementPdfError);
        Assert.IsFalse(model.IsOpeningAgreementPdf);
        Assert.AreEqual(2, model.CustomerAgreements.Count);
    }

    [TestMethod]
    public async Task AgreementListFailureKeepsLaptopsAndCanBeRetried()
    {
        var failAgreements = true;
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/agreements", StringComparison.Ordinal) && failAgreements)
                return Task.FromResult(Json(HttpStatusCode.InternalServerError, """{"detail":"boom"}"""));
            return SampleApi(request);
        });
        var model = CreateModel(http, _ => Task.FromResult(true));

        await model.LoadCustomerAsync("CUST-002");

        Assert.AreEqual("The agreement service encountered an error. Try again later.", model.CustomerAgreementsError);
        Assert.AreEqual(4, model.CustomerDevices.Count);
        Assert.IsFalse(model.ShowCustomerAgreementsEmpty);

        failAgreements = false;
        await model.RetryCustomerAgreementsCommand.ExecuteAsync(null);

        Assert.IsNull(model.CustomerAgreementsError);
        Assert.AreEqual(2, model.CustomerAgreements.Count);
    }

    [TestMethod]
    public async Task CustomerWithoutAgreementsShowsTheEmptyState()
    {
        using var http = CreateHttp(SampleApi);
        var model = CreateModel(http, _ => Task.FromResult(true));

        await model.LoadCustomerAsync("CUST-001");

        Assert.AreEqual(0, model.CustomerAgreements.Count);
        Assert.IsTrue(model.ShowCustomerAgreementsEmpty);
    }

    [TestMethod]
    public async Task UnknownCustomerClearsOldAgreementsAndPdfErrors()
    {
        using var http = CreateHttp(SampleApi);
        var model = CreateModel(http, _ => Task.FromResult(false));
        await model.LoadCustomerAsync("CUST-002");
        await model.OpenAgreementPdfCommand.ExecuteAsync(model.CustomerAgreements[0]);
        Assert.IsTrue(model.HasAgreementPdfError);

        await model.LoadCustomerAsync("CUST-999");

        Assert.AreEqual(0, model.CustomerAgreements.Count);
        Assert.IsNull(model.AgreementPdfError);
        Assert.IsFalse(model.ShowCustomerAgreementsEmpty);
    }

    [TestMethod]
    [DataRow("AGR-002-2026B", "AGR-002-2026B")]
    [DataRow("../../evil", "______evil")]
    [DataRow("C:\\temp\\x.exe", "C__temp_x_exe")]
    [DataRow("", "agreement")]
    public void DocumentNamesAreSafe(string agreementId, string expected) =>
        Assert.AreEqual(expected, AgreementDocumentStore.SafeFileName(agreementId));

    [TestMethod]
    public void OldDocumentsAreCleanedUpAndNewOnesStayInTheInstanceFolder()
    {
        var store = new AgreementDocumentStore(_documents);
        var old = store.Save("AGR-OLD", Pdf("AGR-OLD"));
        File.SetLastWriteTimeUtc(old.FullName, DateTime.UtcNow - TimeSpan.FromDays(2));

        var fresh = store.Save("../AGR-NEW", Pdf("AGR-NEW"));

        Assert.IsFalse(File.Exists(old.FullName));
        Assert.IsTrue(File.Exists(fresh.FullName));
        Assert.AreEqual(store.DirectoryPath, fresh.DirectoryName);
        Assert.AreEqual(Path.GetFullPath(_documents), Path.GetDirectoryName(store.DirectoryPath));

        store.DeleteAll();
        Assert.IsFalse(File.Exists(fresh.FullName));
        Assert.IsFalse(Directory.Exists(store.DirectoryPath));
    }

    [TestMethod]
    public void ExitingOneInstanceKeepsAnotherInstancesDocuments()
    {
        var first = new AgreementDocumentStore(_documents);
        var second = new AgreementDocumentStore(_documents);
        var firstFile = first.Save("AGR-002-2026A", Pdf("AGR-002-2026A"));
        var secondFile = second.Save("AGR-002-2026B", Pdf("AGR-002-2026B"));

        first.DeleteAll();

        Assert.IsFalse(File.Exists(firstFile.FullName));
        Assert.IsTrue(File.Exists(secondFile.FullName));
        Assert.AreNotEqual(first.DirectoryPath, second.DirectoryPath);
    }

    [TestMethod]
    public void OnlyOldFilesAreRemovedFromOtherInstanceFolders()
    {
        var crashed = new AgreementDocumentStore(_documents);
        var running = new AgreementDocumentStore(_documents);
        var abandoned = crashed.Save("AGR-OLD", Pdf("AGR-OLD"));
        File.SetLastWriteTimeUtc(abandoned.FullName, DateTime.UtcNow - TimeSpan.FromDays(2));
        var recent = running.Save("AGR-RECENT", Pdf("AGR-RECENT"));

        new AgreementDocumentStore(_documents).Save("AGR-NEW", Pdf("AGR-NEW"));

        Assert.IsFalse(File.Exists(abandoned.FullName));
        Assert.IsFalse(Directory.Exists(crashed.DirectoryPath));
        Assert.IsTrue(File.Exists(recent.FullName));
    }

    [TestMethod]
    public void DefaultFolderIsPerUserAppDataNotSharedTemp()
    {
        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var store = new AgreementDocumentStore();

        Assert.AreEqual(Path.GetFullPath(Path.Combine(localAppData, "CompanyBrain", "agreements")), store.RootPath);
        Assert.AreEqual(store.RootPath, Path.GetDirectoryName(store.DirectoryPath));
    }

    [TestMethod]
    public void OnUnixFoldersAndFilesAreReadableOnlyByTheCurrentUser()
    {
        if (OperatingSystem.IsWindows())
        {
            Assert.Inconclusive("Unix permissions; on Windows the per-user AppData folder is private.");
            return;
        }

        var store = new AgreementDocumentStore(_documents);
        var file = store.Save("AGR-002-2026B", Pdf("AGR-002-2026B"));

        const UnixFileMode Private = UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute;
        Assert.AreEqual(Private, File.GetUnixFileMode(store.RootPath));
        Assert.AreEqual(Private, File.GetUnixFileMode(store.DirectoryPath));
        Assert.AreEqual(UnixFileMode.UserRead | UnixFileMode.UserWrite, File.GetUnixFileMode(file.FullName));
    }

    [TestMethod]
    public async Task ApiClientDownloadsBytesAndMapsErrors()
    {
        string? accept = null;
        using var http = CreateHttp(request =>
        {
            accept = request.Headers.Accept.Single().MediaType;
            return request.RequestUri!.AbsolutePath.EndsWith("/AGR-1/pdf", StringComparison.Ordinal)
                ? Task.FromResult(PdfResponse("AGR-1"))
                : Task.FromResult(Json(HttpStatusCode.NotFound, """{"detail":"Agreement not found"}"""));
        });
        var api = new ApiClient(http);

        CollectionAssert.AreEqual(Pdf("AGR-1"), await api.GetBytesAsync("agreements/AGR-1/pdf", "application/pdf"));
        Assert.AreEqual("application/pdf", accept);
        var error = await Assert.ThrowsAsync<ApiException>(() => api.GetBytesAsync("agreements/AGR-2/pdf", "application/pdf"));
        Assert.AreEqual(ApiErrorKind.NotFound, error.Kind);
        await Assert.ThrowsAsync<ArgumentException>(() => api.GetBytesAsync("/agreements/AGR-1/pdf", "application/pdf"));
    }

    private MainViewModel CreateModel(HttpClient http, Func<FileInfo, Task<bool>> openFile) =>
        new(new ApiClient(http))
        {
            DocumentStore = new AgreementDocumentStore(_documents),
            OpenFile = openFile,
        };

    private static Task<HttpResponseMessage> SampleApi(HttpRequestMessage request)
    {
        var path = request.RequestUri!.AbsolutePath;
        var response = path switch
        {
            "/api/v1/customers/CUST-002" => Json(HttpStatusCode.OK, WestQuay),
            "/api/v1/customers/CUST-001" => Json(HttpStatusCode.OK, Birchline),
            "/api/v1/customers/CUST-002/devices" => Json(HttpStatusCode.OK, DeviceList(4)),
            "/api/v1/customers/CUST-001/devices" => Json(HttpStatusCode.OK, DeviceList(0)),
            "/api/v1/customers/CUST-002/agreements" => Json(HttpStatusCode.OK,
                $$"""{"items":[{{AgreementB}},{{AgreementA}}],"total":2,"limit":100,"offset":0}"""),
            "/api/v1/customers/CUST-001/agreements" => Json(HttpStatusCode.OK,
                """{"items":[],"total":0,"limit":100,"offset":0}"""),
            "/api/v1/agreements/AGR-002-2026A/pdf" => PdfResponse("AGR-002-2026A"),
            "/api/v1/agreements/AGR-002-2026B/pdf" => PdfResponse("AGR-002-2026B"),
            _ => Json(HttpStatusCode.NotFound, """{"detail":"Not found"}"""),
        };
        return Task.FromResult(response);
    }

    private static string DeviceList(int count)
    {
        var items = Enumerable.Range(1, count).Select(index =>
            $$"""{"device_id":"LT-104{{index}}","manufacturer":"Dell","model":"Latitude 5450","serial_number":"EI-SAMPLE-104{{index}}","operating_system":"Windows 11 Pro","site":"Central Office","status":"active"}""");
        return $$"""{"items":[{{string.Join(",", items)}}],"total":{{count}},"limit":100,"offset":0}""";
    }

    // Each agreement gets distinct bytes, so a test can tell the documents apart.
    private static byte[] Pdf(string agreementId) => Encoding.ASCII.GetBytes($"%PDF-1.7\n% {agreementId}\n%%EOF\n");

    private static HttpResponseMessage PdfResponse(string agreementId)
    {
        var response = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(Pdf(agreementId)) };
        response.Content.Headers.ContentType = new("application/pdf");
        return response;
    }

    private static HttpClient CreateHttp(Func<HttpRequestMessage, Task<HttpResponseMessage>> send) =>
        new(new StubHandler(send)) { BaseAddress = new Uri("https://records.example/api/v1/") };

    private static HttpResponseMessage Json(HttpStatusCode status, string body) => new(status)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    private sealed class StubHandler(Func<HttpRequestMessage, Task<HttpResponseMessage>> send) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken cancellationToken) => send(request);
    }
}
