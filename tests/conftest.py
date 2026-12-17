import pytest

from shop.config import settings


@pytest.fixture(autouse=True)
def isolate_provider(monkeypatch):
    # Test suites must never make authenticated production calls.
    monkeypatch.setattr(settings, "xrocket_token", None)
    monkeypatch.setattr(settings, "xrocket_testnet", False)
