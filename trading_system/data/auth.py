from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Callable

import keyring
from dotenv import load_dotenv
import pyotp


class SmartAPIAuthError(RuntimeError):
    pass


@dataclass(slots=True)
class SmartAPIAuthConfig:
    api_key: str
    client_code: str
    pin: str
    totp_keyring_service: str = "angelone"
    totp_keyring_username: str = "totp_secret"

    @classmethod
    def from_env(cls) -> "SmartAPIAuthConfig":
        _project_root = Path(__file__).resolve().parents[2]
        load_dotenv(_project_root / ".env")
        api_key = os.getenv("ANGEL_API_KEY", "")
        client_code = os.getenv("ANGEL_CLIENT_CODE", "")
        pin = os.getenv("ANGEL_PIN", "")
        if not api_key or not client_code or not pin:
            raise SmartAPIAuthError(
                "Missing required env vars: ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN"
            )
        return cls(api_key=api_key, client_code=client_code, pin=pin)


def store_totp_secret(secret: str, service: str = "angelone", username: str = "totp_secret") -> None:
    keyring.set_password(service, username, secret)


class SmartAPISessionManager:
    def __init__(
        self,
        config: SmartAPIAuthConfig,
        smart_connect_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.config = config
        self.smart_connect_factory = smart_connect_factory

    def _resolve_factory(self) -> Callable[[str], Any]:
        if self.smart_connect_factory is not None:
            return self.smart_connect_factory
        try:
            from SmartApi import SmartConnect  # type: ignore
        except Exception as exc:
            raise SmartAPIAuthError(
                "smartapi-python SDK import failed. Install package 'smartapi-python'."
            ) from exc
        return SmartConnect

    def _get_totp_secret(self) -> str:
        secret = keyring.get_password(
            self.config.totp_keyring_service,
            self.config.totp_keyring_username,
        )
        if not secret:
            raise SmartAPIAuthError(
                "TOTP secret not found in keyring. Call store_totp_secret(...) during setup."
            )
        return secret

    def create_authenticated_client(self) -> tuple[Any, dict[str, Any]]:
        secret = self._get_totp_secret()
        totp = pyotp.TOTP(secret).now()
        factory = self._resolve_factory()
        client = factory(self.config.api_key, timeout=30)
        response = client.generateSession(
            self.config.client_code,
            self.config.pin,
            totp,
        )
        if not isinstance(response, dict):
            raise SmartAPIAuthError("Unexpected SmartAPI session response type")
        if response.get("status") is False:
            message = response.get("message", "Unknown auth failure")
            raise SmartAPIAuthError(f"SmartAPI authentication failed: {message}")
        return client, response
