"""matrix_updater — raw 更新触发 matrix 同步 (含增量)。

策略 (按形态分支):
- OV: 全量重算 (单行快照)
- OOTV: 全量重算 (含 MultiIndex columns, 增量切片复杂)
- OTV / OTTV / OTIV: 增量切片追加 (按 date 列)
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from quant_core.data.adapter.form_handlers import HANDLERS
from quant_core.data.adapter.time_consistency import check
from quant_core.runtime import RunRecord, TaskState


def _read_matrix_last_date(matrix_path: Path) -> str | None:
    if not matrix_path.exists():
        return None
    try:
        df = pd.read_parquet(matrix_path)
    except Exception:  # noqa: BLE001
        return None
    if not len(df.index) or isinstance(df.index, pd.MultiIndex):
        # MultiIndex (OTTV) 的最大日期取 level 0
        if isinstance(df.index, pd.MultiIndex) and len(df.index):
            level0 = df.index.get_level_values(0)
            if len(level0):
                return str(max(level0))
        return None
    try:
        return str(df.index.max())
    except (TypeError, ValueError):
        return None


class MatrixUpdater:
    INCREMENTAL_FORMS = {"OTV", "OTTV", "OTIV"}

    def __init__(self, matrix_root: str | Path = ".data/matrix") -> None:
        self.matrix_root = Path(matrix_root)

    def detect_stale(
        self, matrix_name: str, raw_paths: Iterable[str | Path] | None = None
    ) -> bool:
        return not check(matrix_name, self.matrix_root, raw_paths).is_consistent

    def update(
        self,
        matrix_name: str,
        mode: str = "rebuild",
        *,
        rebuild_callback: Callable[[], list[Path]] | None = None,
        incremental_callback: Callable[[str | None], pd.DataFrame] | None = None,
        form: str | None = None,
        fields_spec: dict | None = None,
    ) -> RunRecord:
        """
        rebuild_callback: callable() → list[Path] (调用方负责把 raw → matrix 全量重算并落地)
        incremental_callback: callable(last_date) → pd.DataFrame (新增段 raw, last_date=None 表示全量)
        form / fields_spec: 增量模式必须提供 (路由到对应 form_handler)
        """
        record = RunRecord(
            runner="matrix_updater",
            version="1.0.1",
            core_version="1.0.0a1",
            inputs_hash=f"{matrix_name}|{mode}",
            outputs_path=str(self.matrix_root / f"{matrix_name}.parquet"),
            status=TaskState.RUNNING,
        )
        try:
            if mode == "incremental":
                form_upper = (form or "").upper()
                if form_upper not in self.INCREMENTAL_FORMS:
                    raise ValueError(
                        f"形态 {form_upper!r} 不支持增量更新 (仅 OTV/OTTV/OTIV); 请用 rebuild"
                    )
                if incremental_callback is None or fields_spec is None:
                    raise ValueError("incremental 模式必须传 incremental_callback + fields_spec")
                paths = self._do_incremental(matrix_name, form_upper, fields_spec, incremental_callback)
                record.outputs_path = str(paths[0]) if paths else record.outputs_path
            elif mode == "rebuild":
                if rebuild_callback is None:
                    raise ValueError("rebuild 模式必须传 rebuild_callback")
                paths = rebuild_callback()
                record.outputs_path = str(paths[0]) if paths else record.outputs_path
            else:
                raise ValueError(f"未知 mode: {mode!r} (应为 rebuild / incremental)")
            record.status = TaskState.SUCCEEDED
        except Exception as exc:
            record.status = TaskState.FAILED
            record.error_message = f"{type(exc).__name__}: {exc}"
            raise
        return record

    def _do_incremental(
        self,
        matrix_name: str,
        form: str,
        fields_spec: dict,
        incremental_callback: Callable[[str | None], pd.DataFrame],
    ) -> list[Path]:
        """OTV/OTTV/OTIV 增量切片追加。"""
        matrix_path = self.matrix_root / f"{matrix_name}.parquet"
        last_date = _read_matrix_last_date(matrix_path)
        new_raw = incremental_callback(last_date)
        if new_raw is None or len(new_raw) == 0:
            return [matrix_path] if matrix_path.exists() else []
        # 用 form_handler 转换增量段
        handler_cls = HANDLERS.get(form)
        if handler_cls is None:
            raise ValueError(f"未知 form: {form}")
        handler = handler_cls()
        new_matrix = handler.fit(new_raw, fields_spec)

        if not matrix_path.exists():
            handler.validate(new_matrix)
            return self._write_matrix(handler, new_matrix, matrix_name)

        # 合并旧 matrix + 新增段
        old_matrix = pd.read_parquet(matrix_path)
        if isinstance(new_matrix, dict):
            # OTIV: 多 indicator 拆 (matrix_name 应含 <indicator> 占位符或直接处理)
            paths: list[Path] = []
            for indicator, df in new_matrix.items():
                ind_name = matrix_name.replace("<indicator>", indicator) if "<indicator>" in matrix_name else f"{matrix_name}_{indicator}"
                ind_path = self.matrix_root / f"{ind_name}.parquet"
                if ind_path.exists():
                    old = pd.read_parquet(ind_path)
                    df = self._merge(old, df)
                handler.validate(df)
                df.to_parquet(ind_path)
                paths.append(ind_path)
            return paths
        # OTV / OTTV: 直接合并
        merged = self._merge(old_matrix, new_matrix)
        handler.validate(merged)
        return self._write_matrix(handler, merged, matrix_name)

    @staticmethod
    def _merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
        merged = pd.concat([old, new])
        if isinstance(merged.index, pd.MultiIndex):
            merged = merged[~merged.index.duplicated(keep="last")]
            merged = merged.sort_index()
        else:
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        merged = merged.sort_index(axis=1)
        return merged

    def _write_matrix(self, handler, df: pd.DataFrame, name: str) -> list[Path]:
        result = handler.write(df, name, self.matrix_root)
        return result if isinstance(result, list) else [result]
