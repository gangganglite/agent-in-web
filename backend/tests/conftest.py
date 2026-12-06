import asyncio
import os
import subprocess
import sys
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select

from app.auth.service import create_user
from app.config import Settings
from app.db import User
from app.main import build_app


class MutableClock:
    def __init__(self, now: int = 1_700_000_000) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += seconds


@dataclass
class AppContext:
    app: FastAPI
    client: TestClient
    settings: Settings
    clock: MutableClock


@pytest.fixture
def app_ctx(tmp_path: Path) -> Generator[AppContext, None, None]:
    settings = Settings(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "missing-dist",
    )
    app = build_app(settings)
    clock = MutableClock()
    app.state.clock = clock
    with TestClient(app) as client:
        yield AppContext(app=app, client=client, settings=settings, clock=clock)


def make_user_sync(app_ctx: AppContext, username: str, password: str) -> None:
    async def run() -> None:
        async with app_ctx.app.state.console_sessionmaker() as db:
            await create_user(db, username, password, app_ctx.clock())

    asyncio.run(run())


@pytest.fixture
def make_user(app_ctx: AppContext) -> Callable[[str, str], None]:
    def factory(username: str, password: str) -> None:
        make_user_sync(app_ctx, username, password)

    return factory


def login(client: TestClient, username: str, password: str) -> Response:
    return client.post("/api/auth/login", json={"username": username, "password": password})


def run_cli(data_dir: Path, args: list[str], stdin_text: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["AIW_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [sys.executable, "-m", "app.cli", *args, "--password-stdin"],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        check=False,
    )


def list_users(app_ctx: AppContext) -> list[User]:
    async def run() -> list[User]:
        async with app_ctx.app.state.console_sessionmaker() as db:
            result = await db.execute(select(User))
            return list(result.scalars())

    return asyncio.run(run())


@pytest.fixture
def fake_responses() -> Generator[object, None, None]:
    from tests.support.fake_responses import FakeResponsesServer

    with FakeResponsesServer() as server:
        yield server


def create_credential(
    client: TestClient,
    base_url: str,
    api_key: str = "AIW-TEST-MODEL-KEY",
    *,
    models: list[dict] | None = None,
) -> str:
    response = client.post(
        "/api/credentials",
        json={
            "name": "test-model",
            "base_url": base_url,
            "api_key": api_key,
            "models": models if models is not None else [{"id": "fake-model"}],
        },
    )
    assert response.status_code == 201
    return response.json()["credential_id"]


def create_agent(client: TestClient, name: str = "agent", rules: str = "规则") -> str:
    response = client.post("/api/as/agent/", json={"name": name, "system_prompt": rules})
    assert response.status_code == 201
    return response.json()["agent_id"]


def create_session(
    client: TestClient,
    agent_id: str,
    credential_id: str,
    name: str = "test-session",
    extra: dict | None = None,
) -> str:
    payload = {
        "agent_id": agent_id,
        "name": name,
        "chat_model_config": {
            "type": "openai",
            "credential_id": credential_id,
            "model": "fake-model",
            "model_class": "openai_response",
            "parameters": {},
        },
    }
    if extra:
        payload.update(extra)
    response = client.post("/api/as/sessions/", json=payload)
    assert response.status_code == 201
    return response.json()["session_id"]


def user_message(text: str = "你好") -> dict:
    return {"name": "user", "role": "user", "content": [{"type": "text", "text": text}]}


def session_status(client: TestClient, agent_id: str, session_id: str) -> str:
    response = client.get(f"/api/as/sessions/{session_id}/status", params={"agent_id": agent_id})
    assert response.status_code == 200
    return response.json()["status"]


def wait_session_status(
    client: TestClient,
    agent_id: str,
    session_id: str,
    expected: str,
    timeout: float = 8.0,
) -> None:
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        if session_status(client, agent_id, session_id) == expected:
            return
        time.sleep(0.1)
    raise AssertionError(f"session did not become {expected}")


def send_message(client: TestClient, agent_id: str, session_id: str, text: str = "你好") -> None:
    response = client.post(
        "/api/as/chat/",
        json={"agent_id": agent_id, "session_id": session_id, "input": user_message(text)},
    )
    assert response.status_code == 200


def send_and_wait(client: TestClient, agent_id: str, session_id: str, text: str = "你好") -> None:
    import time

    send_message(client, agent_id, session_id, text)
    time.sleep(0.4)
    wait_session_status(client, agent_id, session_id, "idle")
