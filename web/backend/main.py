"""web.backend.main — FastAPI app 入口

启动: uvicorn web.backend.main:app --reload --port 8000
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from web.backend.routers import execution, data, factor, strategy, runs, experience, ops, literature, state, system
from web.backend.routers import execute as execute_router, charts as charts_router
from web.backend.routers import schedule as schedule_router
from web.backend.routers.content import make_content_router

app = FastAPI(title="AlchemistQuantHub", version="2.0.0a0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(execution.router, prefix="/api/execution", tags=["execution"])
app.include_router(data.router, prefix="/api/data", tags=["data"])
app.include_router(factor.router, prefix="/api/factor", tags=["factor"])
app.include_router(strategy.router, prefix="/api/strategy", tags=["strategy"])
app.include_router(runs.router, prefix="/api/runs", tags=["runs"])
app.include_router(experience.router, prefix="/api/experience", tags=["experience"])
app.include_router(ops.router, prefix="/api/ops", tags=["ops"])
app.include_router(execute_router.router, prefix="/api/execute")
app.include_router(charts_router.router, prefix="/api/charts")
app.include_router(literature.router, prefix="/api/literature", tags=["literature"])
app.include_router(state.router, prefix="/api/state", tags=["state"])
app.include_router(system.router, prefix="/api/system", tags=["system"])
app.include_router(make_content_router("framework"), prefix="/api/frameworks")
app.include_router(make_content_router("ppt"), prefix="/api/ppts")
app.include_router(schedule_router.router, prefix="/api/schedule", tags=["schedule"])
app.include_router(schedule_router.page_router)  # /schedule 自包含监控页


@app.on_event("startup")
async def _startup():
    await state.startup_scan()


@app.get("/")
async def root():
    return {"name": "AlchemistQuantHub", "status": "M3-Phase1"}


@app.get("/api/search")
async def search(q: str = "", type: str = "all", page: int = 1):
    """统一搜索端点 — Phase 1 占位, 返回空列表"""
    return {"items": [], "total": 0, "page": page, "query": q, "type": type}


@app.get("/api/notifications")
async def notifications(limit: int = 80):
    """系统通知端点 — Phase 1 占位"""
    return []
