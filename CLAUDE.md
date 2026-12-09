# Project: Multi-Carrier Shipping API

A .NET API that creates shipments through one interface over multiple carriers (UPS, FedEx) and stores them with tracking and label data. Built with Clean Architecture and run with .NET Aspire. A Python AI service explains failed shipments and suggests a corrected request (`src/ShipmentDiagnostics`, see `docs/decisions/0003-ai-failure-diagnostics.md`).

## Tech Stack (WHAT)
- **Runtime:** .NET 10 (SDK pinned in `global.json`), Minimal APIs, nullable enabled
- **Orchestration:** .NET Aspire (`src/AppHost`), ServiceDefaults for OpenTelemetry, health checks and service discovery
- **Data:** EF Core + PostgreSQL (Npgsql), ASP.NET Core Identity with bearer tokens
- **Patterns:** Clean Architecture, CQRS with MediatR, FluentValidation, AutoMapper, Ardalis.GuardClauses
- **API docs:** OpenAPI + Scalar (`/scalar`)
- **Tests:** NUnit, Shouldly, Moq, Respawn; Aspire `TestAppHost` provides PostgreSQL for integration and functional tests
- **AI diagnostics:** Python 3.12+, FastAPI, Pydantic, `uv`, `pytest`, `ruff`; provider-agnostic LLM behind an `LlmClient` protocol, OpenAI (`openai` SDK, structured outputs) implemented

## Architecture (WHY)
Dependencies only flow inward:
`Web / AppHost` ──> `Infrastructure` ──> `Application` ──> `Domain`

1. **Domain:** Entities, Value Objects, Enums, Domain Events and Constants. No EF Core and no web references (only `MediatR.Contracts` for events). Entities protect their own state: private setters, a static `Create(...)` factory and intent methods (`MarkCreated`, `MarkFailed`), never public setters.
2. **Application:** Use cases organised by feature (`Shipments/Commands/<UseCase>/`, `Shipments/Queries/<UseCase>/`). Each use case is a command/query record, its handler and its `AbstractValidator`. Interfaces live in `Common/Interfaces` (`IApplicationDbContext`, `ICarrierShipmentAdapter`, `ICarrierAdapterFactory`). Cross-cutting concerns go in pipeline behaviours (`Common/Behaviours`), not in handlers.
3. **Infrastructure:** Implements the Application interfaces: `ApplicationDbContext`, entity configurations, interceptors (auditing, domain-event dispatch), Identity and carrier adapters.
4. **Web:** Thin endpoint groups (`IEndpointGroup` in `Endpoints/`) that only call `ISender.Send(...)` and turn the result into `TypedResults`. No business logic and no `DbContext` access in endpoints.
5. **AppHost / ServiceDefaults / Shared:** Wiring only. Resource names are constants in `src/Shared/Services.cs`; never hard-code them.
6. **ShipmentDiagnostics (Python):** A separate FastAPI service run by the AppHost. It sits outside the .NET layers: the API calls it through `IShipmentDiagnosticsClient` (interface in Application, HTTP implementation in `Infrastructure/Diagnostics/`), reached by service discovery. It is stateless and never reads the database.

## AI Diagnostics Rules
- **On demand only:** `POST /api/Shipments/{id}/diagnosis` (use case `Shipments/Commands/DiagnoseShipment/`). Nothing runs automatically when a shipment fails.
- **REST contract:** the service answers `POST /diagnoses`. Example bodies in `src/ShipmentDiagnostics/contract/` are checked by both the .NET and the Python tests; change both sides and the examples together.
- **No retries from .NET:** `ShipmentDiagnosticsClient` drops the standard resilience handler (the service retries the LLM itself) and waits up to 100 s. Outages become `ShipmentDiagnosticsUnavailableException` → 503.
- **Only `Failed` shipments:** any other status returns 409. The data-isolation rule (`CreatedBy`, or `Administrator`) applies to this endpoint too.
- **Return only:** the response is `explanation` + `suggestedRequest`, which has the same shape as the `POST /api/Shipments` body and must validate against it (`<FILL_IN>` marks values the user must provide; `null` when the request cannot fix the failure). Never resubmit it automatically (retry/idempotency is still open in ADR 0002).
- **Provider-agnostic LLM:** all LLM calls go through `LlmClient`. Provider SDKs are imported only in its implementations; provider and model come from `LLM_PROVIDER` / `LLM_MODEL`.
- **Carrier docs in the repo:** curated docs live in `src/ShipmentDiagnostics/carrier_docs/<carrier>/`. Only the shipment's carrier docs go to the LLM.
- **The model proposes, the service applies:** the model returns field changes limited to `EditablePath` (`llm.py`), and `guardrails.check_and_apply` applies them to the original request. Carrier, packages, weights and dimensions are never editable. Personal fields (name, street, phone) may only become `<FILL_IN>`.
- **Fail safe:** any guardrail violation discards the model's answer and returns a summary of the carrier errors with no suggestion. Outages and account/credential codes (`_NON_REQUEST_CODES`) and instruction-like input never reach the model.
- **Secrets:** `LLM_API_KEY` comes from the git-ignored `.env` (passed by the AppHost), never from committed config.
- **Privacy:** personal fields are tokenised and free text is scrubbed in `pii.py`; a leak check blocks any prompt that still holds a personal value. City, state, postal code and country are sent. Calls use `store=False`. Logs carry codes and outcomes only.
- **Tests and evals:** use `ScriptedLlmClient`; tests never call a real provider. A behaviour change to the prompt, guardrails or carrier notes needs eval cases in `evals/data/cases.json`; a new guardrail needs an attack in `evals/data/attacks.json`. Live evals (`uv run python -m evals --live`) cost money: run them only when asked.

## Carrier Integration Rules
- All carriers sit behind `ICarrierShipmentAdapter`, chosen by `CarrierType` through `ICarrierAdapterFactory`. Handlers never refer to a specific carrier class.
- Each carrier has a real adapter (`Infrastructure/Carriers/<Carrier>/`) and a mock (`Infrastructure/Carriers/Mock<Carrier>Adapter.cs`). `Carriers:<Carrier>:UseMock` in configuration chooses which one is registered in `DependencyInjection.AddCarrierAdapters`.
- Adding a carrier means: a new `CarrierType` value, a real adapter and a mock, an options entry in `CarriersOptions` and `appsettings.json`, registration in `AddCarrierAdapters`, its documentation in `src/ShipmentDiagnostics/carrier_docs/<carrier>/`, plus tests.
- Carrier-specific request/response shapes stay inside the adapter. Map them to `ShipmentRequest` / `CarrierShipmentResponse`; never let them reach Application or Domain.
- An expected carrier rejection returns `CarrierShipmentResponse.Failure(...)`; it does not throw. The handler stores the shipment as `Failed` and the endpoint returns 422.
- Never commit carrier credentials. `AccountNumber`, `ClientId` and `ClientSecret` are not in `appsettings.json` at all; they come from the git-ignored `.env` file at the repo root (read by the AppHost, see `.env.example`) or Key Vault.

## Coding Principles & Guardrails
- **No over-engineering:** Build exactly what was asked. Don't add abstractions, configuration, docstrings or error handling nobody requested.
- **Surgical changes:** Don't refactor, reformat or "improve" nearby code. Match the existing style (`.editorconfig`, `_camelCase` fields, constructor injection, file-scoped namespaces). Mention unrelated problems you spot instead of fixing them.
- **No silent assumptions:** If an entity property, route, status transition or carrier behaviour is unclear, ask before writing code.
- **Fail fast:** Validate incoming requests with FluentValidation in Application. Put domain invariants in Domain factories and methods. Don't validate raw input deep in Infrastructure.
- **Single source for field lengths:** Column limits live in `Domain/Constants/ShipmentFieldLengths.cs`, used by both the validators and the EF configurations. Change them there only.
- **Async first:** All I/O is async and passes the `CancellationToken` all the way through.
- **Data isolation:** Shipment reads are limited to the user who created them (`CreatedBy`), except for `Administrator`. Every new query must keep this rule.
- **Warnings are errors** (`TreatWarningsAsErrors`). Fix the warning; don't suppress it without asking.
- **Packages:** Versions are managed centrally in `Directory.Packages.props`. Add `<PackageVersion>` there and a version-less `<PackageReference>` in the `.csproj`.

## Core Commands (HOW)

### Build & Run
- Build: `dotnet build`
- Run the full Aspire stack (needs Docker for PostgreSQL): `dotnet run --project src/AppHost`
- In Development, the database is migrated and seeded on startup (`InitialiseDatabaseAsync`).

### EF Core Migrations (from repo root)
- Add: `dotnet ef migrations add <Name> --project src/Infrastructure --startup-project src/Web --output-dir Data/Migrations`
- Never edit an existing migration that has been pushed; add a new one instead.

### Testing
- All tests (as CI runs them): `dotnet test`
- Fast, no Docker: `dotnet test tests/Domain.UnitTests` and `dotnet test tests/Application.UnitTests`
- `Infrastructure.IntegrationTests` and `Application.FunctionalTests` start PostgreSQL through `TestAppHost` and need Docker.
- Functional tests inherit from `TestBase`, which resets the database before each test.

### Python (`src/ShipmentDiagnostics`)
- Install: `uv sync`
- Test: `uv run pytest`
- Lint/format: `uv run ruff check` and `uv run ruff format`
- Offline evals: `uv run python -m evals` (also run by `pytest`); live: `uv run python -m evals --live`
- Python code follows PEP 8 with type hints on public functions. Dependencies are declared in `pyproject.toml` and locked in `uv.lock`.

## Workflow
1. State a short plan with a check for each step (e.g. "add validator → test for the invalid input fails, then passes").
2. Bug fix: write a failing test first. New feature: add tests at the right level (Domain unit, Application unit, functional).
3. Before committing, run `dotnet build` and the relevant tests. CI (`.github/workflows/ci.yml`) builds in Release and runs every test on every push. A second CI job runs `ruff` and `pytest` (including the offline evals) for the Python service.
4. Commit messages use Conventional Commits, matching the history: `feat(scope):`, `fix(scope):`, `chore:`, `ci:`.
