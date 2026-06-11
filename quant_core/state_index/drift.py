"""StateIndex 漂移检测 — 对比代码/产物实际状态与 SQLite 记录."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from quant_core.state_index.db import ensure_db, get_session
from quant_core.state_index.models import DriftEvent, Entity, EntityArtifact

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_NOW = lambda: datetime.now(timezone.utc).isoformat()


def detect_all() -> list[dict[str, Any]]:
    """全量漂移检测. 返回新发现的漂移事件列表."""
    ensure_db()
    session = get_session()
    events: list[dict[str, Any]] = []
    now = _NOW()

    try:
        entities = session.query(Entity).all()
        for entity in entities:
            events.extend(_check_code_drift(session, entity, now))
            events.extend(_check_artifact_drift(session, entity, now))

        _detect_orphan_artifacts(session, events, now)

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return events


def detect_entity(entity_type: str, entity_code: str) -> list[dict[str, Any]]:
    """单实体漂移检测."""
    ensure_db()
    session = get_session()
    events: list[dict[str, Any]] = []
    now = _NOW()

    try:
        entity = session.query(Entity).filter_by(
            entity_type=entity_type, entity_code=entity_code,
        ).first()
        if entity is None:
            return []

        events.extend(_check_code_drift(session, entity, now))
        events.extend(_check_artifact_drift(session, entity, now))
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return events


def list_unresolved() -> list[dict[str, Any]]:
    """返回所有未解决的漂移事件."""
    ensure_db()
    session = get_session()
    try:
        rows = (
            session.query(DriftEvent)
            .filter(DriftEvent.resolved_at.is_(None))
            .all()
        )
        return [_event_to_dict(r) for r in rows]
    finally:
        session.close()


def resolve(drift_id: int, resolved_by: str = "manual") -> None:
    """标记漂移事件为已解决."""
    ensure_db()
    session = get_session()
    try:
        event = session.query(DriftEvent).get(drift_id)
        if event:
            event.resolved_at = _NOW()
            event.resolved_by = resolved_by
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _check_code_drift(session, entity: Entity, now: str) -> list[dict]:
    """检测代码文件变更: mtime 或 hash 不匹配."""
    events = []
    if not entity.source_path:
        return events

    code_candidates = ["factor.py", "strategy.py"]
    for fname in code_candidates:
        code_path = _PROJECT_ROOT / entity.source_path / fname
        if not code_path.exists():
            continue

        stat = code_path.stat()
        current_mtime = stat.st_mtime
        current_hash = _file_hash(code_path)

        mtime_changed = (
            entity.code_file_mtime is not None
            and abs(current_mtime - entity.code_file_mtime) > 0.5
        )
        hash_changed = (
            entity.code_file_hash is not None
            and current_hash != entity.code_file_hash
        )

        if mtime_changed or hash_changed:
            if not _has_unresolved(session, entity.id, "code_changed", str(code_path)):
                event = DriftEvent(
                    entity_id=entity.id,
                    drift_type="code_changed",
                    artifact_path=str(code_path.relative_to(_PROJECT_ROOT)),
                    detail=f"mtime {entity.code_file_mtime}->{current_mtime}, hash {entity.code_file_hash}->{current_hash}",
                    detected_at=now,
                )
                session.add(event)
                events.append(_event_to_dict_raw(event, entity))

        entity.code_file_mtime = current_mtime
        entity.code_file_hash = current_hash
        break

    return events


def _check_artifact_drift(session, entity: Entity, now: str) -> list[dict]:
    """检测产物文件: 缺失或 mtime 变化."""
    events = []
    artifacts = session.query(EntityArtifact).filter_by(entity_id=entity.id).all()

    for art in artifacts:
        if art.artifact_type == "code_source":
            continue

        full_path = _PROJECT_ROOT / art.path_pattern
        if full_path.is_dir():
            exists = any(full_path.iterdir()) if full_path.exists() else False
        else:
            exists = full_path.exists()

        if art.file_exists and not exists:
            if not _has_unresolved(session, entity.id, "artifact_missing", art.path_pattern):
                event = DriftEvent(
                    entity_id=entity.id,
                    drift_type="artifact_missing",
                    artifact_path=art.path_pattern,
                    detail=f"artifact_type={art.artifact_type}",
                    detected_at=now,
                )
                session.add(event)
                events.append(_event_to_dict_raw(event, entity))
            art.file_exists = 0

        elif not art.file_exists and exists:
            _auto_resolve(session, entity.id, "artifact_missing", art.path_pattern, now)
            art.file_exists = 1

        if exists and not full_path.is_dir():
            new_mtime = full_path.stat().st_mtime
            if art.file_mtime and abs(new_mtime - art.file_mtime) > 0.5:
                if not _has_unresolved(session, entity.id, "artifact_changed", art.path_pattern):
                    event = DriftEvent(
                        entity_id=entity.id,
                        drift_type="artifact_changed",
                        artifact_path=art.path_pattern,
                        detail=f"mtime {art.file_mtime}->{new_mtime}",
                        detected_at=now,
                    )
                    session.add(event)
                    events.append(_event_to_dict_raw(event, entity))
            art.file_mtime = new_mtime

    return events


def _detect_orphan_artifacts(session, events: list[dict], now: str) -> None:
    """检测孤立结果目录 (result 域有 score 但无对应 entity)."""
    from quant_core.runtime.paths import factor_result_root

    cache_root = factor_result_root()
    if not cache_root.exists():
        return

    known_codes = {
        e.entity_code.lower()
        for e in session.query(Entity).filter_by(entity_type="factor_standard").all()
        if e.entity_code
    }

    for cat_dir in cache_root.iterdir():
        # research 是探索期临时结果保留目录, 不参与 orphan 检测
        if not cat_dir.is_dir() or cat_dir.name == "research" or cat_dir.name.startswith("."):
            continue
        for factor_dir in cat_dir.iterdir():
            if not factor_dir.is_dir():
                continue
            if factor_dir.name.lower() not in known_codes:
                rel = str(factor_dir.relative_to(_PROJECT_ROOT))
                if not _has_unresolved(session, None, "artifact_orphan", rel):
                    event = DriftEvent(
                        entity_id=None,
                        drift_type="artifact_orphan",
                        artifact_path=rel,
                        detail="cache directory has no matching entity",
                        detected_at=now,
                    )
                    session.add(event)
                    events.append({
                        "drift_type": "artifact_orphan",
                        "artifact_path": rel,
                        "detail": event.detail,
                        "detected_at": now,
                    })


def _has_unresolved(session, entity_id: int | None, drift_type: str, path: str) -> bool:
    q = session.query(DriftEvent).filter(
        DriftEvent.drift_type == drift_type,
        DriftEvent.artifact_path == path,
        DriftEvent.resolved_at.is_(None),
    )
    if entity_id is not None:
        q = q.filter(DriftEvent.entity_id == entity_id)
    return q.first() is not None


def _auto_resolve(session, entity_id: int, drift_type: str, path: str, now: str) -> None:
    events = (
        session.query(DriftEvent)
        .filter(
            DriftEvent.entity_id == entity_id,
            DriftEvent.drift_type == drift_type,
            DriftEvent.artifact_path == path,
            DriftEvent.resolved_at.is_(None),
        )
        .all()
    )
    for e in events:
        e.resolved_at = now
        e.resolved_by = "scan_auto"


def _file_hash(path: Path) -> str:
    h = hashlib.md5()
    h.update(path.read_bytes())
    return h.hexdigest()


def _event_to_dict(event: DriftEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "entity_id": event.entity_id,
        "drift_type": event.drift_type,
        "artifact_path": event.artifact_path,
        "detail": event.detail,
        "detected_at": event.detected_at,
        "resolved_at": event.resolved_at,
        "resolved_by": event.resolved_by,
    }


def _event_to_dict_raw(event: DriftEvent, entity: Entity) -> dict[str, Any]:
    return {
        "entity_type": entity.entity_type,
        "entity_code": entity.entity_code,
        "drift_type": event.drift_type,
        "artifact_path": event.artifact_path,
        "detail": event.detail,
        "detected_at": event.detected_at,
    }
