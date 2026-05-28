"""Python code sandbox for chart source_code and controller options_code.

Pre-injected:
  pd, np, datetime, filters, extra, result
  read_matrix(name) → DataFrame
  read_cache(path)  → DataFrame / dict / str
  run_factor(code, start, end, ...) → dict (reads factor_standard artifacts; no Web-side calculation)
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
        n_groups: int = 20,
    ) -> dict:
        if horizons is None:
            horizons = [10]
        cache_key = f"{factor_code}|{start}|{end}|{horizons}|{n_groups}"
        if cache_key in _run_factor_cache:
            return _run_factor_cache[cache_key]

        from web.backend.routers.factor import _parse_catalog
        catalog = _parse_catalog()
        match = next((f for f in catalog if f.get("factor_code", "").upper() == factor_code.upper()), None)
        if not match:
            raise ValueError(f"因子 {factor_code} 不在 catalog 中")

        pipeline_cache = _resolve_factor_cache(match, factor_code)
        result = _read_pipeline_cache(pipeline_cache, factor_code, horizons, n_groups, start, end)
        _run_factor_cache[cache_key] = result
        return result
    return run_factor


def _resolve_factor_cache(match: dict, factor_code: str) -> Path:
    """Resolve standard score cache; never starts calculation from Web sandbox."""
    style = match.get("style", match.get("category", "other"))
    name = match.get("name", factor_code.lower())
    root = DATA_ROOT / "cache" / "factor" / style / name
    if (root / "score.parquet").exists():
        return root
    candidate = root / factor_code.upper()
    if (candidate / "score.parquet").exists():
        return candidate
    candidates = sorted(p for p in root.glob("*/score.parquet"))
    if len(candidates) == 1:
        return candidates[0].parent
    raise FileNotFoundError(
        f"{factor_code} 缺少标准 score cache。Web 沙盒不实时计算因子；"
        "请先通过因子页 Run 或 factor_standard CLI 生成 .data/cache/factor 产物。"
    )


def _slice_indexed(df: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.to_datetime(df.index, errors="coerce")
    df = df[~df.index.isna()].sort_index()
    if start:
        df = df[df.index >= start]
    if end:
        df = df[df.index <= end]
    return df


def _series_payload(series: pd.Series) -> dict:
    values = series.dropna()
    return {
        "dates": values.index.astype(str).tolist(),
        "values": [float(v) if pd.notna(v) else 0.0 for v in values.values],
    }


def _read_pipeline_cache(
    cache_dir: Path,
    factor_code: str,
    horizons: list[int],
    n_groups: int,
    start: str,
    end: str,
) -> dict:
    """Read factor_standard score-backtest artifacts for chart source code."""
    payload: dict[str, Any] = {"summary": {}, "coverage": {}, "ic": {}, "groups": {}}
    for idx, horizon in enumerate(horizons):
        h = int(horizon)
        out_dir = cache_dir / f"analysis_{h}d_{int(n_groups)}g"
        if not out_dir.exists():
            raise FileNotFoundError(
                f"{factor_code} 缺少标准回测产物 {out_dir.relative_to(PROJECT_ROOT)}。"
                "Web 沙盒不实时计算回测；请先通过因子页 Run 或 factor_standard CLI 生成。"
            )
        summary_path = out_dir / "summary.parquet"
        if idx == 0 and summary_path.exists():
            summary = pd.read_parquet(summary_path)
            if not summary.empty:
                payload["summary"].update(summary.iloc[0].dropna().to_dict())
        coverage_path = out_dir / "coverage.parquet"
        if idx == 0 and coverage_path.exists():
            coverage = _slice_indexed(pd.read_parquet(coverage_path), start, end)
            col = "target_coverage" if "target_coverage" in coverage.columns else coverage.columns[0]
            payload["coverage"] = _series_payload(coverage[col])
            payload["summary"]["coverage_mean"] = float(coverage[col].dropna().mean()) if len(coverage) else None
        ic_path = out_dir / "ic_series.parquet"
        if ic_path.exists():
            ic_df = _slice_indexed(pd.read_parquet(ic_path), start, end)
            col = f"ic_{h}d" if f"ic_{h}d" in ic_df.columns else ic_df.columns[0]
            ic_series = ic_df[col].dropna()
            cum_path = out_dir / "cumulative_ic.parquet"
            if cum_path.exists():
                cum_df = _slice_indexed(pd.read_parquet(cum_path), start, end)
                cum_col = f"cum_ic_{h}d" if f"cum_ic_{h}d" in cum_df.columns else cum_df.columns[0]
                cumulative = cum_df[cum_col].dropna()
            else:
                cumulative = ic_series.fillna(0).cumsum()
            payload["ic"][str(h)] = {
                **_series_payload(ic_series),
                "cumulative": [float(v) if pd.notna(v) else 0.0 for v in cumulative.values],
                "ic_mean": float(ic_series.mean()) if len(ic_series) else None,
                "ic_ir": float(ic_series.mean() / ic_series.std()) if len(ic_series) > 1 and float(ic_series.std()) else None,
            }
            if idx == 0:
                payload["summary"]["ic_mean"] = payload["ic"][str(h)]["ic_mean"]
                payload["summary"]["icir"] = payload["ic"][str(h)]["ic_ir"]
        group_path = out_dir / "group_nav.parquet"
        if group_path.exists():
            group_nav = _slice_indexed(pd.read_parquet(group_path), start, end)
            long_nav_path = out_dir / "long_nav.parquet"
            long_short_nav = []
            if long_nav_path.exists():
                long_nav = _slice_indexed(pd.read_parquet(long_nav_path), start, end)
                if "long_short_nav" in long_nav.columns:
                    long_short_nav = [float(v) if pd.notna(v) else 1.0 for v in long_nav["long_short_nav"].dropna().values]
            cols = list(group_nav.columns)
            spread = None
            if len(cols) >= 2 and len(group_nav):
                spread = float(group_nav[cols[-1]].iloc[-1] - group_nav[cols[0]].iloc[-1])
            payload["groups"][str(h)] = {
                "dates": group_nav.index.astype(str).tolist(),
                "groups": {
                    str(col): [float(v) if pd.notna(v) else 1.0 for v in group_nav[col].values]
                    for col in cols
                },
                "long_short_nav": long_short_nav,
                "spread": spread,
                "monotonicity": None,
            }
            if idx == 0:
                payload["summary"]["spread"] = spread

    for h in horizons:
        h_str = str(h)
        if h_str not in payload["ic"] and payload["ic"]:
            closest = list(payload["ic"].keys())[0]
            payload["ic"][h_str] = payload["ic"][closest]
        if h_str not in payload["groups"] and payload["groups"]:
            closest = list(payload["groups"].keys())[0]
            payload["groups"][h_str] = payload["groups"][closest]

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
