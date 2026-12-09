using MultiCarrierApi.Application.Shipments.Models;

namespace MultiCarrierApi.Application.Common.Interfaces;

public interface IShipmentDiagnosticsClient
{
    /// <exception cref="Exceptions.ShipmentDiagnosticsUnavailableException">
    /// The diagnostics service or its model could not answer.
    /// </exception>
    Task<ShipmentDiagnosis> DiagnoseAsync(ShipmentDiagnosisRequest request, CancellationToken cancellationToken);
}
