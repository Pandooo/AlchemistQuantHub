import json
from pathlib import Path
from typing import Optional

from web.backend.models.chart import ChartMeta, ChartDetail, ChartCreate, ChartUpdate, Controller, now_iso
from web.backend.storage.base import cache, read_json, write_json, new_id


def _chart_dir(chart_id: str) -> Path:
    return cache(f"charts/{chart_id}")


def _cover_path(chart_id: str) -> Path:
    return _chart_dir(chart_id) / "cover.png"


def has_cover(chart_id: str) -> bool:
    return _cover_path(chart_id).exists()


def save_cover(chart_id: str, data: bytes) -> bool:
    d = _chart_dir(chart_id)
    if not d.exists():
        return False
    _cover_path(chart_id).write_bytes(data)
    return True


def get_cover_path(chart_id: str) -> Optional[Path]:
    p = _cover_path(chart_id)
    return p if p.exists() else None


def _enrich_cover_url(meta: ChartMeta) -> ChartMeta:
    if has_cover(meta.id):
        meta.cover_url = f"/api/charts/{meta.id}/cover"
    return meta


def create_chart(data: ChartCreate, author: str) -> ChartDetail:
    chart_id = new_id()
    now = now_iso()
    meta = ChartMeta(
        id=chart_id, title=data.title, author=author,
        description=data.description, render_type=data.render_type,
        tags=data.tags, is_public=data.is_public, created_at=now, updated_at=now,
    )
    d = _chart_dir(chart_id)
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / "meta.json", meta.model_dump())
    (d / "source_code.py").write_text(data.source_code, encoding="utf-8")
    (d / "visualization.js").write_text(data.visualization, encoding="utf-8")
    write_json(d / "controllers.json", [c.model_dump() for c in data.controllers])
    return get_chart(chart_id)  # type: ignore


def get_chart(chart_id: str) -> Optional[ChartDetail]:
    d = _chart_dir(chart_id)
    if not d.exists():
        return None
    meta = ChartMeta(**read_json(d / "meta.json"))
    _enrich_cover_url(meta)
    source_code = (d / "source_code.py").read_text(encoding="utf-8") if (d / "source_code.py").exists() else ""
    viz_js = d / "visualization.js"
    visualization = viz_js.read_text(encoding="utf-8") if viz_js.exists() else ""
    controllers_raw = read_json(d / "controllers.json") if (d / "controllers.json").exists() else []
    controllers = [Controller(**c) for c in controllers_raw]
    return ChartDetail(**meta.model_dump(), source_code=source_code, visualization=visualization, controllers=controllers)


def update_chart(chart_id: str, data: ChartUpdate) -> Optional[ChartDetail]:
    d = _chart_dir(chart_id)
    if not d.exists():
        return None
    meta = ChartMeta(**read_json(d / "meta.json"))
    updates = data.model_dump(exclude_none=True)
    for field in ["title", "description", "render_type", "tags", "is_public"]:
        if field in updates:
            setattr(meta, field, updates[field])
    meta.updated_at = now_iso()
    write_json(d / "meta.json", meta.model_dump())
    if "source_code" in updates:
        (d / "source_code.py").write_text(updates["source_code"], encoding="utf-8")
    if "visualization" in updates:
        (d / "visualization.js").write_text(updates["visualization"], encoding="utf-8")
    if "controllers" in updates and data.controllers is not None:
        write_json(d / "controllers.json", [c.model_dump() for c in data.controllers])
    return get_chart(chart_id)


def soft_delete_chart(chart_id: str) -> bool:
    d = _chart_dir(chart_id)
    if not d.exists():
        return False
    meta = ChartMeta(**read_json(d / "meta.json"))
    meta.is_deleted = True
    meta.deleted_at = now_iso()
    write_json(d / "meta.json", meta.model_dump())
    return True


def restore_chart(chart_id: str) -> Optional[ChartMeta]:
    d = _chart_dir(chart_id)
    if not d.exists():
        return None
    meta = ChartMeta(**read_json(d / "meta.json"))
    meta.is_deleted = False
    meta.deleted_at = None
    meta.updated_at = now_iso()
    write_json(d / "meta.json", meta.model_dump())
    return meta


def hard_delete_chart(chart_id: str) -> bool:
    d = _chart_dir(chart_id)
    if not d.exists():
        return False
    import shutil
    shutil.rmtree(d)
    return True


def copy_chart(chart_id: str, author: str) -> Optional[ChartDetail]:
    src = get_chart(chart_id)
    if not src:
        return None
    new_controllers = [
        Controller(id=new_id(), label=c.label, form_type=c.form_type,
                   options_code=c.options_code, default_value=c.default_value)
        for c in src.controllers
    ]
    data = ChartCreate(
        title=f"{src.title} (副本)", description=src.description,
        render_type=src.render_type, source_code=src.source_code,
        visualization=src.visualization, controllers=new_controllers,
        tags=src.tags, is_public=src.is_public,
    )
    return create_chart(data, author)


def list_charts(author: Optional[str] = None, public_only: bool = False, deleted_only: bool = False) -> list[ChartMeta]:
    from web.backend.storage.base import list_ids
    results = []
    for cid in list_ids("charts"):
        p = _chart_dir(cid) / "meta.json"
        if not p.exists():
            continue
        meta = ChartMeta(**read_json(p))
        if deleted_only and not meta.is_deleted:
            continue
        if not deleted_only and meta.is_deleted:
            continue
        if public_only and not meta.is_public:
            continue
        if author and meta.author != author:
            continue
        _enrich_cover_url(meta)
        results.append(meta)
    results.sort(key=lambda m: m.updated_at, reverse=True)
    return results
