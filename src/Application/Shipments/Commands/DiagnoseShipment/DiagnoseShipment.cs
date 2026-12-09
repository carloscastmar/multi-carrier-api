using MultiCarrierApi.Application.Common.Interfaces;
using MultiCarrierApi.Application.Shipments.Models;
using MultiCarrierApi.Domain.Constants;
using MultiCarrierApi.Domain.Entities;
using MultiCarrierApi.Domain.Enums;
using MultiCarrierApi.Domain.ValueObjects;

namespace MultiCarrierApi.Application.Shipments.Commands.DiagnoseShipment;

public record DiagnoseShipmentCommand(int Id) : IRequest<DiagnoseShipmentResult>;

public enum DiagnoseShipmentOutcome
{
    Diagnosed,
    NotFound,
    NotFailed
}

public record DiagnoseShipmentResult(DiagnoseShipmentOutcome Outcome, ShipmentDiagnosis? Diagnosis = null);

public class DiagnoseShipmentCommandHandler : IRequestHandler<DiagnoseShipmentCommand, DiagnoseShipmentResult>
{
    public const string UnspecifiedErrorCode = "unspecified";

    private readonly IApplicationDbContext _context;
    private readonly IShipmentDiagnosticsClient _diagnosticsClient;
    private readonly IUser _user;

    public DiagnoseShipmentCommandHandler(
        IApplicationDbContext context,
        IShipmentDiagnosticsClient diagnosticsClient,
        IUser user)
    {
        _context = context;
        _diagnosticsClient = diagnosticsClient;
        _user = user;
    }

    public async Task<DiagnoseShipmentResult> Handle(DiagnoseShipmentCommand request, CancellationToken cancellationToken)
    {
        var query = _context.Shipments.AsNoTracking().Where(s => s.Id == request.Id);

        // Shipments are only visible to the user who created them, unless the caller is an administrator.
        if (_user.Roles?.Contains(Roles.Administrator) != true)
        {
            var userId = _user.Id;
            query = query.Where(s => userId != null && s.CreatedBy == userId);
        }

        var shipment = await query.FirstOrDefaultAsync(cancellationToken);

        if (shipment is null)
        {
            return new DiagnoseShipmentResult(DiagnoseShipmentOutcome.NotFound);
        }

        if (shipment.Status != ShipmentStatus.Failed)
        {
            return new DiagnoseShipmentResult(DiagnoseShipmentOutcome.NotFailed);
        }

        var diagnosis = await _diagnosticsClient.DiagnoseAsync(BuildRequest(shipment), cancellationToken);

        return new DiagnoseShipmentResult(DiagnoseShipmentOutcome.Diagnosed, diagnosis);
    }

    private static ShipmentDiagnosisRequest BuildRequest(Shipment shipment)
    {
        var errors = shipment.Errors
            .Select(e => new ShipmentErrorDto { Code = e.Code, Message = e.Message, Field = e.Field })
            .ToList();

        // The diagnostics service needs at least one error; a failure without details still has a reason.
        if (errors.Count == 0)
        {
            errors.Add(new ShipmentErrorDto
            {
                Code = UnspecifiedErrorCode,
                Message = shipment.FailureReason ?? "The carrier rejected the shipment without details."
            });
        }

        return new ShipmentDiagnosisRequest
        {
            ShipmentId = shipment.Id,
            Request = new ShipmentRequest
            {
                Carrier = shipment.Carrier,
                ShipFrom = MapAddress(shipment.ShipFrom),
                ShipTo = MapAddress(shipment.ShipTo),
                Packages = shipment.Packages.Select(MapPackage).ToList(),
                ServiceLevel = shipment.ServiceLevel
            },
            FailureReason = shipment.FailureReason,
            Errors = errors
        };
    }

    private static AddressDto MapAddress(Address address) =>
        new()
        {
            Name = address.Name,
            Street1 = address.Street1,
            Street2 = address.Street2,
            City = address.City,
            State = address.State,
            PostalCode = address.PostalCode,
            CountryCode = address.CountryCode,
            Phone = address.Phone
        };

    private static PackageDto MapPackage(Package package) =>
        new()
        {
            Weight = new WeightDto { Value = package.Weight.Value, Unit = package.Weight.Unit },
            Dimensions = new DimensionsDto
            {
                Length = package.Dimensions.Length,
                Width = package.Dimensions.Width,
                Height = package.Dimensions.Height,
                Unit = package.Dimensions.Unit
            },
            Description = package.Description
        };
}
