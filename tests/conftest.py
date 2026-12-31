import os

import pytest


@pytest.fixture(autouse=True)
def no_developer_provider_settings(monkeypatch):
    """Keep a developer's real key and settings out of the tests."""
    for name in list(os.environ):
        if name.startswith(("NVIDIA_", "CONTEXT_HUB_")):
            monkeypatch.delenv(name)
