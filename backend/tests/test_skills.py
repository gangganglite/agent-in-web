import json

from tests.conftest import (
    create_agent,
    create_credential,
    create_session,
    login,
    make_user_sync,
    send_and_wait,
)
from tests.test_chat_flow import model_input_text

PASSWORD = "password123"


def skill_md(name: str, description: str, body: str = "技能正文") -> bytes:
    return f"---\nname: {name}\ndescription: {description}\n---\n{body}\n".encode()


def upload_files(folder: str, files: dict[str, bytes]) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [
        ("files", (path.split("/")[-1], content, "application/octet-stream"))
        for path, content in files.items()
    ]


def upload_payload(
    folder: str,
    files: dict[str, bytes],
) -> tuple[dict[str, str], list[tuple[str, tuple[str, bytes, str]]]]:
    entries = [
        {"path": f"{folder}/{path}", "size": len(content)} for path, content in files.items()
    ]
    return {"manifest": json.dumps({"entries": entries})}, upload_files(folder, files)


def setup(app_ctx):
    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    return create_agent(app_ctx.client)


def test_skill_upload_detail_replace_delete_and_invalid(app_ctx) -> None:
    agent_id = setup(app_ctx)
    client = app_ctx.client
    data, files = upload_payload(
        "s1-folder",
        {
            "SKILL.md": skill_md("s1", "第一个技能", "第一版全文"),
            "references/data.txt": "参考内容".encode(),
        },
    )
    created = client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files)
    assert created.status_code == 201
    assert created.json()["name"] == "s1"

    listed = client.get(f"/api/agents/{agent_id}/skills")
    assert listed.status_code == 200
    assert listed.json()["skills"] == [{"name": "s1", "description": "第一个技能"}]
    detail = client.get(f"/api/agents/{agent_id}/skills/s1")
    assert detail.status_code == 200
    assert detail.json()["markdown"] == skill_md("s1", "第一个技能", "第一版全文").decode()

    duplicate = client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "skill_exists"

    replacement_data, replacement_files = upload_payload(
        "new-folder",
        {"SKILL.md": skill_md("s1", "替换后的技能", "第二版全文")},
    )
    replaced = client.post(
        f"/api/agents/{agent_id}/skills/upload?replace=true",
        data=replacement_data,
        files=replacement_files,
    )
    assert replaced.status_code == 201
    detail = client.get(f"/api/agents/{agent_id}/skills/s1")
    assert "第二版全文" in detail.json()["markdown"]
    workdir = app_ctx.settings.data_dir / "workspaces" / agent_id
    assert not list(workdir.glob("skills/*/*/references/data.txt"))

    invalid_data, invalid_files = upload_payload("bad", {"note.txt": b"no skill"})
    rejected = client.post(
        f"/api/agents/{agent_id}/skills/upload",
        data=invalid_data,
        files=invalid_files,
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "无法添加：文件夹根目录没有 SKILL.md"

    second_data, second_files = upload_payload("s2", {"SKILL.md": skill_md("s2", "第二个技能")})
    assert (
        client.post(
            f"/api/agents/{agent_id}/skills/upload",
            data=second_data,
            files=second_files,
        ).status_code
        == 201
    )
    assert client.delete(f"/api/agents/{agent_id}/skills/s2").status_code == 204
    names = [row["name"] for row in client.get(f"/api/agents/{agent_id}/skills").json()["skills"]]
    assert names == ["s1"]


def test_skill_appears_in_model_instructions_and_is_isolated(app_ctx, fake_responses) -> None:
    agent_id = setup(app_ctx)
    client = app_ctx.client
    data, files = upload_payload("s1", {"SKILL.md": skill_md("skill-one", "唯一技能")})
    assert (
        client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files).status_code
        == 201
    )
    credential_id = create_credential(client, fake_responses.base_url)
    session_id = create_session(client, agent_id, credential_id)
    fake_responses.script([[{"type": "text", "text": "ok"}]])
    send_and_wait(client, agent_id, session_id)
    fixed = model_input_text(fake_responses.requests[0])
    assert "skill-one" in fixed
    assert "唯一技能" in fixed

    other_agent = create_agent(client, name="other")
    other_skills = client.get(f"/api/agents/{other_agent}/skills")
    assert other_skills.status_code == 200
    assert other_skills.json()["skills"] == []

    make_user_sync(app_ctx, "other-user", "password456")
    client.cookies.clear()
    assert login(client, "other-user", "password456").status_code == 200
    checks = [
        client.get(f"/api/agents/{agent_id}/skills"),
        client.get(f"/api/agents/{agent_id}/skills/skill-one"),
        client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files),
        client.delete(f"/api/agents/{agent_id}/skills/skill-one"),
    ]
    assert all(response.status_code == 404 for response in checks)


def test_skill_upload_requires_login(app_ctx) -> None:
    agent_id = setup(app_ctx)
    client = app_ctx.client
    data, files = upload_payload("s1", {"SKILL.md": skill_md("s1", "desc")})
    client.cookies.clear()
    response = client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files)
    assert response.status_code == 401
