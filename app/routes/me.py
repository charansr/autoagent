from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_current_user_id, get_user_repo
from app.repositories.user_repository import UserRepository

router = APIRouter()

@router.get("/api/v1/auth/me")
async def get_user_profile(
    repo: UserRepository = Depends(get_user_repo),
    user_id: str = Depends(get_current_user_id),
):
    user_profile = await repo.get_by_user_id(user_id)
    if user_profile is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user_profile
   