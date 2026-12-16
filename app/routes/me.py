from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies import get_current_user_id, get_token_claims, get_user_repo
from app.repositories.user_repository import EmailTaken, UserRepository

router = APIRouter()

# Must match the keys of scoring.cost.AGE_FACTOR, which prices insurance by bracket.
AgeBracket = Literal["18-24", "25-34", "35-44", "45-54", "55-64", "65+"]


class UserProfile(BaseModel):
    id: str
    email: str
    zip_code: str | None
    age_bracket: str | None
    monthly_mileage_est: int | None
    created_at: datetime


class ProfileUpdate(BaseModel):
    """Full replacement of the editable fields (PUT): an omitted field is cleared."""

    zip_code: str | None = Field(default=None, pattern=r"^\d{5}$")
    age_bracket: AgeBracket | None = None
    monthly_mileage_est: int | None = Field(default=None, ge=0, le=20_000)


def _profile(record) -> UserProfile:
    return UserProfile(**{k: getattr(record, k) for k in UserProfile.model_fields})


@router.get("/api/v1/auth/me", response_model=UserProfile)
async def get_user_profile(
    repo: UserRepository = Depends(get_user_repo),
    user_id: str = Depends(get_current_user_id),
):
    record = await repo.get_by_user_id(user_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return _profile(record)


@router.put("/api/v1/auth/me", response_model=UserProfile)
async def update_user_profile(
    body: ProfileUpdate,
    claims: dict = Depends(get_token_claims),
    repo: UserRepository = Depends(get_user_repo),
):
    # Upsert, so the web app's onboarding form works whether or not the extension already
    # created a bare profile row. The email comes from the verified token, never the client.
    if not claims.get("email"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Token has no email claim")
    try:
        record = await repo.upsert(
            user_id=claims["sub"], email=claims["email"], **body.model_dump()
        )
    except EmailTaken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    return _profile(record)
