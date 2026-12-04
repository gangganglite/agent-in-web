import json
import re
import shutil
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from fastapi import HTTPException, Request
from python_multipart import MultipartParser
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import parse_options_header

RESERVED_TOP = frozenset({"skills", "sessions", "data", ".mcp"})
MAX_IMPORT_BYTES = 200 * 1024 * 1024
MAX_IMPORT_FILES = 10000
MAX_MANIFEST_BYTES = 16 * 1024 * 1024


def safe_relative(path: str, status_code: int = 400) -> PurePosixPath:
    if not path or "\x00" in path or "\\" in path or re.match(r"^[A-Za-z]:", path):
        raise HTTPException(status_code=status_code, detail="路径不合法")
    rel = PurePosixPath(path)
    raw_parts = path.split("/")
    if rel.is_absolute() or any(part in ("", ".", "..") for part in raw_parts):
        raise HTTPException(status_code=status_code, detail="路径不合法")
    return rel


def is_reserved(path: str) -> bool:
    return safe_relative(path).parts[0] in RESERVED_TOP


class UploadRejected(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class StreamingUpload:
    def __init__(self, staging_root: Path, max_bytes: int, max_files: int) -> None:
        self.staging_root = staging_root
        self.max_bytes = max_bytes
        self.max_files = max_files
        self.manifest: dict[str, Any] | None = None
        self.entries: list[tuple[PurePosixPath, int]] = []
        self.paths: list[str] = []
        self.total = 0
        self.file_index = 0
        self.header_name = b""
        self.header_value = b""
        self.content_disposition = b""
        self.part_kind = ""
        self.manifest_bytes = bytearray()
        self.current_file: BinaryIO | None = None
        self.current_size = 0
        self.current_written = 0
        self.current_relative: PurePosixPath | None = None

    def reject(self, status_code: int, detail: str) -> None:
        raise UploadRejected(status_code, detail)

    def on_part_begin(self) -> None:
        self.header_name = b""
        self.header_value = b""
        self.content_disposition = b""
        self.part_kind = ""
        self.manifest_bytes = bytearray()
        self.current_file = None
        self.current_size = 0
        self.current_written = 0
        self.current_relative = None

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.header_name += data[start:end]

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.header_value += data[start:end]

    def on_header_end(self) -> None:
        if self.header_name.lower() == b"content-disposition":
            self.content_disposition = self.header_value
        self.header_name = b""
        self.header_value = b""

    def validate_entries(self, entries: Any) -> list[tuple[PurePosixPath, int]]:
        if not isinstance(entries, list):
            self.reject(422, "上传清单格式不正确")
        if len(entries) > self.max_files:
            self.reject(413, "文件数量超过上限")
        prepared = []
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict):
                self.reject(422, "上传清单格式不正确")
            declared_path = entry.get("path")
            declared_size = entry.get("size")
            if not isinstance(declared_path, str) or not declared_path:
                self.reject(422, "上传清单格式不正确")
            if not isinstance(declared_size, int) or declared_size < 0:
                self.reject(422, "上传清单格式不正确")
            try:
                rel = safe_relative(declared_path)
            except HTTPException as exc:
                self.reject(exc.status_code, str(exc.detail))
            if rel.as_posix() in seen:
                self.reject(422, "上传清单与实际文件不一致")
            seen.add(rel.as_posix())
            prepared.append((rel, declared_size))
        return prepared

    def finish_manifest(self) -> None:
        try:
            manifest = json.loads(bytes(self.manifest_bytes).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.reject(422, "上传清单格式不正确")
        if not isinstance(manifest, dict):
            self.reject(422, "上传清单格式不正确")
        self.entries = self.validate_entries(manifest.get("entries"))
        self.manifest = manifest

    def open_file_part(self) -> None:
        if self.manifest is None:
            self.reject(422, "上传清单必须排在文件之前")
        if self.file_index >= len(self.entries):
            self.reject(422, "上传清单与实际文件不一致")
        rel, size = self.entries[self.file_index]
        target = self.staging_root / Path(*rel.parts)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            self.current_file = target.open("wb")
        except OSError:
            self.reject(422, "上传清单与实际文件不一致")
        self.current_size = size
        self.current_relative = rel

    def on_headers_finished(self) -> None:
        try:
            _, options = parse_options_header(self.content_disposition)
        except ValueError:
            self.reject(422, "上传清单格式不正确")
        raw_name = options.get(b"name")
        if raw_name is None:
            self.reject(422, "上传清单格式不正确")
        name = raw_name.decode("utf-8", errors="replace")
        has_filename = b"filename" in options
        if name == "manifest" and not has_filename:
            if self.manifest is not None:
                self.reject(422, "上传清单格式不正确")
            self.part_kind = "manifest"
            return
        if name == "files" and has_filename:
            self.part_kind = "file"
            self.open_file_part()
            return
        self.reject(422, "上传清单格式不正确")

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        chunk = data[start:end]
        if self.part_kind == "manifest":
            if len(self.manifest_bytes) + len(chunk) > MAX_MANIFEST_BYTES:
                self.reject(413, "上传清单超过上限")
            self.manifest_bytes.extend(chunk)
            return
        if self.part_kind == "file":
            self.total += len(chunk)
            if self.total > self.max_bytes:
                self.reject(413, "上传内容超过 200 MiB")
            self.current_written += len(chunk)
            if self.current_written > self.current_size:
                self.reject(422, "上传清单与实际文件不一致")
            if self.current_file is not None:
                try:
                    self.current_file.write(chunk)
                except OSError:
                    self.reject(422, "上传清单与实际文件不一致")

    def on_part_end(self) -> None:
        if self.part_kind == "manifest":
            self.finish_manifest()
        elif self.part_kind == "file":
            if self.current_file is not None:
                self.current_file.close()
                self.current_file = None
            if self.current_written != self.current_size:
                self.reject(422, "上传清单与实际文件不一致")
            assert self.current_relative is not None
            self.paths.append(self.current_relative.as_posix())
            self.file_index += 1

    def on_end(self) -> None:
        pass

    def close_current_file(self) -> None:
        if self.current_file is not None:
            self.current_file.close()
            self.current_file = None

    def callbacks(self) -> dict[str, Any]:
        return {
            "on_part_begin": self.on_part_begin,
            "on_part_data": self.on_part_data,
            "on_part_end": self.on_part_end,
            "on_header_field": self.on_header_field,
            "on_header_value": self.on_header_value,
            "on_header_end": self.on_header_end,
            "on_headers_finished": self.on_headers_finished,
            "on_end": self.on_end,
        }


async def stage_upload(
    request: Request,
    staging_root: Path,
    max_bytes: int = MAX_IMPORT_BYTES,
    max_files: int = MAX_IMPORT_FILES,
) -> tuple[dict[str, Any], list[str]]:
    content_type = request.headers.get("content-type", "")
    try:
        _, params = parse_options_header(content_type)
        boundary = params[b"boundary"]
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="上传清单格式不正确") from exc

    upload = StreamingUpload(staging_root, max_bytes, max_files)
    staging_root.mkdir(parents=True, exist_ok=False)
    parser = MultipartParser(boundary, upload.callbacks())
    try:
        async for chunk in request.stream():
            parser.write(chunk)
        parser.finalize()
        if upload.manifest is None:
            upload.reject(422, "上传清单格式不正确")
        if upload.file_index != len(upload.entries):
            upload.reject(422, "上传清单与实际文件不一致")
    except UploadRejected as exc:
        upload.close_current_file()
        shutil.rmtree(staging_root, ignore_errors=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except FormParserError as exc:
        upload.close_current_file()
        shutil.rmtree(staging_root, ignore_errors=True)
        raise HTTPException(status_code=422, detail="上传清单格式不正确") from exc
    except Exception:
        upload.close_current_file()
        shutil.rmtree(staging_root, ignore_errors=True)
        raise
    assert upload.manifest is not None
    return upload.manifest, upload.paths


def new_staging_dir(tmp_root: Path) -> Path:
    return tmp_root / f"upload-{uuid.uuid4().hex}"
