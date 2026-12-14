"""Saved searches and alerts over HTTP."""

from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.dependencies as deps
from app.repositories.alerts_repository import Alert
from app.repositories.preferences_repository import Preference
from app.routes.preferences import router
from tests.test_gateway import make_settings

BODY = {"make": " Honda ", "model": "Civic", "price_max": 12000, "craigslist_site": "sfbay"}


class Prefs:
    def __init__(self):
        self.rows: list[Preference] = []

    async def create(self, user_id, values, limit):
        if len(self.rows) >= limit:
            return None
        self.rows.append(Preference(id=f"p{len(self.rows)}", user_id=user_id, **values))
        return self.rows[-1]

    async def list_for_user(self, user_id):
        return self.rows

    async def delete(self, user_id, preference_id):
        return preference_id == "p0"


class Alerts:
    async def list_for_user(self, user_id):
        return [
            Alert(
                id="a1",
                listing_id="L1",
                title="2015 Civic",
                price=9000,
                url=None,
                deal_score=70,
                risk_score=None,
                monthly_cost=400,
                created_at=datetime.now(UTC),
                opened_at=None,
                email="a@example.com",
            )  # fmt: skip
        ]

    async def mark_opened(self, user_id, alert_id):
        return alert_id == "a1"


class Users:
    def __init__(self, profile=True):
        self.profile = profile

    async def get_by_user_id(self, user_id):
        return object() if self.profile else None


def client(profile=True):
    app = FastAPI()
    app.state.settings = make_settings(MAX_SEARCHES_PER_USER=2)
    app.include_router(router)
    prefs = Prefs()
    app.dependency_overrides[deps.get_current_user_id] = lambda: "u1"
    app.dependency_overrides[deps.get_preferences_repo] = lambda: prefs
    app.dependency_overrides[deps.get_alerts_repo] = Alerts
    app.dependency_overrides[deps.get_user_repo] = lambda: Users(profile)
    return TestClient(app)


def test_create_and_list_a_search_up_to_the_limit():
    c = client()
    made = c.post("/api/v1/preferences", json=BODY)
    assert made.status_code == 201
    assert made.json()["make"] == "Honda" and made.json()["radius_miles"] == 50
    assert made.json()["notify_email"] is True and "user_id" not in made.json()
    c.post("/api/v1/preferences", json=BODY)
    assert c.post("/api/v1/preferences", json=BODY).status_code == 409
    assert len(c.get("/api/v1/preferences").json()["items"]) == 2


def test_a_profile_is_needed_first_for_the_zip():
    assert client(profile=False).post("/api/v1/preferences", json=BODY).status_code == 409


def test_bad_input_is_rejected():
    for bad in (
        {**BODY, "make": "  "},
        {**BODY, "craigslist_site": "evil.com/x"},  # becomes part of a URL the server scrapes
        {**BODY, "radius_miles": 5000},
        {**BODY, "min_deal_score": 101},
        {**BODY, "year_min": 2020, "year_max": 2010},
    ):
        assert client().post("/api/v1/preferences", json=bad).status_code == 422, bad


def test_delete_and_alerts():
    c = client()
    assert c.delete("/api/v1/preferences/p0").status_code == 204
    assert c.delete("/api/v1/preferences/other").status_code == 404
    [alert] = c.get("/api/v1/alerts").json()["items"]
    assert alert["title"] == "2015 Civic" and "email" not in alert
    assert c.post("/api/v1/alerts/a1/opened").status_code == 204
    assert c.post("/api/v1/alerts/zz/opened").status_code == 404


def test_a_malformed_id_is_a_422_not_a_500():
    import asyncpg

    from app.main import bad_value

    app = FastAPI()
    app.add_exception_handler(asyncpg.DataError, bad_value)

    @app.get("/boom")
    async def boom():
        raise asyncpg.DataError("invalid input for query argument $1")

    r = TestClient(app).get("/boom")
    assert r.status_code == 422 and "$1" not in r.text
