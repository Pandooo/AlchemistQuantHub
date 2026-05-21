"""literature router — 文献研究页 API

读取 .data/literature/ 下的 pools + catalog, 返回给前端。
另含 /research-classify (haiku 初判) + /research-dispatch (派发 Claude Code 长跑 session).
"""
from __future__ import annotations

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

from fastapi import APIRouter, HTTPException, Query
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


def _scan_research_dirs() -> tuple[set[str], set[str]]:
    """Scan factor/strategy research dirs, return sets of linked_strategy names found."""
    factor_dirs: set[str] = set()
    strategy_dirs: set[str] = set()
    for user_dir in FACTOR_RESEARCH.iterdir():
        if user_dir.is_dir() and not user_dir.name.startswith("."):
            for d in user_dir.iterdir():
                if d.is_dir():
                    factor_dirs.add(d.name)
    for user_dir in STRATEGY_RESEARCH.iterdir():
        if user_dir.is_dir() and not user_dir.name.startswith("."):
            for d in user_dir.iterdir():
                if d.is_dir():
                    for dd in d.iterdir():
                        if dd.is_dir():
                            strategy_dirs.add(dd.name)
    return factor_dirs, strategy_dirs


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

    factor_dirs, strategy_dirs = _scan_research_dirs()

    records = []
    for _, row in pool.iterrows():
        linked = row.get("linked_strategy") if "linked_strategy" in row.index else None
        if isinstance(linked, float):
            linked = None
        linked = str(linked) if linked else None

        factor_match = linked in factor_dirs if linked else False
        strategy_match = linked in strategy_dirs if linked else False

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
            2. 走 `/auto-factor:spec` 写 SPEC.md (歧义点必须 AskUserQuestion, 不自行假设)
            3. `/auto-factor:construct` 生成 factor.py (静态校验 + 5-bar smoke)
            4. `/auto-factor:backtest` 跑 Phase A 因子值 → `rounds/r1/factors/`
            5. `/auto-factor:align` 对照报告锚点 (IC / 分层 / 多空) 做差距审查
            6. 全部 hard gate 通过后 `/auto-factor:standard` 入库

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
            2. `/auto-strategy:spec` 写 SPEC.md
            3. `/auto-strategy:construct` 生成 strategy.py + run.py
            4. `/auto-strategy:backtest` 跑回测 → `rounds/r1/strategies/<CODE>/`
            5. `/auto-strategy:align` 与报告净值 / 回撤 / 换手锚点对比
            6. 通过门控后 `/auto-strategy:standard` 入库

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
            2. `/auto-factor:factor` 主线先把核心因子复现到 standard 包
            3. `/auto-strategy:strategy` 在复现好的 factor 之上构建策略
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
    haiku_ok: bool      # haiku 调用是否成功 (失败时 fallback 到启发式分类)


def _haiku_classify(meta: dict) -> Optional[dict]:
    """Invoke `claude --model haiku -p` to classify the report.

    Returns parsed dict or None on failure / timeout / unparseable output.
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
                CLAUDE_CLI, "--model", "haiku", "-p", instruction,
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
        "rationale": "(haiku 不可用, 按关键词回退)",
    }


@router.post("/research-classify", response_model=ClassifyResponse)
async def research_classify(body: ClassifyRequest):
    """调 haiku 对报告分类, 同时返回默认 prompt 模板 (前端可继续编辑)."""
    meta = _resolve_doc(body.doc_id)
    if meta is None:
        raise HTTPException(404, f"doc_id not found: {body.doc_id}")

    parsed = _haiku_classify(meta)
    haiku_ok = parsed is not None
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
        haiku_ok=haiku_ok,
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

    cmd = [
        CLAUDE_CLI,
        "--model", body.model,
        "--session-id", session_id,
        "--permission-mode", "acceptEdits",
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
