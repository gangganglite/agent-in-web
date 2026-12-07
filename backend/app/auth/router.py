import math
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.auth.domain.errors import LoginLocked, LoginRejected
from app.auth.domain.login_policy import SESSION_SECONDS
from app.auth.schemas import COOKIE_NAME, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
async def login_route(request: Request, body: LoginRequest, response: Response) -> dict[str, Any]:
    try:
        token = await request.app.state.auth_service.login(
            body.username, body.password, request.app.state.clock()
        )
    except LoginRejected:
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"detail": "用户名或密码错误"}
    except LoginLocked as exc:
        response.status_code = 423
        minutes = max(1, math.ceil(exc.seconds_left / 60))
        return {
            "detail": f"登录失败次数过多，请 {minutes} 分钟后再试",
            "retry_after_seconds": exc.seconds_left,
        }
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.cookie_secure,
        path="/",
    )
    return {"username": body.username}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout_route(request: Request) -> Response:
    token = request.cookies.get(COOKIE_NAME)
    await request.app.state.auth_service.logout(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


@router.get("/me")
async def me_route(request: Request) -> dict[str, str]:
    user_id = request.scope.get("aiw_user_id")
    username = await request.app.state.auth_service.current_username(user_id)
    if username is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    return {"username": username}
