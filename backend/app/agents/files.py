import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.agents.deps import owned_agent
from app.agents.uploads import RESERVED_TOP, safe_relative

router = APIRouter(prefix="/api/agents/{agent_id}/files", tags=["agent-files"])

MAX_TEXT_BYTES = 2 * 1024 * 1024


def resolve_inside(workdir: Path, relative: str) -> Path:
    try:
        rel = safe_relative(relative)
    except HTTPException:
        raise HTTPException(status_code=404, detail="Not Found") from None
    if rel.parts and rel.parts[0] in RESERVED_TOP:
        raise HTTPException(status_code=404, detail="Not Found")
    root = workdir.resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise HTTPException(status_code=404, detail="Not Found")
    try:
        real_relative = target.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not Found") from None
    if real_relative.parts and real_relative.parts[0] in RESERVED_TOP:
        raise HTTPException(status_code=404, detail="Not Found")
    return target


def read_text(path: Path) -> str:
    if not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
        raise HTTPException(
            status_code=415, detail="这个文件不是文本，或超过 2 MiB，不能在这里查看。"
        )
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=415,
            detail="这个文件不是文本，或超过 2 MiB，不能在这里查看。",
        ) from None


def write_text(path: Path, content: str) -> None:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not Found")
    data = content.encode("utf-8")
    if len(data) > MAX_TEXT_BYTES:
        raise HTTPException(
            status_code=413, detail="这个文件不是文本，或超过 2 MiB，不能在这里查看。"
        )
    tmp = path.with_name(path.name + ".aiw-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


async def workspace_root(request: Request, agent_id: str) -> Path:
    workspace = await request.app.state.workspace_manager.get_workspace(
        request.scope["aiw_user_id"],
        agent_id,
        "",
        None,
    )
    return Path(workspace.workdir)


class FileWrite(BaseModel):
    content: str


@router.get("")
async def list_files(request: Request, agent_id: str, path: str = "") -> dict[str, Any]:
    await owned_agent(request, agent_id)
    root = (await workspace_root(request, agent_id)).resolve()
    directory = resolve_inside(root, path) if path else root
    if not directory.is_dir():
        raise HTTPException(status_code=404, detail="Not Found")
    entries = []
    for child in sorted(directory.iterdir(), key=lambda item: item.name):
        try:
            resolved = child.resolve()
        except OSError:
            continue
        if root not in resolved.parents and resolved != root:
            continue
        try:
            real_relative = resolved.relative_to(root).as_posix()
        except ValueError:
            continue
        first = real_relative.split("/", 1)[0]
        if first in RESERVED_TOP:
            continue
        relative = child.relative_to(root).as_posix()
        if child.is_symlink() and not resolved.exists():
            continue
        entries.append(
            {
                "name": child.name,
                "path": relative,
                "type": "directory" if child.is_dir() else "file",
                "size": child.stat().st_size if child.is_file() else None,
            },
        )
    return {"path": path, "entries": entries}


@router.get("/content")
async def file_content(request: Request, agent_id: str, path: str) -> dict[str, str]:
    await owned_agent(request, agent_id)
    target = resolve_inside(await workspace_root(request, agent_id), path)
    return {"path": path, "content": read_text(target)}


@router.put("/content")
async def save_file(request: Request, agent_id: str, path: str, body: FileWrite) -> dict[str, str]:
    await owned_agent(request, agent_id)
    target = resolve_inside(await workspace_root(request, agent_id), path)
    write_text(target, body.content)
    return {"path": path}
