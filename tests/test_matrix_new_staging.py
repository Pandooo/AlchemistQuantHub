from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def _load_stage_module():
    script = Path("tests/matrix_new_staging_tool.py").resolve()
    spec = importlib.util.spec_from_file_location("matrix_new_staging_tool_for_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_matrix(project: Path, name: str, body: str) -> None:
    matrix_root = project / ".data" / "matrix"
    matrix_root.mkdir(parents=True, exist_ok=True)
    (matrix_root / f"{name}.parquet").write_bytes(b"placeholder")
    (matrix_root / f"{name}.md").write_text(body, encoding="utf-8")


def test_matrix_new_staging_routes_temp_and_keeps_base_without_copying_parquet(tmp_path: Path) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        """contracts:
  - id: temp_contract
    status: blocked_temp_migration_required
    action: temp_matrix_migration_required
    matrix_class: temp_matrix
    matrix_regex:
      - '^research_feature_.+$'
  - id: adjusted_price
    status: derived_auto_ready
    action: matrix_derived_with_parent
    matrix_regex:
      - '^base_close_adj$'
    build:
      derivation: 'base_close * adj_factor'
""",
        encoding="utf-8",
    )
    _write_matrix(
        tmp_path,
        "research_feature_alpha",
        """# research_feature_alpha

## 1. 来源信息
- matrix 来源: research
- 数据变形描述: rolling window research feature

## 2. raw 使用描述
- 来源 raw: .data/raw/vendor/foo
- raw 字段: date, symbol, value
""",
    )
    _write_matrix(
        tmp_path,
        "base_close_adj",
        """# base_close_adj

## 1. 来源信息
- matrix 来源: vendor
- 数据变形描述: adjusted close

## 2. raw 使用描述
- 来源 raw: .data/raw/vendor/foo
- raw 字段: date, symbol, close
""",
    )

    module = _load_stage_module()
    result = module.build_classification(tmp_path, registry_path=registry)
    rows = {row["name"]: row for row in result["rows"]}

    assert rows["research_feature_alpha"]["target_layer"] == "temp_matrix"
    assert rows["research_feature_alpha"]["matrix_class"] == "temp_matrix"
    assert rows["base_close_adj"]["target_layer"] == "matrix_new"
    assert rows["base_close_adj"]["matrix_class"] == "source_normalized"

    module.write_staging(result, tmp_path)
    assert (tmp_path / ".data" / "matrix_new" / "README.md").exists()
    assert (tmp_path / ".data" / "matrix_new" / "CLASSIFICATION.md").exists()
    assert not list((tmp_path / ".data" / "matrix_new").glob("*.parquet"))


def test_matrix_new_staging_flags_source_normalized_derivation_gap(tmp_path: Path) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        """contracts:
  - id: dividend_y_sum
    status: blocked_custom_builder
    action: matrix_rebuild_blocked
    matrix_regex:
      - '^ricequant_cn_eq_stock_dividend_y_sum$'
""",
        encoding="utf-8",
    )
    _write_matrix(
        tmp_path,
        "ricequant_cn_eq_stock_dividend_y_sum",
        """# ricequant_cn_eq_stock_dividend_y_sum

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_dividend
- 数据变形描述: groupby yearly sum

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_dividend
- raw 字段: secu_code, ex_dividend_date, dividend_cash_before_tax
""",
    )

    module = _load_stage_module()
    result = module.build_classification(tmp_path, registry_path=registry)
    row = result["rows"][0]

    assert row["matrix_class"] == "source_normalized"
    assert "source_normalized_derivation_missing" in row["issues"]


def test_matrix_new_staging_uses_contract_matrix_class_for_event_state(tmp_path: Path) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        """contracts:
  - id: dividend_event_stream
    status: contract_candidate
    action: matrix_rebuild_candidate
    matrix_class: raw_state
    matrix_regex:
      - '^ricequant_cn_eq_stock_dividend_event$'
""",
        encoding="utf-8",
    )
    _write_matrix(
        tmp_path,
        "ricequant_cn_eq_stock_dividend_event",
        """# ricequant_cn_eq_stock_dividend_event

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_dividend
- 数据变形描述: 事件流长表

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_dividend
- raw 字段: secu_code, ex_dividend_date, dividend_cash_before_tax
""",
    )

    module = _load_stage_module()
    result = module.build_classification(tmp_path, registry_path=registry)
    row = result["rows"][0]

    assert row["matrix_class"] == "raw_state"
    assert row["target_layer"] == "matrix_new"
    assert row["issues"] == []
