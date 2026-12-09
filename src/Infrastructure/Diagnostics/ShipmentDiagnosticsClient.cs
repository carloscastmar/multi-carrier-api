using System.Net;
using System.Net.Http.Json;
using MultiCarrierApi.Application.Common.Exceptions;
using MultiCarrierApi.Application.Common.Interfaces;
using MultiCarrierApi.Application.Shipments.Models;

namespace MultiCarrierApi.Infrastructure.Diagnostics;

public class ShipmentDiagnosticsClient : IShipmentDiagnosticsClient
{
    public const string HttpClientName = "ShipmentDiagnostics";

    public const string DiagnosesPath = "/diagnoses";

    /// <summary>
    /// The Python service gives the model 30 seconds per attempt and its SDK retries twice, so a slow
    /// answer can take about 90 seconds. Calls are not retried here: each one pays for a model call.
    /// </summary>
    public static readonly TimeSpan Timeout = TimeSpan.FromSeconds(100);

    private readonly HttpClient _httpClient;

    public ShipmentDiagnosticsClient(HttpClient httpClient)
    {
        _httpClient = httpClient;
    }

    public async Task<ShipmentDiagnosis> DiagnoseAsync(ShipmentDiagnosisRequest request, CancellationToken cancellationToken)
    {
        HttpResponseMessage response;
        try
        {
            response = await _httpClient.PostAsJsonAsync(DiagnosesPath, request, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            throw new ShipmentDiagnosticsUnavailableException("The diagnostics service could not be reached.", ex);
        }
        catch (TaskCanceledException ex) when (!cancellationToken.IsCancellationRequested)
        {
            throw new ShipmentDiagnosticsUnavailableException("The diagnostics service did not answer in time.", ex);
        }

        using (response)
        {
            if (response.StatusCode == HttpStatusCode.ServiceUnavailable)
            {
                throw new ShipmentDiagnosticsUnavailableException("The diagnostics model is unavailable.");
            }

            // Any other failure (for example a 422 because the contract drifted) is a bug, not an outage.
            response.EnsureSuccessStatusCode();

            return await response.Content.ReadFromJsonAsync<ShipmentDiagnosis>(cancellationToken)
                ?? throw new InvalidOperationException("The diagnostics service returned an empty body.");
        }
    }
}
