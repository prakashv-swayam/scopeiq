"""The tests must give the same result whether or not the switches are set in the PowerShell window."""

import pytest


@pytest.fixture(autouse=True)
def _switches_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCOPEIQ_AGENT", raising=False)
    monkeypatch.delenv("CONTRACT_STEP", raising=False)
