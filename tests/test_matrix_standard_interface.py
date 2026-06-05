from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from quant_core.data.matrix import (
    MatrixAdapter,
    MatrixAuditor,
    MatrixBuilder,
    MatrixDeleteError,
    MatrixDeleter,
    MatrixEnsureError,
    TempMatrixCatalog,
    ensure_matrix,
)
from quant_core.matrix import MatrixAdapter as ShortMatrixAdapter


def test_matrix_standard_namespace_exports_tools() -> None:
    assert ShortMatrixAdapter is MatrixAdapter
    assert MatrixBuilder.__name__ == "MatrixBuilder"
    assert MatrixAuditor.__name__ == "MatrixAuditor"
    assert ensure_matrix.__name__ == "ensure_matrix"


def test_matrix_ensure_builds_known_registry_contract_and_rejects_unknown_name(tmp_path: Path) -> None:
    project = tmp_path
    matrix_root = project / ".data" / "matrix"
    temp_root = project / ".data" / "temp_matrix"
    raw_dir = project / ".data" / "raw" / "unit" / "quote_1d"
    raw_dir.mkdir(parents=True)
    (project / "agent" / "skills" / "data" / "data-pipeline-update" / "references").mkdir(parents=True)
    registry_path = (
        project
        / "agent"
        / "skills"
        / "data"
        / "data-pipeline-update"
        / "references"
        / "raw-to-matrix-build-registry.yaml"
    )
    registry_path.write_text(
        """
contracts:
  - id: unit_quote_close
    status: auto_ready
    action: matrix_rebuild
    matrix_regex:
      - "^unit_cn_eq_stock_quote_1d_close$"
    build:
      raw_cache_dir: unit/quote_1d
      form: OTV
      loader:
        select_columns: ["date", "symbol", "close"]
        dropna_subset: ["close"]
      fields_spec:
        date_col: date
        ann_date_col: date
        biz_date_col: date
        symbol_col: symbol
        field: close
      md_meta:
        matrix_source: "unit.quote_1d - close"
        matrix_class: raw_direct
        transform_desc: "OTV direct close pivot"
        raw_path: ".data/raw/unit/quote_1d"
        raw_fields: ["date", "symbol", "close"]
        extract_snippet: "pivot close"
        scope: "unit"
        adjusted: "not adjusted"
        frequency: "1d"
default:
  status: blocked_contract_missing
  notes: "unknown matrix must be renamed to a canonical raw-derived matrix"
""",
        encoding="utf-8",
    )
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "symbol": ["000001.SZ", "000001.SZ"],
            "close": [10.0, 11.0],
        }
    ).to_parquet(raw_dir / "2024.parquet")

    result = MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).ensure(
        "unit_cn_eq_stock_quote_1d_close",
        project_root=project,
        registry_path=registry_path,
    )
    assert result.status == "built"
    assert result.contract_id == "unit_quote_close"
    assert (matrix_root / "unit_cn_eq_stock_quote_1d_close.parquet").exists()
    assert (matrix_root / "unit_cn_eq_stock_quote_1d_close.md").exists()
    assert "unit_cn_eq_stock_quote_1d_close" in (matrix_root / "CATALOG.md").read_text(encoding="utf-8")

    loaded = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
        auto_update=False,
    ).get_matrix("unit_cn_eq_stock_quote_1d_close", warn_stale=False)
    assert float(loaded.iloc[-1, 0]) == 11.0

    with pytest.raises(MatrixEnsureError, match="blocked_contract_missing"):
        MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).ensure(
            "legacy_bad_name_close",
            project_root=project,
            registry_path=registry_path,
        )


def test_matrix_builder_routes_and_builds_temp_with_metadata(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    builder = MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root)

    base_route = builder.route("ricequant_cn_eq_stock_quote_1d_close")
    temp_route = builder.route("temp_alpha_signal_1d")
    assert base_route["layer"] == "matrix"
    assert base_route["root"] == str(matrix_root)
    assert temp_route["layer"] == "temp_matrix"
    assert temp_route["root"] == str(temp_root)

    raw_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "symbol": ["000001.SZ", "000001.SZ"],
            "value": [1.0, 2.0],
        }
    )
    paths = builder.build_temp_matrix(
        raw_df=raw_df,
        matrix_name="temp_alpha_signal_1d",
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "symbol", "field": "value"},
        md_meta={
            "matrix_source": "alpha temp pipeline",
            "transform_desc": "OTV temp signal",
            "scope": "A 股",
            "frequency": "1d",
        },
        owner_code="alpha",
        rebuild_hint="python -m factor.alpha.build_temp",
        upstream_matrices=["ricequant_cn_eq_stock_quote_1d_close"],
    )
    assert paths == [temp_root / "temp_alpha_signal_1d.parquet"]
    md_text = (temp_root / "temp_alpha_signal_1d.md").read_text(encoding="utf-8")
    assert md_text.startswith("---\ntemp_matrix:")
    assert "owner_code: alpha" in md_text
    assert "python -m factor.alpha.build_temp" in md_text

    loaded = MatrixAdapter(matrix_root=matrix_root, temp_matrix_root=temp_root, code_style="wind", auto_update=False).get_matrix(
        "temp_alpha_signal_1d",
        warn_stale=False,
    )
    assert list(loaded.columns) == ["000001.SZ"]
    assert float(loaded.iloc[-1, 0]) == 2.0

    semantic_name = "temp_unit_cn_eq_signal_1d_alpha"
    semantic_paths = builder.build_temp_matrix(
        raw_df=raw_df,
        matrix_name=semantic_name,
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "symbol", "field": "value"},
        md_meta={
            "matrix_source": "unit semantic temp pipeline",
            "transform_desc": "OTV semantic temp signal",
            "scope": "A 股",
            "frequency": "1d",
            "research_project": "factor.alpha",
        },
        owner_code="alpha",
        rebuild_hint="python -m factor.alpha.build_temp",
        upstream_matrices=["ricequant_cn_eq_stock_quote_1d_close"],
    )
    assert semantic_paths == [temp_root / f"{semantic_name}.parquet"]
    semantic_md = (temp_root / f"{semantic_name}.md").read_text(encoding="utf-8")
    assert "research_project: factor.alpha" in semantic_md
    assert TempMatrixCatalog(temp_root).list_by_owner("alpha") == [
        "temp_alpha_signal_1d",
        semantic_name,
    ]
    assert semantic_name in MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
    ).list_temp(owner_prefix="alpha")


def test_matrix_adapter_does_not_auto_build_by_default(tmp_path: Path) -> None:
    adapter = MatrixAdapter(tmp_path / "matrix", code_style="wind")
    with pytest.raises(FileNotFoundError, match="build --from-registry"):
        adapter.get_matrix("unit_cn_eq_stock_quote_1d_close", warn_stale=False)


def test_matrix_adapter_lists_columns_and_inspects_metadata(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    raw_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "symbol": ["000001.SZ", "000001.SZ"],
            "value": [1.0, 2.0],
        }
    )
    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_matrix(
        raw_df=raw_df,
        matrix_name="ricequant_cn_eq_stock_quote_1d_close",
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "symbol", "field": "value"},
        md_meta={
            "matrix_source": "unit test",
            "transform_desc": "OTV test",
            "raw_path": ".data/raw/unit/test",
            "raw_fields": ["date", "symbol", "value"],
            "scope": "A 股",
            "frequency": "1d",
        },
    )

    adapter = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
        auto_update=False,
    )
    columns = adapter.list_columns("ricequant_cn_eq_stock_quote_1d_close")
    assert "000001.SZ" in columns["data_columns"]
    assert "ann_date" in columns["index_columns"]
    assert "biz_date" in columns["index_columns"]

    meta = adapter.inspect("ricequant_cn_eq_stock_quote_1d_close")
    assert meta["rows"] == 2
    assert meta["cols"] >= 1
    assert meta["parquet_path"].endswith("ricequant_cn_eq_stock_quote_1d_close.parquet")


def test_matrix_builder_builds_pre_shaped_base_frame(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    idx = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(["2024-04-30", "2024-04-30"]),
            pd.to_datetime(["2024-03-31", "2024-03-31"]),
            ["F001", "F001"],
            ["000001.SZ", "000002.SZ"],
        ],
        names=["ann_date", "biz_date", "fund_code", "stock_code"],
    )
    frame = pd.DataFrame({"weight": [0.1, 0.2]}, index=idx)

    path = MatrixBuilder(matrix_root=matrix_root).build_base_frame(
        matrix_df=frame,
        matrix_name="unit_cn_fund_portfolio_ootv_long",
        md_meta={
            "matrix_source": "unit raw",
            "matrix_class": "raw_state",
            "transform_desc": "OOTV-long pre-shaped frame",
            "raw_path": ".data/raw/unit/portfolio",
            "raw_fields": ["ann_date", "biz_date", "fund_code", "stock_code", "weight"],
            "scope": "unit",
            "frequency": "quarterly/PIT",
        },
    )

    assert path == matrix_root / "unit_cn_fund_portfolio_ootv_long.parquet"
    assert path.exists()
    md_text = (matrix_root / "unit_cn_fund_portfolio_ootv_long.md").read_text(encoding="utf-8")
    assert "- matrix 类型: raw_state" in md_text
    assert "- 时间范围: 2024-03-31 - 2024-03-31" in md_text
    assert (matrix_root / "CATALOG.md").exists()


def test_matrix_adapter_load_frame_preserves_physical_index_and_lists_shards(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    idx = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(["2024-04-30", "2024-05-31"]),
            pd.to_datetime(["2024-03-31", "2024-03-31"]),
        ],
        names=["ann_date", "biz_date"],
    )
    frame = pd.DataFrame({"000001.SZ": [1.0, None], "000002.SZ": [2.0, 2.2]}, index=idx)

    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_frame(
        matrix_df=frame,
        matrix_name="unit_cn_eq_stock_fin_pit_value",
        md_meta={
            "matrix_source": "unit raw",
            "matrix_class": "raw_direct",
            "transform_desc": "pre-shaped PIT frame",
            "raw_path": ".data/raw/unit/fin",
            "raw_fields": ["ann_date", "biz_date", "000001.SZ", "000002.SZ"],
            "scope": "unit",
            "frequency": "quarterly/PIT",
        },
    )
    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_frame(
        matrix_df=frame,
        matrix_name="unit_cn_eq_stock_fin_pit_2024_value",
        md_meta={
            "matrix_source": "unit raw",
            "matrix_class": "raw_direct",
            "transform_desc": "pre-shaped PIT shard frame",
            "raw_path": ".data/raw/unit/fin",
            "raw_fields": ["ann_date", "biz_date", "000001.SZ", "000002.SZ"],
            "scope": "unit",
            "frequency": "quarterly/PIT",
        },
    )

    adapter = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
        auto_update=False,
    )
    raw = adapter.load_frame(
        "unit_cn_eq_stock_fin_pit_value",
        columns=["000001.SZ"],
        warn_stale=False,
    )
    assert isinstance(raw.index, pd.MultiIndex)
    assert list(raw.index.names) == ["ann_date", "biz_date"]
    assert list(raw.columns) == ["000001.SZ"]

    early = adapter.get_matrix("unit_cn_eq_stock_fin_pit_value", T="2024-04-30", warn_stale=False)
    assert list(early.index) == [pd.Timestamp("2024-03-31")]
    assert float(early.loc[pd.Timestamp("2024-03-31"), "000001.SZ"]) == 1.0

    pit = adapter.get_matrix("unit_cn_eq_stock_fin_pit_value", T="2024-05-31", warn_stale=False)
    assert not isinstance(pit.index, pd.MultiIndex)
    assert list(pit.index) == [pd.Timestamp("2024-03-31")]
    assert float(pit.loc[pd.Timestamp("2024-03-31"), "000001.SZ"]) == 1.0
    assert float(pit.loc[pd.Timestamp("2024-03-31"), "000002.SZ"]) == 2.2
    assert list(adapter.list_matching("unit_cn_eq_stock_fin_pit_*_value")) == [
        "unit_cn_eq_stock_fin_pit_2024_value"
    ]


def test_matrix_delete_is_dry_run_and_protects_active_base(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    matrix_root.mkdir()
    pd.DataFrame({"000001.SZ": [1.0]}, index=pd.to_datetime(["2024-01-01"])).to_parquet(
        matrix_root / "ricequant_cn_eq_stock_quote_1d_close.parquet"
    )
    (matrix_root / "ricequant_cn_eq_stock_quote_1d_close.md").write_text(
        "# ricequant_cn_eq_stock_quote_1d_close\n",
        encoding="utf-8",
    )

    deleter = MatrixDeleter(matrix_root=matrix_root, temp_matrix_root=tmp_path / "temp_matrix")
    dry_run = deleter.delete("ricequant_cn_eq_stock_quote_1d_close")
    assert dry_run.deleted_paths == ()
    assert dry_run.plan.requires_allow_active is True
    assert (matrix_root / "ricequant_cn_eq_stock_quote_1d_close.parquet").exists()

    with pytest.raises(MatrixDeleteError):
        deleter.delete("ricequant_cn_eq_stock_quote_1d_close", confirm=True, rebuild_catalog_after=False)

    result = deleter.delete(
        "ricequant_cn_eq_stock_quote_1d_close",
        confirm=True,
        allow_active=True,
        rebuild_catalog_after=False,
    )
    assert len(result.deleted_paths) == 2
    assert not (matrix_root / "ricequant_cn_eq_stock_quote_1d_close.parquet").exists()


def test_matrix_auditor_and_cli_routes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    matrix_root.mkdir()
    temp_root.mkdir()
    pd.DataFrame({"000001.SZ": [1.0]}, index=pd.to_datetime(["2024-01-01"])).to_parquet(
        matrix_root / "temp_bad_signal_1d.parquet"
    )

    report = MatrixAuditor(matrix_root=matrix_root, temp_matrix_root=temp_root).audit_roots()
    assert any(f.code == "temp_name_in_base_matrix" for f in report.findings)

    from quant_core.data.matrix.cli import main

    rc = main(
        [
            "routes",
            "temp_alpha_signal_1d",
            "--matrix-root",
            str(matrix_root),
            "--temp-matrix-root",
            str(temp_root),
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["layer"] == "temp_matrix"
    assert payload["root"] == str(temp_root)
