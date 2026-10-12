from fastapi.testclient import TestClient

from app.main import app


def preflight(origin: str):
    return TestClient(app).options(
        "/api/v1/quota",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )


def test_web_app_origin_allowed():
    r = preflight("http://localhost:5173")
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_unknown_origin_rejected():
    assert "access-control-allow-origin" not in preflight("https://evil.example").headers
