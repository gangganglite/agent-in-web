from dataclasses import dataclass, field


@dataclass
class Account:
    id: str
    username: str
    password_hash: str = field(repr=False)
    created_at: int
    failed_count: int = 0
    locked_until: int | None = None


@dataclass(frozen=True)
class LoginSession:
    token_hash: str = field(repr=False)
    user_id: str
    expires_at: int
    created_at: int
