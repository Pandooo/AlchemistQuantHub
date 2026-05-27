"""StateIndex 写入动作 API — 所有状态修改的统一入口.

agent / pipeline / skill 通过此模块修改实体状态,
禁止直接操作 SQLite 或绕过此 API.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from quant_core.state_index.db import ensure_db, get_session
from quant_core.state_index.models import Entity, PipelineRun

_NOW = lambda: datetime.now(timezone.utc).isoformat()


def register_entity(
    entity_type: str,
    entity_code: str,
    *,
    display_name: str = "",
    category: str = "",
    version: str = "",
    source_path: str = "",
    author: str = "",
    origin: str = "",
    **extra: Any,
) -> int:
    """注册或更新实体. 返回 entity.id."""
    ensure_db()
    session = get_session()
    now = _NOW()
    try:
        entity = session.query(Entity).filter_by(
            entity_type=entity_type, entity_code=entity_code,
        ).first()

        if entity is None:
            entity = Entity(
                entity_type=entity_type,
                entity_code=entity_code,
                registered_at=now,
                scanned_at=now,
            )
            session.add(entity)

        entity.display_name = display_name or entity.display_name
        entity.category = category or entity.category
        entity.version = version or entity.version
        entity.source_path = source_path or entity.source_path
        entity.author = author or entity.author
        entity.origin = origin or entity.origin
        entity.updated_at = now
        entity.scanned_at = now

        for key, val in extra.items():
            if hasattr(entity, key):
                if isinstance(val, (dict, list)):
                    setattr(entity, key, json.dumps(val, ensure_ascii=False))
                else:
                    setattr(entity, key, val)

        session.commit()
        return entity.id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def set_lifecycle(entity_type: str, entity_code: str, state: str) -> None:
    """设置实体生命周期状态."""
    _update_field(entity_type, entity_code, "lifecycle_state", state)


def set_audit_status(
    entity_type: str,
    entity_code: str,
    audit_status: str,
    validation_status: str | None = None,
) -> None:
    """设置审计状态."""
    ensure_db()
    session = get_session()
    now = _NOW()
    try:
        entity = _get_entity(session, entity_type, entity_code)
        entity.audit_status = audit_status
        if validation_status is not None:
            entity.validation_status = validation_status
        entity.audited_at = now
        entity.updated_at = now
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def set_model_policy(
    entity_type: str,
    entity_code: str,
    *,
    model_artifacts: dict | None = None,
    model_update_policy: dict | None = None,
) -> None:
    """设置 ML 模型产物和更新策略."""
    ensure_db()
    session = get_session()
    now = _NOW()
    try:
        entity = _get_entity(session, entity_type, entity_code)
        if model_artifacts is not None:
            entity.model_artifacts = json.dumps(model_artifacts, ensure_ascii=False)
            entity.has_model_artifacts = 1
        if model_update_policy is not None:
            entity.model_update_policy = json.dumps(model_update_policy, ensure_ascii=False)
            entity.has_model_update_policy = 1
        entity.updated_at = now
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def record_pipeline_run(
    entity_type: str,
    entity_code: str,
    *,
    run_mode: str = "update",
    start_date: str = "",
    end_date: str = "",
    status: str = "success",
    detail: dict | None = None,
) -> int:
    """记录管线运行, 同时更新 entity 运行时字段. 返回 run.id."""
    ensure_db()
    session = get_session()
    now = _NOW()
    try:
        entity = _get_entity(session, entity_type, entity_code)

        run = PipelineRun(
            entity_id=entity.id,
            run_mode=run_mode,
            start_date=start_date,
            end_date=end_date,
            started_at=now,
            finished_at=now,
            status=status,
            detail_json=json.dumps(detail, ensure_ascii=False) if detail else None,
        )
        session.add(run)

        entity.last_run_mode = run_mode
        entity.last_run_start = start_date
        entity.last_run_end = end_date
        entity.last_date = end_date
        entity.run_count = (entity.run_count or 0) + 1
        entity.updated_at = now

        session.commit()
        return run.id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _get_entity(session, entity_type: str, entity_code: str) -> Entity:
    entity = session.query(Entity).filter_by(
        entity_type=entity_type, entity_code=entity_code,
    ).first()
    if entity is None:
        raise ValueError(f"Entity not found: {entity_type}/{entity_code}")
    return entity


def _update_field(entity_type: str, entity_code: str, field: str, value: Any) -> None:
    ensure_db()
    session = get_session()
    now = _NOW()
    try:
        entity = _get_entity(session, entity_type, entity_code)
        setattr(entity, field, value)
        entity.updated_at = now
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
