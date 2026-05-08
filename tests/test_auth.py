import os

import pytest

from trading_system.data.auth import (
    SmartAPIAuthConfig,
    SmartAPIAuthError,
    SmartAPISessionManager,
)


@pytest.fixture(autouse=True)
def _ignore_dotenv_file(monkeypatch):
    monkeypatch.setattr("trading_system.data.auth.load_dotenv", lambda *_a, **_kw: None)


class _FakeSmartConnect:
    def __init__(self, api_key: str, **kwargs: object) -> None:
        self.api_key = api_key

    def generateSession(self, client_code: str, pin: str, totp: str):
        if not totp:
            return {"status": False, "message": "Missing TOTP"}
        return {"status": True, "data": {"jwtToken": "token"}, "message": "SUCCESS"}


def test_auth_config_from_env(monkeypatch) -> None:
    monkeypatch.setenv("ANGEL_API_KEY", "api")
    monkeypatch.setenv("ANGEL_CLIENT_CODE", "client")
    monkeypatch.setenv("ANGEL_PIN", "1234")
    cfg = SmartAPIAuthConfig.from_env()
    assert cfg.api_key == "api"
    assert cfg.client_code == "client"
    assert cfg.pin == "1234"


def test_auth_config_from_env_missing(monkeypatch) -> None:
    monkeypatch.delenv("ANGEL_API_KEY", raising=False)
    monkeypatch.delenv("ANGEL_CLIENT_CODE", raising=False)
    monkeypatch.delenv("ANGEL_PIN", raising=False)
    with pytest.raises(SmartAPIAuthError):
        SmartAPIAuthConfig.from_env()


def test_create_authenticated_client(monkeypatch) -> None:
    cfg = SmartAPIAuthConfig(api_key="api", client_code="client", pin="1234")
    monkeypatch.setattr(
        "trading_system.data.auth.keyring.get_password",
        lambda service, username: "BASE32SECRET3232",
    )

    manager = SmartAPISessionManager(
        config=cfg,
        smart_connect_factory=_FakeSmartConnect,
    )
    client, session = manager.create_authenticated_client()
    assert client.api_key == "api"
    assert session["status"] is True
