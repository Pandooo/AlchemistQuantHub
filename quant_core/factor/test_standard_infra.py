from __future__ import annotations

import json
import textwrap

import pandas as pd
import yaml

from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
from quant_core.factor.standard_register import normalize_standard_dependency_spec


def test_normalize_standard_dependency_spec_splits_matrix_and_factor_deps(tmp_path):
    factor_py = tmp_path / "factor.py"
    factor_py.write_text(
        textwrap.dedent(
            """
            from quant_core.factor import BaseFactor, Dependency

            class Factor(BaseFactor):
                factor_code = "HF_TECH_EOM"
                factor_name = "hf tech eom"
                category = "liquidity"
                dependencies = (
                    Dependency("HF_AGGR_EOM_DAILY", window=1),
                    Dependency("manual_cn_eq_stock_quote_1m_*_high", window=2, intraday_1min=True),
                )

                def calc(self, data):
                    return data["manual_cn_eq_stock_quote_1m_*_high"].iloc[-1]
            """
        ),
        encoding="utf-8",
    )
    manifest = {
        "matrix_inputs": [
            "HF_TECH_EOM",
            "HF_AGGR_EOM_DAILY",
            {"field": "manual_cn_eq_stock_quote_1m_*_high", "window": 99},
        ],
        "upstream_factor_codes": [],
    }

    spec = normalize_standard_dependency_spec(
        factor_py,
        manifest=manifest,
        factor_code="HF_TECH_EOM",
        known_factor_codes={"HF_TECH_EOM", "HF_AGGR_EOM_DAILY"},
    )

    assert [d["field"] for d in spec["matrix_inputs"]] == [
        "manual_cn_eq_stock_quote_1m_*_high"
    ]
    assert spec["matrix_inputs"][0]["window"] == 2
    assert spec["matrix_inputs"][0]["intraday_1min"] is True
    assert spec["upstream_factor_codes"] == ["HF_AGGR_EOM_DAILY"]


def test_factor_standard_cache_dir_prefers_style(tmp_path):
    pipeline = FactorStandardPipeline(
        registry_path=tmp_path / "registry.yaml",
        cache_root=tmp_path / "cache",
    )
    entry = {
        "factor_code": "ANALYST_FORECAST_BIAS",
        "style": "sentiment",
        "category": "other",
    }

    assert pipeline._cache_dir_for(entry) == tmp_path / "cache" / "sentiment" / "analyst_forecast_bias"


def test_write_frame_merge_keeps_latest_duplicate_index(tmp_path):
    path = tmp_path / "score.parquet"
    old = pd.DataFrame({"000001.SZ": [1.0, 2.0]}, index=pd.to_datetime(["2024-01-01", "2024-01-02"]))
    new = pd.DataFrame({"000001.SZ": [20.0, 3.0]}, index=pd.to_datetime(["2024-01-02", "2024-01-03"]))

    FactorStandardPipeline._write_frame(path, old, merge=False)
    FactorStandardPipeline._write_frame(path, new, merge=True)

    merged = pd.read_parquet(path)
    assert list(merged.index.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-02", "2024-01-03"]
    assert merged.loc[pd.Timestamp("2024-01-02"), "000001.SZ"] == 20.0


def test_dependency_layers_and_matrix_affected_index(tmp_path):
    registry_path = tmp_path / "registry.yaml"
    registry_path.write_text(
        yaml.safe_dump(
            {
                "factors": [
                    {
                        "factor_code": "A",
                        "name": "a",
                        "style": "value",
                        "matrix_inputs": [{"field": "matrix_x"}],
                        "upstream_factor_codes": [],
                    },
                    {
                        "factor_code": "B",
                        "name": "b",
                        "style": "value",
                        "matrix_inputs": [],
                        "upstream_factor_codes": ["A"],
                    },
                    {
                        "factor_code": "C",
                        "name": "c",
                        "style": "value",
                        "matrix_inputs": [{"field": "manual_*_close"}],
                        "upstream_factor_codes": [],
                    },
                    {
                        "factor_code": "D",
                        "name": "d",
                        "style": "value",
                        "matrix_inputs": [],
                        "upstream_factor_codes": ["B"],
                    },
                ]
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    pipeline = FactorStandardPipeline(registry_path=registry_path, cache_root=tmp_path / "cache")

    assert pipeline.dependency_layers() == [["A", "C"], ["B"], ["D"]]
    assert pipeline.affected_by_matrix(["matrix_x"])["affected_factors"] == ["A", "B", "D"]
    assert pipeline.affected_by_matrix(["manual_2024_close"])["direct_factors"] == ["C"]


def test_update_all_skips_downstream_when_upstream_failed(tmp_path):
    registry_path = tmp_path / "registry.yaml"
    registry_path.write_text(
        yaml.safe_dump(
            {
                "factors": [
                    {"factor_code": "A", "name": "a", "style": "value", "upstream_factor_codes": []},
                    {"factor_code": "B", "name": "b", "style": "value", "upstream_factor_codes": ["A"]},
                ]
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    pipeline = FactorStandardPipeline(registry_path=registry_path, cache_root=tmp_path / "cache")

    def fake_update(code):
        if code == "A":
            return {"status": "failed", "error": "boom"}
        return {"status": "done"}

    pipeline.update_factor = fake_update  # type: ignore[method-assign]

    result = pipeline.update_all()

    assert result["A"]["status"] == "failed"
    assert result["B"]["status"] == "skipped"
    assert "A" in result["B"]["reason"]


def test_state_summary_groups_next_actions(tmp_path):
    registry_path = tmp_path / "registry.yaml"
    registry_path.write_text(
        yaml.safe_dump(
            {
                "factors": [
                    {
                        "factor_code": "A",
                        "name": "a",
                        "style": "value",
                        "standard_path": "factor/standard/value/a/v1",
                        "upstream_factor_codes": [],
                    }
                ]
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    pipeline = FactorStandardPipeline(registry_path=registry_path, cache_root=tmp_path / "cache")

    summary = pipeline.state_summary()

    assert summary["total"] == 1
    assert summary["by_next_action"] == {"init": ["A"]}


def test_first_executable_date_respects_dependency_warmup():
    from quant_core.factor.execute import _filter_rebal_dates

    available = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2004-09-01", "2005-06-30")]
    late_dep_dates = {d for d in available if d >= "2004-12-31"}
    early_dep_dates = set(available)

    start = FactorStandardPipeline._first_executable_date(
        available_dates=available,
        common_start="2005-01-04",
        common_end="2005-06-30",
        dependency_windows=[
            ("early", 100, early_dep_dates),
            ("late", 100, late_dep_dates),
        ],
        frequency="M",
    )

    first_pos = available.index(start)
    first_required = available[first_pos - 99: first_pos + 1]
    assert first_required[0] >= "2004-12-31"

    previous_month_ends = _filter_rebal_dates(
        [d for d in available if "2005-01-04" <= d and pd.Period(d, "M") < pd.Period(start, "M")],
        "M",
    )
    for prev in previous_month_ends:
        pos = available.index(prev)
        required = available[max(0, pos - 99): pos + 1]
        assert any(d < "2004-12-31" for d in required)


def test_repair_cache_registry_from_existing_score(tmp_path):
    registry_path = tmp_path / "registry.yaml"
    registry_path.write_text(
        yaml.safe_dump(
            {
                "factors": [
                    {
                        "factor_code": "A",
                        "name": "a",
                        "style": "value",
                        "standard_path": "factor/standard/value/a/v1",
                        "upstream_factor_codes": [],
                    }
                ]
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    cache_root = tmp_path / "cache"
    cache_dir = cache_root / "value" / "a"
    cache_dir.mkdir(parents=True)
    score = pd.DataFrame({"000001.SZ": [1.0]}, index=pd.to_datetime(["2024-01-02"]))
    score.to_parquet(cache_dir / "score.parquet")
    pipeline = FactorStandardPipeline(registry_path=registry_path, cache_root=cache_root)

    result = pipeline.repair_cache_registry("A")

    assert result["status"] == "done"
    registry = json.loads((cache_dir / "_registry.json").read_text(encoding="utf-8"))
    assert registry["last_run_mode"] == "repair"
    assert registry["last_date"] == "2024-01-02 00:00:00"
