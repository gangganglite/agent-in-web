import shutil
from pathlib import Path
from typing import Any

import frontmatter
from fastapi import APIRouter, HTTPException, Request, Response, status

from app.agents.deps import owned_agent
from app.agents.uploads import new_staging_dir, stage_upload

router = APIRouter(prefix="/api/agents/{agent_id}/skills", tags=["agent-skills"])


def skill_meta(skill_dir: Path) -> tuple[str, str, str]:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        raise HTTPException(status_code=422, detail="无法添加：文件夹根目录没有 SKILL.md")
    try:
        parsed = frontmatter.loads(skill_md.read_bytes().decode("utf-8-sig"))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="无法添加：SKILL.md 缺少 name") from exc
    if not parsed.get("name"):
        raise HTTPException(status_code=422, detail="无法添加：SKILL.md 缺少 name")
    if not parsed.get("description"):
        raise HTTPException(status_code=422, detail="无法添加：SKILL.md 缺少 description")
    return (
        str(parsed["name"]),
        str(parsed["description"]),
        skill_md.read_bytes().decode("utf-8-sig"),
    )


def uploaded_skill_root(staging: Path, paths: list[str]) -> Path:
    if (staging / "SKILL.md").is_file():
        return staging
    first_parts = [path.split("/", 1)[0] for path in paths if "/" in path]
    if first_parts and len(set(first_parts)) == 1:
        candidate = staging / first_parts[0]
        if candidate.is_dir():
            return candidate
    return staging


async def workspace_for(request: Request, agent_id: str) -> Any:
    return await request.app.state.workspace_manager.get_workspace(
        request.scope["aiw_user_id"],
        agent_id,
        "",
        None,
    )


@router.get("")
async def list_skills(request: Request, agent_id: str) -> dict[str, Any]:
    await owned_agent(request, agent_id)
    workspace = await workspace_for(request, agent_id)
    skills = await workspace.list_skills(agent_id=agent_id)
    return {
        "skills": [{"name": skill.name, "description": skill.description} for skill in skills],
    }


@router.get("/{name}")
async def skill_detail(request: Request, agent_id: str, name: str) -> dict[str, str]:
    await owned_agent(request, agent_id)
    workspace = await workspace_for(request, agent_id)
    for skill in await workspace.list_skills(agent_id=agent_id):
        if skill.name == name:
            markdown_path = Path(skill.dir) / "SKILL.md"
            markdown = markdown_path.read_bytes().decode("utf-8-sig")
            return {
                "name": skill.name,
                "description": skill.description,
                "markdown": markdown,
            }
    raise HTTPException(status_code=404, detail="Not Found")


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_skill(request: Request, agent_id: str, replace: bool = False) -> dict[str, str]:
    await owned_agent(request, agent_id)
    staging = new_staging_dir(request.app.state.settings.data_dir / "tmp")
    try:
        _, paths = await stage_upload(request, staging)
        root = uploaded_skill_root(staging, paths)
        name, _, _ = skill_meta(root)
        workspace = await workspace_for(request, agent_id)
        existing = {skill.name for skill in await workspace.list_skills(agent_id=agent_id)}
        if name in existing:
            if not replace:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "skill_exists", "name": name},
                )
            await workspace.remove_skill(name, agent_id=agent_id)
        try:
            await workspace.add_skill(str(root), agent_id=agent_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"无法添加：{exc}") from exc
        return {"name": name}
    finally:
        shutil.rmtree(staging, ignore_errors=True)


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_skill(request: Request, agent_id: str, name: str) -> Response:
    await owned_agent(request, agent_id)
    workspace = await workspace_for(request, agent_id)
    existing = {skill.name for skill in await workspace.list_skills(agent_id=agent_id)}
    if name not in existing:
        raise HTTPException(status_code=404, detail="Not Found")
    await workspace.remove_skill(name, agent_id=agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
