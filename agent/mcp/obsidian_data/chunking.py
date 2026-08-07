"""markdown 解析: frontmatter/日期提取 + 标题分段 + 滑窗分块.

日期优先级: frontmatter(publish_time|date) → 文件名 YYYY-MM-DD 前缀
→ gangtise catalog (report_id → publish_date, 由构建侧传入 date_hints)
→ gangtise 正文「报告日期：YYYY年MM月DD日」→ null (null 恒通过日期过滤)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FENCE = "---"
_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HEADING_RE = re.compile(r"^#{1,2}\s+", re.MULTILINE)
_FNAME_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[_\s]")
_GANGTISE_DATE_RE = re.compile(r"报告日期[：:]\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

CHUNK_SIZE = 500
CHUNK_OVERLAP = 80


@dataclass
class Chunk:
    chunk_id: str
    path: str
    seq: int
    title: str
    date: str | None
    source_type: str
    text: str


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """极简 YAML frontmatter 解析 (只取 key: "value" / key: value 单行), 返回 (meta, body)."""
    m = _FM_RE.match(text)
    if not m:
        return {}, text
    meta: dict = {}
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z_][\w]*)\s*:\s*(.*)$", line)
        if not kv:
            continue
        val = kv.group(2).strip().strip('"').strip("'")
        meta[kv.group(1)] = val
    return meta, text[m.end():]


def _norm_date(y: str, m: str, d: str) -> str:
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def extract_date(
    meta: dict, body: str, fname: str, date_hints: dict[str, str] | None = None
) -> str | None:
    for key in ("publish_time", "date"):
        raw = meta.get(key)
        if raw:
            hit = _ISO_DATE_RE.search(raw)
            if hit:
                return _norm_date(*hit.groups())
    hit = _FNAME_DATE_RE.match(fname)
    if hit:
        return hit.group(1)
    if date_hints:
        hinted = date_hints.get(fname.rsplit(".", 1)[0])
        if hinted:
            return hinted
    hit = _GANGTISE_DATE_RE.search(body[:2000])
    if hit:
        return _norm_date(*hit.groups())
    return None


def extract_title(meta: dict, body: str, fname: str) -> str:
    if meta.get("title"):
        return str(meta["title"])
    m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    if m:
        return m.group(1).strip()
    return fname


def source_type_for(rel_path: str) -> str:
    parts = rel_path.split("/")
    if rel_path.startswith("literature/docs/weibo/") and "/articles/" in rel_path:
        return "weibo_article"
    if rel_path.startswith("literature/docs/gangtise/"):
        return "literature_gangtise"
    if rel_path.startswith("literature/"):
        return "literature_doc"
    if parts[0] == "experience":
        return "experience"
    if parts[0] == "matrix":
        return "matrix_doc"
    if parts[0] == "raw":
        return "raw_doc"
    if parts[0] in ("factor", "strategy"):
        return f"{parts[0]}_doc"
    if parts[0] == "cache":
        return "cache_doc"
    return "other"


def _sliding_windows(text: str, size: int, overlap: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    out = []
    step = max(size - overlap, 1)
    for start in range(0, len(text), step):
        piece = text[start : start + size].strip()
        if piece:
            out.append(piece)
        if start + size >= len(text):
            break
    return out


def chunk_markdown(
    rel_path: str, text: str, date_hints: dict[str, str] | None = None
) -> list[Chunk]:
    meta, body = parse_frontmatter(text)
    fname = rel_path.rsplit("/", 1)[-1]
    title = extract_title(meta, body, fname)
    hints = date_hints if rel_path.startswith("literature/docs/gangtise/") else None
    date = extract_date(meta, body, fname, hints)
    stype = source_type_for(rel_path)

    sections = _HEADING_RE.split(body)
    chunks: list[Chunk] = []
    seq = 0
    for si, section in enumerate(sections):
        for piece in _sliding_windows(section, CHUNK_SIZE, CHUNK_OVERLAP):
            if si == 0 and seq == 0:
                piece = f"{title}\n{piece}"
            chunks.append(
                Chunk(
                    chunk_id=f"{rel_path}#{seq}",
                    path=rel_path,
                    seq=seq,
                    title=title,
                    date=date,
                    source_type=stype,
                    text=piece,
                )
            )
            seq += 1
    return chunks


@dataclass
class WalkResult:
    chunks: list[Chunk] = field(default_factory=list)
    fingerprints: dict[str, dict] = field(default_factory=dict)


def should_index(rel_path: str) -> bool:
    if rel_path.startswith((".obsidian/", ".index/")):
        return False
    # vendor 垃圾 (第三方包内 md, 非知识语料)
    if "site-packages/" in rel_path or ".dist-info/" in rel_path or "node_modules/" in rel_path:
        return False
    return rel_path.endswith(".md")
