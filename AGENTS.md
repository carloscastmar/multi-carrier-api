# Agent Guidelines for multi-carrier-api

## Project Overview

Clean Architecture .NET solution (v10.8.0) using Aspire for distributed development. Core domain: multi-carrier shipping integration (FedEx, UPS).

A Python AI diagnostics service (`src/ShipmentDiagnostics`) is planned: it explains why a carrier rejected a shipment and suggests a corrected request. See [AI Diagnostics Service (Python)](#ai-diagnostics-service-python) and [ADR 0003](docs/decisions/0003-ai-failure-diagnostics.md).

## Build & Run

```bash
# Build
dotnet build

# Run
dotnet run --project ./src/AppHost
```

The Aspire dashboard opens automatically showing all services and logs.

## Testing

```bash
# Run all tests
dotnet test

# Run specific test project
dotnet test --project tests/Application.UnitTests
```

### Test Categories

- **Unit tests** (`tests/*.UnitTests`): Fast, isolated tests
- **Functional tests** (`tests/Application.FunctionalTests`): End-to-end use cases against PostgreSQL started by `tests/TestAppHost` (needs Docker)
- **Integration tests** (`tests/Infrastructure.IntegrationTests`): PostgreSQL-backed infrastructure tests

## Architecture

### Layer Dependencies (strict, no cycles)

```
Web / AppHost → Infrastructure → Application → Domain
```

### Core Layers

| Layer | Purpose | Key Files |
|-------|---------|-----------|
| `src/Domain` | Core entities, value objects, domain events | `Entities/`, `Enums/`, `ValueObjects/`, `Events/` |
| `src/Application` | Use cases, commands, queries, business logic | `Shipments/` (feature), `DependencyInjection.cs` |
| `src/Infrastructure` | Data access, external adapters, identity | `Carriers/` (FedEx/UPS adapters), `Data/`, `Identity/` |
| `src/Web` | ASP.NET Core Minimal API endpoints, authentication, OpenAPI | `Program.cs`, `Endpoints/` (`IEndpointGroup`) |
| `src/AppHost` | Aspire orchestration, service composition | `appsettings.*.json` |
| `src/ServiceDefaults` | Shared service defaults (logging, health, etc.) | - |
| `src/ShipmentDiagnostics` | *Planned.* Python (FastAPI) AI service for failed shipments | `carrier_docs/<carrier>/`, `LlmClient` |

## Key Dependencies

- **Database**: PostgreSQL (via Npgsql)
- **Identity**: ASP.NET Core Identity with EF Core
- **CQRS/Mediator**: MediatR with pipeline behaviors
- **Mapping**: AutoMapper
- **External APIs**: FedEx, UPS (configurable adapters)

## Configuration & Environment

The AppHost defines service connections. Check `src/AppHost/appsettings.Development.json` and `aspire.config.json` for connection string patterns.

### Carrier Adapter Configuration

Each carrier has a real adapter and a mock. `Carriers:<Carrier>:UseMock` in `src/Web/appsettings.json` (bound to `CarriersOptions`) picks which one is registered. Both default to `true`. The real adapters also need `AccountNumber`, `ClientId` and `ClientSecret`, which come from the git-ignored `.env` file at the repository root (see `.env.example`); the AppHost passes them to the API.

### LLM Configuration

The planned diagnostics service reads `LLM_PROVIDER`, `LLM_MODEL` and `LLM_API_KEY` from the same `.env` file; the AppHost passes them to the Python service. Never commit the key.

## AI Diagnostics Service (Python)

*Planned, not built yet.* Design: [ADR 0003](docs/decisions/0003-ai-failure-diagnostics.md).

### Flow

```
POST /api/Shipments/{id}/diagnosis
  Web endpoint → DiagnoseShipment handler (Application) → IShipmentDiagnosticsClient (Infrastructure)
    → HTTP → src/ShipmentDiagnostics (Python) → LLM + carrier_docs/<carrier>/
```

- **.NET side**: use case in `Application/Shipments/Commands/DiagnoseShipment/`, interface `IShipmentDiagnosticsClient` in `Application/Common/Interfaces`, HTTP implementation in `Infrastructure/Diagnostics/`. The handler applies the `CreatedBy`/`Administrator` ownership rule and only accepts `Failed` shipments (409 otherwise).
- **Python side**: FastAPI app run by the AppHost; its resource name is a constant in `src/Shared/Services.cs` (`Services.ShipmentDiagnostics`), and the API reaches it through service discovery.

### Commands

```bash
cd src/ShipmentDiagnostics
uv sync          # install dependencies
uv run pytest    # run tests (no real LLM calls)
```

### Rules

- **Stateless**: the Python service never reads or writes the database. It only receives the shipment and its carrier errors from the .NET API.
- **On demand only**: a diagnosis runs when the user asks for it, never automatically when a shipment fails.
- **Provider-agnostic LLM**: all LLM calls go through the `LlmClient` interface. Provider SDKs are only imported in its implementations; the provider is chosen by `LLM_PROVIDER`.
- **Carrier docs in the repo**: curated documentation lives in `src/ShipmentDiagnostics/carrier_docs/<carrier>/` (`ups/`, `fedex/`). Only the docs of the shipment's carrier are sent to the LLM.
- **Return only**: the response is `explanation` + `suggestedRequest`. `suggestedRequest` must validate against the `POST /api/Shipments` body schema. Nothing is resubmitted automatically.
- **Never invent data**: no account numbers, credentials or personal data the service cannot know. Use a placeholder and say so in the explanation.
- **Tests**: mock the `LlmClient`; tests must not call a real provider.

## Code Scaffolding

Install template if needed:

```bash
dotnet new install Clean.Architecture.Solution.Template::10.8.0
```

Create new features in `./src/Application/`:

```bash
# Command
dotnet new ca-usecase --name CreateX --feature-name FeatureName --usecase-type command --return-type int

# Query
dotnet new ca-usecase -n GetX -fn FeatureName -ut query -rt XVm
```

## Coding Conventions

- **EditorConfig**: `.editorconfig` (4-space indent, LF line endings)
- **Naming**: PascalCase for types, camelCase for methods/params, `_camelCase` for private fields
- **Namespace**: File-scoped namespaces
- **Imports**: Sorted, system directives first, single group (no separation)
- **Python** (`src/ShipmentDiagnostics`): PEP 8, formatted and linted with `ruff`, type hints on public functions

## Important Notes

1. **Functional tests require AppHost**: They use `TestAppHost` project as a bootstrap
2. **Database interceptors**: `AuditableEntityInterceptor` and `DispatchDomainEventsInterceptor` are registered in infrastructure
3. **Pipeline behaviors**: Logging, exception handling, authorization, validation, and performance tracking are all registered in Application DI
4. **Guard validations**: Use `Guard.Against.Null()` for connection string validation
