"""Entry point for uvicorn (`shipment_diagnostics.main:app`), as run by the Aspire AppHost.

Importing this module reads the LLM settings, so tests use `create_app` instead.
"""

from shipment_diagnostics.app import create_app

app = create_app()
