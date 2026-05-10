"""web.backend.main — FastAPI app 入口

启动: uvicorn web.backend.main:app --reload --port 8000
M0 占位; M3 实现完整路由挂载。
"""
from fastapi import FastAPI
app = FastAPI(title="AlchemistQuantHub", version="2.0.0a0")


@app.get("/")
async def root():
    return {"name": "AlchemistQuantHub", "status": "M0 骨架, web 待 M3 实现"}


# M3: include 7 routers
# from web.backend.routers import execution, data, factor, strategy, runs, experience, ops
# app.include_router(execution.router, prefix="/api/execution")
# app.include_router(data.router, prefix="/api/data")
# ...
