using System.Net;
using System.Text;
using System.Text.Json;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Tests;

[TestClass]
[DoNotParallelize]
public sealed class TicketFeatureTests
{
    [TestMethod]
    public async Task DeviceHistoryIsNewestFirstAndTicketDetailsMatchFromBothParents()
    {
        var requests = new List<string>();
        using var http = CreateHttp(request =>
        {
            var path = request.RequestUri!.PathAndQuery;
            requests.Add(path);
            return path switch
            {
                "/api/v1/devices/LT-1042" => Json(HttpStatusCode.OK, DeviceJson("LT-1042")),
                "/api/v1/devices/LT-1042/tickets?limit=100&offset=0" => Json(HttpStatusCode.OK,
                    """{"items":[{"ticket_id":"HD-230","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T17:30:00+02:00","title":"Laptop fails on Friday evening","status":"open"},{"ticket_id":"HD-218","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-13T14:05:00+02:00","title":"Laptop will not start","status":"resolved"}],"total":2,"limit":100,"offset":0}"""),
                "/api/v1/customers/CUST-002" => Json(HttpStatusCode.OK, CustomerJson("CUST-002")),
                "/api/v1/customers/CUST-002/devices?limit=100&offset=0" => Json(HttpStatusCode.OK,
                    """{"items":[],"total":0,"limit":100,"offset":0}"""),
                "/api/v1/customers/CUST-002/tickets?limit=100&offset=0" => Json(HttpStatusCode.OK,
                    """{"items":[{"ticket_id":"HD-218","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-13T14:05:00+02:00","title":"Laptop will not start","status":"resolved"}],"total":1,"limit":100,"offset":0}"""),
                "/api/v1/tickets/HD-230" => Json(HttpStatusCode.OK,
                    TicketJson("HD-230", "LT-1042", "open", null, "Laptop stays off and no loan unit has been allocated.")),
                "/api/v1/tickets/HD-218" => Json(HttpStatusCode.OK,
                    TicketJson("HD-218", "LT-1042", "resolved", "A replacement dock cable resolved the original issue.", "No startup screen and no charging light.")),
                _ => Json(HttpStatusCode.NotFound, """{"detail":"Not found"}"""),
            };
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT-1042");
        await WaitUntilAsync(() => !model.IsTicketHistoryLoading);

        CollectionAssert.AreEqual(new[] { "HD-230", "HD-218" },
            model.TicketResults.Select(ticket => ticket.TicketId).ToArray());
        Assert.AreEqual("2 tickets", model.TicketHistoryCountLabel);

        await model.OpenTicketCommand.ExecuteAsync("HD-230");
        Assert.AreEqual("open", model.CurrentTicket!.Status);
        Assert.AreEqual("Unresolved", model.CurrentTicket.ResolutionLabel);
        Assert.AreEqual("2026-11-20 15:30 UTC", model.CurrentTicket.OpenedAtUtcDisplay);

        await model.OpenTicketCommand.ExecuteAsync("HD-218");
        var deviceEntry = model.CurrentTicket!;
        Assert.AreEqual("resolved", deviceEntry.Status);
        Assert.AreEqual("A replacement dock cable resolved the original issue.", deviceEntry.Resolution);

        await model.LoadCustomerAsync("CUST-002");
        await WaitUntilAsync(() => !model.IsTicketHistoryLoading);
        await model.OpenTicketCommand.ExecuteAsync("HD-218");

        Assert.AreEqual(deviceEntry.TicketId, model.CurrentTicket!.TicketId);
        Assert.AreEqual(deviceEntry.Description, model.CurrentTicket.Description);
        Assert.AreEqual(deviceEntry.Resolution, model.CurrentTicket.Resolution);
        Assert.AreEqual(2, requests.Count(path => path == "/api/v1/tickets/HD-218"));
    }

    [TestMethod]
    public async Task CustomerHistoryIsIsolatedAndNullDeviceDisplaysWithoutALaptopAction()
    {
        using var http = CreateHttp(request => request.RequestUri!.PathAndQuery switch
        {
            "/api/v1/customers/CUST-003" => Json(HttpStatusCode.OK, CustomerJson("CUST-003")),
            "/api/v1/customers/CUST-003/devices?limit=100&offset=0" => Json(HttpStatusCode.OK,
                """{"items":[],"total":0,"limit":100,"offset":0}"""),
            "/api/v1/customers/CUST-003/tickets?limit=100&offset=0" => Json(HttpStatusCode.OK,
                """{"items":[{"ticket_id":"HD-210","customer_id":"CUST-003","device_id":null,"opened_at":"2026-11-03T10:10:00+02:00","title":"Sign-in problem after a phone change","status":"resolved"}],"total":1,"limit":100,"offset":0}"""),
            "/api/v1/tickets/HD-210" => Json(HttpStatusCode.OK,
                TicketJson("HD-210", null, "resolved", "Account support restored access after identity verification.", "Employee could not use their previous authentication method.")),
            _ => Json(HttpStatusCode.NotFound, """{"detail":"Not found"}"""),
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadCustomerAsync("CUST-003");
        await WaitUntilAsync(() => !model.IsTicketHistoryLoading);

        Assert.AreEqual("HD-210", model.TicketResults.Single().TicketId);
        await model.OpenTicketCommand.ExecuteAsync("HD-210");

        Assert.IsFalse(model.CurrentTicket!.HasDevice);
        Assert.AreEqual("No associated laptop", model.CurrentTicket.DeviceLabel);
        Assert.AreEqual("CUST-003", model.CurrentTicket.CustomerId);
        Assert.AreEqual("Account support restored access after identity verification.", model.CurrentTicket.Resolution);
    }

    [TestMethod]
    public async Task ChangingDeviceClearsHistoryAndIgnoresLateParentResponse()
    {
        var oldHistoryStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseOldHistory = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp(request =>
        {
            var path = request.RequestUri!.PathAndQuery;
            if (path == "/api/v1/devices/LT-1042/tickets?limit=100&offset=0")
            {
                oldHistoryStarted.SetResult();
                return releaseOldHistory.Task;
            }

            if (path == "/api/v1/devices/LT-1042" || path == "/api/v1/devices/LT-1043")
                return Task.FromResult(Json(HttpStatusCode.OK, DeviceJson(path.EndsWith("1042", StringComparison.Ordinal) ? "LT-1042" : "LT-1043")));

            if (path == "/api/v1/devices/LT-1043/tickets?limit=100&offset=0")
                return Task.FromResult(Json(HttpStatusCode.OK,
                    """{"items":[],"total":0,"limit":100,"offset":0}"""));

            return Task.FromResult(Json(HttpStatusCode.NotFound, """{"detail":"Not found"}"""));
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT-1042");
        await oldHistoryStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        await model.LoadDeviceAsync("LT-1043");
        await WaitUntilAsync(() => !model.IsTicketHistoryLoading && model.CurrentDevice?.DeviceId == "LT-1043");
        releaseOldHistory.SetResult(Json(HttpStatusCode.OK,
            """{"items":[{"ticket_id":"OLD","customer_id":"CUST-002","device_id":"LT-1042","opened_at":"2026-11-20T17:30:00+02:00","title":"Old parent ticket","status":"open"}],"total":1,"limit":100,"offset":0}"""));
        await Task.Delay(20);

        Assert.AreEqual("Tickets for LT-1043", model.TicketHistoryTitle);
        Assert.AreEqual(0, model.TicketResults.Count);
        Assert.AreEqual(0, model.TicketHistoryTotal);
    }

    [TestMethod]
    public async Task TicketHistoryNetworkFailureIsVisible()
    {
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath == "/api/v1/devices/LT-1042")
                return Task.FromResult(Json(HttpStatusCode.OK, DeviceJson("LT-1042")));
            return Task.FromResult(Json(HttpStatusCode.InternalServerError, """{"detail":"database unavailable"}"""));
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT-1042");
        await WaitUntilAsync(() => model.TicketHistoryError is not null);

        Assert.AreEqual("The ticket service encountered an error. Try again later.", model.TicketHistoryError);
        Assert.IsFalse(model.IsTicketHistoryLoading);
        Assert.AreEqual(0, model.TicketResults.Count);
    }

    [TestMethod]
    public async Task MissingTicketReplacesOldDetailsWithNotFoundState()
    {
        using var http = CreateHttp(request => request.RequestUri!.AbsolutePath switch
        {
            "/api/v1/tickets/HD-218" => Json(HttpStatusCode.OK,
                TicketJson("HD-218", "LT-1042", "resolved", "Fixed the dock cable.", "Laptop would not start.")),
            _ => Json(HttpStatusCode.NotFound, """{"detail":"Ticket not found"}"""),
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.OpenTicketCommand.ExecuteAsync("HD-218");
        Assert.IsNotNull(model.CurrentTicket);

        await model.OpenTicketCommand.ExecuteAsync("HD-999");

        Assert.IsNull(model.CurrentTicket);
        Assert.AreEqual("Ticket HD-999 was not found.", model.TicketDetailError);
        Assert.IsFalse(model.IsTicketDetailLoading);
    }

    private static string DeviceJson(string deviceId) => JsonSerializer.Serialize(new
    {
        device_id = deviceId,
        manufacturer = "Dell",
        model = "Latitude 5450",
        serial_number = "EI-SAMPLE-1042",
        operating_system = "Windows 11 Pro",
        site = "Central Office",
        status = "in_repair",
        customer = new { customer_id = "CUST-002", organisation_name = "West Quay Accounting" },
    });

    private static string CustomerJson(string customerId) => JsonSerializer.Serialize(new
    {
        customer_id = customerId,
        organisation_name = customerId == "CUST-003" ? "Northside School" : "West Quay Accounting",
        support_email = "it@example.com",
        site = "Central Office",
    });

    private static string TicketJson(
        string ticketId, string? deviceId, string status, string? resolution, string description) =>
        JsonSerializer.Serialize(new
        {
            ticket_id = ticketId,
            customer_id = ticketId == "HD-210" ? "CUST-003" : "CUST-002",
            device_id = deviceId,
            opened_at = "2026-11-20T17:30:00+02:00",
            title = "Ticket " + ticketId,
            status,
            description,
            resolution,
        });

    private static async Task WaitUntilAsync(Func<bool> condition)
    {
        var timeout = DateTime.UtcNow.AddSeconds(2);
        while (!condition() && DateTime.UtcNow < timeout)
            await Task.Delay(10);

        Assert.IsTrue(condition(), "The ticket request did not complete in time.");
    }

    private static HttpClient CreateHttp(Func<HttpRequestMessage, Task<HttpResponseMessage>> send) =>
        new(new StubHandler(send)) { BaseAddress = new Uri("https://tickets.example/api/v1/") };

    private static HttpClient CreateHttp(Func<HttpRequestMessage, HttpResponseMessage> send) =>
        CreateHttp(request => Task.FromResult(send(request)));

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
