from .base import MissingAPIKeyError, ProviderError
from .config import ProviderSettings
from .nvidia import NVIDIAProvider

MISSING_API_KEY = (
    "NVIDIA API key is not configured. Set the NVIDIA_API_KEY environment variable and try again."
)


def get_provider(settings: ProviderSettings | None = None) -> NVIDIAProvider:
    """Return NVIDIA, or explain what is missing. There is no fallback provider."""
    settings = settings or ProviderSettings.from_env()
    if settings.provider.lower() != "nvidia":
        raise ProviderError(
            f"Unsupported provider: {settings.provider}. NVIDIA is the only provider; "
            "unset CONTEXT_HUB_PROVIDER."
        )
    if not settings.api_key:
        raise MissingAPIKeyError(MISSING_API_KEY)
    return NVIDIAProvider(settings)
