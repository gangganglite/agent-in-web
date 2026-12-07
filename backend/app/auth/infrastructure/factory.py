from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.application.service import AuthService
from app.auth.infrastructure.passwords import DUMMY_HASH, hash_password, verify_password
from app.auth.infrastructure.repositories import auth_transactions


def build_auth_service(sessionmaker: async_sessionmaker[AsyncSession]) -> AuthService:
    return AuthService(auth_transactions(sessionmaker), hash_password, verify_password, DUMMY_HASH)
