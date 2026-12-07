from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from app.auth.domain.repositories import AccountRepository, SessionRepository


class AuthTransaction(Protocol):
    accounts: AccountRepository
    sessions: SessionRepository

    async def commit(self) -> None: ...


OpenAuthTransaction = Callable[[], AbstractAsyncContextManager[AuthTransaction]]
