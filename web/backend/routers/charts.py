"""charts router — 图表 CRUD"""
from typing import Optional
from fastapi import APIRouter, HTTPException, Body
from fastapi.responses import FileResponse, Response

from web.backend.models.chart import ChartCreate, ChartUpdate, ChartMeta, ChartDetail
from web.backend.storage import charts as store

router = APIRouter(tags=["charts"])


@router.get("", response_model=list[ChartMeta])
async def list_charts_api(space: str = "all"):
    deleted_only = space == "trash"
    author = None
    return store.list_charts(author=author, deleted_only=deleted_only)


@router.post("", response_model=ChartDetail, status_code=201)
async def create_chart_api(data: ChartCreate):
    return store.create_chart(data, author="local")


@router.get("/{chart_id}", response_model=ChartDetail)
async def get_chart_api(chart_id: str):
    chart = store.get_chart(chart_id)
    if not chart:
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return chart


@router.put("/{chart_id}", response_model=ChartDetail)
async def update_chart_api(chart_id: str, data: ChartUpdate):
    chart = store.update_chart(chart_id, data)
    if not chart:
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return chart


@router.delete("/{chart_id}", status_code=204)
async def delete_chart_api(chart_id: str, hard: bool = False):
    if hard:
        ok = store.hard_delete_chart(chart_id)
    else:
        ok = store.soft_delete_chart(chart_id)
    if not ok:
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return Response(status_code=204)


@router.post("/{chart_id}/restore", response_model=ChartMeta)
async def restore_chart_api(chart_id: str):
    meta = store.restore_chart(chart_id)
    if not meta:
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return meta


@router.post("/{chart_id}/copy", response_model=ChartDetail, status_code=201)
async def copy_chart_api(chart_id: str):
    chart = store.copy_chart(chart_id, author="local")
    if not chart:
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return chart


@router.post("/{chart_id}/cover", status_code=204)
async def upload_cover(chart_id: str, body: bytes = Body(...)):
    if not store.save_cover(chart_id, body):
        raise HTTPException(404, f"图表 {chart_id} 不存在")
    return Response(status_code=204)


@router.get("/{chart_id}/cover")
async def serve_cover(chart_id: str):
    p = store.get_cover_path(chart_id)
    if not p:
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png")
