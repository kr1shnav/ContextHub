from .base import ProviderError
from .config import ProviderSettings
from .nvidia import NVIDIAProvider

NOT_CONFIGURED = (
    "This command needs a hosted model, and none is configured. "
    "To opt in to NVIDIA, set CONTEXT_HUB_PROVIDER=nvidia and NVIDIA_API_KEY, "
    "then check the result with `ctx provider status`."
)


def get_provider(settings: ProviderSettings | None = None) -> NVIDIAProvider:
    """Return the explicitly selected hosted provider; never choose one implicitly."""
    settings = settings or ProviderSettings.from_env()
    if settings.provider is None:
        raise ProviderError(NOT_CONFIGURED)
    if settings.provider.lower() == "nvidia":
        return NVIDIAProvider(settings)
    raise ProviderError(
        f"Unsupported provider: {settings.provider}. "
        "Set CONTEXT_HUB_PROVIDER=nvidia, or unset it to use local commands only."
    )
