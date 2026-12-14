"""Saved searches and the alerts they produce (PRD §7.7). The worker does the searching."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.dependencies import (
    get_alerts_repo,
    get_current_user_id,
    get_preferences_repo,
    get_user_repo,
)
from app.repositories.alerts_repository import AlertsRepository
from app.repositories.preferences_repository import PreferencesRepository
from app.repositories.user_repository import UserRepository

router = APIRouter()

Year = Field(default=None, ge=1900, le=2100)
Score = Field(default=None, ge=0, le=100)


class PreferenceCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    make: str = Field(..., min_length=1, max_length=40)
    model: str = Field(..., min_length=1, max_length=40)
    year_min: int | None = Year
    year_max: int | None = Year
    price_max: int | None = Field(default=None, gt=0)
    mileage_max: int | None = Field(default=None, gt=0)
    radius_miles: int = Field(default=50, ge=5, le=500)
    min_deal_score: int | None = Score
    min_risk_score: int | None = Score
    # Becomes the host name of a URL the worker scrapes, so only letters are allowed.
    craigslist_site: str | None = Field(default=None, pattern=r"^[a-z]{2,30}$")
    notify_email: bool = True

    @model_validator(mode="after")
    def years_in_order(self):
        if self.year_min and self.year_max and self.year_min > self.year_max:
            raise ValueError("year_min is after year_max")
        return self


class PreferenceResponse(PreferenceCreate):
    id: str
    zip_code: str | None  # searches are centred on the profile ZIP


class PreferenceList(BaseModel):
    items: list[PreferenceResponse]


class AlertItem(BaseModel):
    id: str
    listing_id: str
    title: str
    price: float
    url: str | None
    deal_score: float | None
    risk_score: float | None
    monthly_cost: float | None
    created_at: datetime
    opened_at: datetime | None


class AlertList(BaseModel):
    items: list[AlertItem]


def _public(preference) -> PreferenceResponse:
    return PreferenceResponse.model_validate(preference, from_attributes=True)


@router.get("/api/v1/preferences", response_model=PreferenceList)
async def list_preferences(
    user_id: str = Depends(get_current_user_id),
    prefs: PreferencesRepository = Depends(get_preferences_repo),
):
    return PreferenceList(items=[_public(p) for p in await prefs.list_for_user(user_id)])


@router.post("/api/v1/preferences", response_model=PreferenceResponse, status_code=201)
async def create_preference(
    body: PreferenceCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    prefs: PreferencesRepository = Depends(get_preferences_repo),
    users: UserRepository = Depends(get_user_repo),
):
    if not await users.get_by_user_id(user_id):
        raise HTTPException(409, {"error": "Add your ZIP code in your profile first."})
    limit = request.app.state.settings.MAX_SEARCHES_PER_USER
    created = await prefs.create(user_id, body.model_dump(), limit)
    if created is None:
        raise HTTPException(409, {"error": f"You can keep {limit} searches. Delete one first."})
    return _public(created)


@router.delete("/api/v1/preferences/{preference_id}", status_code=204)
async def delete_preference(
    preference_id: str,
    user_id: str = Depends(get_current_user_id),
    prefs: PreferencesRepository = Depends(get_preferences_repo),
):
    if not await prefs.delete(user_id, preference_id):
        raise HTTPException(404, {"error": "Search not found."})
    return Response(status_code=204)


@router.get("/api/v1/alerts", response_model=AlertList)
async def list_alerts(
    user_id: str = Depends(get_current_user_id),
    alerts: AlertsRepository = Depends(get_alerts_repo),
):
    rows = await alerts.list_for_user(user_id)
    return AlertList(items=[AlertItem.model_validate(a, from_attributes=True) for a in rows])


@router.post("/api/v1/alerts/{alert_id}/opened", status_code=204)
async def open_alert(
    alert_id: str,
    user_id: str = Depends(get_current_user_id),
    alerts: AlertsRepository = Depends(get_alerts_repo),
):
    if not await alerts.mark_opened(user_id, alert_id):
        raise HTTPException(404, {"error": "Alert not found."})
    return Response(status_code=204)
