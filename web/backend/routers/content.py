"""content router — 框架 / PPT CRUD (通用)"""
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from web.backend.models.tree import ContentCreate, ContentUpdate, ContentMeta, ContentDetail
from web.backend.storage import content as store


def make_content_router(kind: Literal["ppt", "framework"]) -> APIRouter:
    router = APIRouter(tags=[f"{kind}s"])

    @router.get("", response_model=list[ContentMeta])
    async def list_api(space: str = "all"):
        deleted_only = space == "trash"
        return store.list_contents(kind, deleted_only=deleted_only)

    @router.post("", response_model=ContentDetail, status_code=201)
    async def create_api(data: ContentCreate):
        data.content_kind = kind
        return store.create_content(data, author="local")

    @router.get("/{content_id}", response_model=ContentDetail)
    async def get_api(content_id: str):
        item = store.get_content(kind, content_id)
        if not item:
            raise HTTPException(404, f"{kind} {content_id} 不存在")
        return item

    @router.put("/{content_id}", response_model=ContentDetail)
    async def update_api(content_id: str, data: ContentUpdate):
        item = store.update_content(kind, content_id, data)
        if not item:
            raise HTTPException(404, f"{kind} {content_id} 不存在")
        return item

    @router.delete("/{content_id}", status_code=204)
    async def delete_api(content_id: str):
        ok = store.soft_delete_content(kind, content_id)
        if not ok:
            raise HTTPException(404, f"{kind} {content_id} 不存在")
        return Response(status_code=204)

    return router
