from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.application.ports import OpenAuthTransaction
from app.auth.domain.errors import UsernameTaken
from app.auth.domain.models import Account, LoginSession
from app.auth.domain.repositories import AccountRepository, SessionRepository
from app.auth.infrastructure.models import AuthSession, User


def to_account(row: User | None) -> Account | None:
    if row is None:
        return None
    return Account(
        row.id, row.username, row.password_hash, row.created_at, row.failed_count, row.locked_until
    )


class SqlAccounts:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def by_username(self, username: str) -> Account | None:
        result = await self.db.execute(select(User).where(User.username == username))
        return to_account(result.scalar_one_or_none())

    async def by_id(self, user_id: str) -> Account | None:
        return to_account(await self.db.get(User, user_id))

    async def add(self, account: Account) -> None:
        self.db.add(
            User(
                id=account.id,
                username=account.username,
                password_hash=account.password_hash,
                created_at=account.created_at,
                failed_count=account.failed_count,
                locked_until=account.locked_until,
            )
        )
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise UsernameTaken from exc

    async def save_login_state(self, account: Account) -> None:
        await self.db.execute(
            update(User)
            .where(User.id == account.id)
            .values(failed_count=account.failed_count, locked_until=account.locked_until)
        )

    async def save_password(self, account: Account) -> None:
        await self.db.execute(
            update(User)
            .where(User.id == account.id)
            .values(
                password_hash=account.password_hash,
                failed_count=account.failed_count,
                locked_until=account.locked_until,
            )
        )


class SqlSessions:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, token_hash: str) -> LoginSession | None:
        row = await self.db.get(AuthSession, token_hash)
        return (
            LoginSession(row.token_hash, row.user_id, row.expires_at, row.created_at)
            if row
            else None
        )

    def add(self, session: LoginSession) -> None:
        self.db.add(
            AuthSession(
                token_hash=session.token_hash,
                user_id=session.user_id,
                expires_at=session.expires_at,
                created_at=session.created_at,
            )
        )

    async def delete(self, token_hash: str) -> None:
        await self.db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))

    async def delete_expired(self, now: int) -> None:
        await self.db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))

    async def delete_for_user(self, user_id: str) -> None:
        await self.db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


class SqlAuthTransaction:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.accounts: AccountRepository = SqlAccounts(db)
        self.sessions: SessionRepository = SqlSessions(db)

    async def commit(self) -> None:
        await self.db.commit()


def auth_transactions(sessionmaker: async_sessionmaker[AsyncSession]) -> OpenAuthTransaction:
    @asynccontextmanager
    async def open_transaction() -> AsyncIterator[SqlAuthTransaction]:
        async with sessionmaker() as db:
            yield SqlAuthTransaction(db)

    return open_transaction
