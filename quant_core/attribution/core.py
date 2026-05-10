"""performance_attribute — 业绩归因路由 + RunRecord。

支持 method: brinson_bhb / brinson_bf / barra
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from quant_core.attribution.barra import BarraStyle, BarraResult
from quant_core.attribution.brinson import BrinsonResult, brinson_bf, brinson_bhb
from quant_core.runtime import RunRecord, TaskState


def _hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def performance_attribute(
    method: str,
    *,
    record_root: str = ".platform",
    emit_record: bool = True,
    **kwargs: Any,
) -> tuple[BrinsonResult | BarraResult, RunRecord]:
    """归因路由 + RunRecord 包装。"""
    record = RunRecord(
        runner="performance_attribute",
        version="1.0.0",
        core_version="1.0.0a0",
        inputs_hash=_hash({"method": method, "kwargs_keys": list(kwargs.keys())}),
        outputs_path=f"_inmemory:performance_attribute_{method}",
        status=TaskState.RUNNING,
    )
    try:
        if method == "brinson_bhb":
            result: BrinsonResult | BarraResult = brinson_bhb(**kwargs)
        elif method == "brinson_bf":
            result = brinson_bf(**kwargs)
        elif method == "barra":
            barra = BarraStyle(factors=kwargs.pop("factors", None))
            result = barra.attribute(**kwargs)
        else:
            raise ValueError(f"未知 method: {method!r}")
        record.status = TaskState.SUCCEEDED
        return result, record
    except Exception as exc:
        record.status = TaskState.FAILED
        record.error_message = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if emit_record:
            try:
                record.write(record_root)
            except Exception:  # noqa: BLE001
                pass
