from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field

from app.dependencies import get_token_claims, get_user_repo
from app.repositories.user_repository import UserRepository

router = APIRouter()


class UserPayload(BaseModel):
    email: EmailStr = Field(..., description="User's email address — must be unique")
    zip_code: str | None = Field(
        default=None, description="User's ZIP code for regional pricing context"
    )
    age_bracket: str | None = Field(default=None, description="Age range, e.g. '25-34'")
    monthly_mileage_est: int | None = Field(
        default=None, ge=0, description="Estimated miles driven per month"
    )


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
        return {"created": False, "user_id": None, "detail": "Email already registered"}

    return {"created": True, "user_id": record.id}
