from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.clients.nhtsa import NHTSAClient
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.scores_repository import ScoresRepository
from app.repositories.user_repository import UserRepository
from app.services.llm import LLMService


def get_nhtsa_client(request: Request) -> NHTSAClient:
    return request.app.state.nhtsa


def get_llm_service(request: Request) -> LLMService:
    return request.app.state.llm


def get_listing_repo(request: Request) -> ListingRepository:
    return ListingRepository(request.app.state.pool)


def get_user_repo(request: Request) -> UserRepository:
    return UserRepository(request.app.state.pool)


def get_market_comps_repo(request: Request) -> MarketCompsRepository:
    return MarketCompsRepository(request.app.state.pool)


def get_scores_repo(request: Request) -> ScoresRepository:
    return ScoresRepository(request.app.state.pool)


def get_embedding_repo(request: Request) -> EmbeddingRepository:
    return EmbeddingRepository(
        request.app.state.pool, request.app.state.settings.SIMILARITY_THRESHOLD
    )


def get_current_user_id(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
) -> str:
    try:
        payload = jwt.decode(
            credentials.credentials,
            request.app.state.jwks,
            algorithms=["ES256"],
            audience="authenticated",
        )
        return payload["sub"]
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        ) from None
