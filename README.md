# Multi-Carrier Shipping API

[![CI](https://github.com/carloscastmar/multi-carrier-api/actions/workflows/ci.yml/badge.svg)](https://github.com/carloscastmar/multi-carrier-api/actions/workflows/ci.yml)

A .NET 10 Web API that creates shipments through a single endpoint across multiple carriers (UPS and FedEx) and stores each shipment with its tracking number and label. Callers send one carrier-neutral request; carrier adapters translate it to each carrier's own API.

> **Status:** The real FedEx adapter has been tested against the FedEx sandbox. The real UPS adapter has only been tested against fake HTTP responses, not yet against the UPS test environment. Both carriers run on mock adapters by default (`Carriers:<Carrier>:UseMock` is `true`), so the project works without any carrier account. An AI diagnostics service for failed shipments is planned (see [AI diagnostics](#ai-diagnostics-planned)).

## Tech Stack

- .NET 10, ASP.NET Core Minimal APIs
- .NET Aspire for local orchestration and OpenTelemetry
- EF Core with PostgreSQL
- ASP.NET Core Identity with bearer tokens
- MediatR (CQRS), FluentValidation, AutoMapper
- OpenAPI with a Scalar API reference
- NUnit, Shouldly, Moq and Respawn for tests
- Python with FastAPI for the AI diagnostics service (planned), with a provider-agnostic LLM client and `pytest` for tests

## Architecture

The solution follows Clean Architecture, with dependencies pointing inward:

```
Web / AppHost  ──>  Infrastructure  ──>  Application  ──>  Domain
```

| Project | Responsibility |
|---------|----------------|
| `src/Domain` | `Shipment` entity, value objects (`Address`, `Package`, `Weight`, `Dimensions`), enums and domain events |
| `src/Application` | Commands, queries, validators and the interfaces the outer layers implement (`ICarrierShipmentAdapter`, `IApplicationDbContext`) |
| `src/Infrastructure` | EF Core persistence, Identity and carrier adapters |
| `src/Web` | HTTP endpoints, authentication and the OpenAPI document |
| `src/AppHost` | Aspire host that runs PostgreSQL and the API together |
| `src/ServiceDefaults` | Shared telemetry, health check and service discovery setup |
| `src/Shared` | Resource names shared by the AppHost and the API |
| `src/ShipmentDiagnostics` | *Planned.* Python (FastAPI) service that explains failed shipments and suggests a corrected request |

### Carrier adapters

Every carrier implements `ICarrierShipmentAdapter`, and `ICarrierAdapterFactory` picks the adapter from the request's `carrier` value. For each carrier, the `Carriers:<Carrier>:UseMock` setting decides whether the mock or the real adapter is registered.

The real adapters (`Infrastructure/Carriers/Ups/`, `Infrastructure/Carriers/FedEx/`) work the same way:

- They get an OAuth client-credentials token and cache it until it is about to expire.
- They request ZPL labels and return them as `LabelFormat.Zpl`.
- They map `serviceLevel` to the carrier's service code. Names such as `Ground`, `Next Day Air` or `Priority Overnight` work, and so do raw carrier codes. If `serviceLevel` is empty, UPS uses Ground (`03`) and FedEx uses `FEDEX_GROUND`. An unknown value is a rejected shipment (422). Some FedEx sandbox accounts are not allowed to ship Ground and get `GROUND.SHIPPING.NOTAUTHORIZED`; use an Express service such as `Priority Overnight` instead.
- If the carrier answers with an error status and its body lists errors, the shipment fails with those errors (codes and messages as the carrier sent them) instead of throwing. For FedEx, the field details in `parameterList` are added to the message.
- Only the first package's label and tracking number are returned for multi-package shipments.

### AI diagnostics (planned)

When a carrier rejects a shipment, its error codes rarely say how to fix the request. A Python service reads a failed shipment, explains the failure in plain language and suggests a corrected request, using the carrier's documentation. The design is recorded in [ADR 0003](docs/decisions/0003-ai-failure-diagnostics.md).

```
POST /api/Shipments/{id}/diagnosis
  Web endpoint ──> DiagnoseShipment handler (Application) ──> IShipmentDiagnosticsClient (Infrastructure)
    ──HTTP──> ShipmentDiagnostics (Python) ──> LLM + carrier_docs/<carrier>/
```

- The diagnosis is **on demand**: the user asks for it; nothing runs automatically when a shipment fails.
- The .NET handler loads the shipment with the usual ownership rule and only accepts shipments with status `Failed`. It sends the shipment and its carrier errors to the Python service, which the AppHost runs and the API reaches through service discovery.
- The Python service is stateless and never reads the database.
- The LLM provider is not fixed: the service talks to an internal `LlmClient` interface and the provider, model and key come from configuration.
- Carrier documentation is curated and stored in the repository, one folder per carrier (`src/ShipmentDiagnostics/carrier_docs/ups/`, `.../fedex/`). Only the docs of the shipment's carrier are used.
- The suggested request is **returned, not submitted**. The user decides whether to send it to `POST /api/Shipments`.

## Getting Started

### Prerequisites

- [.NET 10 SDK](https://dotnet.microsoft.com/download) (version pinned in `global.json`)
- Docker, used by Aspire to run PostgreSQL
- For the planned AI diagnostics service: Python 3.12+ and [uv](https://docs.astral.sh/uv/)

### Run

```bash
dotnet run --project src/AppHost
```

The Aspire dashboard opens with the service URLs and logs. The API redirects `/` to the Scalar API reference at `/scalar`.

In Development only, the database is migrated and seeded on startup with an administrator account (never created in other environments):

- Email: `administrator@localhost`
- Password: `Administrator1!`

### Configuration

Carrier settings live in `src/Web/appsettings.json`:

```json
"Carriers": {
  "Ups":   { "UseMock": true,  "ApiUrl": "https://wwwcie.ups.com" },
  "FedEx": { "UseMock": true,  "ApiUrl": "https://apis-sandbox.fedex.com" }
}
```

To use a real carrier, set `UseMock` to `false` and provide `AccountNumber` (the account that pays for the shipment), `ClientId` and `ClientSecret` in a `.env` file at the repository root. Copy `.env.example` and fill in the values:

```bash
cp .env.example .env
```

| `.env` variable | Configuration key |
| --- | --- |
| `UPS_ACCOUNT_NUMBER` | `Carriers:Ups:AccountNumber` |
| `UPS_CLIENT_ID` | `Carriers:Ups:ClientId` |
| `UPS_CLIENT_SECRET` | `Carriers:Ups:ClientSecret` |
| `FEDEX_ACCOUNT_NUMBER` | `Carriers:FedEx:AccountNumber` |
| `FEDEX_API_KEY` | `Carriers:FedEx:ClientId` |
| `FEDEX_SECRET_KEY` | `Carriers:FedEx:ClientSecret` |

The AppHost reads `.env` and passes these values to the API as environment variables. `.env` is git-ignored.

The planned AI diagnostics service reads its LLM settings from the same `.env` file:

| `.env` variable | Purpose |
| --- | --- |
| `LLM_PROVIDER` | Which LLM provider the `LlmClient` uses |
| `LLM_MODEL` | Model name for that provider |
| `LLM_API_KEY` | API key for that provider |

A diagnosis sends the failed shipment (names, addresses, phone numbers and carrier errors) to the configured LLM provider.

The URLs above are the carriers' test environments. For production, use `https://onlinetools.ups.com` for UPS and `https://apis.fedex.com` for FedEx.

Do not commit carrier credentials. Provide them through `.env` locally, or through Azure Key Vault by setting `AZURE_KEY_VAULT_ENDPOINT`. For now the account and credentials are global per carrier; per-user carrier accounts are planned in [ADR 0001](docs/decisions/0001-carrier-account-credentials.md).

## API

All shipment endpoints require a bearer token.

| Method | Route | Description |
|--------|-------|-------------|
| `POST` | `/api/Users/register` | Create a user account |
| `POST` | `/api/Users/login` | Get an access token and refresh token |
| `POST` | `/api/Users/refresh` | Exchange a refresh token for a new access token |
| `POST` | `/api/Shipments` | Create a shipment with the selected carrier |
| `GET` | `/api/Shipments/{id}` | Get a shipment by ID |
| `POST` | `/api/Shipments/{id}/diagnosis` | *Planned.* Explain why a failed shipment was rejected and suggest a corrected request |

### Create a shipment

```http
POST /api/Shipments
Authorization: Bearer <token>
Content-Type: application/json

{
  "carrier": 1,
  "shipFrom": {
    "name": "Acme Warehouse",
    "street1": "123 Main St",
    "city": "Chicago",
    "state": "IL",
    "postalCode": "60601",
    "countryCode": "US",
    "phone": "3125550100"
  },
  "shipTo": {
    "name": "Jane Doe",
    "street1": "456 Oak Ave",
    "city": "Atlanta",
    "state": "GA",
    "postalCode": "30301",
    "countryCode": "US",
    "phone": "4045550100"
  },
  "packages": [
    {
      "weight": { "value": 5.5, "unit": 1 },
      "dimensions": { "length": 12, "width": 8, "height": 6, "unit": 1 },
      "description": "Books"
    }
  ],
  "serviceLevel": "Ground"
}
```

`phone` is optional, but the carriers may reject a shipment without one. Enum values are sent as numbers:

| Field | Values |
|-------|--------|
| `carrier` | `1` = UPS, `2` = FedEx |
| `weight.unit` | `1` = lb, `2` = kg |
| `dimensions.unit` | `1` = in, `2` = cm |
| `labelFormat` (response) | `1` = PDF, `2` = ZPL, `3` = URL |
| `status` (response) | `1` = Pending, `2` = Created, `3` = Failed |

Responses:

- **201 Created**: the carrier accepted the shipment. The body holds the shipment ID, tracking number, label data and carrier reference.
- **400 Bad Request**: the request failed validation.
- **422 Unprocessable Entity**: the carrier rejected the shipment. It is stored with status `Failed` and `errors` holds the carrier's own error codes and messages. If the carrier could not be reached or its response held no readable errors, `errors` holds a single `carrier_request_failed` entry.

Users can only read the shipments they created. Administrators can read all shipments.

### Diagnose a failed shipment (planned)

```http
POST /api/Shipments/{id}/diagnosis
Authorization: Bearer <token>
```

```json
{
  "explanation": "FedEx rejected the shipment because the recipient phone number is missing. FedEx requires a phone number for the recipient on every shipment.",
  "suggestedRequest": {
    "carrier": 2,
    "shipFrom": { "...": "unchanged" },
    "shipTo": { "...": "same as before", "phone": "<recipient phone number>" },
    "packages": [ { "...": "unchanged" } ],
    "serviceLevel": "Ground"
  }
}
```

`suggestedRequest` has the same shape as the `POST /api/Shipments` body. It is only a suggestion: nothing is resubmitted, and values the service cannot know (such as a missing phone number) are left as placeholders for the user to fill in.

Responses:

- **200 OK**: the explanation and the suggested request.
- **404 Not Found**: the shipment does not exist or belongs to another user.
- **409 Conflict**: the shipment's status is not `Failed`.
- **503 Service Unavailable**: the diagnostics service or the LLM provider could not be reached.

## Development

### Build

```bash
dotnet build
```

Warnings are treated as errors. Package versions are managed centrally in `Directory.Packages.props`.

### Database migrations

```bash
dotnet ef migrations add <Name> --project src/Infrastructure --startup-project src/Web --output-dir Data/Migrations
```

### Tests

Run the full suite:

```bash
dotnet test
```

| Project | Type | Needs Docker |
|---------|------|--------------|
| `tests/Domain.UnitTests` | Domain unit tests | No |
| `tests/Application.UnitTests` | Application unit tests | No |
| `tests/Infrastructure.IntegrationTests` | Persistence against PostgreSQL | Yes |
| `tests/Application.FunctionalTests` | End-to-end use cases against PostgreSQL | Yes |

The integration and functional tests start PostgreSQL through `tests/TestAppHost`.

The planned Python diagnostics service has its own tests, which do not call a real LLM:

```bash
cd src/ShipmentDiagnostics
uv sync
uv run pytest
```

### Design decisions

Decisions are recorded in [`docs/decisions`](docs/decisions):

- [0001 Carrier account credentials](docs/decisions/0001-carrier-account-credentials.md): accepted. Users connect their own carrier account once (bring your own account). Not built yet.
- [0002 Idempotency key](docs/decisions/0002-use-of-idempotency-key.md): proposed and still open. Retrying a failed shipment request safely is not implemented yet.
- [0003 AI diagnostics for failed shipments](docs/decisions/0003-ai-failure-diagnostics.md): accepted. A Python service explains failed shipments and suggests a corrected request. Not built yet.

### Licensing note

MediatR and AutoMapper (v14 and v16) are commercial for production use. They run in development and testing without a license key, and log a warning at startup. This project is not intended for production as it stands.

### CI

GitHub Actions (`.github/workflows/ci.yml`) restores, builds in Release and runs every test on each push.
