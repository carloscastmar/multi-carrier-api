# Contract between the .NET API and this service

Example bodies for `POST /diagnoses`. Both sides test against them:

- Python (`tests/test_contract.py`): the request parses as `DiagnosisRequest`, and the service's
  answer for it has the shape of the response example.
- .NET (`tests/Application.UnitTests/Diagnostics`): `ShipmentDiagnosticsClient` sends exactly the
  request example and reads the response example.

Change these files and both test suites together.
