using System.Net;
using System.Text;
using System.Text.Json.Nodes;
using MultiCarrierApi.Application.Common.Exceptions;
using MultiCarrierApi.Application.Shipments.Models;
using MultiCarrierApi.Domain.Enums;
using MultiCarrierApi.Infrastructure.Diagnostics;

namespace MultiCarrierApi.Application.UnitTests.Diagnostics;

public class ShipmentDiagnosticsClientTests
{
    private static string Contract(string name) =>
        File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "Diagnostics", "Contract", name));

    [Test]
    public async Task ShouldSendTheContractRequest()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, Contract("diagnosis-response.json")));

        await CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None);

        handler.Path.ShouldBe(ShipmentDiagnosticsClient.DiagnosesPath);
        JsonNode.DeepEquals(JsonNode.Parse(handler.Body!), JsonNode.Parse(Contract("diagnosis-request.json")))
            .ShouldBeTrue($"Sent body differs from the contract example:\n{handler.Body}");
    }

    [Test]
    public async Task ShouldReadTheContractResponse()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, Contract("diagnosis-response.json")));

        var diagnosis = await CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None);

        diagnosis.Explanation.ShouldStartWith("FedEx needs a phone number");
        diagnosis.SuggestedRequest.ShouldNotBeNull();
        diagnosis.SuggestedRequest!.Carrier.ShouldBe(CarrierType.FedEx);
        diagnosis.SuggestedRequest.ShipTo.Phone.ShouldBe(ShipmentDiagnosis.FillIn);
        diagnosis.SuggestedRequest.Packages.ShouldHaveSingleItem().Weight.Value.ShouldBe(5.5m);
    }

    [Test]
    public async Task ShouldReadAResponseWithoutSuggestion()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, """{"explanation":"Retry later.","suggestedRequest":null}"""));

        var diagnosis = await CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None);

        diagnosis.SuggestedRequest.ShouldBeNull();
    }

    [Test]
    public async Task ShouldReportServiceUnavailableAsUnavailable()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.ServiceUnavailable, """{"detail":"down"}"""));

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None));
    }

    [Test]
    public async Task ShouldReportConnectionFailureAsUnavailable()
    {
        var handler = new StubHandler(_ => throw new HttpRequestException("Connection refused"));

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None));
    }

    [Test]
    public async Task ShouldReportTimeoutAsUnavailable()
    {
        var handler = new StubHandler(_ => throw new TaskCanceledException("Timed out"));

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None));
    }

    [Test]
    public async Task ShouldLetCallerCancellationThrough()
    {
        using var cancellation = new CancellationTokenSource();
        cancellation.Cancel();
        var handler = new StubHandler(_ => throw new TaskCanceledException("Cancelled"));

        await Should.ThrowAsync<TaskCanceledException>(
            () => CreateClient(handler).DiagnoseAsync(ContractRequest(), cancellation.Token));
    }

    [Test]
    public async Task ShouldTreatOtherErrorsAsBugs()
    {
        // A 422 means the two sides disagree on the contract: that must surface, not look like an outage.
        var handler = new StubHandler(_ => Json(HttpStatusCode.UnprocessableEntity, """{"detail":[]}"""));

        var exception = await Should.ThrowAsync<HttpRequestException>(
            () => CreateClient(handler).DiagnoseAsync(ContractRequest(), CancellationToken.None));
        exception.ShouldNotBeOfType<ShipmentDiagnosticsUnavailableException>();
    }

    internal static ShipmentDiagnosisRequest ContractRequest() =>
        new()
        {
            ShipmentId = 42,
            Request = new ShipmentRequest
            {
                Carrier = CarrierType.FedEx,
                ShipFrom = new AddressDto
                {
                    Name = "Acme Warehouse",
                    Street1 = "123 Main St",
                    City = "Chicago",
                    State = "IL",
                    PostalCode = "60601",
                    CountryCode = "US",
                    Phone = "3125550100"
                },
                ShipTo = new AddressDto
                {
                    Name = "Jane Doe",
                    Street1 = "456 Oak Ave",
                    Street2 = "Apt 2",
                    City = "Atlanta",
                    State = "GA",
                    PostalCode = "30301",
                    CountryCode = "US"
                },
                Packages =
                [
                    new PackageDto
                    {
                        Weight = new WeightDto { Value = 5.5m, Unit = WeightUnit.Lb },
                        Dimensions = new DimensionsDto { Length = 12, Width = 8, Height = 6, Unit = DimensionUnit.In },
                        Description = "Books"
                    }
                ],
                ServiceLevel = "Ground"
            },
            FailureReason = "FedEx rejected the shipment.",
            Errors =
            [
                new ShipmentErrorDto
                {
                    Code = "RECIPIENTS.CONTACT.PHONENUMBER.REQUIRED",
                    Message = "Recipient phone number is required."
                }
            ]
        };

    private static ShipmentDiagnosticsClient CreateClient(HttpMessageHandler handler) =>
        new(new HttpClient(handler) { BaseAddress = new Uri("http://shipment-diagnostics") });

    private static HttpResponseMessage Json(HttpStatusCode status, string body) =>
        new(status) { Content = new StringContent(body, Encoding.UTF8, "application/json") };

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        public string? Path { get; private set; }

        public string? Body { get; private set; }

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Path = request.RequestUri!.AbsolutePath;
            Body = request.Content is null ? null : await request.Content.ReadAsStringAsync(cancellationToken);
            return respond(request);
        }
    }
}
