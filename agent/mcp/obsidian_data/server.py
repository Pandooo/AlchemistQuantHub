#!/usr/bin/env python3
"""aqh-obsidian — .data Obsidian vault 语义检索 MCP server (stdio).

工具: semantic_search (query + top_k + start/end 日期 + path_prefix) / index_status / rebuild_index。
日期过滤语义: 有日期语料 (weibo 文章 / gangtise 报告) 按区间过滤; 无日期语料
(matrix/raw 数据描述等) 恒通过。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_ROOT = SCRIPT_DIR.parents[2] / ".data"

try:
    from .embedder import encode_query
    from .store import IndexStore, search
except ImportError:  # 直跑脚本形态
    sys.path.insert(0, str(SCRIPT_DIR))
    from embedder import encode_query
    from store import IndexStore, search

from mcp.server.fastmcp import FastMCP


def data_root() -> Path:
    return Path(os.environ.get("AQH_DATA_ROOT", DEFAULT_DATA_ROOT)).resolve()


mcp = FastMCP("aqh-obsidian")
_store: IndexStore | None = None


def get_store() -> IndexStore:
    global _store
    if _store is None:
        _store = IndexStore(data_root())
    return _store


@mcp.tool()
def semantic_search(
    query: str,
    top_k: int = 10,
    start_date: str | None = None,
    end_date: str | None = None,
    path_prefix: str | None = None,
) -> list[dict]:
    """在 .data 知识库 (raw/matrix/experience/literature 等全部 markdown) 做语义检索.

    start_date/end_date 为 YYYY-MM-DD 闭区间: 有日期语料 (weibo 文章、gangtise 报告)
    按日期过滤; 无日期语料 (matrix/raw 等纯数据描述) 不受日期限制恒通过。
    path_prefix 限定 vault 相对路径前缀 (如 "literature/docs/weibo/")。
    返回 path/chunk_id/title/date/source_type/score/snippet, 之后可 Read/grep 原文。
    """
    store = get_store()
    if not store.exists():
        raise RuntimeError(
            "语义索引未构建 — 先跑: .venv/bin/python3 agent/mcp/obsidian_data/build_index.py"
        )
    vectors, metas = store.load()
    qvec = encode_query(query)
    return search(
        qvec, vectors, metas,
        top_k=top_k, start_date=start_date, end_date=end_date, path_prefix=path_prefix,
    )


@mcp.tool()
def index_status() -> dict:
    """查看语义索引状态: 文件/chunk 数、模型、构建时间。"""
    store = get_store()
    if not store.exists():
        return {"built": False, "hint": "先跑 build_index.py 构建索引"}
    manifest = store.load_manifest()
    vectors, metas = store.load()
    return {
        "built": True,
        "model_id": manifest.get("model_id"),
        "dim": manifest.get("dim"),
        "chunks": int(vectors.shape[0]),
        "files": len(manifest.get("files", {})),
        "build_ts": manifest.get("build_ts"),
        "data_root": str(data_root()),
    }


@mcp.tool()
def rebuild_index(full: bool = False) -> dict:
    """重建语义索引 (默认增量: 只重编 mtime/size 变化的文件; full=True 全量重编)."""
    try:
        from .build_index import build
    except ImportError:
        from build_index import build

    result = build(data_root(), full=full, log=lambda _msg: None)
    store = get_store()
    store._vectors = None  # 强制下次检索重载
    store._meta = None
    return result


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
