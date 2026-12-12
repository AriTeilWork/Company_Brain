using Avalonia;
using Avalonia.Automation;
using Avalonia.Controls;
using Avalonia.Controls.Documents;
using Avalonia.Headless;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Threading;
using Avalonia.VisualTree;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;
using CompanyBrain.Client.Views;

namespace CompanyBrain.Client.Tests;

[TestClass]
[DoNotParallelize]
[TestCategory("UI")]
public sealed class DesktopUiTests
{
    private static HeadlessUnitTestSession _session = null!;

    [ClassInitialize]
    public static void Initialize(TestContext _) =>
        _session = HeadlessUnitTestSession.StartNew(typeof(UiTestAppBuilder));

    [ClassCleanup]
    public static Task Cleanup() => Task.Run(_session.Dispose);

    [TestMethod]
    [DataRow("Devices", typeof(DevicesView))]
    [DataRow("Customers", typeof(CustomersView))]
    [DataRow("Support guides", typeof(GuidesView))]
    [DataRow("Ask", typeof(AskView))]
    public Task SidebarShowsOnlyTheSelectedScreen(string name, Type viewType) => WithWindow((window, model) =>
    {
        var api = model.Api;
        model.Notice = "Previous screen notice";
        var button = Named<Button>(window, name);
        Click(window, button);

        var views = window.GetVisualDescendants().OfType<UserControl>()
            .Where(view => view is DevicesView or CustomersView or GuidesView or AskView).ToArray();
        Assert.AreEqual(4, views.Length);
        Assert.AreEqual(1, views.Count(view => view.IsEffectivelyVisible));
        Assert.IsTrue(views.Single(view => view.GetType() == viewType).IsEffectivelyVisible);
        Assert.IsTrue(button.Classes.Contains("active"));
        Assert.AreSame(api, model.Api);
        Assert.IsFalse(model.HasNotice);
    });

    [TestMethod]
    [DataRow("Devices", "Search devices", "LT-1028")]
    [DataRow("Customers", "Search customers", "West Quay")]
    [DataRow("Support guides", "Search support guides", "after hours")]
    [DataRow("Ask", "Question for Company Brain", "Where is the loan laptop?")]
    public Task TextInputUpdatesItsBoundValue(string screen, string field, string text) => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, screen));
        var input = Named<TextBox>(window, field);
        Assert.IsTrue(input.Focus());
        input.SelectAll();
        window.KeyTextInput(text);

        Assert.AreEqual(text, input.Text);
        Assert.AreEqual(text, screen switch
        {
            "Devices" => model.DeviceQuery,
            "Customers" => model.CustomerQuery,
            "Support guides" => model.GuideQuery,
            _ => model.Question,
        });
    });

    [TestMethod]
    public Task DevicesScreenStartsWithALookupPrompt() => WithWindow((window, model) =>
    {
        Assert.IsTrue(model.ShowDevicePrompt);
        Assert.IsFalse(Named<ListBox>(window, "Device results").IsEffectivelyVisible);
        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Enter an exact device ID to look up a laptop."));
    });

    [TestMethod]
    public Task RelatedRecordLinksNavigateInBothDirections() => WithWindow(SampleRecords, (window, model) =>
    {
        var tickets = model.DeviceTickets;
        Click(window, Named<Button>(window, "Look up device"));
        PumpUntil(() => model.CurrentDevice is not null && !model.IsDeviceLoading);
        PumpUntil(() => !tickets.IsTicketHistoryLoading);
        Assert.AreEqual("in_repair", model.CurrentDevice!.Status);
        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "EI-SAMPLE-1042"));
        Assert.AreEqual(2, tickets.TicketResults.Count);
        Assert.AreEqual("HD-230", tickets.TicketResults[0].TicketId);
        Assert.AreEqual("HD-218", tickets.TicketResults[1].TicketId);
        Click(window, VisibleTicketButton(window, "HD-230"));
        PumpUntil(() => tickets.CurrentTicket?.TicketId == "HD-230" && !tickets.IsTicketDetailLoading);
        Assert.AreEqual("open", tickets.CurrentTicket!.Status);
        Assert.AreEqual("Unresolved", tickets.CurrentTicket.ResolutionLabel);
        Assert.AreEqual("2026-11-20 15:30 UTC", tickets.CurrentTicket.OpenedAtUtcDisplay);
        Assert.IsFalse(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.Text?.Contains("TCK-2041", StringComparison.Ordinal) == true));

        Click(window, Named<Button>(window, "Device customer"));
        PumpUntil(() => model.CustomerDevices.Count == 2 && !model.IsCustomerDevicesLoading);
        PumpUntil(() => !model.CustomerTickets.IsTicketHistoryLoading);
        Assert.IsTrue(model.IsCustomers);
        Assert.AreEqual("West Quay Accounting", model.CurrentCustomer!.OrganisationName);

        var deviceLink = window.GetVisualDescendants().OfType<CustomersView>().Single()
            .GetVisualDescendants().OfType<Button>().Single(button => Equals(button.Tag, "LT-1043"));
        Click(window, deviceLink);
        PumpUntil(() => model.CurrentDevice?.DeviceId == "LT-1043" && !model.IsDeviceLoading);

        Assert.IsTrue(model.IsDevices);
        Assert.AreEqual("LT-1043", model.DeviceQuery);
        Assert.IsTrue(window.GetVisualDescendants().OfType<DevicesView>().Single().IsEffectivelyVisible);
    });

    [TestMethod]
    public Task AgreementRowsShowPeriodsAndOpenTheirOwnPdf() => WithWindow(SampleRecords, (window, model) =>
    {
        var documents = Path.Combine(Path.GetTempPath(), "CompanyBrainTests", Guid.NewGuid().ToString("N"));
        var opened = new List<FileInfo>();
        model.DocumentStore = new AgreementDocumentStore(documents);
        model.OpenFile = file =>
        {
            opened.Add(file);
            return Task.FromResult(true);
        };
        try
        {
            model.OpenCustomerCommand.Execute("CUST-002");
            PumpUntil(() => model.CustomerAgreements.Count == 2 && !model.IsCustomerAgreementsLoading);
            Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
                .Any(text => text.IsEffectivelyVisible && text.Text == "2026-01-01 – 2026-09-30"));

            Click(window, Named<Button>(window, "Open PDF AGR-002-2026A"));
            PumpUntil(() => opened.Count == 1 && !model.IsOpeningAgreementPdf);

            StringAssert.Contains(File.ReadAllText(opened[0].FullName), "AGR-002-2026A");
            Assert.IsNull(model.AgreementPdfError);
        }
        finally
        {
            if (Directory.Exists(documents))
                Directory.Delete(documents, recursive: true);
        }
    });

    [TestMethod]
    public Task CustomersViewShowsSearchPromptAndPaginationControls() => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, "Customers"));

        Assert.IsTrue(Named<TextBox>(window, "Search customers").IsEffectivelyVisible);
        Assert.IsFalse(Named<Button>(window, "Previous customer results page").IsEnabled);
        Assert.IsFalse(Named<Button>(window, "Next customer results page").IsEnabled);
        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Search by customer ID or organisation name."));
        Assert.IsNull(model.CurrentCustomer);
    });

    [TestMethod]
    public Task GuidesViewShowsSearchPromptAndPaginationControls() => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, "Support guides"));

        Assert.IsTrue(Named<TextBox>(window, "Search support guides").IsEffectivelyVisible);
        Assert.IsTrue(Named<Button>(window, "Search guides").IsEffectivelyVisible);
        Assert.IsFalse(Named<Button>(window, "Previous guide results page").IsEnabled);
        Assert.IsFalse(Named<Button>(window, "Next guide results page").IsEnabled);
        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Search by keyword to find a current support guide."));
        Assert.AreEqual("loan", model.GuideQuery);
    });

    [TestMethod]
    public Task InDocumentLinkScrollsToHeadingWithoutReloadingTheGuide() => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, "Support guides"));
        var guide = new GuideDetail("GUIDE-101", "Loan policy", "2.0", """
            # Loan policy

            [Jump to pickup](#pick%75p)

            ## Pickup
            """);
        model.CurrentGuide = guide;
        Dispatcher.UIThread.RunJobs();

        var view = window.GetVisualDescendants().OfType<GuidesView>().Single();
        var content = view.FindControl<StackPanel>("MarkdownContent")!;
        var blocks = ((StackPanel)content.Children.Single()).Children.OfType<TextBlock>().ToArray();
        var heading = blocks.Single(block => Equals(block.Tag, "pickup"));
        var link = blocks.SelectMany(block => block.Inlines?.OfType<InlineUIContainer>() ?? [])
            .Select(container => container.Child)
            .OfType<HyperlinkButton>()
            .Single();

        var scrollRequests = 0;
        heading.AddHandler(Control.RequestBringIntoViewEvent, (_, _) => scrollRequests++);
        for (var click = 1; click <= 2; click++)
        {
            link.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Dispatcher.UIThread.RunJobs();
            Assert.AreEqual(click, scrollRequests);
        }

        Assert.AreSame(guide, model.CurrentGuide);
        Assert.IsNull(model.GuideDetailError);
    });

    [TestMethod]
    public Task MarkdownRendererFormatsListsAndOnlyCreatesSafeLinkControls() => _session.Dispatch(() =>
    {
        const string markdown = """
            # Loan policy

            Use **bold**, *italic*, [after-hours](/api/v1/guides/GUIDE-103#after-hours), and
            [external](https://support.example.com).

            - Checklist item

            [local](file:///C:/private/guide.md)
            """;

        var rendered = GuideMarkdownRenderer.Render(markdown, _ => { });
        var paragraph = rendered.Content.Children.OfType<TextBlock>()
            .Single(text => text.Inlines?.OfType<Bold>().Any() == true);
        var inlines = paragraph.Inlines
            ?? throw new AssertFailedException("Expected inline paragraph content.");
        var links = inlines.OfType<InlineUIContainer>()
            .Select(container => container.Child)
            .OfType<HyperlinkButton>()
            .ToArray();

        Assert.IsTrue(rendered.Headings.ContainsKey("loan-policy"));
        Assert.IsTrue(inlines.OfType<Bold>().Any());
        Assert.IsTrue(inlines.OfType<Italic>().Any());
        Assert.AreEqual(2, links.Length);
        Assert.AreEqual("/api/v1/guides/GUIDE-103#after-hours", links[0].Tag);
        Assert.AreEqual("https://support.example.com", links[1].Tag);
        Assert.IsTrue(rendered.Content.Children.OfType<StackPanel>()
            .Any(list => list.Children.OfType<Grid>().Any()));
        Assert.IsFalse(rendered.Content.Children.OfType<TextBlock>()
            .SelectMany(text => text.Inlines?.OfType<InlineUIContainer>() ?? [])
            .Any(container => container.Child is HyperlinkButton button
                && Equals(button.Tag, "file:///C:/private/guide.md")));
    }, CancellationToken.None);

    [TestMethod]
    public Task AskDisplaysTheApiAnswerAndOpensItsCitedGuide() => WithWindow(request =>
    {
        return request.RequestUri!.PathAndQuery switch
        {
            "/api/v1/ask" when request.Method == HttpMethod.Post => Json(AskJob, System.Net.HttpStatusCode.Accepted),
            "/api/v1/ask/ae31be19-aac1-4f4d-8be3-71a7d716daa2" when request.Headers.Authorization?.Parameter == "poll-token" =>
                Json("""
                    {"job_id":"ae31be19-aac1-4f4d-8be3-71a7d716daa2","status":"answered","answer":"Check the pickup hours.",
                    "sources":[{"kind":"guide","source_id":"GUIDE-101","version":"2.0","heading":"Pickup","heading_anchor":"pickup",
                    "source_url":"/api/v1/guides/GUIDE-101?version=2.0#pickup"}]}
                    """),
            "/api/v1/guides/GUIDE-101?version=2.0" =>
                Json("""{"guide_id":"GUIDE-101","title":"Loan devices","version":"2.0","markdown_body":"## Pickup"}"""),
            _ => throw new AssertFailedException($"Unexpected request {request.RequestUri}"),
        };
    }, (window, model) =>
    {
        model.Question = "When can I pick up a loan device?";
        Click(window, Named<Button>(window, "Ask"));
        Click(window, Named<Button>(window, "Submit Ask question"));
        PumpUntil(() => model.HasAskAnswer);

        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Check the pickup hours."));
        var sourceLink = window.GetVisualDescendants().OfType<AskView>().Single()
            .GetVisualDescendants().OfType<Button>()
            .Single(button => button.Content is TextBlock label && label.Text == "GUIDE-101 · v2.0 · Pickup");
        Click(window, sourceLink);
        PumpUntil(() => model.GuideHeadingFragment == "pickup");

        Assert.AreEqual("Guides", model.Section);
        Assert.AreEqual("2.0", model.CurrentGuide?.Version);
    });

    [TestMethod]
    public Task AskTicketCitationOpensTheTicketCard() => WithWindow(request =>
    {
        return request.RequestUri!.PathAndQuery switch
        {
            "/api/v1/ask" when request.Method == HttpMethod.Post => Json(AskJob, System.Net.HttpStatusCode.Accepted),
            "/api/v1/ask/ae31be19-aac1-4f4d-8be3-71a7d716daa2" =>
                Json("""
                    {"job_id":"ae31be19-aac1-4f4d-8be3-71a7d716daa2","status":"answered",
                    "answer":"Ticket HD-218 has status resolved.",
                    "sources":[{"kind":"ticket","source_id":"HD-218","source_url":"/api/v1/tickets/HD-218"}]}
                    """),
            "/api/v1/tickets/HD-218" =>
                Json("""
                    {"ticket_id":"HD-218","customer_id":"CUST-002","device_id":"LT-1042","status":"resolved",
                    "title":"Laptop will not start","opened_at":"2026-11-13T14:05:00+02:00",
                    "description":"No startup screen.","resolution":"Replaced the dock cable."}
                    """),
            _ => throw new AssertFailedException($"Unexpected request {request.RequestUri}"),
        };
    }, (window, model) =>
    {
        model.Question = "HD-218 ticket status?";
        Click(window, Named<Button>(window, "Ask"));
        Click(window, Named<Button>(window, "Submit Ask question"));
        PumpUntil(() => model.HasAskAnswer);
        Assert.AreEqual("Ticket HD-218 has status resolved.", model.AskAnswer);

        var ask = window.GetVisualDescendants().OfType<AskView>().Single();
        var ticketPanel = ask.GetVisualDescendants().OfType<TicketDetailPanel>().Single();
        Assert.IsFalse(ticketPanel.IsEffectivelyVisible);
        var sourceLink = ask.GetVisualDescendants().OfType<Button>()
            .Single(button => button.IsEffectivelyVisible && button.Content is TextBlock label && label.Text == "HD-218");
        Click(window, sourceLink);
        PumpUntil(() => model.AskTicket.CurrentTicket?.TicketId == "HD-218");

        Assert.AreEqual("Ask", model.Section);
        Assert.IsTrue(ticketPanel.IsEffectivelyVisible);
        Assert.IsTrue(ticketPanel.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Replaced the dock cable."));

        Click(window, Named<Button>(window, "Devices"));
        Assert.IsNull(model.AskTicket.CurrentTicket);
        Assert.IsFalse(ticketPanel.IsEffectivelyVisible);
    });

    [TestMethod]
    public Task AskShowsRetryAfterFailureAndInsufficientEvidenceAfterRetry()
    {
        var submissions = 0;
        return WithWindow(request =>
        {
            if (request.Method == HttpMethod.Post)
            {
                return ++submissions == 1
                    ? Json("""{"detail":"Ask is disabled"}""", System.Net.HttpStatusCode.ServiceUnavailable)
                    : Json(AskJob, System.Net.HttpStatusCode.Accepted);
            }

            return Json("""{"job_id":"ae31be19-aac1-4f4d-8be3-71a7d716daa2","status":"insufficient_evidence"}""");
        }, (window, model) =>
        {
            model.Question = "What is the current stock?";
            Click(window, Named<Button>(window, "Ask"));
            Click(window, Named<Button>(window, "Submit Ask question"));
            PumpUntil(() => model.HasAskError);

            var retry = Named<Button>(window, "Retry Ask question");
            Assert.IsTrue(retry.IsEffectivelyVisible);
            Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
                .Any(text => text.IsEffectivelyVisible && text.Text == "Ask is disabled on this server."));
            Click(window, retry);
            PumpUntil(() => model.HasInsufficientAskEvidence);

            Assert.IsFalse(retry.IsEffectivelyVisible);
            Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
                .Any(text => text.IsEffectivelyVisible && text.Text == "There is not enough evidence to answer this question."));
            Assert.AreEqual(2, submissions);
        });
    }

    private const string AskJob = """{"job_id":"ae31be19-aac1-4f4d-8be3-71a7d716daa2","poll_token":"poll-token"}""";

    [TestMethod]
    public Task CaptionButtonsMaximizeRestoreMinimizeAndClose() => WithWindow((window, _) =>
    {
        Click(window, Named<Button>(window, "Maximize or restore window"));
        Assert.AreEqual(WindowState.Maximized, window.WindowState);
        Click(window, Named<Button>(window, "Maximize or restore window"));
        Assert.AreEqual(WindowState.Normal, window.WindowState);
        Click(window, Named<Button>(window, "Minimize window"));
        Assert.AreEqual(WindowState.Minimized, window.WindowState);
        window.WindowState = WindowState.Normal;
        Dispatcher.UIThread.RunJobs();

        var closed = false;
        window.Closed += (_, _) => closed = true;
        Click(window, Named<Button>(window, "Close window"));

        Assert.IsTrue(closed);
        Assert.IsFalse(window.IsVisible);
    });

    [TestMethod]
    public Task TitleBarDoubleClickMaximizesAndRightClickLeavesStateUnchanged() => WithWindow((window, _) =>
    {
        var titleBar = window.GetVisualDescendants().OfType<Grid>().Single(grid => grid.Height == 32);
        var point = titleBar.TranslatePoint(new Rect(titleBar.Bounds.Size).Center, window)!.Value;
        window.MouseDown(point, MouseButton.Right);
        window.MouseUp(point, MouseButton.Right);
        Assert.AreEqual(WindowState.Normal, window.WindowState);
        window.MouseDown(point, MouseButton.Left);
        window.MouseUp(point, MouseButton.Left);
        Assert.AreEqual(WindowState.Normal, window.WindowState);
        window.MouseDown(point, MouseButton.Left);
        window.MouseUp(point, MouseButton.Left);

        Assert.AreEqual(WindowState.Maximized, window.WindowState);
    });

    [TestMethod]
    public Task SidebarKeepsTicketHistoryAndDetailsWithTheirOwnRecord() => WithWindow(SampleRecords, (window, model) =>
    {
        Click(window, Named<Button>(window, "Look up device"));
        PumpUntil(() => model.DeviceTickets.TicketResults.Count == 2);
        Click(window, VisibleTicketButton(window, "HD-230"));
        PumpUntil(() => model.DeviceTickets.CurrentTicket?.TicketId == "HD-230");

        model.OpenCustomerCommand.Execute("CUST-003");
        PumpUntil(() => model.CurrentCustomer?.CustomerId == "CUST-003" && model.CustomerTickets.TicketResults.Count == 1);
        Click(window, VisibleTicketButton(window, "HD-210"));
        PumpUntil(() => model.CustomerTickets.CurrentTicket?.TicketId == "HD-210");

        Click(window, Named<Button>(window, "Devices"));

        Assert.AreEqual("LT-1042", model.CurrentDevice!.DeviceId);
        var deviceView = window.GetVisualDescendants().OfType<DevicesView>().Single();
        var deviceTickets = deviceView.GetVisualDescendants().OfType<Button>()
            .Where(button => button.IsEffectivelyVisible && button.Tag is string id && id.StartsWith("HD-", StringComparison.Ordinal))
            .Select(button => (string)button.Tag!).ToArray();
        CollectionAssert.AreEqual(new[] { "HD-230", "HD-218" }, deviceTickets);
        Assert.IsTrue(deviceView.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text == "Laptop stays off with an approved charger connected directly."));

        Click(window, Named<Button>(window, "Customers"));
        Assert.IsTrue(VisibleTicketButton(window, "HD-210").IsEffectivelyVisible);
        Assert.AreEqual("HD-210", model.CustomerTickets.CurrentTicket?.TicketId);
    });

    [TestMethod]
    public Task OpeningATicketScrollsItsDetailsIntoView() => WithWindow(request =>
    {
        if (request.RequestUri!.AbsolutePath != "/api/v1/devices/LT-1042/tickets")
            return SampleRecords(request);

        var ids = new[] { "HD-230" }.Concat(Enumerable.Range(1, 24).Select(number => $"HD-{number}"));
        var items = string.Join(",", ids.Select(id =>
            $$"""{"ticket_id":"{{id}}","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T15:30:00Z","title":"Example ticket","status":"open"}"""));
        return Json($$"""{"items":[{{items}}],"total":25,"limit":100,"offset":0}""");
    }, (window, model) =>
    {
        Click(window, Named<Button>(window, "Look up device"));
        PumpUntil(() => model.DeviceTickets.TicketResults.Count == 25);

        Click(window, VisibleTicketButton(window, "HD-230"));

        PumpUntil(() => model.DeviceTickets.CurrentTicket?.TicketId == "HD-230");
        var detail = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(text => text.IsEffectivelyVisible && text.Text == "Laptop stays off with an approved charger connected directly.");
        var scroll = detail.GetVisualAncestors().OfType<ScrollViewer>().First();
        PumpUntil(() => detail.TranslatePoint(default, scroll) is { } position
            && position.Y >= 0 && position.Y < scroll.Viewport.Height);
    });

    private static Button VisibleTicketButton(MainWindow window, string ticketId) => window.GetVisualDescendants()
        .OfType<Button>().Single(button => button.IsEffectivelyVisible && Equals(button.Tag, ticketId));

    private static Task WithWindow(Action<MainWindow, MainViewModel> check) =>
        WithWindow(new NoRequestsHandler(), check);

    private static Task WithWindow(
        Func<HttpRequestMessage, HttpResponseMessage> respond, Action<MainWindow, MainViewModel> check) =>
        WithWindow(new StubHandler(respond), check);

    private static Task WithWindow(HttpMessageHandler handler, Action<MainWindow, MainViewModel> check) => _session.Dispatch(() =>
    {
        using var http = new HttpClient(handler) { BaseAddress = new Uri(ApiSettings.DefaultBaseUrl) };
        var model = new MainViewModel(new ApiClient(http));
        var window = new MainWindow { DataContext = model };
        try
        {
            window.Show();
            Dispatcher.UIThread.RunJobs();
            check(window, model);
        }
        finally
        {
            window.Close();
        }
    }, CancellationToken.None);

    private static T Named<T>(MainWindow window, string name) where T : Control =>
        window.GetVisualDescendants().OfType<T>().Single(control => AutomationProperties.GetName(control) == name);

    private static Button ActionButton(MainWindow window, string text) =>
        window.GetVisualDescendants().OfType<Button>().Single(button => Equals(button.Content, text));

    private static void Click(MainWindow window, Control control)
    {
        control.BringIntoView();
        Dispatcher.UIThread.RunJobs();
        var point = control.TranslatePoint(new Rect(control.Bounds.Size).Center, window)!.Value;
        window.MouseDown(point, MouseButton.Left);
        window.MouseUp(point, MouseButton.Left);
        Dispatcher.UIThread.RunJobs();
    }

    private static void PumpUntil(Func<bool> condition)
    {
        var timeout = DateTime.UtcNow.AddSeconds(2);
        while (!condition() && DateTime.UtcNow < timeout)
        {
            Dispatcher.UIThread.RunJobs();
            Thread.Sleep(5);
        }

        Dispatcher.UIThread.RunJobs();
        Assert.IsTrue(condition(), "The record request did not complete in time.");
    }

    private static HttpResponseMessage Json(string body, System.Net.HttpStatusCode status = System.Net.HttpStatusCode.OK) => new(status)
    {
        Content = new StringContent(body, System.Text.Encoding.UTF8, "application/json"),
    };

    private static HttpResponseMessage SampleRecords(HttpRequestMessage request)
    {
        const string device = """
            "manufacturer":"Dell","model":"Latitude 5450","operating_system":"Windows 11 Pro","site":"Central Office"
            """;
        return request.RequestUri!.AbsolutePath switch
        {
            "/api/v1/devices/LT-1042" => Json($$$"""{"device_id":"LT-1042",{{{device}}},"serial_number":"EI-SAMPLE-1042","status":"in_repair","customer":{"customer_id":"CUST-002","organisation_name":"West Quay Accounting"}}"""),
            "/api/v1/devices/LT-1043" => Json($$$"""{"device_id":"LT-1043",{{{device}}},"serial_number":"EI-SAMPLE-1043","status":"in_use","customer":{"customer_id":"CUST-002","organisation_name":"West Quay Accounting"}}"""),
            "/api/v1/customers/CUST-002" => Json("""{"customer_id":"CUST-002","organisation_name":"West Quay Accounting","support_email":"it@westquay.example","site":"Central Office"}"""),
            "/api/v1/customers/CUST-003" => Json("""{"customer_id":"CUST-003","organisation_name":"Northside School","support_email":"it@example.test","site":"School"}"""),
            "/api/v1/customers/CUST-003/devices" => Json("""{"items":[],"total":0,"limit":100,"offset":0}"""),
            "/api/v1/customers/CUST-003/tickets" => Json("""{"items":[{"ticket_id":"HD-210","customer_id":"CUST-003","device_id":null,"opened_at":"2026-11-03T08:10:00Z","title":"Sign-in problem","status":"resolved"}],"total":1,"limit":100,"offset":0}"""),
            "/api/v1/tickets/HD-210" => Json("""{"ticket_id":"HD-210","customer_id":"CUST-003","device_id":null,"opened_at":"2026-11-03T08:10:00Z","title":"Sign-in problem","status":"resolved","description":"Account access failed","resolution":"Account access restored"}"""),
            "/api/v1/customers/CUST-002/devices" => Json($$"""{"items":[{"device_id":"LT-1042",{{device}},"serial_number":"EI-SAMPLE-1042","status":"in_repair"},{"device_id":"LT-1043",{{device}},"serial_number":"EI-SAMPLE-1043","status":"in_use"}],"total":2,"limit":100,"offset":0}"""),
            "/api/v1/devices/LT-1042/tickets" => Json("""{"items":[{"ticket_id":"HD-230","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T17:30:00+02:00","title":"Laptop fails on Friday evening","status":"open"},{"ticket_id":"HD-218","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-13T14:05:00+02:00","title":"Laptop will not start","status":"resolved"}],"total":2,"limit":100,"offset":0}"""),
            "/api/v1/devices/LT-1043/tickets" => Json("""{"items":[],"total":0,"limit":100,"offset":0}"""),
            "/api/v1/customers/CUST-002/tickets" => Json("""{"items":[{"ticket_id":"HD-230","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T17:30:00+02:00","title":"Laptop fails on Friday evening","status":"open"},{"ticket_id":"HD-218","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-13T14:05:00+02:00","title":"Laptop will not start","status":"resolved"}],"total":2,"limit":100,"offset":0}"""),
            "/api/v1/tickets/HD-230" => Json("""{"ticket_id":"HD-230","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T17:30:00+02:00","title":"Laptop fails on Friday evening","status":"open","description":"Laptop stays off with an approved charger connected directly.","resolution":null}"""),
            "/api/v1/customers/CUST-002/agreements" => Json("""{"items":[{"agreement_id":"AGR-002-2026B","customer_id":"CUST-002","title":"Premium IT support","support_plan":"Premium","valid_from":"2026-10-01","valid_until":"2027-09-30","pdf_url":"/api/v1/agreements/AGR-002-2026B/pdf"},{"agreement_id":"AGR-002-2026A","customer_id":"CUST-002","title":"Business IT support","support_plan":"Business","valid_from":"2026-01-01","valid_until":"2026-09-30","pdf_url":"/api/v1/agreements/AGR-002-2026A/pdf"}],"total":2,"limit":100,"offset":0}"""),
            "/api/v1/agreements/AGR-002-2026A/pdf" => new HttpResponseMessage(System.Net.HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(System.Text.Encoding.ASCII.GetBytes("%PDF-1.7\n% AGR-002-2026A\n%%EOF\n")),
            },
            _ => new HttpResponseMessage(System.Net.HttpStatusCode.NotFound),
        };
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(respond(request));
    }

    private sealed class NoRequestsHandler : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            throw new AssertFailedException("Creating and navigating the shell must not send an HTTP request.");
    }
}

internal static class UiTestAppBuilder
{
    public static AppBuilder BuildAvaloniaApp() => AppBuilder.Configure<App>()
        .WithInterFont()
        .UseHeadless(new AvaloniaHeadlessPlatformOptions());
}
