from types import SimpleNamespace

import pytest
from app.api import auth
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials


def test_configured_access_token_is_required(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_access_token="local-secret", environment="production"),
    )

    with pytest.raises(HTTPException) as missing:
        auth.require_api_access(None)
    assert missing.value.status_code == 401

    good = HTTPAuthorizationCredentials(scheme="Bearer", credentials="local-secret")
    assert auth.require_api_access(good) is None


def test_non_development_without_token_is_blocked(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_access_token=None, environment="production"),
    )

    with pytest.raises(HTTPException) as result:
        auth.require_api_access(None)
    assert result.value.status_code == 503


def test_development_can_run_without_access_token(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_access_token=None, environment="development"),
    )
    assert auth.require_api_access(None) is None
