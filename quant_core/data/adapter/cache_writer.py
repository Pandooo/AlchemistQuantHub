"""CacheWriter — cache 子目录式落地。

约定: .data/cache/<user>_<module>_<name>/<indicator>.parquet + meta.md

支持与 RunRecord 联动 (M1.5a):
    cw = CacheWriter('zhang', 'factor', 'mom20', run_record=record)
    cw.write_indicator('ic', ic_series)
    cw.finalize()  # 自动从 run_record 提取 lineage 落 meta.md
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.runtime.cache_dir import resolve as resolve_cache_dir
from quant_core.runtime.run_record import RunRecord


class CacheWriter:
    def __init__(
        self,
        user: str,
        module: str,
        name: str,
        *,
        run_record: RunRecord | None = None,
        root: str | Path | None = None,
    ) -> None:
        self.user = user
        self.module = module
        self.name = name
        self.run_record = run_record
        self._indicators_written: list[str] = []
        if root is not None:
            self._root = Path(root)
        else:
            self._root = resolve_cache_dir(user, module, name)
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def write_indicator(self, indicator: str, df: pd.DataFrame | pd.Series) -> Path:
        if isinstance(df, pd.Series):
            df = df.to_frame()
        out = self._root / f"{indicator}.parquet"
        df.to_parquet(out)
        self._indicators_written.append(indicator)
        return out

    def write_meta(
        self,
        *,
        lineage: dict[str, list[str]] | None = None,
        code_hash: str | None = None,
        version: str = "v1",
        extra: dict[str, Any] | None = None,
    ) -> Path:
        # 优先使用显式 lineage; 否则从 run_record 提取
        effective_lineage = lineage
        if effective_lineage is None and self.run_record is not None:
            effective_lineage = dict(self.run_record.lineage)
        effective_lineage = effective_lineage or {}

        if code_hash is None:
            code_hash = hashlib.sha256(b"").hexdigest()
        ts = datetime.now(UTC).isoformat() + "Z"
        s = f"# {self.user}_{self.module}_{self.name}\n\n"
        s += f"- 生成时间: {ts}\n"
        s += f"- 版本: {version}\n"
        s += f"- 代码哈希: {code_hash}\n"
        if self.run_record is not None:
            s += f"- run_id: {self.run_record.run_id}\n"
            s += f"- runner: {self.run_record.runner} v{self.run_record.version}\n"
            s += f"- core_version: {self.run_record.core_version}\n"
            s += f"- caller: {self.run_record.caller}\n"
            s += f"- duration_ms: {self.run_record.duration_ms}\n"
        if self._indicators_written:
            s += f"- indicators: {sorted(set(self._indicators_written))}\n"
        s += "- 上游 matrix lineage:\n"
        for matrix in effective_lineage.get("data_sources", []):
            s += f"  - {matrix}\n"
        for fkey in ("parent_factors", "parent_strategies"):
            for item in effective_lineage.get(fkey, []):
                s += f"  - {fkey}: {item}\n"
        if extra:
            s += "- 额外信息:\n"
            for k, v in extra.items():
                s += f"  - {k}: {v}\n"
        out = self._root / "meta.md"
        out.write_text(s, encoding="utf-8")
        return out

    def finalize(
        self,
        *,
        version: str = "v1",
        code_hash: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Path:
        """便捷收口: 自动从 run_record 提取 lineage 落 meta.md。

        使用模式:
            cw = CacheWriter(..., run_record=record)
            cw.write_indicator('ic', ic_series)
            cw.write_indicator('groups', groups_df)
            cw.finalize()  # 一行收尾
        """
        return self.write_meta(version=version, code_hash=code_hash, extra=extra)
