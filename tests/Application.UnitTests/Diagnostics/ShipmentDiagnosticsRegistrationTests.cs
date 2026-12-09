using System.Net;
using MultiCarrierApi.Application.Common.Exceptions;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using MultiCarrierApi.Infrastructure.Diagnostics;
using MultiCarrierApi.Shared;

namespace MultiCarrierApi.Application.UnitTests.Diagnostics;

public class ShipmentDiagnosticsRegistrationTests
{
    [Test]
    public async Task ShouldNotRetryAFailedDiagnosis()
    {
        // ServiceDefaults adds the standard resilience handler to every client, which retries 503s.
        // A retry would pay for the model again, so this client must send exactly one request.
        var handler = new CountingHandler(HttpStatusCode.ServiceUnavailable);
        using var provider = BuildProvider(handler);

        var client = provider.GetRequiredService<IShipmentDiagnosticsClient>();

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => client.DiagnoseAsync(ShipmentDiagnosticsClientTests.ContractRequest(), CancellationToken.None));
        handler.Calls.ShouldBe(1);
    }

    [Test]
    public async Task ShouldStillResolveTheServiceThroughServiceDiscovery()
    {
        var handler = new CountingHandler(HttpStatusCode.ServiceUnavailable);
        using var provider = BuildProvider(handler);

        var client = provider.GetRequiredService<IShipmentDiagnosticsClient>();

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => client.DiagnoseAsync(ShipmentDiagnosticsClientTests.ContractRequest(), CancellationToken.None));
        handler.LastUri.ShouldBe(new Uri("http://localhost:5999/diagnoses"));
    }

    private static ServiceProvider BuildProvider(HttpMessageHandler primaryHandler)
    {
        var builder = Host.CreateApplicationBuilder();
        builder.Configuration.AddInMemoryCollection(new Dictionary<string, string?>
        {
            ["ConnectionStrings:multi-carrier-apiDb"] = "Host=localhost;Database=test",
            // What the AppHost's WithReference sets for the Web project.
            [$"services:{Services.ShipmentDiagnostics}:http:0"] = "http://localhost:5999"
        });

        // What AddServiceDefaults does for every HttpClient.
        builder.Services.AddServiceDiscovery();
        builder.Services.ConfigureHttpClientDefaults(http =>
        {
            http.AddStandardResilienceHandler();
            http.AddServiceDiscovery();
        });
        builder.AddInfrastructureServices();
        builder.Services.AddHttpClient(ShipmentDiagnosticsClient.HttpClientName)
            .ConfigurePrimaryHttpMessageHandler(() => primaryHandler);

        return builder.Services.BuildServiceProvider();
    }

    private sealed class CountingHandler(HttpStatusCode status) : HttpMessageHandler
    {
        public int Calls { get; private set; }

        public Uri? LastUri { get; private set; }

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Calls++;
            LastUri = request.RequestUri;
            return Task.FromResult(new HttpResponseMessage(status));
        }
    }
}
