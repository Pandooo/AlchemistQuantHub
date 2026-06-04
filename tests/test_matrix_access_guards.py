from __future__ import annotations

from pathlib import Path

from agent.gateway.cc_hooks.matrix_access_guard import guard_bash, guard_read, guard_write


def test_matrix_read_guard_blocks_base_and_temp_parquet(tmp_path: Path) -> None:
    root = tmp_path

    base = guard_read(str(root / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close.parquet"), root)
    temp = guard_read(str(root / ".data" / "temp_matrix" / "temp_alpha_signal_1d.parquet"), root)
    md = guard_read(str(root / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close.md"), root)
    raw = guard_read(str(root / ".data" / "raw" / "ricequant" / "dataset" / "part.parquet"), root)

    assert base.block is True
    assert "MatrixAdapter" in base.reason
    assert temp.block is True
    assert "temp_matrix" in temp.reason
    assert md.block is False
    assert raw.block is False


def test_matrix_write_guard_blocks_base_and_temp_assets(tmp_path: Path) -> None:
    root = tmp_path

    base = guard_write(str(root / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close.md"), root)
    temp = guard_write(str(root / ".data" / "temp_matrix" / "temp_alpha_signal_1d.parquet"), root)
    staging = guard_write(str(root / ".data" / "matrix_new" / "ACCESS_AUDIT.md"), root)

    assert base.block is True
    assert "MatrixBuilder" in base.reason
    assert temp.block is True
    assert "build_temp_matrix" in temp.reason
    assert staging.block is False


def test_matrix_bash_guard_blocks_direct_io_but_allows_cli_and_metadata_search() -> None:
    direct_read = guard_bash(
        ".venv/bin/python3 - <<'PY'\n"
        "import pandas as pd\n"
        "pd.read_parquet('.data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet')\n"
        "PY"
    )
    direct_write = guard_bash(
        ".venv/bin/python3 - <<'PY'\n"
        "df.to_parquet('.data/temp_matrix/temp_alpha_signal_1d.parquet')\n"
        "PY"
    )
    path_write = guard_bash(
        ".venv/bin/python3 - <<'PY'\n"
        "from pathlib import Path\n"
        "Path('.data/matrix/foo.md').write_text('bad')\n"
        "PY"
    )
    cli = guard_bash(
        ".venv/bin/python3 -m quant_core.data.matrix get ricequant_cn_eq_stock_quote_1d_close --json"
    )
    metadata_search = guard_bash("rg -n 'close' .data/matrix/*.md")

    assert direct_read.block is True
    assert "get <name>" in direct_read.reason
    assert direct_write.block is True
    assert "build|delete|catalog-rebuild" in direct_write.reason
    assert path_write.block is True
    assert cli.block is False
    assert metadata_search.block is False
