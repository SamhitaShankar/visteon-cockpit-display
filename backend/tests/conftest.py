"""Pytest configuration isolating backend tests from deployment .env auth tokens."""

from __future__ import annotations

import os
import pytest


@pytest.fixture(autouse=True)
def _isolate_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure local .env VISTEON_ACCESS_TOKEN does not leak into unrelated tests."""
    for var in ("VISTEON_ACCESS_TOKEN", "VISTEON_TRUSTED_CONTROL_HOSTS", "VISTEON_ALLOW_LAN_CONTROL"):
        if var in os.environ:
            monkeypatch.delenv(var, raising=False)
