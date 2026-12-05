import asyncio
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db import AuthSession, User
from app.main import build_app
from tests.conftest import AppContext, list_users, login, run_cli

PASSWORD_A = "password-a-123"
PASSWORD_B = "password-b-123"
PASSWORD_NEW = "password-new-123"


def test_unauthorized_and_login_success(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("alice", PASSWORD_A)
    client = app_ctx.client
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/as/agent/").status_code == 401
    assert client.get("/api/as/sessions/?agent_id=x").status_code == 401
    assert client.get("/api/as/sessions/x/stream").status_code == 401

    response = login(client, "alice", PASSWORD_A)
    assert response.status_code == 200
    assert response.json() == {"username": "alice"}
    agents = client.get("/api/as/agent/")
    assert agents.status_code == 200
    assert agents.json()["agents"] == []


def test_failed_login_lock_and_expiry(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("locked", PASSWORD_A)
    client = app_ctx.client
    for _ in range(5):
        response = login(client, "locked", "wrong-password")
        assert response.status_code == 401
        assert response.json() == {"detail": "用户名或密码错误"}

    locked = login(client, "locked", PASSWORD_A)
    assert locked.status_code == 423
    body = locked.json()
    assert body["retry_after_seconds"] <= 15 * 60
    assert "分钟后再试" in body["detail"]

    again = login(client, "locked", "wrong-password")
    assert again.status_code == 423
    assert again.json()["retry_after_seconds"] <= body["retry_after_seconds"]

    missing = login(client, "missing-user", PASSWORD_A)
    assert missing.status_code == 401

    app_ctx.clock.advance(15 * 60 + 1)
    success = login(client, "locked", PASSWORD_A)
    assert success.status_code == 200

    users = list_users(app_ctx)
    user = next(item for item in users if item.username == "locked")
    assert user.failed_count == 0
    assert user.locked_until is None


def test_login_validation_does_not_echo_password(app_ctx: AppContext, caplog) -> None:
    password = "FAKE-LOGIN-PASSWORD"
    client = app_ctx.client
    missing_username = client.post("/api/auth/login", json={"password": password})
    malformed_json = client.post(
        "/api/auth/login",
        content=f'{{"password":"{password}",',
        headers={"content-type": "application/json"},
    )

    assert missing_username.status_code == 422
    assert malformed_json.status_code == 422
    missing_error = missing_username.json()["detail"][0]
    parse_error = malformed_json.json()["detail"][0]
    assert missing_error["loc"] == ["body", "username"]
    assert parse_error["type"] == "json_invalid"
    for error in (missing_error, parse_error):
        assert set(error) == {"loc", "type", "msg"}
    assert password not in missing_username.text
    assert password not in malformed_json.text
    assert password not in caplog.text


def test_cookie_attributes_and_secure_flag(
    tmp_path: Path, app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("cookie-user", PASSWORD_A)
    response = login(app_ctx.client, "cookie-user", PASSWORD_A)
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Max-Age=604800" in cookie
    assert "Secure" not in cookie

    settings = Settings(
        data_dir=tmp_path / "secure-data",
        frontend_dist=tmp_path / "missing-dist",
        cookie_secure=True,
    )
    secure_app = build_app(settings)
    with TestClient(secure_app) as secure_client:

        async def add_user() -> None:
            async with secure_app.state.console_sessionmaker() as db:
                from app.auth.service import create_user

                await create_user(db, "secure-user", PASSWORD_A, 1)

        asyncio.run(add_user())
        secure_response = login(secure_client, "secure-user", PASSWORD_A)
    assert "Secure" in secure_response.headers["set-cookie"]


def test_session_expires_after_seven_days(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("expiring", PASSWORD_A)
    client = app_ctx.client
    assert login(client, "expiring", PASSWORD_A).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    app_ctx.clock.advance(7 * 24 * 3600 - 10)
    assert client.get("/api/auth/me").status_code == 200
    app_ctx.clock.advance(11)
    assert client.get("/api/auth/me").status_code == 401


def test_logout_and_token_storage(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("logout-user", PASSWORD_A)
    client = app_ctx.client
    response = login(client, "logout-user", PASSWORD_A)
    assert response.status_code == 200
    token = client.cookies.get("aiw_session")
    assert token
    assert client.post("/api/auth/logout").status_code == 204

    old = client.get("/api/auth/me", headers={"Cookie": f"aiw_session={token}"})
    assert old.status_code == 401

    async def read_rows() -> list[AuthSession]:
        async with app_ctx.app.state.console_sessionmaker() as db:
            result = await db.execute(select(AuthSession))
            return list(result.scalars())

    rows = asyncio.run(read_rows())
    assert all(row.token_hash != token for row in rows)


def test_cli_users_isolation_and_reset_password(app_ctx: AppContext) -> None:
    data_dir = app_ctx.settings.data_dir
    result_a = run_cli(data_dir, ["create-user", "user-a"], PASSWORD_A + "\n")
    assert result_a.returncode == 0, result_a.stderr
    result_b = run_cli(data_dir, ["create-user", "user-b"], PASSWORD_B + "\n")
    assert result_b.returncode == 0, result_b.stderr

    client = app_ctx.client
    assert login(client, "user-a", PASSWORD_A).status_code == 200
    created = client.post("/api/as/agent/", json={"name": "x", "system_prompt": "y"})
    assert created.status_code == 201
    client.cookies.clear()

    assert login(client, "user-b", PASSWORD_B).status_code == 200
    agents = client.get("/api/as/agent/")
    assert agents.status_code == 200
    assert agents.json()["agents"] == []
    client.cookies.clear()

    assert login(client, "user-a", PASSWORD_A).status_code == 200
    old_token = client.cookies.get("aiw_session")
    reset = run_cli(data_dir, ["reset-password", "user-a"], PASSWORD_NEW + "\n")
    assert reset.returncode == 0, reset.stderr

    stale = client.get("/api/auth/me", headers={"Cookie": f"aiw_session={old_token}"})
    assert stale.status_code == 401
    client.cookies.clear()
    assert login(client, "user-a", PASSWORD_A).status_code == 401
    assert login(client, "user-a", PASSWORD_NEW).status_code == 200

    users = list_users(app_ctx)
    assert users
    assert all(PASSWORD_A not in user.password_hash for user in users)
    assert all(PASSWORD_NEW not in user.password_hash for user in users)

    duplicate = run_cli(data_dir, ["create-user", "user-a"], PASSWORD_A + "\n")
    assert duplicate.returncode != 0
    assert "用户名已存在" in duplicate.stderr
    missing = run_cli(data_dir, ["reset-password", "missing"], PASSWORD_A + "\n")
    assert missing.returncode != 0
    assert "用户名不存在" in missing.stderr


def test_account_b_cannot_access_account_a_resources(app_ctx: AppContext) -> None:
    data_dir = app_ctx.settings.data_dir
    assert run_cli(data_dir, ["create-user", "owner-a"], PASSWORD_A + "\n").returncode == 0
    assert run_cli(data_dir, ["create-user", "other-b"], PASSWORD_B + "\n").returncode == 0
    client = app_ctx.client
    assert login(client, "owner-a", PASSWORD_A).status_code == 200
    agent = client.post("/api/as/agent/", json={"name": "private", "system_prompt": "rule"})
    assert agent.status_code == 201
    agent_id = agent.json()["agent_id"]
    session = client.post("/api/as/sessions/", json={"agent_id": agent_id})
    assert session.status_code == 201
    session_id = session.json()["session_id"]
    before_agents = client.get("/api/as/agent/").json()
    client.cookies.clear()

    assert login(client, "other-b", PASSWORD_B).status_code == 200
    checks = [
        client.patch(f"/api/as/agent/{agent_id}", json={"name": "changed"}),
        client.get("/api/as/sessions/", params={"agent_id": agent_id}),
        client.get(f"/api/as/sessions/{session_id}/messages", params={"agent_id": agent_id}),
        client.get(f"/api/as/sessions/{session_id}/stream", params={"agent_id": agent_id}),
        client.delete(f"/api/as/sessions/{session_id}", params={"agent_id": agent_id}),
    ]
    assert all(response.status_code == 404 for response in checks)
    client.cookies.clear()

    assert login(client, "owner-a", PASSWORD_A).status_code == 200
    assert client.get("/api/as/agent/").json() == before_agents
    sessions = client.get("/api/as/sessions/", params={"agent_id": agent_id})
    assert sessions.status_code == 200
    assert any(item["session"]["id"] == session_id for item in sessions.json()["sessions"])


def test_me_returns_401_when_user_record_was_deleted(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("deleted-user", PASSWORD_A)
    client = app_ctx.client
    assert login(client, "deleted-user", PASSWORD_A).status_code == 200

    async def delete_user() -> None:
        async with app_ctx.app.state.console_sessionmaker() as db:
            result = await db.execute(select(User).where(User.username == "deleted-user"))
            user = result.scalar_one()
            await db.delete(user)
            await db.commit()

    asyncio.run(delete_user())
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "未登录"}
