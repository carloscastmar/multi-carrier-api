using MultiCarrierApi.Shared;

var builder = DistributedApplication.CreateBuilder(args);

builder.AddAzureContainerAppEnvironment("aca-env");

var databaseServer = builder
    .AddAzurePostgresFlexibleServer(Services.DatabaseServer)
    .WithPasswordAuthentication()
    .RunAsContainer(container => 
        container.WithLifetime(ContainerLifetime.Persistent))
    .AddDatabase(Services.Database);

var envFile = Path.Combine(builder.AppHostDirectory, "..", "..", ".env");

var diagnostics = builder
    .AddUvicornApp(Services.ShipmentDiagnostics, "../ShipmentDiagnostics", "shipment_diagnostics.main:app")
    .WithUv()
    .WithLlmSettings(envFile)
    .WithHttpHealthCheck("/health");

var web = builder.AddDotnetProject(Services.WebApi, "../Web/Web.csproj")
    .WithReference(databaseServer)
    .WaitFor(databaseServer)
    .WithReference(diagnostics)
    .WithExternalHttpEndpoints()
    .WithAspNetCoreEnvironment()
    .WithCarrierCredentials(envFile)
    .WithUrlForEndpoint("http", url =>
    {
        url.DisplayText = "Scalar API Reference";
        url.Url = "/scalar";
    });


builder.Build().Run();
