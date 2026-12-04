import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.service import create_user
from app.config import Settings
from app.main import build_app


def test_boot_health_lifespan_and_data_dir(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "missing-dist",
    )
    app = build_app(settings)
    with TestClient(app) as client:
        assert app.state.core_lifespan_count == 1
        assert hasattr(app.state.core_app.state, "session_service")
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    assert (settings.data_dir / "workspaces").is_dir()
    assert (settings.data_dir / "tmp").is_dir()
    assert (settings.data_dir / "console.db").is_file()
    assert (settings.data_dir / "agentscope.db").is_file()
    assert oct(os.stat(settings.data_dir).st_mode & 0o777) == "0o700"


def test_frontend_fallback_and_api_404(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("INDEX", encoding="utf-8")
    (dist / "assets" / "x.js").write_text("console.log(1)", encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "data", frontend_dist=dist)
    app = build_app(settings)
    with TestClient(app) as client:

        async def add_user() -> None:
            async with app.state.console_sessionmaker() as db:
                await create_user(db, "boot-user", "boot-password", 1)

        import asyncio

        asyncio.run(add_user())
        assert (
            client.post(
                "/api/auth/login",
                json={"username": "boot-user", "password": "boot-password"},
            ).status_code
            == 200
        )
        assert client.get("/").text == "INDEX"
        assert client.get("/chat/abc").text == "INDEX"
        asset = client.get("/assets/x.js")
        assert asset.status_code == 200
        assert asset.text == "console.log(1)"
        api_response = client.get("/api/nope")
        assert api_response.status_code == 404
        assert api_response.json() == {"detail": "Not Found"}


def test_frontend_missing_dist_returns_503(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "missing-dist",
    )
    app = build_app(settings)
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 503
    assert "前端尚未构建" in response.text


def test_console_engine_closed_when_core_lifespan_fails(tmp_path, monkeypatch) -> None:
    from contextlib import asynccontextmanager

    import pytest

    from app.main import close_engine as original_close_engine

    settings = Settings(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "missing-dist",
    )
    app = build_app(settings)
    close_calls = []

    async def counting_close(engine) -> None:
        close_calls.append(engine)
        await original_close_engine(engine)

    @asynccontextmanager
    async def broken_lifespan(core_app):
        raise RuntimeError("startup failure")
        yield

    monkeypatch.setattr("app.main.close_engine", counting_close)
    monkeypatch.setattr(app.state.core_app.router, "lifespan_context", broken_lifespan)
    with pytest.raises(RuntimeError, match="startup failure"), TestClient(app):
        pass
    assert close_calls == [app.state.console_engine]


def test_health_allows_head_without_login(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", frontend_dist=tmp_path / "missing-dist")
    with TestClient(build_app(settings)) as client:
        assert client.head("/api/health").status_code == 200
        assert client.post("/api/health").status_code == 401
