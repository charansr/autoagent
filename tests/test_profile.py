"""Profile endpoints the web app's onboarding and settings pages use, plus the listing's
url/saved fields. Fakes only."""

from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.dependencies as deps
from app.repositories.user_repository import EmailTaken, UserRecord
from app.routes.me import router as me_router
from app.routes.onboard import router as onboard_router

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class FakeUsers:
    def __init__(self):
        self.rows: dict[str, UserRecord] = {}

    async def get_by_user_id(self, user_id):
        return self.rows.get(user_id)

    async def upsert(self, *, user_id, email, zip_code, age_bracket, monthly_mileage_est):
        if any(r.email == email and r.id != user_id for r in self.rows.values()):
            raise EmailTaken
        self.rows[user_id] = UserRecord(
            id=user_id, email=email, zip_code=zip_code, age_bracket=age_bracket,
            monthly_mileage_est=monthly_mileage_est, api_calls_today=0, api_calls_month=0,
            created_at=NOW,
        )  # fmt: skip
        return self.rows[user_id]

    async def create(self, **kw):
        if kw["user_id"] in self.rows:
            return None
        return await self.upsert(**kw)


def client(users, claims=None):
    app = FastAPI()
    app.include_router(me_router)
    app.include_router(onboard_router)
    claims = claims or {"sub": "u1", "email": "real@example.com"}
    app.dependency_overrides[deps.get_token_claims] = lambda: claims
    app.dependency_overrides[deps.get_user_repo] = lambda: users
    return TestClient(app)


def test_put_me_creates_then_updates_the_profile():
    users = FakeUsers()
    c = client(users)
    assert c.get("/api/v1/auth/me").status_code == 404

    r = c.put("/api/v1/auth/me", json={"zip_code": "94568", "age_bracket": "25-34"})
    assert r.status_code == 200 and r.json()["email"] == "real@example.com"

    r = c.put("/api/v1/auth/me", json={"zip_code": "10001", "monthly_mileage_est": 800})
    assert r.json()["zip_code"] == "10001"
    assert c.get("/api/v1/auth/me").json()["monthly_mileage_est"] == 800


def test_put_me_validates_zip_age_and_mileage():
    c = client(FakeUsers())
    for bad in ({"zip_code": "abc"}, {"age_bracket": "12-17"}, {"monthly_mileage_est": -1}):
        assert c.put("/api/v1/auth/me", json=bad).status_code == 422


def test_onboard_takes_the_email_from_the_token_not_the_body():
    # Otherwise anyone could claim someone else's email and block their sign-up.
    users = FakeUsers()
    client(users).post("/api/v1/auth/onboard", json={"email": "victim@example.com"})
    assert users.rows["u1"].email == "real@example.com"


def test_put_me_conflicting_email_is_409():
    users = FakeUsers()
    client(users).put("/api/v1/auth/me", json={})
    other = client(users, {"sub": "u2", "email": "real@example.com"})
    assert other.put("/api/v1/auth/me", json={}).status_code == 409
