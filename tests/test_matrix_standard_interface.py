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
    (project / ".data" / "matrix_registry").mkdir(parents=True)
    registry_path = project / ".data" / "matrix_registry" / "core.yaml"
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


def _build_pit_fin_matrix(matrix_root: Path, temp_root: Path, matrix_name: str) -> pd.DataFrame:
    """合成双 index 财报 matrix: 含修订版本 / 同日多报告期 / 跨 symbol 缺失 / 乱序写入."""
    rows = [
        # (ann_date, biz_date, 000001.SZ, 000002.SZ) — 故意乱序
        ("2024-08-30", "2024-06-30", 2.0, None),    # 000001 Q2
        ("2024-04-26", "2023-12-31", 10.0, None),   # 000001 FY23 首发
        ("2024-06-15", "2023-12-31", 10.5, None),   # 000001 FY23 修订版本
        ("2024-04-26", "2024-03-31", 1.0, None),    # 000001 Q1 (与 FY23 同日披露)
        ("2024-04-30", "2023-12-31", None, -5.0),   # 000002 FY23
        ("2024-08-25", "2024-06-30", None, 3.0),    # 000002 Q2 (Q1 始终缺失)
    ]
    idx = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime([r[0] for r in rows]),
            pd.to_datetime([r[1] for r in rows]),
        ],
        names=["ann_date", "biz_date"],
    )
    frame = pd.DataFrame(
        {"000001.SZ": [r[2] for r in rows], "000002.SZ": [r[3] for r in rows]},
        index=idx,
    )
    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_frame(
        matrix_df=frame,
        matrix_name=matrix_name,
        md_meta={
            "matrix_source": "unit raw",
            "matrix_class": "raw_direct",
            "transform_desc": "pre-shaped PIT fin frame",
            "raw_path": ".data/raw/unit/fin",
            "raw_fields": ["ann_date", "biz_date", "000001.SZ", "000002.SZ"],
            "scope": "unit",
            "frequency": "quarterly/PIT",
        },
    )
    return frame


def _last_non_null(col: pd.Series) -> float:
    observed = col.dropna()
    return float(observed.iloc[-1]) if len(observed) else float("nan")


def test_matrix_adapter_get_matrix_keep_ann_matches_per_section_pit_views(tmp_path: Path) -> None:
    """keep_ann=True 一次 IO 的完整 PIT 历史, 消费端切片与逐截面 get_matrix(T=S) / state_at(S) 一致."""
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    name = "unit_cn_eq_stock_fin_pit_cfo"
    frame = _build_pit_fin_matrix(matrix_root, temp_root, name)

    adapter = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
        auto_update=False,
    )

    full = adapter.get_matrix(name, keep_ann=True, warn_stale=False)
    assert isinstance(full.index, pd.MultiIndex)
    assert list(full.index.names) == ["ann_date", "biz_date"]
    assert len(full) == len(frame)
    assert full.index.is_monotonic_increasing  # 乱序物理行 → keep_ann 返回前排序

    # 截面集: 首发日 / 000002 披露日 / 修订日 / 全披露后
    sections = ["2024-04-26", "2024-04-30", "2024-06-15", "2024-09-30"]
    ann_level = full.index.get_level_values("ann_date")
    for S in sections:
        S_ts = pd.Timestamp(S)
        visible = full[ann_level <= S_ts]

        # (a) 消费端配方"报告期面板" ≡ 逐截面 get_matrix(T=S):
        #     ann_date<=S 过滤后按 biz_date 分组, 每列取最后非空 (公告版本序)
        derived_panel = (
            visible.reset_index(level="ann_date", drop=True)
            .groupby(level=0)
            .agg(_last_non_null)
        )
        expected_panel = adapter.get_matrix(name, T=S, warn_stale=False)
        pd.testing.assert_frame_equal(
            derived_panel.astype(float),
            expected_panel.astype(float),
            check_names=False,
        )

        # (b) 消费端配方"最新可见值" ≡ 逐截面 state_at(S):
        #     跨报告期按 ann_date 序, 每列取最后非空观测
        derived_latest = visible.droplevel("biz_date").apply(_last_non_null)
        expected_latest = adapter.state_at(name, S)
        pd.testing.assert_series_equal(
            derived_latest.astype(float),
            expected_latest.astype(float),
            check_names=False,
        )

    # 修订语义抽查: 修订日前 FY23 取首发值, 修订日起取修订版本
    pre_revision = adapter.get_matrix(name, T="2024-04-30", warn_stale=False)
    assert float(pre_revision.loc[pd.Timestamp("2023-12-31"), "000001.SZ"]) == 10.0
    post_revision = adapter.get_matrix(name, T="2024-06-15", warn_stale=False)
    assert float(post_revision.loc[pd.Timestamp("2023-12-31"), "000001.SZ"]) == 10.5

    # 空截面 (任何披露前): 两条路径都为空
    early_full = adapter.get_matrix(name, T="2024-04-25", keep_ann=True, warn_stale=False)
    assert early_full.empty
    assert adapter.state_at(name, "2024-04-25").empty

    # 默认行为不变 (向后兼容): 不传 keep_ann → 单 index biz_date 宽表, 含修订后版本
    default_view = adapter.get_matrix(name, warn_stale=False)
    assert not isinstance(default_view.index, pd.MultiIndex)
    assert float(default_view.loc[pd.Timestamp("2023-12-31"), "000001.SZ"]) == 10.5


def test_matrix_adapter_get_matrix_keep_ann_guards_and_slicing(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    temp_root = tmp_path / "temp_matrix"
    name = "unit_cn_eq_stock_fin_pit_cfo"
    _build_pit_fin_matrix(matrix_root, temp_root, name)

    daily_name = "unit_cn_eq_stock_quote_1d_close"
    MatrixBuilder(matrix_root=matrix_root, temp_matrix_root=temp_root).build_base_frame(
        matrix_df=pd.DataFrame(
            {"000001.SZ": [10.0, 11.0]},
            index=pd.DatetimeIndex(["2024-01-02", "2024-01-03"], name="date"),
        ),
        matrix_name=daily_name,
        md_meta={
            "matrix_source": "unit raw",
            "matrix_class": "raw_direct",
            "transform_desc": "daily close",
            "raw_path": ".data/raw/unit/quote_1d",
            "raw_fields": ["date", "000001.SZ"],
            "scope": "unit",
            "frequency": "1d",
        },
    )

    adapter = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="wind",
        auto_update=False,
    )

    # T 上界截断仍生效 (e.g. T=回测终点)
    truncated = adapter.get_matrix(name, T="2024-04-30", keep_ann=True, warn_stale=False)
    assert isinstance(truncated.index, pd.MultiIndex)
    assert truncated.index.get_level_values("ann_date").max() <= pd.Timestamp("2024-04-30")
    assert len(truncated) == 3  # 04-26 两行 + 04-30 一行

    # universe 列筛选 (normalize 到物理 wind 列)
    sliced = adapter.get_matrix(name, keep_ann=True, universe=["000001.SZ"], warn_stale=False)
    assert list(sliced.columns) == ["000001.SZ"]

    # 出口 code_style 翻译照常生效
    rq_adapter = MatrixAdapter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_root,
        code_style="ricequant",
        auto_update=False,
    )
    rq_full = rq_adapter.get_matrix(name, keep_ann=True, warn_stale=False)
    assert "000001.XSHE" in rq_full.columns

    # 互斥 guards
    with pytest.raises(ValueError, match="start/end"):
        adapter.get_matrix(name, keep_ann=True, start="2024-01-01", warn_stale=False)
    with pytest.raises(ValueError, match="start/end"):
        adapter.get_matrix(name, keep_ann=True, end="2024-12-31", warn_stale=False)
    with pytest.raises(ValueError, match="互斥"):
        adapter.get_matrix(name, keep_ann=True, as_industry_dummy=True, warn_stale=False)
    with pytest.raises(ValueError, match="互斥"):
        adapter.get_matrix(name, keep_ann=True, pit_anchor_matrix="anchor", warn_stale=False)

    # 单 index matrix 不适用 keep_ann
    with pytest.raises(ValueError, match="MultiIndex"):
        adapter.get_matrix(daily_name, keep_ann=True, warn_stale=False)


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
