from typing import Any

from fastapi import HTTPException, Request


async def owned_agent(request: Request, agent_id: str) -> Any:
    record = await request.app.state.storage.get_agent(request.scope["aiw_user_id"], agent_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return record
