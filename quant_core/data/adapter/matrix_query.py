"""MatrixAdapter — 按需查询接口 (主入口)。

任何模块取数都走这里。内部:
1. 找 .data/matrix/<name>.parquet
2. 调 time_consistency.check (传入 raw_paths 时)
3. 不一致 → 抛警告 (M1) / 自动 update (M2 接 raw loader 后)
4. 返回 matrix DataFrame (按 start/end/universe/columns 切片)
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from quant_core.data.adapter.matrix_updater import MatrixUpdater
from quant_core.data.adapter.raw_to_matrix import FormType, convert
from quant_core.data.adapter.time_consistency import check
from quant_core.runtime import RunRecord


class MatrixAdapter:
    """统一查询接口。"""

    def __init__(self, matrix_root: str | Path = ".data/matrix") -> None:
        self.matrix_root = Path(matrix_root)
        self.updater = MatrixUpdater(self.matrix_root)

    def get_matrix(
        self,
        name: str,
        *,
        start: str | None = None,
        end: str | None = None,
        universe: list[str] | None = None,
        columns: list[str] | None = None,
        raw_paths: Iterable[str | Path] | None = None,
        warn_stale: bool = True,
    ) -> pd.DataFrame:
        path = self.matrix_root / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"matrix {path} 不存在; 调用 raw_to_matrix() 先转换")
        if raw_paths is not None and warn_stale:
            report = check(name, self.matrix_root, raw_paths)
            if not report.is_consistent:
                warnings.warn(
                    f"[matrix_query] {name} 时间一致性警告: {report.issues}; 调用 update_matrix() 修复",
                    stacklevel=2,
                )
        df = pd.read_parquet(path)
        if start is not None:
            df = df.loc[df.index >= start]
        if end is not None:
            df = df.loc[df.index <= end]
        cols = columns or universe
        if cols:
            df = df.reindex(columns=cols)
        return df

    def raw_to_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        return convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            matrix_root=self.matrix_root,
            user=user,
            version=version,
        )

    def update_matrix(self, name: str, *, rebuild_callback=None) -> RunRecord:
        return self.updater.update(name, mode="rebuild", rebuild_callback=rebuild_callback)

    def list(self, *, source_prefix: str | None = None) -> list[str]:
        names = sorted(p.stem for p in self.matrix_root.glob("*.parquet"))
        if source_prefix:
            names = [n for n in names if n.startswith(f"{source_prefix}_")]
        return names
