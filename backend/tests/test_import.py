import json
import shutil
from pathlib import Path

import pytest
from agentscope.workspace._local_workspace import LocalWorkspace
from sqlalchemy import select

from app.agents.infrastructure.mcp_repository import SqlMcpRepository
from app.agents.infrastructure.models import AgentMcp
from tests.conftest import create_agent, login, make_user_sync

PASSWORD = "password123"
MCP_ENV_SECRET = "AIW-IMPORT-MCP-SECRET"


def skill_md(name: str, description: str = "描述") -> bytes:
    return f"---\nname: {name}\ndescription: {description}\n---\nbody\n".encode()


def mcp_client(name: str = "imported") -> dict:
    return {
        "name": name,
        "is_stateful": True,
        "mcp_config": {
            "type": "stdio_mcp",
            "command": "python3",
            "args": ["server.py"],
            "env": {"TOKEN": MCP_ENV_SECRET},
        },
    }


def import_file_map() -> dict[str, bytes]:
    return {
        "AGENTS.md": "导入规则全文".encode(),
        ".agents/skills/skill-one/SKILL.md": skill_md("skill-one"),
        ".agents/skills/skill-one/references/ref.txt": "技能参考".encode(),
        "work_rule/rule.md": "工作规则".encode(),
    }


def import_files() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in import_file_map().items()
    ]


def manifest(name: str = "导入智能体") -> str:
    entries = [{"path": path, "size": len(content)} for path, content in import_file_map().items()]
    return json.dumps(
        {
            "name": name,
            "rules": True,
            "skills": ["skill-one"],
            "mcps": [mcp_client()],
            "references": ["work_rule/rule.md"],
            "entries": entries,
        },
        ensure_ascii=False,
    )


def setup(app_ctx) -> None:
    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200


def post_import(client, manifest_text: str | None = None):
    return client.post(
        "/api/agents/import",
        data={"manifest": manifest_text or manifest()},
        files=import_files(),
    )


def test_import_directory_complete_and_agent_id_is_workdir(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    response = post_import(client)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["rules_imported"] is True
    assert result["skills"] == 1
    assert result["mcps"] == 1
    assert result["references"] == 1
    assert result["skipped"] == []
    agent_id = result["agent_id"]

    agents = client.get("/api/as/agent/")
    assert agents.status_code == 200
    row = agents.json()["agents"][0]
    assert row["id"] == agent_id
    assert row["data"]["id"] == agent_id
    assert row["data"]["system_prompt"] == "导入规则全文"

    workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
    assert workdir.is_dir()
    assert (workdir / "work_rule" / "rule.md").read_text(encoding="utf-8") == "工作规则"
    skill_file = next(workdir.glob("skills/*/*/references/ref.txt"), None)
    if skill_file is None:
        skill_file = next(workdir.glob("skills/*/skill-one/references/ref.txt"))
    assert skill_file.read_text(encoding="utf-8") == "技能参考"

    skills = client.get(f"/api/agents/{agent_id}/skills")
    assert skills.json()["skills"] == [{"name": "skill-one", "description": "描述"}]
    mcps = client.get(f"/api/agents/{agent_id}/mcps")
    assert mcps.json()["mcps"][0]["name"] == "imported"
    assert MCP_ENV_SECRET not in mcps.text
    assert not (workdir / ".mcp").exists()


def test_import_duplicate_name_and_reserved_reference(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    existing = create_agent(client, name="导入智能体")
    del existing
    duplicate = post_import(client)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "已有同名的智能体，请换一个名称"

    other_manifest = json.dumps(
        {
            "name": "另一个",
            "rules": True,
            "skills": ["skill-one"],
            "mcps": [],
            "references": ["work_rule/rule.md", "skills/system.txt"],
            "entries": [
                {"path": path, "size": len(content)} for path, content in import_file_map().items()
            ],
        },
        ensure_ascii=False,
    )
    response = post_import(client, other_manifest)
    assert response.status_code == 201
    assert response.json()["references"] == 1
    assert response.json()["skipped"] == [
        {"kind": "file", "name": "skills/system.txt", "reason": "与系统目录重名"},
    ]


async def mcp_rows(app_ctx) -> list[AgentMcp]:
    async with app_ctx.app.state.console_sessionmaker() as db:
        result = await db.execute(select(AgentMcp))
        return list(result.scalars())


@pytest.mark.parametrize("failure_point", ["add_skill", "copy", "mcp", "record"])
def test_import_failure_rolls_back(
    app_ctx, monkeypatch: pytest.MonkeyPatch, failure_point: str
) -> None:
    setup(app_ctx)
    client = app_ctx.client

    if failure_point == "add_skill":

        async def fail_add_skill(self, skill_path: str, *, agent_id: str | None = None) -> None:
            raise RuntimeError("injected add_skill failure")

        monkeypatch.setattr(LocalWorkspace, "add_skill", fail_add_skill)
    elif failure_point == "copy":

        def fail_copyfile(source, target):
            raise RuntimeError("injected copy failure")

        monkeypatch.setattr(shutil, "copyfile", fail_copyfile)
    elif failure_point == "mcp":

        async def fail_replace_all(self, agent_id: str, clients: list[dict]) -> None:
            raise RuntimeError("injected mcp failure")

        monkeypatch.setattr(SqlMcpRepository, "replace_all", fail_replace_all)
    elif failure_point == "record":

        async def fail_upsert(self, user_id_inner, record):
            raise RuntimeError("injected record failure")

        storage = app_ctx.app.state.core_app.state.storage
        monkeypatch.setattr(type(storage), "upsert_agent", fail_upsert)

    workspaces_before = set((Path(app_ctx.settings.data_dir) / "workspaces").glob("*"))
    response = post_import(client)
    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail.startswith("导入没有完成，未创建智能体。")
    assert "injected" not in detail
    assert str(app_ctx.settings.data_dir) not in detail
    agents = client.get("/api/as/agent/")
    assert agents.json()["agents"] == []
    workspaces_after = set((Path(app_ctx.settings.data_dir) / "workspaces").glob("*"))
    assert workspaces_after == workspaces_before
    import asyncio

    assert asyncio.run(mcp_rows(app_ctx)) == []
    tmp_entries = list((Path(app_ctx.settings.data_dir) / "tmp").glob("upload-*"))
    assert tmp_entries == []


def test_upload_rejects_path_traversal_and_manifest_mismatch(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    traversal_manifest = json.dumps(
        {
            "name": "x",
            "entries": [{"path": "../evil.txt", "size": 3}],
        },
    )
    response = client.post(
        "/api/agents/import",
        data={"manifest": traversal_manifest},
        files=[("files", ("evil.txt", b"bad", "application/octet-stream"))],
    )
    assert response.status_code == 400
    assert not (Path(app_ctx.settings.data_dir) / "evil.txt").exists()

    mismatch = json.dumps(
        {
            "name": "x",
            "entries": [{"path": "AGENTS.md", "size": 999}],
        },
    )
    response = client.post(
        "/api/agents/import",
        data={"manifest": mismatch},
        files=[("files", ("AGENTS.md", b"rules", "application/octet-stream"))],
    )
    assert response.status_code == 422


def test_import_skips_invalid_and_duplicate_skills(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    files_map = {
        "AGENTS.md": "规则".encode(),
        ".agents/skills/bad/SKILL.md": b"---\nname: bad\n---\nbody\n",
        ".agents/skills/dup-a/SKILL.md": skill_md("same-name"),
        ".agents/skills/dup-b/SKILL.md": skill_md("same-name"),
    }
    entries = [{"path": path, "size": len(content)} for path, content in files_map.items()]
    upload = [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in files_map.items()
    ]
    body = {
        "name": "跳过技能",
        "rules": True,
        "skills": ["bad", "dup-a", "dup-b"],
        "mcps": [],
        "references": [],
        "entries": entries,
    }
    response = client.post(
        "/api/agents/import",
        data={"manifest": json.dumps(body, ensure_ascii=False)},
        files=upload,
    )
    assert response.status_code == 201
    result = response.json()
    assert result["skills"] == 1
    assert result["skipped"] == [
        {"kind": "skill", "name": "bad", "reason": "技能无效"},
        {"kind": "skill", "name": "same-name", "reason": "技能重名"},
    ]


def test_import_requires_manifest(app_ctx) -> None:
    setup(app_ctx)
    response = app_ctx.client.post(
        "/api/agents/import",
        files=[("files", ("AGENTS.md", b"rules", "application/octet-stream"))],
    )
    assert response.status_code == 422


def post_files_import(client, name: str, files_map: dict[str, bytes], references: list[str]):
    entries = [{"path": path, "size": len(content)} for path, content in files_map.items()]
    body = {
        "name": name,
        "rules": False,
        "skills": [],
        "mcps": [],
        "references": references,
        "entries": entries,
    }
    files = [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in files_map.items()
    ]
    return client.post(
        "/api/agents/import",
        data={"manifest": json.dumps(body, ensure_ascii=False)},
        files=files,
    )


def test_import_colon_filename_positive_and_drive_letter_negative(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    files_map = {"notes/a:b.md": b"colon"}
    response = post_files_import(client, "冒号文件", files_map, ["notes/a:b.md"])
    assert response.status_code == 201, response.text
    assert response.json()["references"] == 1
    agent_id = response.json()["agent_id"]
    workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
    assert (workdir / "notes" / "a:b.md").read_text(encoding="utf-8") == "colon"

    bad_manifest = json.dumps(
        {"name": "bad", "entries": [{"path": "C:/x", "size": 1}]},
    )
    response = client.post(
        "/api/agents/import",
        data={"manifest": bad_manifest},
        files=[("files", ("x", b"x", "application/octet-stream"))],
    )
    assert response.status_code == 400


def test_import_reference_missing_binary_and_large_skip_reasons(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    files_map = {
        "binary.bin": b"\xff\x00\x01",
        "large.txt": b"x" * (2 * 1024 * 1024 + 1),
    }
    response = post_files_import(
        client,
        "参考跳过",
        files_map,
        ["missing.txt", "binary.bin", "large.txt"],
    )
    assert response.status_code == 201, response.text
    assert response.json()["references"] == 0
    assert response.json()["skipped"] == [
        {"kind": "file", "name": "missing.txt", "reason": "文件未上传"},
        {"kind": "file", "name": "binary.bin", "reason": "不是文本文件"},
        {"kind": "file", "name": "large.txt", "reason": "超过 2 MiB"},
    ]


def test_upload_conflicting_file_and_directory_is_422_and_cleaned(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    body = {
        "name": "冲突",
        "entries": [
            {"path": "a", "size": 1},
            {"path": "a/b", "size": 1},
        ],
    }
    response = client.post(
        "/api/agents/import",
        data={"manifest": json.dumps(body)},
        files=[
            ("files", ("a", b"x", "application/octet-stream")),
            ("files", ("b", b"x", "application/octet-stream")),
        ],
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "上传清单与实际文件不一致"
    assert list((Path(app_ctx.settings.data_dir) / "tmp").glob("upload-*")) == []


def test_import_skill_names_only_resolve_under_agents_skills(app_ctx) -> None:
    setup(app_ctx)
    client = app_ctx.client
    files_map = {"notes/SKILL.md": skill_md("notes"), "notes/readme.md": b"reference"}
    entries = [{"path": path, "size": len(content)} for path, content in files_map.items()]
    files = [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in files_map.items()
    ]

    def post(skills: list[str]):
        body = {
            "name": "目录歧义",
            "rules": False,
            "skills": skills,
            "mcps": [],
            "references": ["notes/readme.md"],
            "entries": entries,
        }
        return client.post(
            "/api/agents/import",
            data={"manifest": json.dumps(body, ensure_ascii=False)},
            files=files,
        )

    nested = post([".agents/skills/notes"])
    assert nested.status_code == 422
    response = post(["notes"])
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["skills"] == 0
    assert result["references"] == 1
    assert {"kind": "skill", "name": "notes", "reason": "技能无效"} in result["skipped"]
