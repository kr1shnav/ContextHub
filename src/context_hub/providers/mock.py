from .base import LLMProvider
from .models import GenerationRequest, GenerationResponse


class MockProvider(LLMProvider):
    """Offline stand-in that adds no analysis; packets then rely on retrieval alone."""

    name = "Mock"
    hosted = False

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        return GenerationResponse(
            text='{"task_type":"task","domains":[],"keywords":[],"likely_files":[],"likely_symbols":[],"required_context":[],"ambiguities":[],"constraints":[],"confidence":0.5,"reasoning":"Local deterministic analysis; no model was used."}',
            model="mock",
            provider=self.name,
        )
