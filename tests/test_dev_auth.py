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
