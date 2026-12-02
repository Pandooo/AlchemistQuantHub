"""StateIndex 查询 API — 所有读取操作的统一入口."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from quant_core.state_index.db import ensure_db, get_session
from quant_core.state_index.models import (
    CacheSnapshot, Entity, EntityArtifact, EntityDependency,
)

INACTIVE_LIFECYCLE_STATES = ("withdrawn", "retracted", "retired", "deleted")


# ── public API ─────────────────────────────────────────────────────────────


def list_entities(
    entity_type: str | None = None,
    *,
    category: str | None = None,
    author: str | None = None,
    lifecycle_state: str | None = None,
    active_only: bool = False,
    incremental_ready: bool | None = None,
    with_deps: bool = False,
    with_artifacts: bool = False,
    with_cache: bool = False,
) -> list[dict[str, Any]]:
    """列出实体, 支持多维度过滤.

    active_only=True excludes soft-withdrawn entities while preserving their
    audit records in StateIndex for explicit lookup/search.
    """
    ensure_db()
    session = get_session()
    try:
        q = session.query(Entity)

        if entity_type:
            q = q.filter(Entity.entity_type == entity_type)
        if category:
            q = q.filter(Entity.category == category)
        if author:
            q = q.filter(Entity.author == author)
        if lifecycle_state:
            q = q.filter(Entity.lifecycle_state == lifecycle_state)
        if active_only:
            q = q.filter(
                or_(
                    Entity.lifecycle_state.is_(None),
                    ~Entity.lifecycle_state.in_(INACTIVE_LIFECYCLE_STATES),
                )
            )
        if incremental_ready is not None:
            q = q.filter(Entity.incremental_ready == (1 if incremental_ready else 0))

        if with_deps:
            q = q.options(joinedload(Entity.dependencies))
        if with_artifacts:
            q = q.options(joinedload(Entity.artifacts))
        if with_cache:
            q = q.options(joinedload(Entity.cache_snapshots))

        entities = q.all()
        return [_entity_to_dict(e, with_deps, with_artifacts, with_cache) for e in entities]
    finally:
        session.close()


def get_entity(
    entity_type: str,
    entity_code: str,
    *,
    with_deps: bool = True,
    with_artifacts: bool = True,
    with_cache: bool = True,
    active_only: bool = False,
) -> dict[str, Any] | None:
    """获取单个实体的完整信息."""
    ensure_db()
    session = get_session()
    try:
        q = session.query(Entity).filter_by(
            entity_type=entity_type, entity_code=entity_code,
        )
        if active_only:
            q = q.filter(
                or_(
                    Entity.lifecycle_state.is_(None),
                    ~Entity.lifecycle_state.in_(INACTIVE_LIFECYCLE_STATES),
                )
            )
        if with_deps:
            q = q.options(joinedload(Entity.dependencies))
        if with_artifacts:
            q = q.options(joinedload(Entity.artifacts))
        if with_cache:
            q = q.options(joinedload(Entity.cache_snapshots))

        entity = q.first()
        if entity is None:
            return None
        return _entity_to_dict(entity, with_deps, with_artifacts, with_cache)
    finally:
        session.close()


def summary() -> dict[str, Any]:
    """全局摘要: 各类型实体数量 + 最近扫描时间."""
    ensure_db()
    session = get_session()
    try:
        rows = (
            session.query(
                Entity.entity_type,
                func.count(Entity.id),
                func.max(Entity.scanned_at),
            )
            .group_by(Entity.entity_type)
            .all()
        )
        types = {}
        for entity_type, count, last_scan in rows:
            types[entity_type] = {
                "count": count,
                "last_scanned_at": last_scan,
            }

        total = sum(t["count"] for t in types.values())
        return {
            "total_entities": total,
            "by_type": types,
        }
    finally:
        session.close()


def cache_status(entity_type: str = "factor_standard") -> list[dict[str, Any]]:
    """返回指定类型所有实体的缓存状态."""
    ensure_db()
    session = get_session()
    try:
        entities = (
            session.query(Entity)
            .filter_by(entity_type=entity_type)
            .options(joinedload(Entity.cache_snapshots))
            .all()
        )
        result = []
        for e in entities:
            snapshots = {
                s.indicator: {
                    "file_size_bytes": s.file_size_bytes,
                    "file_mtime": s.file_mtime,
                    "gap_days": s.gap_days,
                    "rows": s.rows,
                    "cols": s.cols,
                    "first_date": s.first_date,
                    "last_date": s.last_date,
                }
                for s in e.cache_snapshots
            }
            result.append({
                "entity_code": e.entity_code,
                "display_name": e.display_name,
                "category": e.category,
                "last_date": e.last_date,
                "last_run_mode": e.last_run_mode,
                "last_run_end": e.last_run_end,
                "run_count": e.run_count,
                "indicators": snapshots,
            })
        return result
    finally:
        session.close()


def search(keyword: str) -> list[dict[str, Any]]:
    """按 entity_code / display_name 模糊搜索."""
    ensure_db()
    session = get_session()
    try:
        pattern = f"%{keyword}%"
        entities = (
            session.query(Entity)
            .filter(
                Entity.entity_code.like(pattern)
                | Entity.display_name.like(pattern)
            )
            .all()
        )
        return [_entity_to_dict(e, False, False, False) for e in entities]
    finally:
        session.close()


def topology(entity_type: str | None = None) -> list[dict[str, Any]]:
    """返回依赖拓扑: 每个实体及其依赖列表."""
    ensure_db()
    session = get_session()
    try:
        q = session.query(Entity).options(joinedload(Entity.dependencies))
        if entity_type:
            q = q.filter(Entity.entity_type == entity_type)

        result = []
        for e in q.all():
            deps = [
                {"dep_type": d.dep_type, "dep_code": d.dep_code}
                for d in e.dependencies
            ]
            result.append({
                "entity_type": e.entity_type,
                "entity_code": e.entity_code,
                "display_name": e.display_name,
                "dependencies": deps,
            })
        return result
    finally:
        session.close()


# ── internal ───────────────────────────────────────────────────────────────


def _entity_to_dict(
    entity: Entity,
    with_deps: bool,
    with_artifacts: bool,
    with_cache: bool,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": entity.id,
        "entity_type": entity.entity_type,
        "entity_code": entity.entity_code,
        "display_name": entity.display_name,
        "category": entity.category,
        "version": entity.version,
        "source_path": entity.source_path,
        "author": entity.author,
        "origin": entity.origin,
        "lifecycle_state": entity.lifecycle_state,
        "audit_status": entity.audit_status,
        "validation_status": entity.validation_status,
        "audited_at": entity.audited_at,
        "schedule": entity.schedule,
        "incremental_ready": bool(entity.incremental_ready) if entity.incremental_ready is not None else None,
        "indicators": _safe_json(entity.indicators),
        "init_start": entity.init_start,
        "init_end": entity.init_end,
        "last_run_mode": entity.last_run_mode,
        "last_run_start": entity.last_run_start,
        "last_run_end": entity.last_run_end,
        "last_date": entity.last_date,
        "run_count": entity.run_count,
        "results": _safe_json(entity.results_json),
        "has_model_artifacts": bool(entity.has_model_artifacts),
        "has_model_update_policy": bool(entity.has_model_update_policy),
        "model_artifacts": _safe_json(entity.model_artifacts),
        "model_update_policy": _safe_json(entity.model_update_policy),
        "source_type": entity.source_type,
        "migration_source": entity.migration_source,
        "migrated_at": entity.migrated_at,
        "research_path": entity.research_path,
        "source_report": entity.source_report,
        "literature_id": entity.literature_id,
        "core_version": entity.core_version,
        "meta": _safe_json(entity.meta_json),
        "registered_at": entity.registered_at,
        "scanned_at": entity.scanned_at,
        "updated_at": entity.updated_at,
    }

    if with_deps:
        d["dependencies"] = [
            {
                "dep_type": dep.dep_type,
                "dep_code": dep.dep_code,
                "window": dep.window,
                "pit_anchor": dep.pit_anchor,
                "as_industry_dummy": bool(dep.as_industry_dummy),
                "sparse_ffill": bool(dep.sparse_ffill),
                "intraday_1min": bool(dep.intraday_1min),
            }
            for dep in entity.dependencies
        ]

    if with_artifacts:
        d["artifacts"] = [
            {
                "artifact_type": art.artifact_type,
                "path_pattern": art.path_pattern,
                "file_exists": bool(art.file_exists),
                "file_mtime": art.file_mtime,
            }
            for art in entity.artifacts
        ]

    if with_cache:
        d["cache_snapshots"] = [
            {
                "indicator": cs.indicator,
                "file_size_bytes": cs.file_size_bytes,
                "gap_days": cs.gap_days,
                "rows": cs.rows,
                "cols": cs.cols,
            }
            for cs in entity.cache_snapshots
        ]

    return d


def _safe_json(val: str | None) -> Any:
    if val is None:
        return None
    try:
        return json.loads(val)
    except (json.JSONDecodeError, TypeError):
        return val


# ── 研究试验记录 (research_ledger / research_node; 事实源见 quant_core.evolution) ──


def list_research_ledgers(*, with_board: bool = False, author: str | None = None) -> list[dict[str, Any]]:
    """全部研究的试验记录概要; with_board=True 时附看板数据 (节点全集 + 派生字段)。"""
    from quant_core.state_index.models import ResearchLedger

    ensure_db()
    session = get_session()
    try:
        q = session.query(ResearchLedger)
        if author:
            q = q.filter(ResearchLedger.author == author)
        out = []
        for r in q.order_by(ResearchLedger.last_event_at.desc()).all():
            item = {
                "project": r.project_path, "domain": r.domain, "author": r.author, "name": r.name,
                "entity_code": r.entity_code, "display_name": r.display_name,
                "node_count": r.node_count, "open_count": r.open_count,
                "mainline_head": r.mainline_head, "goal_changes": r.goal_changes,
                "hint_count": r.hint_count, "last_event_at": r.last_event_at,
                "scanned_at": r.scanned_at,
            }
            if with_board:
                item["board"] = _safe_json(r.board_json)
            out.append(item)
        return out
    finally:
        session.close()


def list_research_nodes(
    project: str | None = None, *, verdict: str | None = None, kind: str | None = None,
    keyword: str | None = None, on_mainline: bool | None = None,
) -> list[dict[str, Any]]:
    """跨项目检索试验节点 (例: 全部判负的消融 / 标题或结论含某关键词)。"""
    from quant_core.state_index.models import ResearchNode

    ensure_db()
    session = get_session()
    try:
        q = session.query(ResearchNode)
        if project:
            q = q.filter(ResearchNode.project_path == project)
        if verdict:
            q = q.filter(ResearchNode.verdict == verdict)
        if kind:
            q = q.filter(ResearchNode.kind == kind)
        if on_mainline is not None:
            q = q.filter(ResearchNode.on_mainline == int(on_mainline))
        if keyword:
            like = f"%{keyword}%"
            q = q.filter(or_(ResearchNode.title.ilike(like), ResearchNode.conclusion.ilike(like)))
        return [
            {
                "project": r.project_path, "id": r.node_id, "title": r.title, "kind": r.kind,
                "status": r.status, "verdict": r.verdict, "parents": _safe_json(r.parents_json),
                "caliber": r.caliber, "batch": r.batch, "decided_by": r.decided_by,
                "date": r.node_date, "depth": r.depth, "on_mainline": bool(r.on_mainline),
                "hint_count": r.hint_count, "conclusion": r.conclusion,
            }
            for r in q.order_by(ResearchNode.project_path, ResearchNode.id).all()
        ]
    finally:
        session.close()
