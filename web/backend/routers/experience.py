"""experience router — 经验池 list + detail

扫 .data/experience/{pipeline}/{user}/entries/*.md, 解析 YAML
frontmatter (兼容部分历史条目无 frontmatter / 字段拼写差异), 提供:
- GET /entries: 过滤 + 排序后的元数据列表
- GET /entry?rel=...: 单条 markdown 全文
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException, Query

from quant_core.runtime.paths import data_root

router = APIRouter(tags=["experience"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
EXP_ROOT = data_root() / "experience"
DOMAIN_TO_PIPELINE = {
    "factor": "auto-factor-replicate",
    "strategy": "auto-strategy-replicate",
    "model": "auto-model",
    "core": "auto-quant-core",
    "scaffold": "auto-scaffold",
    "shared": "shared",
}
PIPELINE_TO_DOMAIN = {v: k for k, v in DOMAIN_TO_PIPELINE.items()}

# 跳过的非 entry 文件 — INDEX/SUMMARY/MOC 是索引文档, .obsidian 是 vault 配置
_SKIP_BASENAMES = {"INDEX.md", "SUMMARY.md", "MOC.md", "README.md"}
_SKIP_DIRS = {".obsidian", ".git"}


_FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
_H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_FILENAME_DATE_RE = re.compile(r"__(\d{4}-\d{2}-\d{2})")
_BODY_DATE_RE = re.compile(r"\*\*日期\*\*[:：]\s*(\d{4}-\d{2}-\d{2})")


def _pipeline_to_domain(pipeline: str) -> str:
    if pipeline in PIPELINE_TO_DOMAIN:
        return PIPELINE_TO_DOMAIN[pipeline]
    if pipeline.startswith("auto-factor-"):
        return "factor"
    if pipeline.startswith("auto-strategy-"):
        return "strategy"
    if pipeline.startswith("auto-model"):
        return "model"
    return pipeline


def _parse_entry_meta(text: str, path: Path, rel: str) -> dict:
    """从 frontmatter + body 推导一条 entry 的元数据.

    历史条目 frontmatter 字段不统一: 主流是 type/phase/factor/strategy/tags/created,
    少量旧条目用 date 替代 created, core 条目可能完全无 frontmatter — 全部 fallback.
    """
    parts = rel.split("/")
    if len(parts) >= 2:
        pipeline, user = parts[0], parts[1]
    else:
        pipeline, user = "other", ""
    domain = _pipeline_to_domain(pipeline)

    meta = {
        "rel": rel,
        "title": "",
        "type": "",
        "phase": "",
        "tags": [],
        "factor": "",
        "strategy": "",
        "source": "",
        "date": "",
        "pipeline": pipeline,
        "domain": domain,
        "user": user,
    }

    body = text
    fm_match = _FM_RE.match(text)
    if fm_match:
        try:
            fm = yaml.safe_load(fm_match.group(1)) or {}
            for k in ("type", "phase", "factor", "strategy", "source", "severity"):
                v = fm.get(k)
                if v:
                    meta[k if k != "severity" else "source"] = (
                        str(v) if k != "severity" else f"{meta['source']} (severity={v})".strip()
                    )
            raw_tags = fm.get("tags")
            if isinstance(raw_tags, list):
                meta["tags"] = [str(t) for t in raw_tags]
            elif isinstance(raw_tags, str):
                meta["tags"] = [raw_tags]
            for k in ("created", "date"):
                v = fm.get(k)
                if v:
                    meta["date"] = str(v)
                    break
            body = text[fm_match.end():]
        except yaml.YAMLError:
            pass

    h1 = _H1_RE.search(body)
    if h1:
        meta["title"] = h1.group(1).strip()
    if not meta["title"]:
        meta["title"] = path.stem

    if not meta["date"]:
        fn_date = _FILENAME_DATE_RE.search(rel)
        if fn_date:
            meta["date"] = fn_date.group(1)
        else:
            body_date = _BODY_DATE_RE.search(body)
            if body_date:
                meta["date"] = body_date.group(1)
            else:
                try:
                    meta["date"] = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")
                except OSError:
                    meta["date"] = ""

    return meta


@router.get("/")
async def index():
    return {"router": "experience", "exp_root": str(EXP_ROOT)}


@router.get("/entries")
async def entries(
    q: str = Query("", description="标题/标签/factor/strategy/正文 子串模糊匹配"),
    pipeline: str = Query("", description="auto-factor-replicate / auto-strategy-replicate / 空=不限"),
    domain: str = Query("", description="历史兼容: factor / strategy / core / 空=不限"),
    user: str = Query("", description="用户名过滤; 空=不限"),
    type_: str = Query("", alias="type", description="type 子串 (失败/成功/理论/方法...)"),
    limit: int = Query(500, ge=1, le=2000),
):
    """枚举全部 entry 元数据, 按 date 倒序."""
    if not EXP_ROOT.exists():
        return {"items": [], "total": 0, "warning": f"经验池目录不存在: {EXP_ROOT}"}

    pipeline_filter = pipeline or DOMAIN_TO_PIPELINE.get(domain, "")
    items: list[dict] = []
    for p in EXP_ROOT.rglob("*.md"):
        if p.name in _SKIP_BASENAMES:
            continue
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        try:
            rel = p.relative_to(EXP_ROOT).as_posix()
            text = p.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        meta = _parse_entry_meta(text, p, rel)
        if pipeline_filter and meta["pipeline"] != pipeline_filter:
            continue
        if domain and not pipeline and meta["domain"] != domain:
            continue
        if user and meta["user"] != user:
            continue
        if type_ and type_ not in meta["type"]:
            continue
        if q:
            ql = q.lower()
            hay = " ".join([
                meta["title"], " ".join(meta["tags"]),
                meta.get("factor", ""), meta.get("strategy", ""),
                meta.get("source", ""), text,
            ]).lower()
            if ql not in hay:
                continue
        items.append(meta)

    items.sort(key=lambda x: x.get("date") or "", reverse=True)
    return {"items": items[:limit], "total": len(items)}


@router.get("/filters")
async def filters():
    """聚合所有 entry 出现过的 pipeline / domain / user / type / tags, 供前端 filter dropdown."""
    if not EXP_ROOT.exists():
        return {"pipelines": [], "domains": [], "users": [], "types": [], "tags": []}
    pipelines: set[str] = set()
    domains: set[str] = set()
    users: set[str] = set()
    types: set[str] = set()
    tags: set[str] = set()
    for p in EXP_ROOT.rglob("*.md"):
        if p.name in _SKIP_BASENAMES:
            continue
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        try:
            rel = p.relative_to(EXP_ROOT).as_posix()
            text = p.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        meta = _parse_entry_meta(text, p, rel)
        if meta["pipeline"]:
            pipelines.add(meta["pipeline"])
        if meta["domain"]:
            domains.add(meta["domain"])
        if meta["user"]:
            users.add(meta["user"])
        if meta["type"]:
            types.add(meta["type"])
        for t in meta["tags"]:
            tags.add(t)
    return {
        "pipelines": sorted(pipelines),
        "domains": sorted(domains),
        "users": sorted(users),
        "types": sorted(types),
        "tags": sorted(tags),
    }


@router.get("/entry")
async def entry_detail(rel: str = Query(..., description="相对 .data/experience 的路径")):
    """按 rel 取单条 entry markdown 全文."""
    if not EXP_ROOT.exists():
        raise HTTPException(404, f"经验池目录不存在: {EXP_ROOT}")
    try:
        target = (EXP_ROOT / rel).resolve()
        target.relative_to(EXP_ROOT.resolve())
    except (ValueError, OSError):
        raise HTTPException(403, f"非法路径 (越界): {rel}")
    if not target.exists() or not target.is_file():
        raise HTTPException(404, f"entry 不存在: {rel}")
    try:
        content = target.read_text(encoding="utf-8")
    except OSError as e:
        raise HTTPException(500, f"读取失败: {e}")
    return {"rel": rel, "content": content}
