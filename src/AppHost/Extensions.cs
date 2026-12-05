internal static class AspireExtensions
{
    public static IResourceBuilder<T> WithAspNetCoreEnvironment<T>(this IResourceBuilder<T> builder) 
        where T : IResourceWithEnvironment
    {
        builder.WithEnvironment(context =>
        {
            var environment = Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT");
            context.EnvironmentVariables["ASPNETCORE_ENVIRONMENT"] = environment ?? "Development";
        });

        return builder;
    }

    private static readonly Dictionary<string, string> CarrierCredentialKeys = new()
    {
        ["UPS_ACCOUNT_NUMBER"] = "Carriers__Ups__AccountNumber",
        ["UPS_CLIENT_ID"] = "Carriers__Ups__ClientId",
        ["UPS_CLIENT_SECRET"] = "Carriers__Ups__ClientSecret",
        ["FEDEX_ACCOUNT_NUMBER"] = "Carriers__FedEx__AccountNumber",
        ["FEDEX_API_KEY"] = "Carriers__FedEx__ClientId",
        ["FEDEX_SECRET_KEY"] = "Carriers__FedEx__ClientSecret",
    };

    public static IResourceBuilder<T> WithCarrierCredentials<T>(this IResourceBuilder<T> builder, string envFilePath)
        where T : IResourceWithEnvironment
    {
        if (!File.Exists(envFilePath))
        {
            return builder;
        }

        foreach (var line in File.ReadAllLines(envFilePath))
        {
            var separator = line.IndexOf('=');
            if (separator <= 0 || line.TrimStart().StartsWith('#'))
            {
                continue;
            }

            var key = line[..separator].Trim();
            var value = line[(separator + 1)..].Trim().Trim('"');

            if (CarrierCredentialKeys.TryGetValue(key, out var configurationKey) && value.Length > 0)
            {
                builder.WithEnvironment(configurationKey, value);
            }
        }

        return builder;
    }
}
