from abc import ABC, abstractmethod

from .models import GenerationRequest, GenerationResponse


class ProviderError(RuntimeError):
    """Safe, user-facing provider failure without credentials or raw responses."""


class MissingAPIKeyError(ProviderError):
    """The default provider was needed but has no API key."""


class LLMProvider(ABC):
    name = "unknown"
    hosted = True

    @abstractmethod
    def generate(self, request: GenerationRequest) -> GenerationResponse:
        raise NotImplementedError
