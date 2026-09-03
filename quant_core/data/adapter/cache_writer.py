"""CacheWriter — cache 子目录式落地。

约定: factor/strategy 域 → {paths.<module>.result}/research/<user>/<name>/; 杂项 → .data/cache/<user>_<module>_<name>/ (<indicator>.parquet + meta.md)

用法:
    cw = CacheWriter('zhang', 'factor', 'mom20')
    cw.write_indicator('ic', ic_series)
    cw.write_indicator('groups', groups_df)
    cw.finalize(lineage={'data_sources': ['matrix_close', 'matrix_turnover_d']})
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

# Python 3.10 兼容: datetime.UTC 是 3.11+ 别名, 远端 GPU Pod 仍是 3.10。
UTC = timezone.utc
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.runtime.cache_dir import resolve as resolve_cache_dir


class CacheWriter:
    def __init__(
        self,
        user: str,
        module: str,
        name: str,
        *,
        root: str | Path | None = None,
    ) -> None:
        self.user = user
        self.module = module
        self.name = name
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
        effective_lineage = lineage or {}

        if code_hash is None:
            code_hash = hashlib.sha256(b"").hexdigest()
        ts = datetime.now(UTC).isoformat() + "Z"
        s = f"# {self.user}_{self.module}_{self.name}\n\n"
        s += f"- 生成时间: {ts}\n"
        s += f"- 版本: {version}\n"
        s += f"- 代码哈希: {code_hash}\n"
        if self._indicators_written:
            s += f"- indicators: {sorted(set(self._indicators_written))}\n"
        if effective_lineage.get("data_sources"):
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
        lineage: dict[str, list[str]] | None = None,
        version: str = "v1",
        code_hash: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Path:
        """便捷收口: 写 meta.md。"""
        return self.write_meta(lineage=lineage, version=version, code_hash=code_hash, extra=extra)
