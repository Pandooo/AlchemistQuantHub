"""analysis_build 单元测试 — 不触达真实 matrix, 只测纯逻辑 (universe 支持集 / meta / 幂等)."""

from __future__ import annotations

import json

from quant_core.factor.analysis_build import (
    SIZE_FIELD,
    UNIVERSE_SPECS,
    cell_meta,
    resolve_build_window,
    should_skip_cell,
    supported_universes,
)
from quant_core.factor.analysis_store import AnalysisCell


def test_supported_universes_cover_local_member_matrices():
    pools = supported_universes()
    assert set(pools) == {"all_market", "csi800", "hs300", "csi500", "csi1000"}


def test_universe_specs_structurally_complete():
    for pool, spec in UNIVERSE_SPECS.items():
        assert spec["benchmark_field"], pool
        assert spec["benchmark_col"], pool
        if pool == "all_market":
            assert spec["member_matrices"] == ()
        else:
            assert len(spec["member_matrices"]) >= 1, pool


def test_cell_meta_neutralized_records_data_sources():
    cell = AnalysisCell(universe="hs300", type="neutralized", forward=10, groups=20)
    meta = cell_meta(
        cell,
        factor_code="DEMO",
        start="2026-01-01",
        end="2026-06-11",
        score_mtime=1234.5678,
        score_last_date="2026-06-10",
        universe_source="m1",
    )
    assert meta["size_field"] == SIZE_FIELD
    assert meta["industry_scheme"] == "sw"
    assert meta["cell"] == cell.name
    assert meta["score_mtime"] == 1234.568


def test_cell_meta_raw_has_no_neutralize_sources():
    cell = AnalysisCell(universe="all_market", type="raw", forward=5, groups=10)
    meta = cell_meta(
        cell,
        factor_code="DEMO",
        start="2026-01-01",
        end="2026-06-11",
        score_mtime=1.0,
        score_last_date="",
        universe_source="all_market",
    )
    assert meta["size_field"] is None
    assert meta["industry_scheme"] is None


def _write_cell(tmp_path, cell, *, start, end, score_mtime):
    cell_dir = tmp_path / cell.name
    cell_dir.mkdir(parents=True)
    (cell_dir / "group_nav.parquet").write_bytes(b"")
    meta = cell_meta(
        cell,
        factor_code="DEMO",
        start=start,
        end=end,
        score_mtime=score_mtime,
        score_last_date=end,
        universe_source="x",
    )
    (cell_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return cell_dir


def test_should_skip_cell_idempotency(tmp_path):
    cell = AnalysisCell(universe="hs300", type="raw", forward=10, groups=20)
    missing_dir = tmp_path / cell.name
    assert not should_skip_cell(missing_dir, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)

    cell_dir = _write_cell(tmp_path, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)
    assert should_skip_cell(cell_dir, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)
    # 请求窗口超出缓存窗口 / score 水位漂移 → 必须重算
    assert not should_skip_cell(cell_dir, cell, start="2020-01-01", end="2026-06-11", score_mtime=10.0)
    assert not should_skip_cell(cell_dir, cell, start="2026-01-01", end="2026-12-31", score_mtime=10.0)
    assert not should_skip_cell(cell_dir, cell, start="2026-01-01", end="2026-06-11", score_mtime=99.0)
    # 覆盖语义: 缓存窗口宽于请求窗口 → 命中 (按需扩窗后的 cell 不被窄请求/跑批缩回)
    assert should_skip_cell(cell_dir, cell, start="2026-03-01", end="2026-06-01", score_mtime=10.0)


def test_resolve_build_window_only_expands(tmp_path):
    cell = AnalysisCell(universe="hs300", type="raw", forward=10, groups=20)
    # 无 meta → 直接用请求窗口
    assert resolve_build_window(tmp_path / cell.name, "2026-01-01", "2026-06-11") == ("2026-01-01", "2026-06-11")

    cell_dir = _write_cell(tmp_path, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)
    # 请求更早起点 → 起点扩展, 终点保留既有
    assert resolve_build_window(cell_dir, "2021-01-01", "2026-03-01") == ("2021-01-01", "2026-06-11")
    # 请求更晚终点 → 终点扩展
    assert resolve_build_window(cell_dir, "2026-02-01", "2026-12-31") == ("2026-01-01", "2026-12-31")
    # 请求窗口在既有范围内 → 不缩
    assert resolve_build_window(cell_dir, "2026-02-01", "2026-03-01") == ("2026-01-01", "2026-06-11")


def test_should_skip_cell_invalidates_on_neutralize_source_change(tmp_path):
    cell = AnalysisCell(universe="hs300", type="neutralized", forward=10, groups=20)
    cell_dir = _write_cell(tmp_path, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)
    meta = json.loads((cell_dir / "meta.json").read_text(encoding="utf-8"))
    meta["size_field"] = "gild_cn_eq_stock_valuation_1d_negotiablemv"  # 退役数据源
    (cell_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert not should_skip_cell(cell_dir, cell, start="2026-01-01", end="2026-06-11", score_mtime=10.0)
