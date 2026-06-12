"""轻量增量水位解析 (_matrix_visibility_end / _dependency_end_light) 单测.

覆盖 2026-06-12 修复:
- dependency_end 用 ann_date 可见边界 (财务 PIT 不被 biz 报告期截断)
- 依赖缺失返回原因而非 fallback today()
- 依赖边界离散时按稀疏标志剔除低频快照依赖
- matrix 边界进程级缓存
"""
import pandas as pd
import pytest

from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline


def _write_matrix(path, *, ann_dates, biz_dates=None, symbol="000001.XSHE"):
    biz_dates = biz_dates or ann_dates
    index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(ann_dates), pd.to_datetime(biz_dates)],
        names=["ann_date", "biz_date"],
    )
    pd.DataFrame({symbol: 1.0}, index=index).to_parquet(path)


@pytest.fixture
def pipeline(tmp_path):
    p = FactorStandardPipeline(cache_root=tmp_path / "cache")

    class _StubAdapter:
        matrix_root = tmp_path / "matrix"
        temp_matrix_root = tmp_path / "temp_matrix"

    _StubAdapter.matrix_root.mkdir()
    _StubAdapter.temp_matrix_root.mkdir()
    p._light_adapter = _StubAdapter()
    return p


def test_visibility_end_uses_ann_not_biz(pipeline):
    root = pipeline._light_adapter.matrix_root
    # 财务 PIT: ann 推进到 6-11, biz 停在季度末 3-31
    _write_matrix(
        root / "fin_pit.parquet",
        ann_dates=["2026-04-25", "2026-06-11"],
        biz_dates=["2026-03-31", "2026-03-31"],
    )
    end = pipeline._matrix_visibility_end("fin_pit")
    assert end == pd.Timestamp("2026-06-11")


def test_visibility_end_cached(pipeline):
    root = pipeline._light_adapter.matrix_root
    path = root / "daily.parquet"
    _write_matrix(path, ann_dates=["2026-06-10", "2026-06-11"])
    assert pipeline._matrix_visibility_end("daily") == pd.Timestamp("2026-06-11")
    path.unlink()  # 缓存命中, 不再读文件
    assert pipeline._matrix_visibility_end("daily") == pd.Timestamp("2026-06-11")


def test_dependency_end_light_min_over_deps(pipeline):
    root = pipeline._light_adapter.matrix_root
    _write_matrix(root / "m_fresh.parquet", ann_dates=["2026-06-11"])
    _write_matrix(root / "m_lag.parquet", ann_dates=["2026-06-09"])
    entry = {
        "factor_code": "T1",
        "matrix_inputs": [
            {"field": "m_fresh", "window": 1, "dep_type": "matrix"},
            {"field": "m_lag", "window": 1, "dep_type": "matrix"},
        ],
        "upstream_factor_codes": [],
    }
    end, reason = pipeline._dependency_end_light(entry)
    assert end == "2026-06-09"
    assert reason == ""


def test_dependency_end_light_missing_dep_blocks(pipeline):
    entry = {
        "factor_code": "T2",
        "matrix_inputs": [{"field": "no_such_matrix", "window": 1, "dep_type": "matrix"}],
        "upstream_factor_codes": [],
    }
    end, reason = pipeline._dependency_end_light(entry)
    assert end == ""
    assert "no_such_matrix" in reason


def test_dependency_end_light_excludes_sparse_when_divergent(pipeline, monkeypatch):
    root = pipeline._light_adapter.matrix_root
    _write_matrix(root / "m_daily.parquet", ann_dates=["2026-06-11"])
    # 行业静态快照: 远落后 (> 容忍), 应被稀疏标志剔除
    _write_matrix(root / "m_industry.parquet", ann_dates=["2026-05-20"])
    entry = {
        "factor_code": "T3",
        "matrix_inputs": [
            {"field": "m_daily", "window": 1, "dep_type": "matrix"},
            {"field": "m_industry", "window": 1, "dep_type": "matrix"},
        ],
        "upstream_factor_codes": [],
    }
    monkeypatch.setattr(
        pipeline, "_sparse_dependency_fields", lambda _entry: {"m_industry"}
    )
    end, reason = pipeline._dependency_end_light(entry)
    assert end == "2026-06-11"
    assert reason == ""


def test_dependency_end_light_keeps_stale_regular_dep(pipeline, monkeypatch):
    root = pipeline._light_adapter.matrix_root
    _write_matrix(root / "m_daily2.parquet", ann_dates=["2026-06-11"])
    # 常规依赖 (无稀疏标志) 落后 → 真实约束, 必须卡水位
    _write_matrix(root / "m_stale_regular.parquet", ann_dates=["2026-05-20"])
    entry = {
        "factor_code": "T4",
        "matrix_inputs": [
            {"field": "m_daily2", "window": 1, "dep_type": "matrix"},
            {"field": "m_stale_regular", "window": 1, "dep_type": "matrix"},
        ],
        "upstream_factor_codes": [],
    }
    monkeypatch.setattr(pipeline, "_sparse_dependency_fields", lambda _entry: set())
    end, _ = pipeline._dependency_end_light(entry)
    assert end == "2026-05-20"
