import hashlib
import secrets
from collections.abc import Callable

from app.auth.application.ports import OpenAuthTransaction
from app.auth.domain import login_policy
from app.auth.domain.errors import LoginRejected
from app.auth.domain.models import Account, LoginSession


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AuthService:
    def __init__(
        self,
        transaction: OpenAuthTransaction,
        hash_password: Callable[[str], str],
        verify_password: Callable[[str, str], bool],
        dummy_hash: str,
    ) -> None:
        self.transaction = transaction
        self.hash_password = hash_password
        self.verify_password = verify_password
        self.dummy_hash = dummy_hash

    async def login(self, username: str, password: str, now: int) -> str:
        async with self.transaction() as tx:
            account = await tx.accounts.by_username(username)
            if account is None:
                self.verify_password(password, self.dummy_hash)
                raise LoginRejected
            had_failures = account.failed_count != 0 or account.locked_until is not None
            login_policy.require_unlocked(account, now)
            if not self.verify_password(password, account.password_hash):
                login_policy.record_failure(account, now)
                await tx.accounts.save_login_state(account)
                await tx.commit()
                raise LoginRejected

            if had_failures:
                login_policy.clear_failures(account)
                await tx.accounts.save_login_state(account)
            token = secrets.token_urlsafe(32)
            tx.sessions.add(
                LoginSession(sha256_hex(token), account.id, now + login_policy.SESSION_SECONDS, now)
            )
            await tx.sessions.delete_expired(now)
            await tx.commit()
            return token

    async def resolve_user_id(self, token: str | None, now: int) -> str | None:
        if not token:
            return None
        async with self.transaction() as tx:
            session = await tx.sessions.get(sha256_hex(token))
        if session is None or not login_policy.session_is_active(session, now):
            return None
        return session.user_id

    async def current_username(self, user_id: str) -> str | None:
        async with self.transaction() as tx:
            account = await tx.accounts.by_id(user_id)
        return account.username if account else None

    async def logout(self, token: str | None) -> None:
        if token:
            async with self.transaction() as tx:
                await tx.sessions.delete(sha256_hex(token))
                await tx.commit()

    async def create_user(self, username: str, password: str, now: int) -> Account:
        login_policy.require_password_length(password)
        account = Account(secrets.token_hex(16), username, self.hash_password(password), now)
        async with self.transaction() as tx:
            await tx.accounts.add(account)
            await tx.commit()
        return account

    async def reset_password(self, username: str, password: str) -> bool:
        login_policy.require_password_length(password)
        async with self.transaction() as tx:
            account = await tx.accounts.by_username(username)
            if account is None:
                return False
            account.password_hash = self.hash_password(password)
            login_policy.clear_failures(account)
            await tx.accounts.save_password(account)
            await tx.sessions.delete_for_user(account.id)
            await tx.commit()
        return True
