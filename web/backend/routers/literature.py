"""literature router — 文献研究页 API

读取 .data/literature/ 下的 pools + catalog, 返回给前端。
另含 /upload (本地 PDF 上传 + 自动注册 catalog + pool),
    /research-classify (sonnet 粗读), /research-dispatch (派发 Claude Code 长跑 session).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import textwrap
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

router = APIRouter(tags=["literature"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LITERATURE_ROOT = PROJECT_ROOT / ".data" / "literature"
POOLS_DIR = LITERATURE_ROOT / "pools"
CATALOG_CSV = LITERATURE_ROOT / "catalog" / "manual" / "index.csv"
DOCS_ROOT = LITERATURE_ROOT / "docs"
FACTOR_RESEARCH = PROJECT_ROOT / "factor" / "research"
STRATEGY_RESEARCH = PROJECT_ROOT / "strategy" / "research"

WORKTREES_ROOT = PROJECT_ROOT / ".claude" / "worktrees"
CLAUDE_CLI = os.environ.get("CLAUDE_CLI", "claude")


_SOURCE_REPORT_RE = re.compile(r"\*\*来源报告\*\*\s*[:：]\s*`([^`]+)`")
_TITLE_CLEAN_RE = re.compile(r"[\s　\(\)（）\[\]【】《》「」<>·,，.。:：;；!！\?？\-—_/\\]+")


def _clean_title(t: str) -> str:
    """归一化标题用于模糊匹配: 小写 + 去掉所有空白/标点/括号."""
    return _TITLE_CLEAN_RE.sub("", (t or "").strip().lower())


def _extract_source_report(spec_path: Path) -> str:
    """从 SPEC.md 抽取 `**来源报告**: \\`...\\`` 字段, 找不到返回空串."""
    if not spec_path.exists():
        return ""
    try:
        text = spec_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = _SOURCE_REPORT_RE.search(text)
    return m.group(1).strip() if m else ""


def _scan_research_dirs() -> tuple[set[str], set[str], list[str], list[str]]:
    """扫描 factor/strategy research 目录.

    返回 (factor_slugs, strategy_slugs, factor_source_titles, strategy_source_titles):
      - *_slugs: 目录名集合 (linked_strategy 字段精确匹配兜底)
      - *_source_titles: 各 SPEC.md 的 `**来源报告**` 字段值, 用于按 catalog title 反向匹配
    """
    factor_dirs: set[str] = set()
    strategy_dirs: set[str] = set()
    factor_sources: list[str] = []
    strategy_sources: list[str] = []
    if FACTOR_RESEARCH.exists():
        for user_dir in FACTOR_RESEARCH.iterdir():
            if not (user_dir.is_dir() and not user_dir.name.startswith(".")):
                continue
            for d in user_dir.iterdir():
                if not d.is_dir():
                    continue
                factor_dirs.add(d.name)
                src = _extract_source_report(d / "SPEC.md")
                if src:
                    factor_sources.append(src)
    if STRATEGY_RESEARCH.exists():
        for user_dir in STRATEGY_RESEARCH.iterdir():
            if not (user_dir.is_dir() and not user_dir.name.startswith(".")):
                continue
            for d in user_dir.iterdir():
                if not d.is_dir():
                    continue
                for dd in d.iterdir():
                    if not dd.is_dir():
                        continue
                    strategy_dirs.add(dd.name)
                    src = _extract_source_report(dd / "SPEC.md")
                    if src:
                        strategy_sources.append(src)
    return factor_dirs, strategy_dirs, factor_sources, strategy_sources


def _title_hits(catalog_title: str, source_titles: list[str]) -> bool:
    """catalog title vs SPEC 来源报告 的双向模糊匹配 (清洗后任一方包含另一方).

    SPEC 中往往携带括号机构后缀, 比如 catalog="行为金融学在量化选股中的应用",
    SPEC="行为金融学在量化选股中的应用（中信建投）"; 单向 startswith 不够.
    """
    a = _clean_title(catalog_title)
    if not a:
        return False
    for src in source_titles:
        b = _clean_title(src)
        if not b:
            continue
        if a in b or b in a:
            return True
    return False


def _load_research_pool() -> list[dict]:
    """Load research pool enriched with catalog metadata."""
    import pandas as pd

    pool_path = POOLS_DIR / "research.parquet"
    if not pool_path.exists():
        return []

    pool = pd.read_parquet(pool_path)
    if pool.empty:
        return []

    if CATALOG_CSV.exists():
        cat = pd.read_csv(CATALOG_CSV)
        enrich_cols = [
            "doc_id", "author", "institution", "publish_date",
            "tags", "category", "strategy_type", "linked_strategy",
            "report_pages", "status", "file_path",
        ]
        existing = [c for c in enrich_cols if c in cat.columns]
        pool = pool.merge(cat[existing], on="doc_id", how="left")

    factor_dirs, strategy_dirs, factor_sources, strategy_sources = _scan_research_dirs()

    records = []
    for _, row in pool.iterrows():
        linked = row.get("linked_strategy") if "linked_strategy" in row.index else None
        if isinstance(linked, float):
            linked = None
        linked = str(linked) if linked else None

        title = row.get("title", "") or ""
        # 优先级 1: linked_strategy 精确命中目录名
        # 优先级 2: catalog title 与 SPEC.md `**来源报告**` 字段模糊匹配 (兜底, 容忍命名差异)
        factor_match = (linked in factor_dirs if linked else False) or _title_hits(title, factor_sources)
        strategy_match = (linked in strategy_dirs if linked else False) or _title_hits(title, strategy_sources)

        tags_raw = row.get("tags", "")
        if isinstance(tags_raw, float) or tags_raw is None:
            tags_raw = ""
        tags = [t.strip() for t in str(tags_raw).replace(";", ",").split(",") if t.strip()]

        pub_date = row.get("publish_date", "")
        if _is_nan(pub_date):
            pub_date = ""
        else:
            pub_date = str(pub_date).strip()
            if pub_date.endswith(".0"):
                pub_date = pub_date[:-2]
            if len(pub_date) == 8 and pub_date.isdigit():
                pub_date = f"{pub_date[:4]}-{pub_date[4:6]}-{pub_date[6:]}"

        pages = row.get("report_pages", None)
        if isinstance(pages, float) and pages == pages:
            pages = int(pages)
        else:
            pages = None

        records.append({
            "doc_id": row["doc_id"],
            "title": row.get("title", ""),
            "author": row.get("author", "") if not _is_nan(row.get("author")) else "",
            "institution": row.get("institution", "") if not _is_nan(row.get("institution")) else "",
            "publish_date": pub_date,
            "tags": tags,
            "category": row.get("category", "") if not _is_nan(row.get("category")) else "",
            "strategy_type": row.get("strategy_type", "") if not _is_nan(row.get("strategy_type")) else "",
            "linked_strategy": linked or "",
            "report_pages": pages,
            "review_summary": row.get("review_summary", "") if not _is_nan(row.get("review_summary")) else "",
            "promoted_at": row.get("promoted_at", "") if not _is_nan(row.get("promoted_at")) else "",
            "file_path": row.get("file_path", "") if not _is_nan(row.get("file_path")) else "",
            "factor_match": factor_match,
            "strategy_match": strategy_match,
        })

    return records


def _is_nan(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float):
        return v != v
    return False


@router.get("/")
async def index():
    return {"router": "literature", "status": "active"}


@router.get("/research")
async def research(
    q: str = Query("", description="search query"),
    strategy_type: str = Query("", description="filter by strategy_type"),
    institution: str = Query("", description="filter by institution"),
):
    """Return enriched research pool literature items.

    已复现 (factor_match or strategy_match) 的报告在 web 端不再展示, 也不参与搜索/筛选.
    判断完全基于 factor/research 与 strategy/research 目录的扫描结果, 不修改池子或 catalog.
    """
    items = [
        it for it in _load_research_pool()
        if not (it["factor_match"] or it["strategy_match"])
    ]

    if q:
        ql = q.lower()
        items = [
            it for it in items
            if ql in it["title"].lower()
            or ql in it["institution"].lower()
            or ql in it["author"].lower()
            or any(ql in t.lower() for t in it["tags"])
            or ql in it["review_summary"].lower()
        ]

    if strategy_type:
        items = [it for it in items if it["strategy_type"] == strategy_type]

    if institution:
        items = [it for it in items if it["institution"] == institution]

    return {"items": items, "total": len(items)}


@router.get("/stats")
async def stats():
    """Return pool statistics."""
    import pandas as pd

    result = {}
    for name in ("triage", "research", "discard"):
        path = POOLS_DIR / f"{name}.parquet"
        if path.exists():
            df = pd.read_parquet(path)
            result[f"{name}_count"] = len(df)
        else:
            result[f"{name}_count"] = 0
    return result


@router.get("/filters")
async def filters():
    """Return available filter options (institutions, strategy_types).

    与 /research 一致, 已复现报告不参与筛选选项的归集.
    """
    items = [
        it for it in _load_research_pool()
        if not (it["factor_match"] or it["strategy_match"])
    ]
    institutions = sorted({it["institution"] for it in items if it["institution"]})
    strategy_types = sorted({it["strategy_type"] for it in items if it["strategy_type"]})
    return {"institutions": institutions, "strategy_types": strategy_types}


# ─────────────────────────────────────────────────────────────────────────
# 研究流程派发: classify (haiku) + dispatch (opus, fire-and-forget)
# ─────────────────────────────────────────────────────────────────────────

_SLUG_RE = re.compile(r"[^a-z0-9_]+")


def _slugify(s: str, max_len: int = 32) -> str:
    s = s.strip().lower().replace("-", "_").replace(" ", "_")
    s = _SLUG_RE.sub("_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s[:max_len] or "untitled"


def _resolve_doc(doc_id: str) -> Optional[dict]:
    """Locate doc metadata + absolute PDF path. None if not found."""
    items = _load_research_pool()
    meta = next((it for it in items if it["doc_id"] == doc_id), None)
    if not meta:
        return None
    rel = meta.get("file_path") or ""
    pdf_path = (DOCS_ROOT / rel).resolve() if rel else None
    meta["pdf_path"] = str(pdf_path) if pdf_path and pdf_path.exists() else ""
    return meta


def _build_prompt(meta: dict, *, classification: str, slug: str, rationale: str) -> str:
    """Render the default research prompt by classification."""
    common_header = textwrap.dedent(
        f"""\
        # 研究任务

        **报告标题**: {meta.get('title', '')}
        **作者 / 机构**: {meta.get('author', '-')} / {meta.get('institution', '-')}
        **发布日期**: {meta.get('publish_date', '-')}
        **本地 PDF**: `{meta.get('pdf_path') or '(未找到本地文件, 需要先补登记)'}`
        **doc_id**: `{meta.get('doc_id', '')}`
        **小模型分类**: `{classification}` — {rationale or '(无说明)'}
        **建议研究目录 slug**: `{slug}`

        ---
        """
    )
    if classification == "factor":
        body = textwrap.dedent(
            """\
            ## 目标
            按 AlchemistQuantHub 因子研究流程, 完整复现本报告的核心因子.

            ## 流程 (硬约束)
            1. **粗读 PDF** → 摘出核心因子定义 / 参数 / 数据频率 / 测试样本
            2. 走 `/auto-factor-replicate:spec` 写 SPEC.md (歧义点必须 AskUserQuestion, 不自行假设)
            3. `/auto-factor-replicate:construct` 生成 factor.py (静态校验 + 5-bar smoke)
            4. `/auto-factor-replicate:backtest` 跑 score 计算 + 标准回测 → `rounds/r1/factors/`
            5. `/auto-factor-replicate:align` 对照报告锚点 (IC / 分层 / 多空) 做差距审查
            6. 全部 hard gate 通过后 `/auto-factor-replicate:standard` 入库

            ## 约束
            - factor.py 只能 `from quant_core.factor import ...` (P0)
            - 数据消费必经 matrix 层 (P3); 缺失 matrix → 走 auto-data 接入, 不绕过
            - 严格遵循报告参数; 任何偏离需先改 SPEC 并停下询问 (SPEC 强制对齐)
            - 默认目录: `factor/research/panyue/{slug}/`

            开始吧.
            """
        ).format(slug=slug)
    elif classification == "strategy":
        body = textwrap.dedent(
            """\
            ## 目标
            按 AlchemistQuantHub 策略研究流程, 完整复现本报告的交易策略.

            ## 流程 (硬约束)
            1. **粗读 PDF** → 摘出交易规则 / 组合构建 / 调仓频率 / 业绩锚点
            2. `/auto-strategy-replicate:spec` 写 SPEC.md
            3. `/auto-strategy-replicate:construct` 生成 strategy.py + run.py
            4. `/auto-strategy-replicate:backtest` 跑回测 → `rounds/r1/strategies/<CODE>/`
            5. `/auto-strategy-replicate:align` 与报告净值 / 回撤 / 换手锚点对比
            6. 通过门控后 `/auto-strategy-replicate:standard` 入库

            ## 约束
            - 走 RQAlphaPlusRunner, 不自造引擎
            - 数据消费必经 matrix 层 (P3)
            - 默认目录: `strategy/research/panyue/<cat>/{slug}/`

            开始吧.
            """
        ).format(slug=slug)
    else:  # hybrid
        body = textwrap.dedent(
            """\
            ## 目标
            本报告既定义因子又包装为策略, 走"先因子后策略"复合流程.

            ## 流程 (硬约束)
            1. **粗读 PDF** → 摘出因子定义 + 上层策略规则
            2. `/auto-factor-replicate:factor` 主线先把核心因子复现到 standard 包
            3. `/auto-strategy-replicate:strategy` 在复现好的 factor 之上构建策略
            4. align 时分别对齐: 因子锚点 (IC/分层) + 策略锚点 (净值/回撤)
            5. 两侧都通过门控后再依次 standard 入库

            ## 约束
            - factor / strategy 必须分两个 SPEC + 两个 standard 包
            - 默认目录: `factor/research/panyue/{slug}/` + `strategy/research/panyue/<cat>/{slug}/`

            开始吧.
            """
        ).format(slug=slug)
    return common_header + body


class ClassifyRequest(BaseModel):
    doc_id: str


class ClassifyResponse(BaseModel):
    doc_id: str
    title: str
    pdf_path: str
    type: str           # factor | strategy | hybrid
    slug: str
    rationale: str
    default_prompt: str
    llm_ok: bool        # 粗读模型 (sonnet) 调用是否成功; 失败时 fallback 到启发式分类
    model: str = "sonnet"  # 实际使用的粗读模型, 便于前端展示


def _sonnet_classify(meta: dict) -> Optional[dict]:
    """Invoke `claude --model sonnet -p` to classify the report.

    Returns parsed dict or None on failure / timeout / unparseable output.
    报告粗读用 sonnet 替代 haiku — 更稳健, 但成本稍高 (适合报告类长文档).
    """
    instruction = textwrap.dedent(
        f"""\
        我有一份金融研究报告需要在量化研究平台 AlchemistQuantHub 中复现。

        报告信息:
        - 标题: {meta.get('title', '')}
        - 作者: {meta.get('author', '')}
        - 机构: {meta.get('institution', '')}
        - 摘要: {meta.get('review_summary', '')}
        - 本地 PDF: {meta.get('pdf_path') or '(未找到)'}

        请判断它属于以下哪一类:
        - "factor": 单因子或多因子研究 (定义指标 + IC/分层/多空评价)
        - "strategy": 完整策略 (含交易规则、组合构建、回测净值)
        - "hybrid": 既定义因子又包装成策略

        同时建议一个 ≤24 字符的英文 slug (snake_case, 仅小写字母+数字+下划线), 作为研究目录名.

        仅输出 JSON, 不要任何额外文字或代码块, schema:
        {{"type": "factor"|"strategy"|"hybrid", "slug": "...", "rationale": "一句中文说明"}}
        """
    )
    try:
        proc = subprocess.run(
            [
                CLAUDE_CLI, "--model", "sonnet", "-p", instruction,
                "--output-format", "json",
                "--no-session-persistence",
                "--permission-mode", "default",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True, text=True, timeout=90,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    # claude -p --output-format json: {"type":"result","subtype":"success","result":"...text..."}
    try:
        wrapper = json.loads(proc.stdout)
        raw = wrapper.get("result", "")
    except json.JSONDecodeError:
        return None
    # 模型可能裹在代码块里 — 抽 JSON 块
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if parsed.get("type") not in ("factor", "strategy", "hybrid"):
        return None
    parsed["slug"] = _slugify(parsed.get("slug") or meta.get("title", "untitled"))
    parsed["rationale"] = (parsed.get("rationale") or "").strip()
    return parsed


def _heuristic_classify(meta: dict) -> dict:
    """Fallback when haiku unreachable: keyword-based rough routing."""
    blob = " ".join([
        meta.get("title", ""), meta.get("review_summary", ""),
        meta.get("strategy_type", ""), meta.get("category", ""),
    ]).lower()
    strategy_kw = ["策略", "组合", "回测", "调仓", "净值", "选股模型", "轮动", "择时"]
    factor_kw = ["因子", "ic", "分层", "多空", "alpha"]
    s_hits = sum(1 for k in strategy_kw if k in blob)
    f_hits = sum(1 for k in factor_kw if k in blob)
    if s_hits and f_hits and abs(s_hits - f_hits) <= 1:
        cls = "hybrid"
    elif s_hits > f_hits:
        cls = "strategy"
    else:
        cls = "factor"
    return {
        "type": cls,
        "slug": _slugify(meta.get("title") or meta.get("doc_id", "untitled")),
        "rationale": "(sonnet 不可用, 按关键词回退)",
    }


class UploadResponse(BaseModel):
    doc_id: str
    title: str
    file_path: str       # 相对 .data/literature/docs/, 同 catalog 列约定
    abs_path: str        # 绝对路径, 便于前端展示
    added_at: str
    duplicate: bool      # 同名文件已存在 → 复用旧 doc_id


_SAFE_NAME_RE = re.compile(r"[^\w一-龥\-\.()（）【】《》]")


def _sanitize_filename(name: str) -> str:
    name = name.replace("/", "_").replace("\\", "_").strip()
    name = _SAFE_NAME_RE.sub("_", name)
    return name[:200] or "upload.pdf"


def _new_doc_id(filename: str) -> str:
    ts = datetime.now().strftime("%Y%m%d")
    h = hashlib.sha1(f"{filename}|{datetime.now().isoformat()}".encode()).hexdigest()[:6]
    return f"manual_{ts}_{h}"


@router.post("/upload", response_model=UploadResponse)
async def upload_document(file: UploadFile = File(...)):
    """本地 PDF 上传 → .data/literature/docs/manual/ + 自动注册 catalog + research pool.

    幂等性: 同名文件已存在时不覆盖, 返回已有 doc_id (duplicate=True).
    上传后 doc_id 立即出现在 /literature/research 列表, 可直接走 classify + dispatch.
    """
    if not file.filename:
        raise HTTPException(400, "上传文件缺少 filename")
    if file.filename.lower().endswith(tuple([".exe", ".sh", ".bat"])):
        raise HTTPException(400, "禁止上传可执行文件")

    safe_name = _sanitize_filename(file.filename)
    target_dir = DOCS_ROOT / "manual"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name
    rel_file = f"manual/{safe_name}"
    now_iso = datetime.now().isoformat(timespec="seconds")

    # 幂等: 同名文件存在 → 复用 catalog 内已存在的 doc_id
    if target_path.exists():
        existing_id = _find_doc_id_by_path(rel_file)
        if existing_id:
            return UploadResponse(
                doc_id=existing_id, title=safe_name, file_path=rel_file,
                abs_path=str(target_path), added_at=now_iso, duplicate=True,
            )
        # 文件在但 catalog 未登记 (孤儿) → 补登记
    else:
        content = await file.read()
        if not content:
            raise HTTPException(400, "上传内容为空")
        if len(content) > 200 * 1024 * 1024:
            raise HTTPException(413, "上传文件超过 200MB 限制")
        target_path.write_bytes(content)

    doc_id = _new_doc_id(safe_name)
    title = Path(safe_name).stem
    _append_catalog_row(
        doc_id=doc_id,
        title=title,
        file_path=rel_file,
        added_at=now_iso,
    )
    _append_research_pool_row(
        doc_id=doc_id,
        title=title,
        promoted_at=now_iso,
        review_summary="(用户上传, 待 sonnet 粗读初判)",
    )
    return UploadResponse(
        doc_id=doc_id, title=title, file_path=rel_file,
        abs_path=str(target_path), added_at=now_iso, duplicate=False,
    )


def _find_doc_id_by_path(rel_file: str) -> Optional[str]:
    if not CATALOG_CSV.exists():
        return None
    import pandas as pd
    df = pd.read_csv(CATALOG_CSV)
    hit = df[df["file_path"] == rel_file]
    if len(hit) == 0:
        return None
    return str(hit.iloc[0]["doc_id"])


def _append_catalog_row(*, doc_id: str, title: str, file_path: str, added_at: str) -> None:
    """追加一行到 catalog/manual/index.csv (保持 header 列顺序)."""
    import pandas as pd
    new_row = {
        "doc_id": doc_id,
        "title": title,
        "author": "",
        "institution": "",
        "publish_date": "",
        "file_path": file_path,
        "source_url": "",
        "tags": "",
        "category": "",
        "notes": "用户上传",
        "added_at": added_at,
        "added_by": "web_upload",
        "status": "unread",
        "linked_strategy": "",
        "data_tags": "",
        "strategy_type": "",
        "report_pages": "",
    }
    if CATALOG_CSV.exists():
        df = pd.read_csv(CATALOG_CSV)
        df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    else:
        CATALOG_CSV.parent.mkdir(parents=True, exist_ok=True)
        df = pd.DataFrame([new_row])
    df.to_csv(CATALOG_CSV, index=False)


def _append_research_pool_row(
    *, doc_id: str, title: str, promoted_at: str, review_summary: str,
) -> None:
    """追加一行到 pools/research.parquet (匹配现有 6 字段 schema)."""
    import pandas as pd
    new_row = {
        "doc_id": doc_id,
        "source": "catalog/manual/index.csv",
        "title": title,
        "promoted_at": promoted_at,
        "promoted_by": "web_upload",
        "review_summary": review_summary,
    }
    pool_path = POOLS_DIR / "research.parquet"
    if pool_path.exists():
        pool = pd.read_parquet(pool_path)
        pool = pd.concat([pool, pd.DataFrame([new_row])], ignore_index=True)
    else:
        POOLS_DIR.mkdir(parents=True, exist_ok=True)
        pool = pd.DataFrame([new_row])
    pool.to_parquet(pool_path, index=False)


@router.post("/research-classify", response_model=ClassifyResponse)
async def research_classify(body: ClassifyRequest):
    """调 sonnet 对报告分类, 同时返回默认 prompt 模板 (前端可继续编辑)."""
    meta = _resolve_doc(body.doc_id)
    if meta is None:
        raise HTTPException(404, f"doc_id not found: {body.doc_id}")

    parsed = _sonnet_classify(meta)
    llm_ok = parsed is not None
    if parsed is None:
        parsed = _heuristic_classify(meta)

    default_prompt = _build_prompt(
        meta,
        classification=parsed["type"],
        slug=parsed["slug"],
        rationale=parsed["rationale"],
    )
    return ClassifyResponse(
        doc_id=body.doc_id,
        title=meta.get("title", ""),
        pdf_path=meta.get("pdf_path", ""),
        type=parsed["type"],
        slug=parsed["slug"],
        rationale=parsed["rationale"],
        default_prompt=default_prompt,
        llm_ok=llm_ok,
        model="sonnet",
    )


class DispatchRequest(BaseModel):
    doc_id: str
    prompt: str
    slug: Optional[str] = None
    model: str = "opus"
    base_branch: str = "main"


class DispatchResponse(BaseModel):
    task_id: str
    pid: int
    session_id: str
    worktree: str
    branch: str
    log_file: str
    resume_command: str
    resume_hint: str


@router.post("/research-dispatch", response_model=DispatchResponse)
async def research_dispatch(body: DispatchRequest):
    """Fire-and-forget 派发: 建 worktree + 启动 detached `claude -p` 进程."""
    meta = _resolve_doc(body.doc_id)
    if meta is None:
        raise HTTPException(404, f"doc_id not found: {body.doc_id}")
    if not body.prompt.strip():
        raise HTTPException(400, "prompt 不能为空")

    slug = _slugify(body.slug or meta.get("title") or body.doc_id)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    doc_short = body.doc_id.split("_")[-1][:6] or "doc"
    task_id = f"report-{slug[:18]}-{doc_short}-{ts}"
    branch = f"claude/{task_id}"
    worktree_path = WORKTREES_ROOT / task_id
    session_id = str(uuid.uuid4())

    WORKTREES_ROOT.mkdir(parents=True, exist_ok=True)

    # 创建 worktree (基于 base_branch, 失败时回落到 HEAD)
    try:
        subprocess.run(
            ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
             str(worktree_path), body.base_branch],
            check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as e:
        # base 不存在时退回 HEAD
        try:
            subprocess.run(
                ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
                 str(worktree_path), "HEAD"],
                check=True, capture_output=True, text=True,
            )
        except subprocess.CalledProcessError as e2:
            raise HTTPException(
                500,
                f"git worktree add failed: {e2.stderr or e.stderr or 'unknown'}",
            )

    log_file = worktree_path / ".claude-session.log"
    log_fh = open(log_file, "w", encoding="utf-8")  # 句柄交由子进程持有 (start_new_session 后自然脱离)

    # 流式 NDJSON 输出: claude 把每条 message/tool 调用立刻写到 session.log,
    # 否则默认 text 模式只在结束时一次性写, 运行中看不到任何进度.
    cmd = [
        CLAUDE_CLI,
        "--model", body.model,
        "--session-id", session_id,
        "--permission-mode", "acceptEdits",
        "--output-format", "stream-json",
        "--verbose",
        "-p", body.prompt,
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(worktree_path),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,  # detach: 与 web 后端生命周期解耦
        )
    except FileNotFoundError:
        log_fh.close()
        raise HTTPException(500, f"claude CLI 未找到 ({CLAUDE_CLI})")

    resume_command = f"claude --resume {session_id}"
    resume_hint = (
        f"在 Claude Code 中: cd {worktree_path} && {resume_command}; "
        f"或直接打开 app, /resume 后选择匹配的 session"
    )
    # 把 dispatch 信息落到 worktree, 便于追溯
    try:
        (worktree_path / ".aqh-dispatch.json").write_text(
            json.dumps(
                {
                    "task_id": task_id,
                    "doc_id": body.doc_id,
                    "session_id": session_id,
                    "pid": proc.pid,
                    "model": body.model,
                    "branch": branch,
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                    "cmd": " ".join(shlex.quote(c) for c in cmd[:-1]) + " -p <prompt>",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    return DispatchResponse(
        task_id=task_id,
        pid=proc.pid,
        session_id=session_id,
        worktree=str(worktree_path),
        branch=branch,
        log_file=str(log_file),
        resume_command=resume_command,
        resume_hint=resume_hint,
    )
