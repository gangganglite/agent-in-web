import logging
import uuid
from collections.abc import AsyncIterable, Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.agents.application.ports import OpenMcpTransaction, Uploads, WorkspaceFiles
from app.agents.domain.errors import ImportFailed, InvalidPath
from app.agents.domain.import_manifest import (
    RESERVED_TOP,
    ImportManifest,
    safe_relative,
)
from app.agents.domain.ports import Workspaces
from app.agents.domain.repositories import Agent, AgentRepository
from app.shared.errors import ApplicationError, Conflict, InvalidInput

logger = logging.getLogger(__name__)
ValidateClient = Callable[[dict[str, Any]], dict[str, Any]]


def skill_dir_for(staging: Path, selected: str) -> Path:
    try:
        rel = safe_relative(selected)
    except InvalidPath as exc:
        raise InvalidInput(exc.detail) from exc
    if len(rel.parts) != 1:
        raise InvalidInput("导入清单格式不正确")
    return staging / ".agents" / "skills" / rel.parts[0]


def validate_import(
    staging: Path,
    manifest: ImportManifest,
    validate_client: ValidateClient,
    workspaces: Workspaces,
    files: WorkspaceFiles,
) -> tuple[list[Path], list[dict[str, Any]], list[str], list[dict[str, str]]]:
    skipped: list[dict[str, str]] = []
    skills: list[Path] = []
    seen_skill_names: set[str] = set()
    for selected in manifest.skills:
        skill_dir = skill_dir_for(staging, selected)
        try:
            metadata = workspaces.read_skill_metadata(skill_dir)
        except ValueError:
            skipped.append({"kind": "skill", "name": selected, "reason": "技能无效"})
            continue
        name = metadata.name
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
        try:
            rel = safe_relative(reference).as_posix()
        except InvalidPath as exc:
            raise InvalidInput(exc.detail) from exc
        if rel.split("/", 1)[0] in RESERVED_TOP:
            skipped.append({"kind": "file", "name": rel, "reason": "与系统目录重名"})
            continue
        problem = files.reference_problem(staging / rel)
        if problem is not None:
            skipped.append({"kind": "file", "name": rel, "reason": problem})
            continue
        references.append(rel)
    return skills, clients, references, skipped


async def import_directory(
    user_id: str,
    manifest: ImportManifest,
    staging: Path,
    repository: AgentRepository,
    workspaces: Workspaces,
    files: WorkspaceFiles,
    transaction: OpenMcpTransaction,
    validate_client: ValidateClient,
) -> dict[str, Any]:
    name = manifest.name.strip()
    if not name:
        raise InvalidInput("智能体名称不能为空")
    agents = await repository.list(user_id)
    if any(agent.name == name for agent in agents):
        raise Conflict("已有同名的智能体，请换一个名称")
    skills, clients, references, skipped = validate_import(
        staging, manifest, validate_client, workspaces, files
    )
    rules_text = files.read_rules(staging) if manifest.rules else None
    agent_id = uuid.uuid4().hex
    try:
        workspace = await workspaces.get(user_id, agent_id)
        for skill_dir in skills:
            await workspace.add_skill(skill_dir)
        for reference in references:
            files.copy(staging / reference, workspace.workdir / reference)
        async with transaction() as tx:
            await tx.mcps.replace_all(agent_id, clients)
            await tx.commit()
        await repository.create(user_id, Agent(agent_id, name), rules_text or "")
    except Exception:
        try:
            await workspaces.evict(agent_id)
        finally:
            workspaces.remove_directory(agent_id)
            async with transaction() as tx:
                await tx.mcps.delete_all(agent_id)
                await tx.commit()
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


async def import_agent(
    user_id: str,
    content_type: str,
    stream: AsyncIterable[bytes],
    uploads: Uploads,
    repository: AgentRepository,
    workspaces: Workspaces,
    files: WorkspaceFiles,
    transaction: OpenMcpTransaction,
    validate_client: ValidateClient,
) -> dict[str, Any]:
    async with uploads.stage(content_type, stream) as (staging, raw_manifest, _):
        try:
            manifest = ImportManifest.model_validate(raw_manifest)
        except ValidationError as exc:
            raise InvalidInput("导入清单格式不正确") from exc
        try:
            return await import_directory(
                user_id,
                manifest,
                staging,
                repository,
                workspaces,
                files,
                transaction,
                validate_client,
            )
        except ApplicationError:
            raise
        except Exception as exc:
            logger.error("import failed: %s", type(exc).__name__)
            reason = "服务器无法写入文件，请检查磁盘和目录权限后重试。"
            if not isinstance(exc, OSError):
                reason = "服务器处理时出错，请稍后重试。"
            raise ImportFailed(f"导入没有完成，未创建智能体。{reason}") from exc
