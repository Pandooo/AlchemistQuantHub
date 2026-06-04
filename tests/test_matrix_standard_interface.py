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
)
from quant_core.matrix import MatrixAdapter as ShortMatrixAdapter


def test_matrix_standard_namespace_exports_tools() -> None:
    assert ShortMatrixAdapter is MatrixAdapter
    assert MatrixBuilder.__name__ == "MatrixBuilder"
    assert MatrixAuditor.__name__ == "MatrixAuditor"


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
