from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, EmailStr
from typing import Optional
from app.repositories.user_repository import UserRepository
from app.dependencies import get_user_repo, get_current_user_id

router = APIRouter()


class UserPayload(BaseModel):
    email: EmailStr = Field(..., description="User's email address — must be unique")
    zip_code: Optional[str] = Field(default=None, description="User's ZIP code for regional pricing context")
    age_bracket: Optional[str] = Field(default=None, description="Age range, e.g. '25-34'")
    monthly_mileage_est: Optional[int] = Field(default=None, ge=0, description="Estimated miles driven per month")


@router.post("/api/v1/auth/onboard")
async def create_user_row(
    user: UserPayload,
    repo: UserRepository = Depends(get_user_repo),
    user_id: str = Depends(get_current_user_id),
):
    record = await repo.create(
        user_id=user_id,
        email=user.email,
        zip_code=user.zip_code,
        age_bracket=user.age_bracket,
        monthly_mileage_est=user.monthly_mileage_est,
    )

    if record is None:
        return {"created": False, "user_id": None, "detail": "Email already registered"}

    return {"created": True, "user_id": record.id}
