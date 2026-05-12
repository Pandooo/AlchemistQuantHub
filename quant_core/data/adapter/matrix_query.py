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
        # ★ PIT 重采样 (季度/年度 → 日频)
        pit_anchor_matrix: str | None = None,
        target_calendar: list[str] | pd.DatetimeIndex | None = None,
    ) -> pd.DataFrame:
        """加载 matrix; PIT 重采样可选.

        Args:
            name: matrix 名 (无 .parquet 后缀)
            start/end: 时间窗 (按 index 字符串比较)
            universe/columns: 列筛选
            raw_paths: 时间一致性检查 (可选)
            warn_stale: 是否在 raw 不一致时 warn
            pit_anchor_matrix: 配套 PIT matrix 名 (e.g. infopubldate_days_q).
                非空时把本 matrix (enddate 索引) 按 anchor 重采样到 target_calendar 日频.
                走 quant_core.data.adapter.pit_resampler.asof_resample_to_daily.
            target_calendar: PIT 重采样的目标交易日历; pit_anchor_matrix 非空时必填.

        PIT 行为: backward merge_asof — 每个 target_date t 取 anndate ≤ t 的最近一期 value,
        不引入 t+1 之后信息.
        """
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

        # ★ PIT 重采样分支 (在 start/end 切之前做, 因为 enddate 与日频不同语义)
        if pit_anchor_matrix is not None:
            if target_calendar is None:
                raise ValueError(
                    f"get_matrix({name!r}) 启用 pit_anchor_matrix 需要传 target_calendar"
                )
            anchor_path = self.matrix_root / f"{pit_anchor_matrix}.parquet"
            if not anchor_path.exists():
                raise FileNotFoundError(
                    f"PIT anchor matrix {anchor_path} 不存在; 无法重采样"
                )
            from quant_core.data.adapter.pit_resampler import asof_resample_to_daily
            anchor_df = pd.read_parquet(anchor_path)
            df = asof_resample_to_daily(df, anchor_df, target_calendar)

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

    def update_matrix(self, name: str, *, rebuild_callback=None):
        return self.updater.update(name, mode="rebuild", rebuild_callback=rebuild_callback)

    def list(self, *, source_prefix: str | None = None) -> list[str]:
        names = sorted(p.stem for p in self.matrix_root.glob("*.parquet"))
        if source_prefix:
            names = [n for n in names if n.startswith(f"{source_prefix}_")]
        return names
