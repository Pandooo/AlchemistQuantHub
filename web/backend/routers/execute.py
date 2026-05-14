"""execute router — 代码执行 SSE 端点"""
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter(tags=["execute"])


class ExecuteRequest(BaseModel):
    code: str
    filters: dict = {}
    extra: dict = {}


@router.post("/chart")
async def execute_chart(req: ExecuteRequest):
    from web.backend.executor.sandbox import execute_sse
    return StreamingResponse(
        execute_sse(req.code, req.filters, req.extra),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/controller")
async def execute_controller(req: ExecuteRequest):
    from web.backend.executor.sandbox import execute_sse
    return StreamingResponse(
        execute_sse(req.code, req.filters, req.extra),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
