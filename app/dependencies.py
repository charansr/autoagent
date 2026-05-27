import asyncpg
from fastapi import Request
from app.repositories.listing_repository import ListingRepository


def get_listing_repo(request: Request) -> ListingRepository:
    pool: asyncpg.Pool = request.app.state.pool
    return ListingRepository(pool)
