from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from app.agents.router import router as agents_router
from app.auth.router import router as auth_router
from app.credentials.router import router as credentials_router

API_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE"]

router = APIRouter()
fallback_router = APIRouter()


@router.api_route("/api/health", methods=["GET", "HEAD"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


router.include_router(auth_router)
router.include_router(credentials_router)
router.include_router(agents_router)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


@fallback_router.api_route("/api/{path:path}", methods=API_METHODS)
async def api_not_found(path: str) -> JSONResponse:
    del path
    return JSONResponse(status_code=404, content={"detail": "Not Found"})


@fallback_router.get("/{path:path}")
async def frontend_fallback(request: Request, path: str) -> Response:
    dist = request.app.state.settings.frontend_dist
    index = dist / "index.html"
    if not dist.is_dir() or not index.is_file():
        return JSONResponse(
            status_code=503,
            content={"detail": "前端尚未构建，请先在 frontend/ 下执行 pnpm build"},
        )
    root = dist.resolve()
    candidate = (dist / path).resolve()
    if path and _is_within(candidate, root) and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(index)
