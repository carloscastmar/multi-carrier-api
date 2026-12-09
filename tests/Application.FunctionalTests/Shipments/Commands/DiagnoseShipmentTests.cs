using MultiCarrierApi.Application.Common.Exceptions;
using MultiCarrierApi.Application.Common.Interfaces;
using MultiCarrierApi.Application.Shipments.Commands.CreateShipment;
using MultiCarrierApi.Application.Shipments.Commands.DiagnoseShipment;
using MultiCarrierApi.Application.Shipments.Models;
using MultiCarrierApi.Domain.Entities;
using MultiCarrierApi.Domain.Enums;
using MultiCarrierApi.Domain.ValueObjects;
using MultiCarrierApi.Infrastructure.Carriers;
using MultiCarrierApi.Infrastructure.Data;
using Microsoft.Extensions.DependencyInjection;

namespace MultiCarrierApi.Application.FunctionalTests.Shipments.Commands;

public class DiagnoseShipmentTests : TestBase
{
    private static readonly ShipmentDiagnosis Diagnosis = new() { Explanation = "The postal code is not valid." };

    [Test]
    public async Task ShouldSendTheFailedShipmentAndReturnTheDiagnosis()
    {
        await TestApp.RunAsDefaultUserAsync();
        var shipmentId = await CreateFailedShipment();
        var client = ClientReturning(Diagnosis);

        var result = await SendWithClient(client.Object, new DiagnoseShipmentCommand(shipmentId));

        result.Outcome.ShouldBe(DiagnoseShipmentOutcome.Diagnosed);
        result.Diagnosis.ShouldBe(Diagnosis);

        var sent = SentRequest(client);
        sent.ShipmentId.ShouldBe(shipmentId);
        sent.Request.Carrier.ShouldBe(CarrierType.FedEx);
        sent.Request.ShipTo.PostalCode.ShouldBe(MockCarrierErrors.InvalidPostalCode);
        sent.Request.ShipTo.Name.ShouldBe("Recipient");
        sent.Request.Packages.ShouldHaveSingleItem().Weight.Value.ShouldBe(2.5m);
        sent.FailureReason.ShouldBe("FedEx rejected the ship-to postal code.");
        var error = sent.Errors.ShouldHaveSingleItem();
        error.Code.ShouldBe(MockCarrierErrors.InvalidPostalCodeErrorCode);
        error.Field.ShouldBe("ShipTo.PostalCode");
    }

    [Test]
    public async Task ShouldNotDiagnoseAShipmentThatDidNotFail()
    {
        await TestApp.RunAsDefaultUserAsync();
        var created = await TestApp.SendAsync(CreateShipmentTests.CreateValidCommand(CarrierType.Ups));
        var client = ClientReturning(Diagnosis);

        var result = await SendWithClient(client.Object, new DiagnoseShipmentCommand(created.ShipmentId));

        result.Outcome.ShouldBe(DiagnoseShipmentOutcome.NotFailed);
        result.Diagnosis.ShouldBeNull();
        client.VerifyNoOtherCalls();
    }

    [Test]
    public async Task ShouldNotDiagnoseAnotherUsersShipment()
    {
        await TestApp.RunAsDefaultUserAsync();
        var shipmentId = await CreateFailedShipment();
        await TestApp.RunAsUserAsync("other@local", "Testing1234!", []);
        var client = ClientReturning(Diagnosis);

        var result = await SendWithClient(client.Object, new DiagnoseShipmentCommand(shipmentId));

        result.Outcome.ShouldBe(DiagnoseShipmentOutcome.NotFound);
        client.VerifyNoOtherCalls();
    }

    [Test]
    public async Task ShouldDiagnoseAnyShipmentForAnAdministrator()
    {
        await TestApp.RunAsDefaultUserAsync();
        var shipmentId = await CreateFailedShipment();
        await TestApp.RunAsAdministratorAsync();

        var result = await SendWithClient(ClientReturning(Diagnosis).Object, new DiagnoseShipmentCommand(shipmentId));

        result.Outcome.ShouldBe(DiagnoseShipmentOutcome.Diagnosed);
    }

    [Test]
    public async Task ShouldReturnNotFoundForAMissingShipment()
    {
        await TestApp.RunAsDefaultUserAsync();

        var result = await SendWithClient(ClientReturning(Diagnosis).Object, new DiagnoseShipmentCommand(999_999));

        result.Outcome.ShouldBe(DiagnoseShipmentOutcome.NotFound);
    }

    [Test]
    public async Task ShouldSendTheFailureReasonWhenNoErrorsWereStored()
    {
        await TestApp.RunAsDefaultUserAsync();
        var shipment = Shipment.Create(
            CarrierType.Ups,
            Address.Create("Acme Warehouse", "123 Main St", null, "Chicago", "IL", "60601", "US", "3125550100"),
            Address.Create("Jane Doe", "456 Oak Ave", null, "Atlanta", "GA", "30301", "US", "4045550100"),
            [Package.Create(Weight.Create(1, WeightUnit.Lb), Dimensions.Create(1, 1, 1, DimensionUnit.In), null)],
            null);
        shipment.MarkFailed("UPS rejected the shipment.", []);
        await TestApp.AddAsync(shipment);
        var client = ClientReturning(Diagnosis);

        await SendWithClient(client.Object, new DiagnoseShipmentCommand(shipment.Id));

        var error = SentRequest(client).Errors.ShouldHaveSingleItem();
        error.Code.ShouldBe(DiagnoseShipmentCommandHandler.UnspecifiedErrorCode);
        error.Message.ShouldBe("UPS rejected the shipment.");
    }

    [Test]
    public async Task ShouldLetAnUnavailableServiceSurface()
    {
        await TestApp.RunAsDefaultUserAsync();
        var shipmentId = await CreateFailedShipment();
        var client = new Mock<IShipmentDiagnosticsClient>();
        client
            .Setup(c => c.DiagnoseAsync(It.IsAny<ShipmentDiagnosisRequest>(), It.IsAny<CancellationToken>()))
            .ThrowsAsync(new ShipmentDiagnosticsUnavailableException("down"));

        await Should.ThrowAsync<ShipmentDiagnosticsUnavailableException>(
            () => SendWithClient(client.Object, new DiagnoseShipmentCommand(shipmentId)));
    }

    [Test]
    public async Task ShouldRequireAValidId()
    {
        await TestApp.RunAsDefaultUserAsync();

        await Should.ThrowAsync<ValidationException>(() => TestApp.SendAsync(new DiagnoseShipmentCommand(0)));
    }

    private static async Task<int> CreateFailedShipment()
    {
        var command = CreateShipmentTests.CreateValidCommand(CarrierType.FedEx);
        command = command with { ShipTo = command.ShipTo with { PostalCode = MockCarrierErrors.InvalidPostalCode } };

        var result = await TestApp.SendAsync(command);
        result.Succeeded.ShouldBeFalse();
        return result.ShipmentId;
    }

    private static Mock<IShipmentDiagnosticsClient> ClientReturning(ShipmentDiagnosis diagnosis)
    {
        var client = new Mock<IShipmentDiagnosticsClient>();
        client
            .Setup(c => c.DiagnoseAsync(It.IsAny<ShipmentDiagnosisRequest>(), It.IsAny<CancellationToken>()))
            .ReturnsAsync(diagnosis);
        return client;
    }

    private static ShipmentDiagnosisRequest SentRequest(Mock<IShipmentDiagnosticsClient> client) =>
        (ShipmentDiagnosisRequest)client.Invocations.ShouldHaveSingleItem().Arguments[0];

    private static async Task<DiagnoseShipmentResult> SendWithClient(
        IShipmentDiagnosticsClient client,
        DiagnoseShipmentCommand command)
    {
        using var scope = FunctionalTestSetup.ScopeFactory.CreateScope();

        var handler = new DiagnoseShipmentCommandHandler(
            scope.ServiceProvider.GetRequiredService<ApplicationDbContext>(),
            client,
            scope.ServiceProvider.GetRequiredService<IUser>());

        return await handler.Handle(command, CancellationToken.None);
    }
}
