using System.Net;
using System.Text;
using System.Text.Json;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Tests;

[TestClass]
[DoNotParallelize]
public sealed class RecordFeatureTests
{
    private const string WestQuay =
        """{"customer_id":"CUST-002","organisation_name":"West Quay Accounting","support_email":"it@westquay.example","site":"Central Office"}""";

    [TestMethod]
    [DataRow("CUST-002", "q=CUST-002")]
    [DataRow("West Quay", "q=West%20Quay")]
    public async Task CustomerSearchFindsWestQuayAndItsFourLaptops(string query, string expectedQuery)
    {
        var requests = new List<string>();
        using var http = CreateHttp(request =>
        {
            requests.Add(request.RequestUri!.PathAndQuery);
            return SampleApi(request);
        });
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = query };

        model.SearchCustomersCommand.Execute(null);
        await WaitUntilAsync(() => model.CustomerDevices.Count == 4 && !model.IsCustomerDevicesLoading);

        Assert.IsTrue(requests.Contains($"/api/v1/customers?{expectedQuery}&limit=20&offset=0"));
        Assert.AreEqual("CUST-002", model.SelectedCustomer!.CustomerId);
        Assert.AreEqual("West Quay Accounting", model.CurrentCustomer!.OrganisationName);
        Assert.AreEqual("it@westquay.example", model.CurrentCustomer.SupportEmail);
        Assert.AreEqual("Central Office", model.CurrentCustomer.Site);
        Assert.AreEqual("4 devices", model.CustomerDevicesLabel);
        Assert.IsTrue(requests.Contains("/api/v1/customers/CUST-002/devices?limit=100&offset=0"));
    }

    [TestMethod]
    public async Task DeviceLookupShowsTheRecordAndNavigationWorksInBothDirections()
    {
        using var http = CreateHttp(SampleApi);
        var model = new MainViewModel(new ApiClient(http)) { DeviceQuery = " LT-1042 " };

        await model.LookUpDeviceCommand.ExecuteAsync(null);

        Assert.AreEqual("LT-1042", model.CurrentDevice!.DeviceId);
        Assert.AreEqual("in_repair", model.CurrentDevice.Status);
        Assert.AreEqual("EI-SAMPLE-1042", model.CurrentDevice.SerialNumber);
        Assert.AreEqual("Dell Latitude 5450", model.CurrentDevice.DisplayName);
        Assert.AreSame(model.CurrentDevice, model.DeviceResults.Single());

        await model.OpenCustomerCommand.ExecuteAsync(model.CurrentDevice.Customer.CustomerId);

        Assert.IsTrue(model.IsCustomers);
        Assert.AreEqual("CUST-002", model.CurrentCustomer!.CustomerId);
        Assert.AreEqual(4, model.CustomerDevices.Count);

        await model.OpenDeviceCommand.ExecuteAsync("LT-1043");

        Assert.IsTrue(model.IsDevices);
        Assert.AreEqual("LT-1043", model.DeviceQuery);
        Assert.AreEqual("LT-1043", model.CurrentDevice!.DeviceId);
        Assert.AreEqual("CUST-002", model.CurrentDevice.Customer.CustomerId);
    }

    [TestMethod]
    public async Task UnknownDeviceDoesNotLeaveOldDetailsAsTheResult()
    {
        using var http = CreateHttp(SampleApi);
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT-1042");
        Assert.IsNotNull(model.CurrentDevice);

        await model.LoadDeviceAsync("LT-9999");

        Assert.IsNull(model.CurrentDevice);
        Assert.AreEqual(0, model.DeviceResults.Count);
        Assert.AreEqual("No device with ID \"LT-9999\" was found.", model.DeviceError);
        Assert.IsFalse(model.IsDeviceLoading);
        Assert.IsFalse(model.ShowDevicePrompt);
    }

    [TestMethod]
    public async Task UnknownCustomerDoesNotLeaveOldDetailsOrLaptops()
    {
        using var http = CreateHttp(SampleApi);
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadCustomerAsync("CUST-002");
        Assert.AreEqual(4, model.CustomerDevices.Count);

        await model.LoadCustomerAsync("CUST-999");

        Assert.IsNull(model.CurrentCustomer);
        Assert.AreEqual(0, model.CustomerDevices.Count);
        Assert.AreEqual("No customer with ID \"CUST-999\" was found.", model.CustomerDetailError);
        Assert.IsFalse(model.ShowCustomerDevicesEmpty);
    }

    [TestMethod]
    public async Task OpeningAnUnknownCustomerClearsTheOldSearchSelection()
    {
        using var http = CreateHttp(SampleApi);
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = "West Quay" };
        model.SearchCustomersCommand.Execute(null);
        await WaitUntilAsync(() => model.CustomerDevices.Count == 4 && !model.IsCustomerDevicesLoading);
        Assert.AreEqual("CUST-002", model.SelectedCustomer!.CustomerId);

        await model.OpenCustomerCommand.ExecuteAsync("CUST-999");

        Assert.IsNull(model.SelectedCustomer);
        Assert.IsNull(model.CurrentCustomer);
        Assert.AreEqual("No customer with ID \"CUST-999\" was found.", model.CustomerDetailError);
        Assert.AreEqual(1, model.CustomerResults.Count);
    }

    [TestMethod]
    public async Task SelectedResultThatFailsToLoadIsUnselected()
    {
        using var http = CreateHttp(request => request.RequestUri!.AbsolutePath == "/api/v1/customers"
            ? Task.FromResult(Json(HttpStatusCode.OK,
                $$"""{"items":[{{CustomerJson("CUST-404", "Removed customer")}}],"total":1,"limit":20,"offset":0}"""))
            : SampleApi(request));
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = "removed" };

        model.SearchCustomersCommand.Execute(null);
        await WaitUntilAsync(() => model.CustomerDetailError is not null && !model.IsCustomerDetailLoading);

        Assert.IsNull(model.SelectedCustomer);
        Assert.IsNull(model.CurrentCustomer);
        Assert.AreEqual("No customer with ID \"CUST-404\" was found.", model.CustomerDetailError);
    }

    [TestMethod]
    public async Task OpeningTheSelectedCustomerAgainKeepsItSelected()
    {
        using var http = CreateHttp(SampleApi);
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = "CUST-002" };
        model.SearchCustomersCommand.Execute(null);
        await WaitUntilAsync(() => model.CustomerDevices.Count == 4 && !model.IsCustomerDevicesLoading);

        await model.OpenCustomerCommand.ExecuteAsync("CUST-002");

        Assert.AreEqual("CUST-002", model.SelectedCustomer!.CustomerId);
        Assert.AreEqual("CUST-002", model.CurrentCustomer!.CustomerId);
        Assert.AreEqual(4, model.CustomerDevices.Count);
    }

    [TestMethod]
    public async Task EmptyOrDotDeviceIdsAreRejectedWithoutARequest()
    {
        var requests = 0;
        using var http = CreateHttp(request =>
        {
            requests++;
            return SampleApi(request);
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("   ");
        Assert.AreEqual("Enter a device ID, for example LT-1042.", model.DeviceError);

        await model.LoadDeviceAsync("..");
        Assert.AreEqual("No device with ID \"..\" was found.", model.DeviceError);

        Assert.AreEqual(0, requests);
    }

    [TestMethod]
    public async Task DeviceIdsAreEscapedInTheRequestPath()
    {
        var requests = new List<string>();
        using var http = CreateHttp(request =>
        {
            requests.Add(request.RequestUri!.AbsolutePath);
            return SampleApi(request);
        });
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT/1042?x");

        Assert.AreEqual("/api/v1/devices/LT%2F1042%3Fx", requests.Single());
        Assert.IsNull(model.CurrentDevice);
    }

    [TestMethod]
    public async Task ServerErrorsShowAMessageInsteadOfARecord()
    {
        using var http = CreateHttp(_ => Task.FromResult(Json(HttpStatusCode.InternalServerError, """{"detail":"boom"}""")));
        var model = new MainViewModel(new ApiClient(http));

        await model.LoadDeviceAsync("LT-1042");

        Assert.IsNull(model.CurrentDevice);
        Assert.AreEqual("The device service encountered an error. Try again later.", model.DeviceError);
    }

    [TestMethod]
    public async Task LateDeviceResponseCannotReplaceANewerLookup()
    {
        var oldRequestStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseOldResponse = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/LT-1042", StringComparison.Ordinal))
            {
                oldRequestStarted.SetResult();
                return releaseOldResponse.Task;
            }

            return SampleApi(request);
        });
        var model = new MainViewModel(new ApiClient(http));

        var olderLookup = model.LoadDeviceAsync("LT-1042");
        await oldRequestStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        await model.LoadDeviceAsync("LT-1043");
        releaseOldResponse.SetResult(Json(HttpStatusCode.OK, DeviceJson("LT-1042", "in_repair")));
        await olderLookup;

        Assert.AreEqual("LT-1043", model.CurrentDevice!.DeviceId);
        Assert.AreEqual("LT-1043", model.DeviceResults.Single().DeviceId);
        Assert.IsFalse(model.IsDeviceLoading);
    }

    [TestMethod]
    public async Task LateCustomerResponseCannotReplaceANewerSelection()
    {
        var oldRequestStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseOldResponse = new TaskCompletionSource<HttpResponseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
        using var http = CreateHttp(request =>
        {
            if (request.RequestUri!.AbsolutePath.EndsWith("/customers/CUST-001", StringComparison.Ordinal))
            {
                oldRequestStarted.SetResult();
                return releaseOldResponse.Task;
            }

            return SampleApi(request);
        });
        var model = new MainViewModel(new ApiClient(http));

        var olderLoad = model.LoadCustomerAsync("CUST-001");
        await oldRequestStarted.Task.WaitAsync(TimeSpan.FromSeconds(2));
        await model.LoadCustomerAsync("CUST-002");
        releaseOldResponse.SetResult(Json(HttpStatusCode.OK,
            """{"customer_id":"CUST-001","organisation_name":"Harbour Clinic","support_email":"it@harbour.example","site":"Harbour"}"""));
        await olderLoad;

        Assert.AreEqual("CUST-002", model.CurrentCustomer!.CustomerId);
        Assert.AreEqual(4, model.CustomerDevices.Count);
        Assert.IsFalse(model.IsCustomerDetailLoading);
    }

    [TestMethod]
    public async Task CustomerPaginationFollowsTheApiAndKeepsTheSubmittedQuery()
    {
        var requests = new List<string>();
        using var http = CreateHttp(request =>
        {
            var path = request.RequestUri!.PathAndQuery;
            requests.Add(path);
            if (path.StartsWith("/api/v1/customers?", StringComparison.Ordinal) && path.Contains("offset=0", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    $$"""{"items":[{{CustomerJson("CUST-001", "Harbour Clinic")}},{{CustomerJson("CUST-002", "West Quay Accounting")}}],"total":3,"limit":2,"offset":0}"""));
            }

            if (path.StartsWith("/api/v1/customers?", StringComparison.Ordinal) && path.Contains("offset=2", StringComparison.Ordinal))
            {
                return Task.FromResult(Json(HttpStatusCode.OK,
                    $$"""{"items":[{{CustomerJson("CUST-003", "Northside School")}}],"total":3,"limit":2,"offset":2}"""));
            }

            if (path.Contains("/devices", StringComparison.Ordinal))
                return Task.FromResult(Json(HttpStatusCode.OK, """{"items":[],"total":0,"limit":100,"offset":0}"""));

            var id = path[(path.LastIndexOf('/') + 1)..];
            return Task.FromResult(Json(HttpStatusCode.OK, CustomerJson(id, "Customer " + id)));
        });
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = "c", CustomerPageSize = 2 };

        model.SearchCustomersCommand.Execute(null);
        await WaitUntilAsync(() => !model.IsCustomerSearchLoading && model.CustomerResults.Count == 2);

        Assert.AreEqual("1–2 of 3", model.CustomerPageLabel);
        Assert.IsFalse(model.CanGoToPreviousCustomerPage);
        Assert.IsTrue(model.CanGoToNextCustomerPage);

        model.CustomerQuery = "edited but not submitted";
        model.NextCustomerPageCommand.Execute(null);
        await WaitUntilAsync(() => !model.IsCustomerSearchLoading && model.CustomerOffset == 2
            && model.CustomerResults.Count == 1);

        Assert.AreEqual("CUST-003", model.CustomerResults.Single().CustomerId);
        Assert.AreEqual("3–3 of 3", model.CustomerPageLabel);
        Assert.IsTrue(model.CanGoToPreviousCustomerPage);
        Assert.IsFalse(model.CanGoToNextCustomerPage);
        Assert.IsTrue(requests.Contains("/api/v1/customers?q=c&limit=2&offset=2"));
    }

    [TestMethod]
    public async Task NoCustomerResultsShowsTheEmptyState()
    {
        using var http = CreateHttp(_ => Task.FromResult(Json(HttpStatusCode.OK,
            """{"items":[],"total":0,"limit":20,"offset":0}""")));
        var model = new MainViewModel(new ApiClient(http)) { CustomerQuery = "nobody" };

        await model.LoadCustomerPageCommand.ExecuteAsync(null);

        Assert.IsTrue(model.ShowCustomerSearchEmpty);
        Assert.IsFalse(model.HasCustomerResults);
        Assert.IsNull(model.CurrentCustomer);
        Assert.AreEqual("0 results", model.CustomerPageLabel);
    }

    // A small fake of the backend with the West Quay sample records.
    private static Task<HttpResponseMessage> SampleApi(HttpRequestMessage request)
    {
        var path = request.RequestUri!.AbsolutePath;
        var response = path switch
        {
            "/api/v1/customers" => Json(HttpStatusCode.OK,
                $$"""{"items":[{{WestQuay}}],"total":1,"limit":20,"offset":0}"""),
            "/api/v1/customers/CUST-002" => Json(HttpStatusCode.OK, WestQuay),
            "/api/v1/customers/CUST-002/devices" => Json(HttpStatusCode.OK,
                $$"""{"items":[{{CustomerDeviceJson("LT-1042", "in_repair")}},{{CustomerDeviceJson("LT-1043", "in_use")}},{{CustomerDeviceJson("LT-1044", "in_use")}},{{CustomerDeviceJson("LT-1045", "spare")}}],"total":4,"limit":100,"offset":0}"""),
            "/api/v1/devices/LT-1042" => Json(HttpStatusCode.OK, DeviceJson("LT-1042", "in_repair")),
            "/api/v1/devices/LT-1043" => Json(HttpStatusCode.OK, DeviceJson("LT-1043", "in_use")),
            _ when path.StartsWith("/api/v1/customers/", StringComparison.Ordinal) =>
                Json(HttpStatusCode.NotFound, """{"detail":"Customer not found"}"""),
            _ => Json(HttpStatusCode.NotFound, """{"detail":"Device not found"}"""),
        };
        return Task.FromResult(response);
    }

    private static string CustomerJson(string id, string name) => JsonSerializer.Serialize(new
    {
        customer_id = id,
        organisation_name = name,
        support_email = "it@example.com",
        site = "Central Office",
    });

    private static string CustomerDeviceJson(string id, string status) => JsonSerializer.Serialize(new
    {
        device_id = id,
        manufacturer = "Dell",
        model = "Latitude 5450",
        serial_number = "EI-SAMPLE-" + id[3..],
        operating_system = "Windows 11 Pro",
        site = "Central Office",
        status,
    });

    private static string DeviceJson(string id, string status) => JsonSerializer.Serialize(new
    {
        device_id = id,
        manufacturer = "Dell",
        model = "Latitude 5450",
        serial_number = "EI-SAMPLE-" + id[3..],
        operating_system = "Windows 11 Pro",
        site = "Central Office",
        status,
        customer = new { customer_id = "CUST-002", organisation_name = "West Quay Accounting" },
    });

    private static async Task WaitUntilAsync(Func<bool> condition)
    {
        var timeout = DateTime.UtcNow.AddSeconds(2);
        while (!condition() && DateTime.UtcNow < timeout)
            await Task.Delay(10);

        Assert.IsTrue(condition(), "The record request did not complete in time.");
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
