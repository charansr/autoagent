from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field

from app.dependencies import get_token_claims, get_user_repo
from app.repositories.user_repository import UserRepository
from app.routes.me import ProfileUpdate

router = APIRouter()


class UserPayload(ProfileUpdate):
    """Same validated profile fields as PUT /auth/me, plus the email."""

    email: EmailStr = Field(..., description="User's email address — must be unique")


class OnboardResponse(BaseModel):
    created: bool
    user_id: str | None
    detail: str | None = None


@router.post("/api/v1/auth/onboard", response_model=OnboardResponse)
async def create_user_row(
    user: UserPayload,
    repo: UserRepository = Depends(get_user_repo),
    claims: dict = Depends(get_token_claims),
):
    record = await repo.create(
        user_id=claims["sub"],
        # The verified token's email wins: a client must not be able to claim someone else's.
        email=claims.get("email") or user.email,
        zip_code=user.zip_code,
        age_bracket=user.age_bracket,
        monthly_mileage_est=user.monthly_mileage_est,
    )

    if record is None:
        # ON CONFLICT DO NOTHING hides which key clashed: the caller's own id is not an email clash.
        if await repo.get_by_user_id(claims["sub"]):
            return {"created": False, "user_id": claims["sub"], "detail": "Already onboarded"}
        return {"created": False, "user_id": None, "detail": "Email already registered"}

    return {"created": True, "user_id": record.id}
