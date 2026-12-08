using System.Net;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using MultiCarrierApi.Infrastructure.Carriers.FedEx;

namespace MultiCarrierApi.Application.UnitTests.Carriers;

public class CarrierHttpClientRegistrationTests
{
    [Test]
    public void FedExClientShouldDecompressResponses()
    {
        // FedEx sends gzip-compressed bodies even when the request does not ask for them.
        var builder = Host.CreateApplicationBuilder();
        builder.Configuration.AddInMemoryCollection(new Dictionary<string, string?>
        {
            ["ConnectionStrings:multi-carrier-apiDb"] = "Host=localhost;Database=test",
            ["Carriers:FedEx:UseMock"] = "false"
        });
        builder.AddInfrastructureServices();

        using var provider = builder.Services.BuildServiceProvider();
        var handler = provider.GetRequiredService<IHttpMessageHandlerFactory>()
            .CreateHandler(FedExShipmentAdapter.HttpClientName);

        while (handler is DelegatingHandler delegating)
        {
            handler = delegating.InnerHandler!;
        }

        var decompression = handler switch
        {
            SocketsHttpHandler sockets => sockets.AutomaticDecompression,
            HttpClientHandler client => client.AutomaticDecompression,
            _ => throw new InvalidOperationException($"Unexpected primary handler {handler.GetType()}.")
        };
        decompression.ShouldBe(DecompressionMethods.All);
    }
}
