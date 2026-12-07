from pydantic import BaseModel


class FileWrite(BaseModel):
    content: str
