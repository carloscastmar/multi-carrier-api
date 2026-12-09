namespace MultiCarrierApi.Application.Shipments.Models;

/// <summary>What the diagnostics service receives for one failed shipment.</summary>
public record ShipmentDiagnosisRequest
{
    public int ShipmentId { get; init; }

    public ShipmentRequest Request { get; init; } = null!;

    public string? FailureReason { get; init; }

    public IReadOnlyList<ShipmentErrorDto> Errors { get; init; } = [];
}

public record ShipmentDiagnosis
{
    public const string FillIn = "<FILL_IN>";

    public string Explanation { get; init; } = string.Empty;

    /// <summary>
    /// Same shape as the create-shipment body. Values the user must provide are <see cref="FillIn"/>.
    /// Null when changing the request cannot fix the failure.
    /// </summary>
    public ShipmentRequest? SuggestedRequest { get; init; }
}
