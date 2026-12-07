from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.agents.domain.errors import InvalidPath, UnsupportedFile, UploadTooLarge
from app.shared.errors import ApplicationError, Conflict, InvalidInput, NotFound

ERROR_STATUS = {
    NotFound: 404,
    Conflict: 409,
    InvalidPath: 400,
    UnsupportedFile: 415,
    UploadTooLarge: 413,
    InvalidInput: 422,
}

SAFE_FIELDS = ("loc", "type", "msg")


async def sanitized_validation_error(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    """永远不要回显被拒绝的请求体——里面可能有密钥。"""

    detail = [{key: error[key] for key in SAFE_FIELDS} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


async def application_error(_request: Request, exc: ApplicationError) -> JSONResponse:
    status_code = next(
        (code for error_type, code in ERROR_STATUS.items() if isinstance(exc, error_type)), 500
    )
    return JSONResponse(status_code=status_code, content={"detail": exc.detail})
