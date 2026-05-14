"""Python code sandbox for chart source_code and controller options_code.

Pre-injected:
  pd, np, datetime, filters, extra, result
  read_matrix(name) → DataFrame
  read_cache(path)  → DataFrame / dict / str
  run_factor(code, start, end, ...) → dict (serialized FactorResult)
  get_factor_catalog() → list[dict]
"""
from __future__ import annotations

import asyncio
import io
import json
import time
import threading
from pathlib import Path
from typing import Any, AsyncGenerator

import numpy as np
import pandas as pd
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = PROJECT_ROOT / ".data"

_BLOCKED = frozenset(["open", "exec", "eval", "compile", "breakpoint", "input", "memoryview", "bytearray"])
_BLOCKED_MODULES = frozenset(["os", "sys", "subprocess", "shutil", "socket", "pathlib", "importlib", "ctypes", "signal"])
EXEC_TIMEOUT = 90


def _check_safety(code: str) -> None:
    for mod in _BLOCKED_MODULES:
        if f"import {mod}" in code or f"import {mod}." in code:
            raise ValueError(f"模块 '{mod}' 在沙盒中不可用")
    if "__import__(" in code:
        raise ValueError("不允许直接调用 __import__()")


def _read_file(full: Path) -> Any:
    if not full.exists():
        raise FileNotFoundError(f"文件不存在: {full.name}")
    if full.suffix == ".json":
        return json.loads(full.read_text(encoding="utf-8"))
    elif full.suffix == ".csv":
        return pd.read_csv(str(full))
    elif full.suffix == ".parquet":
        return pd.read_parquet(str(full))
    elif full.suffix == ".yaml" or full.suffix == ".yml":
        import yaml
        return yaml.safe_load(full.read_text(encoding="utf-8"))
    else:
        return full.read_text(encoding="utf-8")


def _make_read_matrix():
    matrix_dir = DATA_ROOT / "matrix"
    def read_matrix(name: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
        p = matrix_dir / f"{name}.parquet"
        if not p.exists():
            raise FileNotFoundError(f"Matrix 不存在: {name}")
        df = pd.read_parquet(str(p))
        if start:
            df = df[df.index >= start]
        if end:
            df = df[df.index <= end]
        return df
    return read_matrix


def _make_read_cache():
    cache_dir = DATA_ROOT / "cache"
    def read_cache(relative_path: str) -> Any:
        full = (cache_dir / relative_path).resolve()
        if not str(full).startswith(str(cache_dir.resolve())):
            raise PermissionError("路径超出 .data/cache/ 范围")
        return _read_file(full)
    return read_cache


_run_factor_cache: dict[str, dict] = {}


def _make_run_factor():
    def run_factor(
        factor_code: str,
        start: str = "2020-01-01",
        end: str = "2025-12-31",
        horizons: list[int] | None = None,
        n_groups: int = 10,
    ) -> dict:
        if horizons is None:
            horizons = [5, 20]
        cache_key = f"{factor_code}|{start}|{end}|{horizons}|{n_groups}"
        if cache_key in _run_factor_cache:
            return _run_factor_cache[cache_key]
        from web.backend.routers.factor import _parse_catalog
        catalog = _parse_catalog()
        match = next((f for f in catalog if f.get("factor_code", "").upper() == factor_code.upper()), None)
        if not match:
            raise ValueError(f"因子 {factor_code} 不在 catalog 中")

        from quant_core.factor.registry import load_factor_classes
        from quant_core.factor.runner import FactorRunner

        path = PROJECT_ROOT / match["standard_path"] / "factor.py"
        classes = load_factor_classes(str(path))
        if not classes:
            raise ValueError(f"因子文件中未找到 BaseFactor 子类: {path}")

        cls = classes[0]
        runner = FactorRunner(user="web", factor_name=factor_code.lower())
        result = runner.run(
            factor=cls, start=start, end=end,
            horizons=tuple(horizons), n_groups=n_groups,
        )
        serialized = _serialize_result(result, horizons)
        _run_factor_cache[cache_key] = serialized
        return serialized
    return run_factor


def _serialize_result(result: Any, horizons: list[int]) -> dict:
    payload: dict[str, Any] = {"summary": {}, "coverage": {}, "ic": {}, "groups": {}}

    if hasattr(result, 'coverage_series') and result.coverage_series is not None:
        cs = result.coverage_series
        payload["coverage"] = {"dates": cs.index.astype(str).tolist(), "values": cs.values.tolist()}
        payload["summary"]["coverage_mean"] = float(cs.mean())

    for h in horizons:
        if hasattr(result, 'ic') and h in result.ic:
            ic_data = result.ic[h]
            ic_series = ic_data.get("ic_series", pd.Series(dtype=float))
            cumulative = ic_series.cumsum()
            payload["ic"][str(h)] = {
                "dates": ic_series.index.astype(str).tolist(),
                "values": [float(v) if pd.notna(v) else 0 for v in ic_series.values],
                "cumulative": [float(v) if pd.notna(v) else 0 for v in cumulative.values],
                "ic_mean": ic_data.get("ic_mean"),
                "ic_ir": ic_data.get("ic_ir"),
            }
            if h == horizons[0]:
                payload["summary"]["ic_mean"] = ic_data.get("ic_mean")
                payload["summary"]["icir"] = ic_data.get("ic_ir")

        if hasattr(result, 'groups') and h in result.groups:
            gd = result.groups[h]
            gn = gd.get("group_navs", pd.DataFrame())
            ls = gd.get("long_short_nav", pd.Series(dtype=float))
            payload["groups"][str(h)] = {
                "dates": gn.index.astype(str).tolist() if not gn.empty else [],
                "groups": {str(col): [float(v) if pd.notna(v) else 1 for v in gn[col].values] for col in gn.columns} if not gn.empty else {},
                "long_short_nav": [float(v) if pd.notna(v) else 1 for v in ls.values] if hasattr(ls, 'values') else [],
                "spread": gd.get("spread"),
                "monotonicity": gd.get("monotonicity"),
            }
            if h == horizons[0]:
                payload["summary"]["monotonicity"] = gd.get("monotonicity")
                payload["summary"]["spread"] = gd.get("spread")

    return payload


def _make_get_factor_catalog():
    def get_factor_catalog() -> list[dict]:
        from web.backend.routers.factor import _parse_catalog
        return [{"label": f["factor_code"], "value": f["factor_code"]} for f in _parse_catalog()]
    return get_factor_catalog


class _JsonEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, pd.DataFrame):
            return obj.to_dict(orient="records")
        if isinstance(obj, pd.Series):
            return obj.tolist()
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj) if not np.isnan(obj) else None
        if isinstance(obj, (np.bool_,)):
            return bool(obj)
        return str(obj)


def _build_namespace(filters: dict, extra: dict) -> dict:
    stdout_buf = io.StringIO()

    def safe_print(*args: Any, **kwargs: Any) -> None:
        kwargs["file"] = stdout_buf
        print(*args, **kwargs)

    safe_builtins = {k: v for k, v in __builtins__.items() if k not in _BLOCKED} if isinstance(__builtins__, dict) else {k: getattr(__builtins__, k) for k in dir(__builtins__) if k not in _BLOCKED}
    safe_builtins["print"] = safe_print

    return {
        "__builtins__": safe_builtins,
        "pd": pd,
        "np": np,
        "datetime": datetime,
        "filters": filters,
        "extra": extra,
        "result": {},
        "read_matrix": _make_read_matrix(),
        "read_cache": _make_read_cache(),
        "run_factor": _make_run_factor(),
        "get_factor_catalog": _make_get_factor_catalog(),
        "_stdout": stdout_buf,
    }


def _event(type_: str, data: Any) -> str:
    payload = json.dumps({"type": type_, "data": data}, cls=_JsonEncoder, ensure_ascii=False)
    return f"data: {payload}\n\n"


async def execute_sse(code: str, filters: dict, extra: dict) -> AsyncGenerator[str, None]:
    yield _event("status", "环境就绪")

    _check_safety(code)
    ns = _build_namespace(filters, extra)

    t0 = time.monotonic()
    error: str | None = None

    def _run() -> None:
        nonlocal error
        try:
            compiled = compile(code, "<sandbox>", "exec")
            exec(compiled, ns)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout=EXEC_TIMEOUT)

    elapsed = round((time.monotonic() - t0) * 1000, 1)

    stdout_text = ns["_stdout"].getvalue()
    if stdout_text:
        for line in stdout_text.strip().split("\n"):
            yield _event("log", line)

    if thread.is_alive():
        yield _event("error", f"执行超时 ({EXEC_TIMEOUT}s)")
    elif error:
        yield _event("error", error)
    else:
        yield _event("result", ns["result"])

    yield _event("done", {"duration_ms": elapsed})
