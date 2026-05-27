import asyncpg
from fastapi import Request
from app.repositories.listing_repository import ListingRepository

pool: asyncpg.Pool | None = None


def get_listing_repo(request: Request) -> ListingRepository:
    return ListingRepository(request.app.state.pool)
