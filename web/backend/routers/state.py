"""StateIndex API — 统一状态索引查询端点."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Query

from quant_core.state_index import ensure_db, scan_all, drift, query

logger = logging.getLogger(__name__)
router = APIRouter()

_SCAN_INTERVAL = 8 * 3600


async def _periodic_scan() -> None:
    while True:
        await asyncio.sleep(_SCAN_INTERVAL)
        try:
            loop = asyncio.get_running_loop()
            results = await loop.run_in_executor(None, scan_all)
            logger.info("periodic scan_all: %s", results)
        except Exception:
            logger.exception("periodic scan_all failed")


async def startup_scan() -> None:
    """App startup 时调用: 建表 + 首次扫描 + 启动定时任务."""
    ensure_db()
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, scan_all)
    asyncio.create_task(_periodic_scan())
    logger.info("StateIndex initialized, periodic scan scheduled (every %ds)", _SCAN_INTERVAL)


@router.get("/summary")
async def state_summary() -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, query.summary)


@router.get("/entities")
async def state_entities(
    type: str | None = Query(None, description="实体类型过滤"),
    category: str | None = Query(None),
    author: str | None = Query(None),
    with_deps: bool = Query(False),
    with_artifacts: bool = Query(False),
    with_cache: bool = Query(False),
) -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: query.list_entities(
            type,
            category=category,
            author=author,
            with_deps=with_deps,
            with_artifacts=with_artifacts,
            with_cache=with_cache,
        ),
    )


@router.get("/entity/{entity_type}/{entity_code}")
async def state_entity_detail(entity_type: str, entity_code: str) -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None,
        lambda: query.get_entity(entity_type, entity_code),
    )
    if result is None:
        return {"error": "not_found"}
    return result


@router.get("/cache")
async def state_cache(
    type: str = Query("factor_standard"),
) -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: query.cache_status(type),
    )


@router.get("/search")
async def state_search(q: str = Query("")) -> list[dict[str, Any]]:
    if not q:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: query.search(q))


@router.get("/topology")
async def state_topology(
    type: str | None = Query(None),
) -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: query.topology(type),
    )


@router.get("/types")
async def state_types() -> list[str]:
    from quant_core.state_index.type_registry import list_types
    return list_types()


@router.get("/drift")
async def state_drift() -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, drift.list_unresolved)


@router.post("/drift/detect")
async def trigger_drift_detect() -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    events = await loop.run_in_executor(None, drift.detect_all)
    return {"status": "ok", "new_events": len(events), "events": events}


@router.post("/drift/{drift_id}/resolve")
async def resolve_drift(drift_id: int) -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, lambda: drift.resolve(drift_id, "manual"))
    return {"status": "ok"}


@router.post("/scan")
async def trigger_scan() -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(None, scan_all)
    return {"status": "ok", "results": results}
