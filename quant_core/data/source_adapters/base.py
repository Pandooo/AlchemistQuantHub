"""DataAdapter Protocol — 任何具体数据源 adapter 实现此协议。

AQH 模型: 业务消费统一走 MatrixAdapter; 本 Protocol 仅给底层 raw 接入层使用 (M2)。
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class DataAdapter(Protocol):
    source_kind: str
    root: Path

    def available_dates(self) -> tuple[str, ...]:
        ...

    def all_symbols(self) -> tuple[str, ...]:
        ...

    def default_date_range(self) -> tuple[str, str]:
        ...

    def available_field_codes(self) -> list[str]:
        ...

    def load_raw_matrix(
        self, field: str, dates: tuple[str, ...], symbols: tuple[str, ...]
    ) -> pd.DataFrame:
        ...

    def load_field_matrix(
        self, field: str, dates: tuple[str, ...], symbols: tuple[str, ...]
    ) -> pd.DataFrame | None:
        ...
