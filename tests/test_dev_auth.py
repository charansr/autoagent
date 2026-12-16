"""The local auth stand-in must issue tokens the real API dependency accepts."""

from types import SimpleNamespace

from fastapi.security import HTTPAuthorizationCredentials

from app.dependencies import get_token_claims
from scripts import dev_auth


def test_dev_token_passes_the_apis_jwt_check():
    token = dev_auth.session("a@b.co")["access_token"]
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(jwks={"keys": [dev_auth.PUBLIC]}))
    )
    claims = get_token_claims(
        request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )
    assert claims["email"] == "a@b.co" and claims["sub"] == dev_auth.session("a@b.co")["user"]["id"]


def _request(jwks, **state):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                jwks=jwks, settings=SimpleNamespace(jwks_url="https://x/jwks"), **state
            )
        )
    )


def _creds():
    token = dev_auth.session("a@b.co")["access_token"]
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_unknown_kid_refetches_jwks_once_then_accepts(monkeypatch):
    import app.dependencies as deps

    calls = []
    monkeypatch.setattr(
        deps, "fetch_jwks", lambda url: calls.append(url) or {"keys": [dev_auth.PUBLIC]}
    )
    req = _request({"keys": []})  # rotated key: the cached set does not know it
    assert get_token_claims(req, _creds())["email"] == "a@b.co"
    assert calls == ["https://x/jwks"]


def test_jwks_refetch_is_rate_limited(monkeypatch):
    import pytest
    from fastapi import HTTPException

    import app.dependencies as deps

    calls = []
    monkeypatch.setattr(deps, "fetch_jwks", lambda url: calls.append(url) or {"keys": []})
    req = _request({"keys": []})
    for _ in range(3):
        with pytest.raises(HTTPException) as e:
            get_token_claims(req, _creds())
        assert e.value.status_code == 401
    assert len(calls) == 1


def test_fetch_jwks_rejects_bad_bodies(monkeypatch):
    import httpx
    import pytest

    import app.dependencies as deps

    def fake(status, body):
        monkeypatch.setattr(
            httpx,
            "get",
            lambda url, timeout: httpx.Response(
                status, json=body, request=httpx.Request("GET", url)
            ),
        )

    fake(200, {"keys": [{"kid": "k"}]})
    assert deps.fetch_jwks("https://x")["keys"]
    for status, body in ((500, {}), (200, {"nope": 1}), (200, {"keys": "x"}), (200, [])):
        fake(status, body)
        with pytest.raises((httpx.HTTPStatusError, RuntimeError)):
            deps.fetch_jwks("https://x")
