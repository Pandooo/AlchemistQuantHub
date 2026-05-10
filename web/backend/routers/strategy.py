"""strategy router — M3 实现

详见 web/README.md 7 模块设计。
"""
from fastapi import APIRouter

router = APIRouter(tags=["strategy"])


@router.get("/")
async def index():
    return {"router": "strategy", "status": "M0 骨架, M3 实现"}
