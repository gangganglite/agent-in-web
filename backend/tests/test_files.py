from pathlib import Path

from tests.conftest import create_agent, login, make_user_sync

PASSWORD = "password123"


def setup(app_ctx) -> tuple[str, Path]:
    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    agent_id = create_agent(app_ctx.client)
    return agent_id, Path(app_ctx.settings.data_dir) / "workspaces" / agent_id


def test_file_list_read_write_and_system_dirs_hidden(app_ctx) -> None:
    agent_id, workdir = setup(app_ctx)
    client = app_ctx.client
    listed = client.get(f"/api/agents/{agent_id}/files")
    assert listed.status_code == 200
    assert listed.json()["entries"] == []

    (workdir / "docs").mkdir(parents=True, exist_ok=True)
    target = workdir / "docs" / "note.txt"
    target.write_text("第一行", encoding="utf-8")
    (workdir / "skills").mkdir(exist_ok=True)
    (workdir / "skills" / "hidden.txt").write_text("hidden", encoding="utf-8")

    root = client.get(f"/api/agents/{agent_id}/files")
    names = [row["name"] for row in root.json()["entries"]]
    assert "docs" in names
    assert "skills" not in names
    assert "sessions" not in names
    assert "data" not in names

    docs = client.get(f"/api/agents/{agent_id}/files", params={"path": "docs"})
    assert docs.status_code == 200
    assert docs.json()["entries"][0]["path"] == "docs/note.txt"

    content = client.get(f"/api/agents/{agent_id}/files/content", params={"path": "docs/note.txt"})
    assert content.status_code == 200
    assert content.json()["content"] == "第一行"
    saved = client.put(
        f"/api/agents/{agent_id}/files/content",
        params={"path": "docs/note.txt"},
        json={"content": "第二行"},
    )
    assert saved.status_code == 200
    assert target.read_text(encoding="utf-8") == "第二行"
    reread = client.get(f"/api/agents/{agent_id}/files/content", params={"path": "docs/note.txt"})
    assert reread.json()["content"] == "第二行"


def test_file_interface_negative_cases(app_ctx, tmp_path: Path) -> None:
    agent_id, workdir = setup(app_ctx)
    client = app_ctx.client
    workdir.mkdir(parents=True, exist_ok=True)
    normal = workdir / "normal.txt"
    normal.write_text("ok", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (workdir / "outside-link").symlink_to(outside)
    binary = workdir / "binary.bin"
    binary.write_bytes(b"\xff\x00\x01")
    large = workdir / "large.txt"
    large.write_bytes(b"x" * (2 * 1024 * 1024 + 1))

    bad_paths = [
        "../normal.txt",
        "/absolute/path",
        "skills/x",
        ".mcp",
        "outside-link",
        "missing.txt",
    ]
    for path in bad_paths:
        response = client.get(f"/api/agents/{agent_id}/files/content", params={"path": path})
        assert response.status_code in (404, 415), (path, response.status_code)
    assert (
        client.get(
            f"/api/agents/{agent_id}/files/content", params={"path": "binary.bin"}
        ).status_code
        == 415
    )
    assert (
        client.get(
            f"/api/agents/{agent_id}/files/content", params={"path": "large.txt"}
        ).status_code
        == 415
    )
    assert (
        client.put(
            f"/api/agents/{agent_id}/files/content",
            params={"path": "missing.txt"},
            json={"content": "new"},
        ).status_code
        == 404
    )
    assert not (workdir / "missing.txt").exists()
    listed = client.get(f"/api/agents/{agent_id}/files")
    assert "outside-link" not in [row["name"] for row in listed.json()["entries"]]

    client.cookies.clear()
    assert client.get(f"/api/agents/{agent_id}/files").status_code == 401
    assert (
        client.get(
            f"/api/agents/{agent_id}/files/content", params={"path": "normal.txt"}
        ).status_code
        == 401
    )


def test_symlinks_to_system_dirs_are_hidden_and_rejected(app_ctx) -> None:
    agent_id, workdir = setup(app_ctx)
    client = app_ctx.client
    (workdir / "skills").mkdir(parents=True, exist_ok=True)
    (workdir / "skills" / "hidden.txt").write_text("hidden", encoding="utf-8")
    (workdir / "sessions").mkdir(parents=True, exist_ok=True)
    (workdir / "sessions" / "session.txt").write_text("session", encoding="utf-8")
    (workdir / "skill-link").symlink_to(workdir / "skills", target_is_directory=True)
    (workdir / "session-link").symlink_to(workdir / "sessions", target_is_directory=True)

    listed = client.get(f"/api/agents/{agent_id}/files")
    names = [row["name"] for row in listed.json()["entries"]]
    assert "skill-link" not in names
    assert "session-link" not in names
    for path in ("skill-link/hidden.txt", "session-link/session.txt"):
        response = client.get(f"/api/agents/{agent_id}/files/content", params={"path": path})
        assert response.status_code == 404
        saved = client.put(
            f"/api/agents/{agent_id}/files/content",
            params={"path": path},
            json={"content": "changed"},
        )
        assert saved.status_code == 404
    assert (workdir / "skills" / "hidden.txt").read_text(encoding="utf-8") == "hidden"
    assert (workdir / "sessions" / "session.txt").read_text(encoding="utf-8") == "session"
