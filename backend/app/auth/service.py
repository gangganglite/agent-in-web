import hashlib
import secrets
from collections.abc import Callable

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import DUMMY_HASH, hash_password, verify_password
from app.db import AuthSession, User

MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
SESSION_SECONDS = 7 * 24 * 3600
COOKIE_NAME = "aiw_session"


class LoginRejected(Exception):
    pass


class LoginLocked(Exception):
    def __init__(self, seconds_left: int) -> None:
        super().__init__(seconds_left)
        self.seconds_left = seconds_left


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def delete_expired_sessions(db: AsyncSession, now: int) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))


async def login(
    db: AsyncSession,
    username: str,
    password: str,
    now: int,
) -> str:
    user = await get_user_by_username(db, username)
    if user is None:
        verify_password(password, DUMMY_HASH)
        raise LoginRejected

    if user.locked_until is not None and user.locked_until > now:
        raise LoginLocked(user.locked_until - now)
    if user.locked_until is not None:
        user.locked_until = None
        user.failed_count = 0

    if not verify_password(password, user.password_hash):
        user.failed_count += 1
        if user.failed_count >= MAX_FAILURES:
            user.locked_until = now + LOCK_SECONDS
        await db.commit()
        raise LoginRejected

    user.failed_count = 0
    user.locked_until = None
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=sha256_hex(token),
            user_id=user.id,
            expires_at=now + SESSION_SECONDS,
            created_at=now,
        ),
    )
    await delete_expired_sessions(db, now)
    await db.commit()
    return token


async def resolve_user_id(
    db: AsyncSession,
    token: str | None,
    now: int,
) -> str | None:
    if not token:
        return None
    row = await db.get(AuthSession, sha256_hex(token))
    if row is None or row.expires_at <= now:
        return None
    return row.user_id


async def logout(db: AsyncSession, token: str | None) -> None:
    if token:
        await db.execute(delete(AuthSession).where(AuthSession.token_hash == sha256_hex(token)))
        await db.commit()


async def create_user(
    db: AsyncSession,
    username: str,
    password: str,
    now: int,
) -> User:
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
    user = User(
        id=secrets.token_hex(16),
        username=username,
        password_hash=hash_password(password),
        failed_count=0,
        locked_until=None,
        created_at=now,
    )
    db.add(user)
    await db.commit()
    return user


async def reset_password(
    db: AsyncSession,
    username: str,
    password: str,
) -> bool:
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
    user = await get_user_by_username(db, username)
    if user is None:
        return False
    user.password_hash = hash_password(password)
    user.failed_count = 0
    user.locked_until = None
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    await db.commit()
    return True


Clock = Callable[[], int]
