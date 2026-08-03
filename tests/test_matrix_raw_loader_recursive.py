from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from quant_core.matrix.raw_loader import MatrixBuildError, load_raw_frame


def _write_partition(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "v_id": [f"{value:015d}"],
            "v_update_time": [pd.Timestamp("2026-07-28")],
            "value": [value],
        }
    ).to_parquet(path, index=False)


def test_raw_loader_recursive_is_explicit_and_default_off(tmp_path: Path) -> None:
    raw_root = tmp_path / ".data" / "raw" / "mac" / "article"
    _write_partition(raw_root / "history" / "year=2025" / "data.parquet", 1)
    _write_partition(raw_root / "recent" / "date=2026-07-28" / "data.parquet", 2)

    build_spec = {
        "raw_cache_dir": "mac/article",
        "date_col": "v_update_time",
        "unique_key": ["v_id"],
    }
    with pytest.raises(MatrixBuildError, match="raw 目录无 parquet"):
        load_raw_frame(build_spec, project_root=tmp_path)

    loaded = load_raw_frame(
        {
            **build_spec,
            "loader": {
                "recursive": True,
                "select_columns": ["v_id", "value"],
            },
        },
        project_root=tmp_path,
    )

    assert loaded["v_id"].tolist() == ["000000000000001", "000000000000002"]
    assert loaded["value"].tolist() == [1, 2]
