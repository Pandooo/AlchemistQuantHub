"""路径索引 — 维护 .entity_path_index.json, 供 hook 做 <1ms 实体反查."""

from __future__ import annotations

import json
from pathlib import Path

from quant_core.state_index.db import ensure_db, get_session
from quant_core.state_index.models import Entity

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_INDEX_PATH = _PROJECT_ROOT / ".data" / ".entity_path_index.json"


def rebuild_path_index() -> int:
    """重建 .entity_path_index.json — 扁平 prefix→entity 映射."""
    ensure_db()
    session = get_session()
    try:
        entities = session.query(Entity).all()
        index: dict[str, dict] = {}
        for e in entities:
            if e.source_path:
                index[e.source_path] = {
                    "entity_type": e.entity_type,
                    "entity_code": e.entity_code,
                    "display": e.display_name or "",
                }
            for art in e.artifacts:
                if art.path_pattern:
                    prefix = art.path_pattern.rstrip("/")
                    if prefix not in index:
                        index[prefix] = {
                            "entity_type": e.entity_type,
                            "entity_code": e.entity_code,
                            "display": e.display_name or "",
                        }

        _INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        _INDEX_PATH.write_text(
            json.dumps(index, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return len(index)
    finally:
        session.close()


def lookup(file_path: str) -> dict | None:
    """从路径索引反查实体. 返回 None 表示无关联实体."""
    if not _INDEX_PATH.exists():
        return None
    try:
        index = json.loads(_INDEX_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None

    rel = _to_relative(file_path)
    if rel is None:
        return None

    rel_lower = rel.lower()
    for prefix, info in index.items():
        if rel_lower.startswith(prefix.lower()):
            return info
    return None


def _to_relative(file_path: str) -> str | None:
    """将绝对路径转为项目相对路径."""
    try:
        p = Path(file_path).resolve()
        return str(p.relative_to(_PROJECT_ROOT))
    except (ValueError, OSError):
        return None
