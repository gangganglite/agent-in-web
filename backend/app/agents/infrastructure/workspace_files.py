from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from app.agents.domain.errors import InvalidPath, UnsupportedFile, UploadTooLarge
from app.agents.domain.import_manifest import MAX_TEXT_BYTES, RESERVED_TOP, safe_relative
from app.shared.errors import NotFound


def resolve_inside(workdir: Path, relative: str) -> Path:
    try:
        rel = safe_relative(relative)
    except InvalidPath:
        raise NotFound() from None
    if rel.parts and rel.parts[0] in RESERVED_TOP:
        raise NotFound()
    root = workdir.resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise NotFound()
    try:
        real_relative = target.relative_to(root)
    except ValueError:
        raise NotFound() from None
    if real_relative.parts and real_relative.parts[0] in RESERVED_TOP:
        raise NotFound()
    return target


def read_text(path: Path) -> str:
    if not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
        raise UnsupportedFile("这个文件不是文本，或超过 2 MiB，不能在这里查看。")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise UnsupportedFile("这个文件不是文本，或超过 2 MiB，不能在这里查看。") from None


def write_text(path: Path, content: str) -> None:
    if not path.is_file():
        raise NotFound()
    data = content.encode("utf-8")
    if len(data) > MAX_TEXT_BYTES:
        raise UploadTooLarge("这个文件不是文本，或超过 2 MiB，不能在这里查看。")
    tmp = path.with_name(path.name + ".aiw-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def list_files(workdir: Path, path: str) -> list[dict[str, Any]]:
    root = workdir.resolve()
    directory = resolve_inside(root, path) if path else root
    if not directory.is_dir():
        raise NotFound()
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
    return entries


class LocalWorkspaceFiles:
    def list(self, workdir: Path, relative: str) -> list[dict[str, Any]]:
        return list_files(workdir, relative)

    def read(self, workdir: Path, relative: str) -> str:
        return read_text(resolve_inside(workdir, relative))

    def write(self, workdir: Path, relative: str, content: str) -> None:
        write_text(resolve_inside(workdir, relative), content)

    def copy(self, source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    def read_markdown(self, path: Path) -> str:
        return path.read_bytes().decode("utf-8-sig")

    def read_rules(self, directory: Path) -> str | None:
        path = directory / "AGENTS.md"
        if path.is_file():
            return path.read_bytes().decode("utf-8")
        return None

    def reference_problem(self, path: Path) -> str | None:
        if not path.is_file():
            return "文件未上传"
        if path.stat().st_size > MAX_TEXT_BYTES:
            return "超过 2 MiB"
        try:
            path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return "不是文本文件"
        return None

    def skill_root(self, staging: Path, paths: list[str]) -> Path:
        if (staging / "SKILL.md").is_file():
            return staging
        first_parts = [path.split("/", 1)[0] for path in paths if "/" in path]
        if first_parts and len(set(first_parts)) == 1:
            candidate = staging / first_parts[0]
            if candidate.is_dir():
                return candidate
        return staging
