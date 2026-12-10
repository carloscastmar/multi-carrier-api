using System.Net;
using MultiCarrierApi.Application.Common.Interfaces;
using MultiCarrierApi.Infrastructure.Carriers;
using MultiCarrierApi.Infrastructure.Carriers.FedEx;
using MultiCarrierApi.Infrastructure.Carriers.Ups;
using MultiCarrierApi.Infrastructure.Data;
using MultiCarrierApi.Infrastructure.Diagnostics;
using MultiCarrierApi.Infrastructure.Data.Interceptors;
using MultiCarrierApi.Infrastructure.Identity;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Http.Resilience;
using OpenTelemetry.Trace;

namespace Microsoft.Extensions.DependencyInjection;

public static class DependencyInjection
{
    public static void AddInfrastructureServices(this IHostApplicationBuilder builder)
    {
        var connectionString = builder.Configuration.GetConnectionString(Services.Database);
        Guard.Against.Null(connectionString, message: $"Connection string '{Services.Database}' not found.");

        builder.Services.AddScoped<ISaveChangesInterceptor, AuditableEntityInterceptor>();
        builder.Services.AddScoped<ISaveChangesInterceptor, DispatchDomainEventsInterceptor>();

        builder.Services.AddDbContext<ApplicationDbContext>((sp, options) =>
        {
            options.AddInterceptors(sp.GetServices<ISaveChangesInterceptor>());
            options.UseNpgsql(connectionString);
        });

        builder.EnrichNpgsqlDbContext<ApplicationDbContext>();

        builder.Services.AddScoped<IApplicationDbContext>(provider => provider.GetRequiredService<ApplicationDbContext>());

        builder.Services.AddScoped<ApplicationDbContextInitialiser>();

        builder.Services.Configure<CarriersOptions>(builder.Configuration.GetSection(CarriersOptions.SectionName));
        AddCarrierAdapters(builder);

        builder.Services.AddHttpClient<IShipmentDiagnosticsClient, ShipmentDiagnosticsClient>(
            ShipmentDiagnosticsClient.HttpClientName,
            client =>
            {
                // The AppHost serves the uvicorn app over HTTPS; https+http prefers it and falls back to HTTP.
                client.BaseAddress = new Uri($"https+http://{Services.ShipmentDiagnostics}");
                client.Timeout = ShipmentDiagnosticsClient.Timeout;
            })
            // ServiceDefaults adds the standard resilience handler to every client. It would cut a diagnosis
            // off after 10 seconds and retry it, paying for the model again, so this client drops it and
            // relies on its own timeout. Service discovery stays.
            .ConfigureAdditionalHttpMessageHandlers((handlers, _) =>
            {
                foreach (var resilience in handlers.OfType<ResilienceHandler>().ToList())
                {
                    handlers.Remove(resilience);
                }
            });

        builder.Services.AddAuthentication()
            .AddBearerToken(IdentityConstants.BearerScheme);

        builder.Services.AddAuthorizationBuilder();

        builder.Services
            .AddIdentityCore<ApplicationUser>()
            .AddRoles<IdentityRole>()
            .AddEntityFrameworkStores<ApplicationDbContext>()
            .AddApiEndpoints();

        builder.Services.AddSingleton(TimeProvider.System);
        builder.Services.AddTransient<IIdentityService, IdentityService>();
    }

    private static void AddCarrierAdapters(IHostApplicationBuilder builder)
    {
        var carriersOptions = builder.Configuration
            .GetSection(CarriersOptions.SectionName)
            .Get<CarriersOptions>() ?? new CarriersOptions();

        if (carriersOptions.Ups.UseMock)
        {
            AddInstrumentedAdapter<MockUpsAdapter>(builder.Services);
        }
        else
        {
            builder.Services.AddHttpClient(UpsShipmentAdapter.HttpClientName);
            builder.Services.AddSingleton<UpsTokenProvider>();
            AddInstrumentedAdapter<UpsShipmentAdapter>(builder.Services);
        }

        if (carriersOptions.FedEx.UseMock)
        {
            AddInstrumentedAdapter<MockFedExAdapter>(builder.Services);
        }
        else
        {
            builder.Services.AddHttpClient(FedExShipmentAdapter.HttpClientName)
                .ConfigurePrimaryHttpMessageHandler(() => new SocketsHttpHandler
                {
                    AutomaticDecompression = DecompressionMethods.All
                });
            builder.Services.AddSingleton<FedExTokenProvider>();
            AddInstrumentedAdapter<FedExShipmentAdapter>(builder.Services);
        }

        builder.Services.AddScoped<ICarrierAdapterFactory, CarrierAdapterFactory>();

        builder.Services.AddOpenTelemetry()
            .WithTracing(tracing => tracing.AddSource(InstrumentedCarrierAdapter.ActivitySourceName));
    }

    private static void AddInstrumentedAdapter<TAdapter>(IServiceCollection services)
        where TAdapter : class, ICarrierShipmentAdapter
    {
        services.AddScoped<TAdapter>();
        services.AddScoped<ICarrierShipmentAdapter>(sp =>
            ActivatorUtilities.CreateInstance<InstrumentedCarrierAdapter>(sp, sp.GetRequiredService<TAdapter>()));
    }
}
