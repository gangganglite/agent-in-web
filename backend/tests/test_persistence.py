import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import build_app
from tests.conftest import (
    create_credential,
    create_session,
    login,
    run_cli,
    send_and_wait,
)
from tests.support.fake_responses import FakeResponsesServer
from tests.test_mcps import stdio_client
from tests.test_skills import skill_md

PASSWORD = "password123"


def make_settings(data_dir: Path, tmp_path: Path) -> Settings:
    return Settings(data_dir=data_dir, frontend_dist=tmp_path / "missing-dist")


def populate(client: TestClient, fake: FakeResponsesServer) -> tuple[str, str]:
    credential_id = create_credential(
        client,
        fake.base_url,
        models=[
            {
                "id": "fake-model",
                "reasoning_levels": [{"key": "high", "api_value": "deep"}],
                "output_size": 777,
            }
        ],
    )
    files_map = {
        "AGENTS.md": "持久规则".encode(),
        ".agents/skills/persist-skill/SKILL.md": skill_md("persist-skill", "持久技能"),
        "reference.txt": "持久参考".encode(),
    }
    entries = [{"path": path, "size": len(content)} for path, content in files_map.items()]
    manifest = {
        "name": "persistent",
        "rules": True,
        "skills": ["persist-skill"],
        "mcps": [stdio_client()],
        "references": ["reference.txt"],
        "entries": entries,
    }
    upload = [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in files_map.items()
    ]
    imported = client.post(
        "/api/agents/import",
        data={"manifest": json.dumps(manifest, ensure_ascii=False)},
        files=upload,
    )
    assert imported.status_code == 201
    agent_id = imported.json()["agent_id"]
    session_id = create_session(
        client,
        agent_id,
        credential_id,
        extra={
            "chat_model_config": {
                "type": "openai_credential",
                "credential_id": credential_id,
                "model": "fake-model",
                "model_class": "openai_response",
                "parameters": {"level": "high"},
            }
        },
    )
    fake.script([[{"type": "text", "text": "第一段历史"}]])
    send_and_wait(client, agent_id, session_id)
    return agent_id, session_id


def verify_persistent_state(
    client: TestClient, data_dir: Path, agent_id: str, session_id: str
) -> None:
    assert login(client, "user", PASSWORD).status_code == 200
    credentials = client.get("/api/credentials")
    assert credentials.status_code == 200
    assert len(credentials.json()["credentials"]) == 1
    credential_id = credentials.json()["credentials"][0]["id"]
    secret = client.get(f"/api/credentials/{credential_id}/secret")
    assert secret.status_code == 200
    assert secret.json()["api_key"] == "AIW-TEST-MODEL-KEY"

    agents = client.get("/api/as/agent/")
    rows = agents.json()["agents"]
    row = next(item for item in rows if item["id"] == agent_id)
    assert row["data"]["system_prompt"] == "持久规则"
    skills = client.get(f"/api/agents/{agent_id}/skills")
    assert [item["name"] for item in skills.json()["skills"]] == ["persist-skill"]
    mcps = client.get(f"/api/agents/{agent_id}/mcps")
    assert [item["name"] for item in mcps.json()["mcps"]] == ["local"]
    mcp_secret = client.get(f"/api/agents/{agent_id}/mcps/local/secrets")
    assert mcp_secret.json()["client"]["mcp_config"]["env"]["AIW_TEST_MCP_ENV"]
    workdir = data_dir / "workspaces" / agent_id
    assert workdir.is_dir()

    messages = client.get(f"/api/as/sessions/{session_id}/messages", params={"agent_id": agent_id})
    assert messages.status_code == 200
    assert "第一段历史" in messages.text


def test_restart_and_copied_data_dir_preserve_everything(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with FakeResponsesServer() as fake:
        result = run_cli(data_dir, ["create-user", "user"], PASSWORD + "\n")
        assert result.returncode == 0
        settings = make_settings(data_dir, tmp_path)
        app = build_app(settings)
        with TestClient(app) as client:
            assert login(client, "user", PASSWORD).status_code == 200
            agent_id, session_id = populate(client, fake)
        restarted = build_app(settings)
        with TestClient(restarted) as client:
            verify_persistent_state(client, data_dir, agent_id, session_id)
            content = client.get(
                f"/api/agents/{agent_id}/files/content",
                params={"path": "reference.txt"},
            )
            assert content.json()["content"] == "持久参考"
            send_and_wait(client, agent_id, session_id, "继续")
            messages = client.get(
                f"/api/as/sessions/{session_id}/messages",
                params={"agent_id": agent_id},
            )
            assert "已完成。" in messages.text
            assert fake.requests[-1]["reasoning"]["effort"] == "deep"
            assert fake.requests[-1]["max_output_tokens"] == 777

        copied_dir = tmp_path / "copied-data"
        shutil.copytree(data_dir, copied_dir)
        copied_settings = make_settings(copied_dir, tmp_path)
        copied_app = build_app(copied_settings)
        with TestClient(copied_app) as copied_client:
            verify_persistent_state(copied_client, copied_dir, agent_id, session_id)
            send_and_wait(copied_client, agent_id, session_id, "继续")
