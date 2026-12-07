from pydantic import BaseModel

COOKIE_NAME = "aiw_session"


class LoginRequest(BaseModel):
    username: str
    password: str
