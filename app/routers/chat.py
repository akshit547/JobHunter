from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import chat

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@router.post("")
def send(body: ChatIn) -> dict[str, Any]:
    chat.save_history("user", body.message)
    out = chat.respond(body.message)
    chat.save_history("bot", out["reply"], {"jobs": out.get("jobs", [])})
    return out


@router.get("/history")
def history() -> dict[str, Any]:
    return {"messages": chat.history()}


@router.delete("/history")
def clear() -> dict[str, bool]:
    from .. import db
    with db.get() as c:
        c.execute("DELETE FROM chat")
    return {"ok": True}
