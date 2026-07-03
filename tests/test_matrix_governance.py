from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

from quant_core.data.adapter import (
    MatrixAdapter,
    MatrixAdmissionError,
    TempMatrixMissing,
    TempMatrixStale,
    validate_matrix_admission,
)
from quant_core.data.adapter.validate_raw_header import parse_header, validate_header


def test_raw_matrix_schema_accepts_legacy_and_field_roles(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.md"
    legacy.write_text(
        """---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
---
# legacy
""",
        encoding="utf-8",
    )
    schema = parse_header(legacy)
    assert schema is not None
    assert schema.ann_date_col == "info_date"
    assert schema.biz_date_col == "quarter"
    assert schema.symbol_col == "secu_code"
    assert schema.object1_col is None

    extended = tmp_path / "extended.md"
    extended.write_text(
        """---
matrix_schema:
  form: OOTV
  field_roles:
    ann_date: change_date
    biz_date: change_date
    symbol: component_code
    object1: index_code
    object2: component_code
    indicator: field_name
    value: weight
    start_date: in_date
    end_date: out_date
  missing_semantics: explicit_absent
  state_semantics: interval_state
  vendor_computed: true
---
# extended
""",
        encoding="utf-8",
    )
    schema = parse_header(extended)
    assert schema is not None
    assert schema.ann_date_col == "change_date"
    assert schema.object1_col == "index_code"
    assert schema.object2_col == "component_code"
    assert schema.value_col == "weight"
    assert schema.missing_semantics == "explicit_absent"
    assert schema.state_semantics == "interval_state"
    assert schema.vendor_computed is True

    pending = tmp_path / "pending.md"
    pending.write_text(
        """---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
---
# pending
""",
        encoding="utf-8",
    )
    schema = validate_header(pending)
    assert schema.form == "PENDING"
    assert schema.symbol_col == ""


def test_base_matrix_admission_routes_temp_names_only(tmp_path: Path) -> None:
    # matrix 无类型区分 (2026-07-03): admission 只强制 temp 命名↔temp 根一致,
    # 不再按 matrix_class 白名单 / consumer-feature / derivation 校验 (matrix_class 已降级惰性描述符)。
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"

    # temp 名写入 base 根 → 拒绝
    with pytest.raises(MatrixAdmissionError):
        validate_matrix_admission(
            "temp_factor_x_feature_1d",
            matrix_root=matrix_root,
            md_meta={"matrix_class": "temp_matrix"},
        )

    # base 名写入 temp 根 → 拒绝
    with pytest.raises(MatrixAdmissionError):
        validate_matrix_admission(
            "ricequant_cn_eq_stock_quote_1d_close_adj",
            matrix_root=temp_root,
            md_meta={},
        )

    # base 名写入 base 根 → 放行 (返回 None, 无需 derivation), 不抛
    assert (
        validate_matrix_admission(
            "ricequant_cn_eq_stock_quote_1d_close_adj",
            matrix_root=matrix_root,
            md_meta={},
        )
        is None
    )
    # 曾被拒的 consumer-feature 名现放行 (matrix 无类型区分, 不再校验)
    assert (
        validate_matrix_admission(
            "manual_cn_eq_stock_ms_1d_body_pct",
            matrix_root=matrix_root,
            md_meta={},
        )
        is None
    )


def test_matrix_adapter_routes_temp_matrix_and_reports_rebuild_hint(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    matrix_root.mkdir()
    temp_root.mkdir()

    pd.DataFrame({"000001.SZ": [1.0]}, index=pd.to_datetime(["2024-01-01"])).to_parquet(
        matrix_root / "ricequant_cn_eq_stock_quote_1d_close.parquet"
    )
    pd.DataFrame({"000001.SZ": [2.0]}, index=pd.to_datetime(["2024-01-01"])).to_parquet(
        temp_root / "temp_alpha_signal_1d.parquet"
    )
    (temp_root / "temp_alpha_signal_1d.md").write_text(
        """---
temp_matrix:
  owner_code: alpha
  rebuild_hint: python -m factor.alpha.build_temp
  upstream_matrices:
    - ricequant_cn_eq_stock_quote_1d_close
---
# temp_alpha_signal_1d
""",
        encoding="utf-8",
    )

    adapter = MatrixAdapter(matrix_root=matrix_root, code_style="wind", auto_update=False)
    base = adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close", warn_stale=False)
    temp = adapter.get_matrix("temp_alpha_signal_1d", warn_stale=False)
    assert float(base.iloc[0, 0]) == 1.0
    assert float(temp.iloc[0, 0]) == 2.0

    with pytest.raises(TempMatrixMissing) as missing:
        adapter.get_matrix("temp_alpha_missing_1d", warn_stale=False)
    assert "alpha" in missing.value.rebuild_hint

    (temp_root / "temp_alpha_signal_1d.md").write_text(
        """---
temp_matrix:
  owner_code: alpha
  rebuild_hint: python -m factor.alpha.build_temp
  stale: true
---
# temp_alpha_signal_1d
""",
        encoding="utf-8",
    )
    with pytest.raises(TempMatrixStale):
        adapter.get_matrix("temp_alpha_signal_1d", warn_stale=False)


def test_data_pipeline_update_plan_has_temp_matrix_layer(tmp_path: Path) -> None:
    project = tmp_path
    matrix_root = project / ".data" / "matrix"
    temp_root = project / ".data" / "temp_matrix"
    raw_root = project / ".data" / "raw" / "ricequant" / "cn_cs_quote_1d"
    matrix_root.mkdir(parents=True)
    temp_root.mkdir(parents=True)
    raw_root.mkdir(parents=True)

    matrix_name = "ricequant_cn_eq_stock_quote_1d_close"
    matrix_idx = pd.to_datetime(["2024-01-01"])
    raw_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-02"]),
            "secu_code": ["000001.XSHE"],
            "close": [10.0],
        }
    )
    pd.DataFrame({"000001.SZ": [9.0]}, index=matrix_idx).to_parquet(
        matrix_root / f"{matrix_name}.parquet"
    )
    raw_df.to_parquet(raw_root / "2024.parquet")
    (matrix_root / f"{matrix_name}.md").write_text(
        f"""# {matrix_name}

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d
- 数据变形描述: OTV direct

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_quote_1d
- raw 字段: date, secu_code, close
- 提取片段: pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股
- 时间范围: 2024-01-01 - 2024-01-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
""",
        encoding="utf-8",
    )
    temp_name = "temp_alpha_signal_1d"
    pd.DataFrame({"000001.SZ": [1.0]}, index=matrix_idx).to_parquet(
        temp_root / f"{temp_name}.parquet"
    )
    (temp_root / f"{temp_name}.md").write_text(
        f"""---
temp_matrix:
  owner_code: alpha
  rebuild_hint: python -m factor.alpha.build_temp
  upstream_matrices:
    - {matrix_name}
---
# {temp_name}
""",
        encoding="utf-8",
    )

    script = Path("agent/skills/data/data-pipeline-update/scripts/plan_matrix_updates.py").resolve()
    spec = importlib.util.spec_from_file_location("plan_matrix_updates_for_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    plan = module.build_plan(project, include_watermark=True)
    assert any(layer["name"] == "owner_pipeline_matrix_update" for layer in plan["layers"])
    assert [node["code"] for node in plan["temp_matrix_nodes"]] == [temp_name]
    assert plan["edges"] == [
        {
            "from": f"matrix:{matrix_name}",
            "to": f"temp_matrix:{temp_name}",
            "dep_type": "matrix_to_temp_matrix",
        }
    ]


def test_data_pipeline_update_skips_deprecated_matrix_alias(tmp_path: Path) -> None:
    project = tmp_path
    matrix_root = project / ".data" / "matrix"
    raw_root = project / ".data" / "raw" / "ricequant" / "cn_cs_quote_1d"
    matrix_root.mkdir(parents=True)
    raw_root.mkdir(parents=True)

    matrix_name = "ricequant_cn_eq_stock_quote_1d_close"
    pd.DataFrame({"000001.SZ": [9.0]}, index=pd.to_datetime(["2024-01-01"])).to_parquet(
        matrix_root / f"{matrix_name}.parquet"
    )
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-02"]),
            "secu_code": ["000001.XSHE"],
            "close": [10.0],
        }
    ).to_parquet(raw_root / "2024.parquet")
    (matrix_root / f"{matrix_name}.md").write_text(
        f"""---
matrix_alias:
  status: deprecated
  replacement: temp_alpha_signal_1d
  target_layer: temp_matrix
---
# {matrix_name}

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d
- 数据变形描述: deprecated alias

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_quote_1d
- raw 字段: date, secu_code, close
- 提取片段: pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股
- 时间范围: 2024-01-01 - 2024-01-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: deprecated

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
""",
        encoding="utf-8",
    )

    script = Path("agent/skills/data/data-pipeline-update/scripts/plan_matrix_updates.py").resolve()
    spec = importlib.util.spec_from_file_location("plan_matrix_updates_for_test_deprecated", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    plan = module.build_plan(project, include_watermark=True)
    assert plan["scan_summary"]["deprecated"] == 1
    assert plan["matrix_nodes"] == []


def test_lineage_scan_uses_business_watermark_not_raw_mtime(tmp_path: Path) -> None:
    project = tmp_path
    matrix_root = project / ".data" / "matrix"
    raw_root = project / ".data" / "raw" / "ricequant" / "cn_cs_dummy"
    matrix_root.mkdir(parents=True)
    raw_root.mkdir(parents=True)

    quote_name = "ricequant_cn_eq_stock_quote_1d_close"
    matrix_name = "ricequant_cn_eq_stock_dummy_1d_value"
    idx = pd.to_datetime(["2024-01-02"])
    pd.DataFrame({"000001.SZ": [1.0]}, index=idx).to_parquet(
        matrix_root / f"{quote_name}.parquet"
    )
    pd.DataFrame({"000001.SZ": [1.0]}, index=idx).to_parquet(
        matrix_root / f"{matrix_name}.parquet"
    )
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-03"]),
            "secu_code": ["000001.XSHE"],
            "value": [2.0],
        }
    ).to_parquet(raw_root / "2024.parquet")
    (matrix_root / f"{matrix_name}.md").write_text(
        f"""# {matrix_name}

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_dummy
- 数据变形描述: OTV direct

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_dummy
- raw 字段: date, secu_code, value
- 提取片段: pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股
- 时间范围: 2024-01-02 - 2024-01-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
""",
        encoding="utf-8",
    )
    (matrix_root / f"{quote_name}.md").write_text(
        f"""# {quote_name}

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d
- 数据变形描述: quote close

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_quote_1d
- raw 字段: date, secu_code, close
- 提取片段: pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股
- 时间范围: 2024-01-02 - 2024-01-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
""",
        encoding="utf-8",
    )

    script = Path("agent/skills/data/data-pipeline-update/scripts/lineage_scan.py").resolve()
    spec = importlib.util.spec_from_file_location("lineage_scan_for_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    payload = module.scan(project, include_watermark=True)
    stale_names = {row["name"] for row in payload["stale"]}
    assert matrix_name not in stale_names
    assert payload["category_counts"].get("stale", 0) == 0


def test_owner_pipeline_matrix_without_standard_consumer_is_skipped(tmp_path: Path) -> None:
    project = tmp_path
    script = Path("agent/skills/data/data-pipeline-update/scripts/plan_matrix_updates.py").resolve()
    spec = importlib.util.spec_from_file_location("plan_matrix_updates_owner_for_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    scan = {
        "owner_pipeline": [
            {
                "name": "wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score",
                "matrix_watermark": "2026-03-31",
                "maintenance_scope": "consumer_pipeline",
                "owner_code": "",
                "rebuild_hint": "",
                "issues": [],
            }
        ]
    }
    nodes = module._owner_pipeline_nodes(project, scan)
    assert nodes[0]["status"] == "skipped_no_standard_consumer"
    assert nodes[0]["action"] == "no_daily_maintenance"
    assert nodes[0]["blockers"] == ["standard_consumer_missing"]


def test_state_index_dependency_type_distinguishes_temp_matrix() -> None:
    from quant_core.state_index.scanner import _standard_dependency_type

    assert _standard_dependency_type("temp_alpha_signal_1d") == "temp_matrix"
    assert _standard_dependency_type("ricequant_cn_eq_stock_quote_1d_close") == "matrix"
    assert _standard_dependency_type("UPSTREAM_FACTOR") == "factor"
