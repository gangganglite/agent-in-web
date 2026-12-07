from app.auth.domain.errors import LoginLocked
from app.auth.domain.models import Account, LoginSession

MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
SESSION_SECONDS = 7 * 24 * 3600


def require_unlocked(account: Account, now: int) -> None:
    if account.locked_until is not None:
        if account.locked_until > now:
            raise LoginLocked(account.locked_until - now)
        clear_failures(account)


def record_failure(account: Account, now: int) -> None:
    account.failed_count += 1
    if account.failed_count >= MAX_FAILURES:
        account.locked_until = now + LOCK_SECONDS


def clear_failures(account: Account) -> None:
    account.failed_count = 0
    account.locked_until = None


def session_is_active(session: LoginSession, now: int) -> bool:
    return session.expires_at > now


def require_password_length(password: str) -> None:
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
