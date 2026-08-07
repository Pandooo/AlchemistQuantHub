"""aqh-obsidian MCP (agent/mcp/obsidian_data) 测试.

- chunking 单测: frontmatter/文件名/正文三类日期提取 + 分块 overlap + vendor 排除
- store.search 单测: 假向量 top-k 排序 + 日期区间过滤 (无日期恒通过) + path_prefix + 参数校验
- stdio 冒烟 (slow): 需 sentence-transformers 与已构建索引, 默认跳过
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "agent" / "mcp" / "obsidian_data"))

import chunking  # noqa: E402
import store  # noqa: E402


# ── chunking ──

def test_frontmatter_date():
    text = '---\ntitle: "测试"\npublish_time: "2026-07-30 06:26:20"\n---\n\n# 标题\n\n正文\n'
    chunks = chunking.chunk_markdown("literature/docs/weibo/x/articles/a.md", text)
    assert chunks[0].date == "2026-07-30"
    assert chunks[0].title == "测试"
    assert chunks[0].source_type == "weibo_article"


def test_filename_date_fallback():
    chunks = chunking.chunk_markdown("experience/e/entries/2025-01-05_某经验.md", "# 标题\n\n正文\n")
    assert chunks[0].date == "2025-01-05"
    assert chunks[0].source_type == "experience"


def test_gangtise_body_date():
    text = "金融工程专题\n\n报告日期：2026年02月25日\n\n# 五维行业配置框架\n\n正文\n"
    chunks = chunking.chunk_markdown("literature/docs/gangtise/123.md", text)
    assert chunks[0].date == "2026-02-25"
    assert chunks[0].source_type == "literature_gangtise"


def test_no_date_is_none():
    chunks = chunking.chunk_markdown("matrix/ricequant_cn_stock_daly_close.md", "# close\n\n收盘价宽表\n")
    assert chunks[0].date is None
    assert chunks[0].source_type == "matrix_doc"


def test_gangtise_catalog_hint():
    hints = {"422675384648880128": "2026-03-27"}
    chunks = chunking.chunk_markdown(
        "literature/docs/gangtise/422675384648880128.md", "# CTA 策略\n\n正文\n", hints
    )
    assert chunks[0].date == "2026-03-27"


def test_catalog_hint_not_applied_outside_gangtise():
    hints = {"a": "2026-03-27"}
    chunks = chunking.chunk_markdown("cache/x/a.md", "# t\n\n正文\n", hints)
    assert chunks[0].date is None


def test_chunking_overlap_and_title_prefix():
    body = "# 大标题\n\n" + "长文本。" * 600
    chunks = chunking.chunk_markdown("raw/x/README.md", body)
    assert len(chunks) >= 3
    assert chunks[0].text.startswith("大标题")
    # overlap: 相邻 chunk 有 80 字符重叠区
    a, b = chunks[0].text, chunks[1].text
    assert a[-chunking.CHUNK_OVERLAP:] == b[: chunking.CHUNK_OVERLAP]


def test_should_index_exclusions():
    assert not chunking.should_index(".obsidian/plugins/x.md")
    assert not chunking.should_index(".index/obsidian/note.md")
    assert not chunking.should_index("cache/x/runtime/lib/python3.12/site-packages/y/LICENSE.md")
    assert not chunking.should_index("cache/x/numpy-2.5.1.dist-info/METADATA.md")
    assert not chunking.should_index("raw/x/data.json")
    assert chunking.should_index("matrix/a.md")


# ── store.search ──

def _fake_index():
    # 4 条 chunk: 定向单位向量, 查询与 chunk0 完全同向
    vectors = np.eye(4, dtype=np.float32)
    metas = [
        {"path": "literature/docs/weibo/x/articles/a.md", "chunk_id": "a#0", "title": "7月FOMC",
         "date": "2026-07-30", "source_type": "weibo_article", "text": "美联储 通胀 " * 50},
        {"path": "literature/docs/weibo/x/articles/b.md", "chunk_id": "b#0", "title": "旧文",
         "date": "2025-01-01", "source_type": "weibo_article", "text": "旧文 " * 50},
        {"path": "matrix/close.md", "chunk_id": "c#0", "title": "close",
         "date": None, "source_type": "matrix_doc", "text": "收盘价 " * 50},
        {"path": "raw/gild/README.md", "chunk_id": "d#0", "title": "gild",
         "date": None, "source_type": "raw_doc", "text": "聚源 " * 50},
    ]
    return vectors, metas


def test_search_topk_order():
    vectors, metas = _fake_index()
    q = np.array([1.0, 0.9, 0.1, 0.0], dtype=np.float32)
    hits = store.search(q, vectors, metas, top_k=2)
    assert [h["chunk_id"] for h in hits] == ["a#0", "b#0"]
    assert hits[0]["score"] > hits[1]["score"]
    assert len(hits[0]["snippet"]) <= 300


def test_search_date_filter():
    vectors, metas = _fake_index()
    q = np.array([1.0, 1.0, 1.0, 0.0], dtype=np.float32)
    hits = store.search(q, vectors, metas, top_k=10, start_date="2026-07-01", end_date="2026-08-01")
    ids = {h["chunk_id"] for h in hits}
    assert "a#0" in ids  # 区间内
    assert "b#0" not in ids  # 区间外 (有日期被滤)
    assert "c#0" in ids and "d#0" in ids  # 无日期恒通过


def test_search_path_prefix():
    vectors, metas = _fake_index()
    q = np.ones(4, dtype=np.float32)
    hits = store.search(q, vectors, metas, top_k=10, path_prefix="matrix/")
    assert {h["chunk_id"] for h in hits} == {"c#0"}


def test_search_date_range_validation():
    vectors, metas = _fake_index()
    with pytest.raises(ValueError, match="start_date"):
        store.search(np.ones(4, dtype=np.float32), vectors, metas,
                     start_date="2026-08-01", end_date="2026-07-01")


# ── stdio 冒烟 (需 embedding extra + 已构建索引) ──

def _payload(call_result):
    """部分 MCP 版本对裸 dict 返回不填 structuredContent, 回退解析 content 文本."""
    import json

    if call_result.structuredContent is not None:
        return call_result.structuredContent
    return json.loads(call_result.content[0].text)


@pytest.mark.skipif(
    os.environ.get("AQH_MCP_SMOKE") != "1",
    reason="冒烟测试需 AQH_MCP_SMOKE=1 且索引已构建",
)
def test_stdio_smoke():
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
        args=[str(PROJECT_ROOT / "agent" / "mcp" / "obsidian_data" / "server.py")],
        env={**os.environ, "HF_HUB_OFFLINE": "1"},
    )

    async def run():
        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = {t.name for t in tools.tools}
                assert {"semantic_search", "index_status", "rebuild_index"} <= names
                status = await session.call_tool("index_status", {})
                assert _payload(status)["built"] is True
                res = await session.call_tool(
                    "semantic_search",
                    {"query": "美联储 通胀", "top_k": 5,
                     "start_date": "2026-07-01", "end_date": "2026-08-31"},
                )
                hits = _payload(res)["result"]
                assert hits and all(
                    h["date"] is None or "2026-07-01" <= h["date"] <= "2026-08-31"
                    for h in hits
                )

    asyncio.run(run())
