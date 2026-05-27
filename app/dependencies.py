import os
import asyncpg
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from app.repositories.listing_repository import ListingRepository
from app.repositories.user_repository import UserRepository


SUPABASE_JWT_SECRET = os.environ["SUPABASE_JWT_SECRET"]


def get_listing_repo(request: Request) -> ListingRepository:
    return ListingRepository(request.app.state.pool)

def get_user_repo(request: Request) -> UserRepository:
    return UserRepository(request.app.state.pool)

def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
) -> str:
    try:
        payload = jwt.decode(
            credentials.credentials,
            SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
        )
        return payload["sub"]
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
