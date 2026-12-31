from __future__ import annotations

import os
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError, field_validator

from .base import ProviderError


class ProviderSettings(BaseModel):
    """Settings for NVIDIA, the default and only AI provider."""

    provider: str = "nvidia"
    model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    api_key: str | None = None
    base_url: str = "https://integrate.api.nvidia.com/v1"
    timeout: float = Field(default=60.0, gt=0)
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_tokens: int = Field(default=800, gt=0)
    max_context_chars: int = Field(default=12000, gt=0)
    retries: int = Field(default=2, ge=0, le=5)
    reasoning_effort: Literal["none", "low", "high"] = "none"

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password:
            raise ValueError("base_url must not contain embedded credentials")
        return value.rstrip("/")

    @classmethod
    def from_env(cls) -> "ProviderSettings":
        values: dict[str, object] = {}
        # Optional: a leftover setting for a removed provider must be reported, not ignored.
        provider = os.getenv("CONTEXT_HUB_PROVIDER", "").strip().lower()
        if provider:
            values["provider"] = provider
        if provider in {"", "nvidia"}:
            for env, field in (
                ("NVIDIA_API_KEY", "api_key"),
                ("NVIDIA_MODEL", "model"),
                ("NVIDIA_BASE_URL", "base_url"),
                ("NVIDIA_REASONING_EFFORT", "reasoning_effort"),
            ):
                if os.getenv(env):
                    values[field] = os.environ[env]
        for env, field in (
            ("CONTEXT_HUB_TIMEOUT", "timeout"),
            ("CONTEXT_HUB_TEMPERATURE", "temperature"),
            ("CONTEXT_HUB_MAX_TOKENS", "max_tokens"),
            ("CONTEXT_HUB_MAX_CONTEXT_CHARS", "max_context_chars"),
            ("CONTEXT_HUB_RETRIES", "retries"),
        ):
            if os.getenv(env):
                values[field] = os.environ[env]
        try:
            return cls(**values)
        except ValidationError as exc:
            # Omit input values: a rejected URL may contain embedded credentials.
            details = "; ".join(f"{error['loc'][0]}: {error['msg']}" for error in exc.errors())
            raise ProviderError(f"Invalid provider configuration ({details}).") from None
