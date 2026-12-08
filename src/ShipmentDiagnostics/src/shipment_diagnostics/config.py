import os
from dataclasses import dataclass

from shipment_diagnostics.llm import LlmClient, OpenAiLlmClient

SUPPORTED_PROVIDERS = ("openai",)


class ConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    api_key: str

    @classmethod
    def from_environment(cls) -> "Settings":
        values = {name: os.environ.get(name, "").strip() for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY")}
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise ConfigurationError(f"Missing environment variables: {', '.join(missing)}")
        provider = values["LLM_PROVIDER"].lower()
        if provider not in SUPPORTED_PROVIDERS:
            raise ConfigurationError(f"LLM_PROVIDER must be one of: {', '.join(SUPPORTED_PROVIDERS)}")
        return cls(provider=provider, model=values["LLM_MODEL"], api_key=values["LLM_API_KEY"])


def create_llm_client(settings: Settings) -> LlmClient:
    if settings.provider == "openai":
        return OpenAiLlmClient(api_key=settings.api_key, model=settings.model)
    raise ConfigurationError(f"Unsupported LLM_PROVIDER: {settings.provider}")
