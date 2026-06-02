"""system router — Web runtime configuration."""

from __future__ import annotations

from fastapi import APIRouter

from web.backend.agent_runtime import agent_runtime_payload

router = APIRouter(tags=["system"])


@router.get("/agent-runtime")
async def agent_runtime():
    return agent_runtime_payload()
