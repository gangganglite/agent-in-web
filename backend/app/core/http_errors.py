from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

SAFE_FIELDS = ("loc", "type", "msg")


async def sanitized_validation_error(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    """永远不要回显被拒绝的请求体——里面可能有密钥。"""

    detail = [{key: error[key] for key in SAFE_FIELDS} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})
