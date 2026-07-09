"""matrix_updater — raw 更新触发 matrix 同步 (目录式增量)。

2026-07 存储改造后, matrix 物理布局为目录式单日文件
(``.data/matrix/<name>/<YYYY-MM-DD>.parquet``), 增量语义天然 append-only:

- 增量 = fit 新段 raw → 只写 >= 水位的新日文件 (store.append_days),
  历史日文件零字节变动 (PIT 物理不可变)
- 旧「读全表 + concat + 整表重写」路径已删除; 全形态均可增量
  (OV 快照 = 写当日新快照文件, 由 executor.update 直接走 store.write_day)
- 水位 = max(日文件名), O(1) 不读数据

返回 list[Path] (本次写入的日文件路径)。
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from quant_core.matrix import store
from quant_core.matrix.form_handlers import HANDLERS
from quant_core.matrix.time_consistency import check


class MatrixUpdater:
    def __init__(self, matrix_root: str | Path = ".data/matrix") -> None:
        self.matrix_root = Path(matrix_root)

    def detect_stale(
        self, matrix_name: str, raw_paths: Iterable[str | Path] | None = None
    ) -> bool:
        return not check(matrix_name, self.matrix_root, raw_paths).is_consistent

    def watermark(self, matrix_name: str) -> pd.Timestamp | None:
        """matrix 当前水位 (max 日文件名), 目录式 O(1)。"""
        return store.watermark(store.matrix_dir(self.matrix_root, matrix_name))

    def update(
        self,
        matrix_name: str,
        mode: str = "rebuild",
        *,
        rebuild_callback: Callable[[], list[Path]] | None = None,
        incremental_callback: Callable[[str | None], pd.DataFrame] | None = None,
        form: str | None = None,
        fields_spec: dict | None = None,
    ) -> list[Path]:
        """
        rebuild_callback: callable() → list[Path] (调用方负责把 raw → matrix 全量重算并落地)
        incremental_callback: callable(last_date) → pd.DataFrame (新增段 raw;
            last_date 为水位 'YYYY-MM-DD' 或 None=无水位需全量)。
            ★ 调用方按 ann_date 语义列过滤 raw (财务类是公告日列, 不是 date 列)。
        form / fields_spec: 增量模式必须提供 (路由到对应 form_handler)

        Returns:
            list[Path]: 本次写入的日文件路径列表 (无新增时为空)
        """
        if mode == "incremental":
            if incremental_callback is None or fields_spec is None:
                raise ValueError("incremental 模式必须传 incremental_callback + fields_spec")
            if not form:
                raise ValueError("incremental 模式必须传 form")
            paths = self._do_incremental(matrix_name, form.upper(), fields_spec, incremental_callback)
            if paths:
                _post_matrix_operation(self.matrix_root)
            return paths
        if mode == "rebuild":
            if rebuild_callback is None:
                raise ValueError("rebuild 模式必须传 rebuild_callback")
            paths = rebuild_callback()
            if paths:
                _post_matrix_operation(self.matrix_root)
            return paths
        raise ValueError(f"未知 mode: {mode!r} (应为 rebuild / incremental)")

    def _do_incremental(
        self,
        matrix_name: str,
        form: str,
        fields_spec: dict,
        incremental_callback: Callable[[str | None], pd.DataFrame],
    ) -> list[Path]:
        """增量追加: fit 新段 → 只写 >= 水位的日文件, 历史文件不动。"""
        matrix_dir = store.matrix_dir(self.matrix_root, matrix_name)
        wm = store.watermark(matrix_dir)
        last_date = wm.strftime("%Y-%m-%d") if wm is not None else None
        new_raw = incremental_callback(last_date)
        if new_raw is None or len(new_raw) == 0:
            return []

        handler_cls = HANDLERS.get(form)
        if handler_cls is None:
            raise ValueError(f"未知 form: {form}")
        handler = handler_cls()
        new_matrix = handler.fit(new_raw, fields_spec)

        if isinstance(new_matrix, dict):
            # OTIV: 多 indicator 各自目录追加
            paths: list[Path] = []
            for indicator, df in new_matrix.items():
                ind_name = (
                    matrix_name.replace("<indicator>", indicator)
                    if "<indicator>" in matrix_name
                    else f"{matrix_name}_{indicator}"
                )
                handler.validate(df)
                paths.extend(self._append_one(ind_name, df))
            return paths
        handler.validate(new_matrix)
        return self._append_one(matrix_name, new_matrix)

    def _append_one(self, matrix_name: str, df: pd.DataFrame) -> list[Path]:
        matrix_dir = store.matrix_dir(self.matrix_root, matrix_name)
        if not store.exists(matrix_dir):
            # 无水位 (首建) → 全量落盘
            return [store.write_full(matrix_dir, df)]
        return store.append_days(matrix_dir, df)


def _post_matrix_operation(matrix_root: Path) -> None:
    from quant_core.matrix.sync import post_matrix_operation

    post_matrix_operation(matrix_root, layer="matrix")
