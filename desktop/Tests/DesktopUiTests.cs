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
            "Support guides" => model.GuideQuery,
            _ => model.Question,
        });
    });

    [TestMethod]
    public Task SelectingAnotherDeviceUpdatesDetailsAndHidesTheMissingTicketLink() => WithWindow((window, model) =>
    {
        var results = Named<ListBox>(window, "Device results");
        var view = window.GetVisualDescendants().OfType<DevicesView>().Single();
        var ticketLink = view.GetVisualDescendants().OfType<Button>()
            .Single(button => button.Classes.Contains("link") && Equals(button.CommandParameter, "Tickets"));
        Assert.IsTrue(ticketLink.IsEffectivelyVisible);
        Click(window, results.ContainerFromIndex(1)!);

        Assert.AreEqual(model.Devices[1], results.SelectedItem);
        Assert.AreEqual(model.Devices[1], model.SelectedDevice);
        Assert.IsFalse(ticketLink.IsEffectivelyVisible);
        Assert.IsTrue(view.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.Text == model.Devices[1].SerialNumber));
    });

    [TestMethod]
    public Task RelatedRecordLinksNavigateInBothDirections() => WithWindow((window, model) =>
    {
        Click(window, ActionButton(window, "Open customer"));
        Assert.IsTrue(model.IsCustomers);

        var deviceLink = window.GetVisualDescendants().OfType<CustomersView>().Single()
            .GetVisualDescendants().OfType<Button>().Single(button => Equals(button.CommandParameter, "Devices"));
        Click(window, deviceLink);

        Assert.IsTrue(model.IsDevices);
        Assert.IsTrue(window.GetVisualDescendants().OfType<DevicesView>().Single().IsEffectivelyVisible);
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
    [DataRow("[1] Premium IT support agreement", "Customers")]
    [DataRow("[3] Loan device policy", "Guides")]
    public Task AskSourceLinksOpenTheRelatedScreen(string text, string section) => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, "Ask"));
        var sourceLink = window.GetVisualDescendants().OfType<AskView>().Single()
            .GetVisualDescendants().OfType<Button>()
            .Single(button => button.Content is TextBlock label && label.Text == text);
        Click(window, sourceLink);

        Assert.AreEqual(section, model.Section);
    });

    [TestMethod]
    [DataRow("Devices", "Search", "Search is a placeholder")]
    [DataRow("Devices", "Tickets", "Ticket details are a placeholder")]
    [DataRow("Customers", "PDF", "document preview placeholder")]
    [DataRow("Ask", "Ask", "sample answer")]
    public Task PlaceholderActionsShowADismissibleNotice(string screen, string action, string expected) => WithWindow((window, model) =>
    {
        Click(window, Named<Button>(window, screen));
        var button = window.GetVisualDescendants().OfType<Button>()
            .First(candidate => candidate.IsEffectivelyVisible && candidate.Command == model.PlaceholderCommand
                && Equals(candidate.CommandParameter, action));
        Click(window, button);

        Assert.IsTrue(model.HasNotice);
        Assert.IsTrue(window.GetVisualDescendants().OfType<TextBlock>()
            .Any(text => text.IsEffectivelyVisible && text.Text?.Contains(expected) == true));
        Click(window, ActionButton(window, "Dismiss"));

        Assert.IsFalse(model.HasNotice);
        Assert.IsFalse(ActionButton(window, "Dismiss").IsEffectivelyVisible);
    });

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

    private static Task WithWindow(Action<MainWindow, MainViewModel> check) => _session.Dispatch(() =>
    {
        using var http = new HttpClient(new NoRequestsHandler()) { BaseAddress = new Uri(ApiSettings.DefaultBaseUrl) };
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
