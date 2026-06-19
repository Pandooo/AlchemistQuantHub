"""literature-arxiv skill 回归测试 (合成数据, 零网络)。

覆盖:
- arxiv_client.parse_feed: Atom XML -> 论文 dict (字段/版本号/分类/作者解析)
- UnifiedCatalog 的 arxiv 来源: _query_arxiv 映射 + keyword/category/date 过滤 + get_by_id + get_meta
- write_catalog 去重 + 落盘 round-trip (需 pyarrow, 沙箱缺则 skip)
- triage 入池 (PoolManager, 临时目录)

运行: .venv/bin/pytest tests/test_literature_arxiv.py -v
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _PROJECT_ROOT / "agent/skills/literature/literature-arxiv/scripts/arxiv_client.py"

SAMPLE_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2406.01234v2</id>
    <updated>2024-06-15T10:00:00Z</updated>
    <published>2024-06-03T18:30:00Z</published>
    <title>Cross-Sectional Momentum with Deep Reinforcement Learning
      for Portfolio Construction</title>
    <summary>  We propose a deep reinforcement learning framework for cross-sectional
momentum that jointly learns asset selection and position sizing.
</summary>
    <author><name>Jane Q. Researcher</name></author>
    <author><name>Wei Zhang</name></author>
    <arxiv:doi>10.1000/xyz123</arxiv:doi>
    <link title="pdf" href="http://arxiv.org/pdf/2406.01234v2" rel="related" type="application/pdf"/>
    <arxiv:primary_category term="q-fin.PM" scheme="http://arxiv.org/schemas/atom"/>
    <category term="q-fin.PM"/>
    <category term="q-fin.TR"/>
    <category term="cs.LG"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2405.09876v1</id>
    <updated>2024-05-20T09:00:00Z</updated>
    <published>2024-05-20T09:00:00Z</published>
    <title>A Statistical Arbitrage Signal from Limit Order Book Imbalance</title>
    <summary>  A high-frequency statistical arbitrage signal based on order book imbalance.
</summary>
    <author><name>Carlos Mendez</name></author>
    <link title="pdf" href="http://arxiv.org/pdf/2405.09876v1" rel="related" type="application/pdf"/>
    <arxiv:primary_category term="q-fin.ST" scheme="http://arxiv.org/schemas/atom"/>
    <category term="q-fin.ST"/>
  </entry>
</feed>
"""


@pytest.fixture(scope="module")
def ac():
    spec = importlib.util.spec_from_file_location("arxiv_client", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def papers(ac):
    return ac.parse_feed(SAMPLE_FEED)


def test_parse_feed_fields(papers):
    assert len(papers) == 2
    p = papers[0]
    assert p["arxiv_id"] == "2406.01234"          # 版本号被剥离
    assert p["version_id"] == "2406.01234v2"        # 下载用保留版本
    assert p["primary_category"] == "q-fin.PM"
    assert p["categories"] == "q-fin.PM, q-fin.TR, cs.LG"
    assert p["published"] == "20240603"
    assert p["authors"] == "Jane Q. Researcher, Wei Zhang"
    assert "\n" not in p["title"] and "Momentum" in p["title"]  # 多行标题被压平
    assert p["pdf_url"] == "http://arxiv.org/pdf/2406.01234v2"


def test_parse_feed_single_author(papers):
    p = papers[1]
    assert p["arxiv_id"] == "2405.09876"
    assert p["authors"] == "Carlos Mendez"
    assert p["primary_category"] == "q-fin.ST"


def _catalog_with(papers):
    """构造 UnifiedCatalog 并注入 arxiv df (绕过磁盘, 测查询逻辑)。"""
    from agent.skills.literature.literature import UnifiedCatalog
    rows = [{**p, "fetched_at": "2026-06-19T00:00:00Z", "query": "test"} for p in papers]
    cat = UnifiedCatalog()
    cat._arxiv_df = pd.DataFrame(rows)
    return cat


def test_query_arxiv_mapping(papers):
    cat = _catalog_with(papers)
    rows = cat.list_all(source="arxiv")
    assert len(rows) == 2
    r = rows[0]  # published desc -> 2406 在前
    assert r["doc_id"] == "2406.01234"
    assert r["source"] == "arxiv"
    assert r["category"] == "q-fin.PM"
    assert r["tags"] == ["q-fin.PM", "q-fin.TR", "cs.LG"]
    assert r["file_path"] == "arxiv/2406.01234.pdf"
    assert r["abstract"] and "reinforcement" in r["abstract"].lower()


def test_query_arxiv_keyword_filter(papers):
    cat = _catalog_with(papers)
    hits = cat.list_all(source="arxiv", keyword="order book")  # 命中摘要
    assert [h["doc_id"] for h in hits] == ["2405.09876"]


def test_query_arxiv_category_filter(papers):
    cat = _catalog_with(papers)
    hits = cat.list_all(source="arxiv", category="cs.LG")
    assert [h["doc_id"] for h in hits] == ["2406.01234"]


def test_query_arxiv_date_filter(papers):
    cat = _catalog_with(papers)
    hits = cat.list_all(source="arxiv", date_start="2024-06-01")
    assert [h["doc_id"] for h in hits] == ["2406.01234"]


def test_get_by_id_and_meta(papers):
    cat = _catalog_with(papers)
    g = cat.get_by_id("2405.09876")
    assert g and g["source"] == "arxiv"
    assert cat.get_by_id("9999.99999") is None
    assert "arxiv" in cat.get_meta()["sources"]


def test_write_catalog_roundtrip_and_dedup(ac, papers, tmp_path, monkeypatch):
    pytest.importorskip("pyarrow")  # 沙箱缺 pyarrow 时跳过, 本机 .venv 会真跑
    monkeypatch.setattr(ac, "_CATALOG_DIR", tmp_path / "arxiv")
    added1 = ac.write_catalog(papers, "momentum [q-fin]")
    added2 = ac.write_catalog(papers, "momentum [q-fin]")  # 重复写
    assert added1 == 2
    assert added2 == 0  # 幂等去重

    from agent.skills.literature.literature import UnifiedCatalog
    cat = UnifiedCatalog(catalog_dir=tmp_path)
    rows = cat.list_all(source="arxiv")
    assert len(rows) == 2


def test_add_to_triage(papers, tmp_path):
    from agent.skills.literature.literature import PoolManager
    pm = PoolManager(pools_dir=tmp_path / "pools")
    for p in papers:
        pm.add_to_triage(doc_id=p["arxiv_id"], source="arxiv", title=p["title"],
                         screen_reason="arxiv search: test")
    assert pm.get_stats()["triage_count"] == 2
    # 幂等: 再加不重复
    pm.add_to_triage(doc_id=papers[0]["arxiv_id"], source="arxiv", title="x")
    assert pm.get_stats()["triage_count"] == 2
    q = pm.get_triage_queue()
    assert all(e["source"] == "arxiv" for e in q)
