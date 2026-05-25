"""ops router — M3 实现

详见 web/README.md 7 模块设计。
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(tags=["ops"])
REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_ROOT = REPO_ROOT / "agent" / "plugins"


@router.get("/")
async def index():
    return {"router": "ops", "status": "M0 骨架, M3 实现"}


@router.get("/plugins")
async def list_plugins(tier: str | None = None, domain: str | None = None):
    """返回 plugin registry, 供 Web 菜单按 common/private 和研究域派生。"""
    items = []
    if not PLUGIN_ROOT.exists():
        return {"items": items, "total": 0}
    market_paths = sorted(PLUGIN_ROOT.glob("common/*/marketplace.json"))
    market_paths += sorted(PLUGIN_ROOT.glob("private/*/marketplace.json"))
    for market_path in market_paths:
        try:
            meta = json.loads(market_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if tier and meta.get("tier") != tier:
            continue
        if domain and meta.get("research_domain") != domain:
            continue
        items.append(
            {
                "name": meta.get("name", market_path.parent.name),
                "version": meta.get("version"),
                "tier": meta.get("tier"),
                "alias_for": meta.get("alias_for"),
                "research_domain": meta.get("research_domain"),
                "workflow_kind": meta.get("workflow_kind"),
                "description": meta.get("description"),
                "skills": meta.get("skills", []),
                "input_contracts": meta.get("input_contracts", []),
                "output_contracts": meta.get("output_contracts", []),
                "web_monitor": meta.get("web_monitor"),
            }
        )
    return {"items": items, "total": len(items)}
