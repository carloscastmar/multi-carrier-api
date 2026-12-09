# 3. AI diagnostics for failed shipments

## Status
Accepted

## Context
When a carrier rejects a shipment, the user gets the carrier's error codes and messages, which are often hard to understand and do not say how to fix the request. We want an AI layer that reads a failed shipment, explains the failure in plain language and suggests a corrected request, using the carriers' own documentation. The AI layer is written in Python.

## Decision
- **Separate Python service** (`src/ShipmentDiagnostics`, FastAPI), run by the Aspire AppHost and reached through service discovery.
- **On demand through the .NET API**: `POST /api/Shipments/{id}/diagnosis`. The .NET handler loads the shipment, applies the usual data-isolation rule (`CreatedBy`, or `Administrator`), accepts only `Failed` shipments and sends the shipment and its errors to the Python service. The Python service is stateless and never reads the database.
- **Provider-agnostic LLM**: the Python service talks to an internal `LlmClient` interface. Provider, model and key come from configuration (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` in `.env`).
- **Carrier documentation stored in the repository**: curated docs per carrier in `src/ShipmentDiagnostics/carrier_docs/<carrier>/`, loaded for the shipment's carrier.
- **Return only**: the response holds an explanation and a suggested request with the same shape as the `POST /api/Shipments` body. Nothing is resubmitted automatically; the user decides whether to send it.

## Consequences
- Some shipment data (city, state, postal code, country, service level, package sizes and scrubbed carrier errors) is sent to the configured LLM provider. Names, street lines, phone numbers and package descriptions are not.
- Adding a carrier also means adding its documentation to `carrier_docs/`.
- The suggestion may be wrong; it must be validated against the create-shipment schema and is never sent without the user.
- Automatic retry stays out of scope until the idempotency question ([ADR 0002](0002-use-of-idempotency-key.md)) is settled.
- CI must also run the Python tests.

## Implementation notes
- OpenAI is the first `LlmClient` implementation.
- The model returns a list of field changes, not a whole request; the service applies them to the original request after checking them. Personal fields are tokenised before the prompt is built and may only be set to `<FILL_IN>`.
- `suggestedRequest` is `null` when changing the request cannot fix the failure.
- The API talks to the service over REST (JSON). gRPC was considered and rejected: the LLM call dominates latency, and protobuf's handling of nulls and enum zero values fits the existing JSON shapes poorly. Example bodies in `src/ShipmentDiagnostics/contract/` are tested on both sides to keep them in step.
- The .NET client does not retry (the service retries the LLM call) and waits up to 100 seconds. Results are not cached.
