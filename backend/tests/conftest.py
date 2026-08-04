"""Shared test fixtures.

Settings are a cached singleton, so every test that touches configuration must
start from a clean environment or results depend on test ordering.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from docsight.config import Settings, reset_settings_cache


@pytest.fixture(autouse=True)
def _isolate_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove all DOCSIGHT_* variables and clear the settings cache."""
    import os

    for key in [k for k in os.environ if k.startswith("DOCSIGHT_")]:
        monkeypatch.delenv(key, raising=False)
    reset_settings_cache()
    yield
    reset_settings_cache()


@pytest.fixture
def settings() -> Settings:
    """Default settings, independent of any ambient environment."""
    return Settings()
