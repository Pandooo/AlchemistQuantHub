"""performance_attribute — 业绩归因路由。

支持 method: brinson_bhb / brinson_bf / barra
"""

from __future__ import annotations

from typing import Any

from quant_core.attribution.barra import BarraStyle, BarraResult
from quant_core.attribution.brinson import BrinsonResult, brinson_bf, brinson_bhb


def performance_attribute(
    method: str,
    **kwargs: Any,
) -> BrinsonResult | BarraResult:
    """归因路由; 返回引擎结果。"""
    if method == "brinson_bhb":
        return brinson_bhb(**kwargs)
    if method == "brinson_bf":
        return brinson_bf(**kwargs)
    if method == "barra":
        barra = BarraStyle(factors=kwargs.pop("factors", None))
        return barra.attribute(**kwargs)
    raise ValueError(f"未知 method: {method!r}")
