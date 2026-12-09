namespace MultiCarrierApi.Application.Common.Exceptions;

public class ShipmentDiagnosticsUnavailableException : Exception
{
    public ShipmentDiagnosticsUnavailableException(string message, Exception? innerException = null)
        : base(message, innerException) { }
}
