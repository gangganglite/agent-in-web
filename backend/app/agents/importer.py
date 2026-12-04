import logging
import shutil
import uuid
from pathlib import Path
from typing import Any

import frontmatter
from agentscope.app.storage._model import AgentData, AgentRecord
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from app.agents.files import MAX_TEXT_BYTES
from app.agents.mcp_store import validate_client
from app.agents.uploads import (
    RESERVED_TOP,
    new_staging_dir,
    safe_relative,
    stage_upload,
)

router = APIRouter(prefix="/api/agents", tags=["agent-import"])
logger = logging.getLogger(__name__)


class ImportManifest(BaseModel):
    name: str
    rules: bool = False
    skills: list[str] = Field(default_factory=list)
    mcps: list[dict[str, Any]] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


def read_skill_metadata(skill_dir: Path) -> tuple[str, str] | None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return None
    try:
        parsed = frontmatter.loads(skill_md.read_bytes().decode("utf-8-sig"))
    except Exception:
        return None
    if not parsed.get("name") or not parsed.get("description"):
        return None
    return str(parsed["name"]), str(parsed["description"])


def skill_dir_for(staging: Path, selected: str) -> Path:
    rel = safe_relative(selected, 422)
    if len(rel.parts) != 1:
        raise HTTPException(status_code=422, detail="导入清单格式不正确")
    return staging / ".agents" / "skills" / rel.parts[0]


def validate_import(
    staging: Path,
    manifest: ImportManifest,
) -> tuple[list[Path], list[dict[str, Any]], list[str], list[dict[str, str]]]:
    skipped: list[dict[str, str]] = []
    skills: list[Path] = []
    seen_skill_names: set[str] = set()
    for selected in manifest.skills:
        skill_dir = skill_dir_for(staging, selected)
        metadata = read_skill_metadata(skill_dir)
        if metadata is None:
            skipped.append({"kind": "skill", "name": selected, "reason": "技能无效"})
            continue
        name, _ = metadata
        if name in seen_skill_names:
            skipped.append({"kind": "skill", "name": name, "reason": "技能重名"})
            continue
        seen_skill_names.add(name)
        skills.append(skill_dir)
    clients: list[dict[str, Any]] = []
    seen_mcp_names: set[str] = set()
    for raw in manifest.mcps:
        try:
            candidate = dict(raw)
            config = candidate.get("mcp_config")
            if isinstance(config, dict) and config.get("type") == "stdio_mcp":
                candidate["is_stateful"] = True
            client = validate_client(candidate)
        except ValidationError:
            skipped.append(
                {"kind": "mcp", "name": str(raw.get("name", "")), "reason": "MCP 配置无效"}
            )
            continue
        if client["name"] in seen_mcp_names:
            skipped.append({"kind": "mcp", "name": client["name"], "reason": "MCP 重名"})
            continue
        seen_mcp_names.add(client["name"])
        clients.append(client)
    references: list[str] = []
    for reference in manifest.references:
        rel = safe_relative(reference, 422).as_posix()
        if rel.split("/", 1)[0] in RESERVED_TOP:
            skipped.append({"kind": "file", "name": rel, "reason": "与系统目录重名"})
            continue
        source = staging / rel
        if not source.is_file():
            skipped.append({"kind": "file", "name": rel, "reason": "文件未上传"})
            continue
        if source.stat().st_size > MAX_TEXT_BYTES:
            skipped.append({"kind": "file", "name": rel, "reason": "超过 2 MiB"})
            continue
        try:
            source.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            skipped.append({"kind": "file", "name": rel, "reason": "不是文本文件"})
            continue
        references.append(rel)
    return skills, clients, references, skipped


async def import_directory(
    user_id: str,
    manifest: ImportManifest,
    staging: Path,
    storage: Any,
    manager: Any,
    mcp_store: Any,
) -> dict[str, Any]:
    name = manifest.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="智能体名称不能为空")
    agents = await storage.list_agents(user_id)
    if any(agent.data.name == name for agent in agents):
        raise HTTPException(status_code=409, detail="已有同名的智能体，请换一个名称")
    skills, clients, references, skipped = validate_import(staging, manifest)
    rules_text = None
    rules_path = staging / "AGENTS.md"
    if manifest.rules and rules_path.is_file():
        rules_text = rules_path.read_bytes().decode("utf-8")
    agent_id = uuid.uuid4().hex
    workdir = Path(manager.workdir_of(agent_id))
    try:
        workspace = await manager.get_workspace(user_id, agent_id, "", None)
        for skill_dir in skills:
            await workspace.add_skill(str(skill_dir), agent_id=agent_id)
        for reference in references:
            source = staging / reference
            target = workdir / reference
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        await mcp_store.replace_all(agent_id, clients)
        data = AgentData(
            id=agent_id,
            name=name,
            system_prompt=rules_text or "",
        )
        record = AgentRecord(id=agent_id, user_id=user_id, data=data)
        await storage.upsert_agent(user_id, record)
    except Exception:
        await manager.evict(agent_id)
        shutil.rmtree(workdir, ignore_errors=True)
        await mcp_store.delete_all(agent_id)
        raise
    return {
        "agent_id": agent_id,
        "name": name,
        "rules_imported": rules_text is not None,
        "skills": len(skills),
        "mcps": len(clients),
        "references": len(references),
        "skipped": skipped,
    }


@router.post("/import", status_code=201)
async def import_agent(request: Request) -> dict[str, Any]:
    staging = new_staging_dir(request.app.state.settings.data_dir / "tmp")
    try:
        raw_manifest, _ = await stage_upload(request, staging)
        try:
            manifest = ImportManifest.model_validate(raw_manifest)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="导入清单格式不正确") from exc
        try:
            return await import_directory(
                request.scope["aiw_user_id"],
                manifest,
                staging,
                request.app.state.storage,
                request.app.state.workspace_manager,
                request.app.state.mcp_store,
            )
        except HTTPException:
            raise
        except Exception as exc:
            # The cause goes to the log only: its text can carry server paths.
            logger.error("import failed: %s", type(exc).__name__, exc_info=exc)
            reason = "服务器无法写入文件，请检查磁盘和目录权限后重试。"
            if not isinstance(exc, OSError):
                reason = "服务器处理时出错，请稍后重试。"
            raise HTTPException(
                status_code=500,
                detail=f"导入没有完成，未创建智能体。{reason}",
            ) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
