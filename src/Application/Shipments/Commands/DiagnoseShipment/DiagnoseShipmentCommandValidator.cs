namespace MultiCarrierApi.Application.Shipments.Commands.DiagnoseShipment;

public class DiagnoseShipmentCommandValidator : AbstractValidator<DiagnoseShipmentCommand>
{
    public DiagnoseShipmentCommandValidator()
    {
        RuleFor(v => v.Id).GreaterThan(0);
    }
}
