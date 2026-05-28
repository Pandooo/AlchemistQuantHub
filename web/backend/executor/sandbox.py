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

        # 对齐 pipeline cache 路径: .data/cache/factor/{style}/{name}/
        style = match.get("style", match.get("category", "other"))
        name = match.get("name", factor_code.lower())
        pipeline_cache = DATA_ROOT / "cache" / "factor" / style / name

        # 如果 pipeline cache 不存在, 通过 pipeline.init_factor 初始化
        if not (pipeline_cache / "score.parquet").exists():
            print(f"[run_factor] cache 不存在, 初始化 {factor_code} via pipeline.init_factor")
            try:
                from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
                pipe = FactorStandardPipeline()
                init_result = pipe.init_factor(factor_code, time_strategy="latest")
                print(f"[run_factor] init_factor: {init_result.get('status')}")
                if init_result.get("status") == "failed":
                    raise ValueError(f"init_factor 失败: {init_result.get('error')}")
            except ImportError:
                print("[run_factor] pipeline 不可用, 直接跑 FactorRunner")

        # 从 pipeline cache 读取 (如果刚初始化完就有了)
        if (pipeline_cache / "score.parquet").exists():
            result = _read_pipeline_cache(pipeline_cache, factor_code, horizons, n_groups, start, end)
            _run_factor_cache[cache_key] = result
            return result

        # fallback: 直接跑 FactorRunner (不落 pipeline cache)
        from quant_core.factor.factor_class_registry import load_factor_classes
        from quant_core.factor.runner import FactorRunner
        from quant_core.factor.backtest import analyze_factor_scores

        path = PROJECT_ROOT / match["standard_path"] / "factor.py"
        classes = load_factor_classes(str(path))
        if not classes:
            raise ValueError(f"因子文件中未找到 BaseFactor 子类: {path}")

        cls = classes[0]
        runner = FactorRunner(user="web", factor_name=factor_code.lower())
        score_result = runner.run(factor=cls, start=start, end=end)
        close = runner.load_close(
            ids=list(score_result.factor_values.columns),
            start=start,
            end="",
        )
        target_universe = runner.load_target_universe_frame(
            score_result.universe_context,
            score_result.factor_values.index,
            columns=score_result.factor_values.columns,
        )
        result = analyze_factor_scores(
            score_result.factor_values,
            close,
            horizons=tuple(horizons),
            n_groups=n_groups,
            target_universe=target_universe,
            close_field=runner.close_field,
            adj_factor_field=runner.adj_factor_field,
        )
        serialized = _serialize_result(result, horizons)
        _run_factor_cache[cache_key] = serialized
        return serialized
    return run_factor


def _read_pipeline_cache(
    cache_dir: Path,
    factor_code: str,
    horizons: list[int],
    n_groups: int,
    start: str,
    end: str,
) -> dict:
    """从 pipeline cache 目录读取产物, 转为与 _serialize_result 一致的 dict 结构."""
    payload: dict[str, Any] = {"summary": {}, "coverage": {}, "ic": {}, "groups": {}}

    # score.parquet → factor_values
    score_path = cache_dir / "score.parquet"
    factor_values = pd.read_parquet(str(score_path))
    if start:
        factor_values = factor_values[factor_values.index >= start]
    if end:
        factor_values = factor_values[factor_values.index <= end]

    # 覆盖率
    coverage = factor_values.notna().mean(axis=1)
    payload["coverage"] = {"dates": coverage.index.astype(str).tolist(), "values": coverage.values.tolist()}
    payload["summary"]["coverage_mean"] = float(coverage.mean())

    # 从 cache 读 IC (如果有)
    ic_path = cache_dir / "ic.parquet"
    if ic_path.exists():
        ic_df = pd.read_parquet(str(ic_path))
        if start:
            ic_df = ic_df[ic_df.index >= start]
        if end:
            ic_df = ic_df[ic_df.index <= end]
        for col in ic_df.columns:
            h_str = col.replace("ic_", "").replace("d", "")
            ic_series = ic_df[col].dropna()
            cumulative = ic_series.cumsum()
            payload["ic"][h_str] = {
                "dates": ic_series.index.astype(str).tolist(),
                "values": [float(v) if pd.notna(v) else 0 for v in ic_series.values],
                "cumulative": [float(v) if pd.notna(v) else 0 for v in cumulative.values],
                "ic_mean": float(ic_series.mean()) if len(ic_series) else None,
                "ic_ir": float(ic_series.mean() / ic_series.std()) if len(ic_series) > 1 else None,
            }
            if not payload["summary"].get("ic_mean"):
                payload["summary"]["ic_mean"] = payload["ic"][h_str]["ic_mean"]
                payload["summary"]["icir"] = payload["ic"][h_str]["ic_ir"]

    # 从 cache 读分组净值 (如果有)
    groups_path = cache_dir / "groups.parquet"
    if groups_path.exists():
        gn = pd.read_parquet(str(groups_path))
        if start:
            gn = gn[gn.index >= start]
        if end:
            gn = gn[gn.index <= end]
        # 构造多空净值 (Q1 - Qn)
        cols = sorted(gn.columns, key=lambda c: int(c) if str(c).isdigit() else 0)
        ls_nav = (gn[cols[0]] - gn[cols[-1]]).cumsum() + 1 if len(cols) >= 2 else pd.Series(dtype=float)

        h_str = "21"  # pipeline 默认 horizon
        payload["groups"][h_str] = {
            "dates": gn.index.astype(str).tolist(),
            "groups": {str(col): [float(v) if pd.notna(v) else 1 for v in gn[col].values] for col in gn.columns},
            "long_short_nav": [float(v) if pd.notna(v) else 1 for v in ls_nav.values] if hasattr(ls_nav, 'values') and len(ls_nav) else [],
            "spread": float(gn[cols[0]].iloc[-1] - gn[cols[-1]].iloc[-1]) if len(cols) >= 2 and len(gn) else None,
            "monotonicity": None,
        }

    # 如果 IC 或 groups 缺失, 从 score 实时计算
    if not payload["ic"] or not payload["groups"]:
        try:
            from quant_core.scorer.ic_scorer import ic_score
            from quant_core.scorer.grouping_scorer import grouping_test
            from quant_core.data.adapter.matrix_query import MatrixAdapter

            adapter = MatrixAdapter()
            close_candidates = [
                "gild_cn_eq_stock_quote_1d_close_price",
                "ricequant_cn_eq_stock_quote_1d_close",
            ]
            returns_df = None
            for cand in close_candidates:
                try:
                    close = adapter.get_matrix(cand)
                    returns_df = close.pct_change().iloc[1:]
                    break
                except Exception:
                    continue

            if returns_df is not None:
                # 统一列名格式 (score 可能带 .SZ/.SH 后缀, close 可能不带)
                score_cols = set(factor_values.columns)
                ret_cols = set(returns_df.columns)
                if not (score_cols & ret_cols):
                    stripped = {c.split(".")[0]: c for c in score_cols}
                    rename_map = {rc: stripped[rc] for rc in ret_cols if rc in stripped}
                    if rename_map:
                        returns_df = returns_df.rename(columns=rename_map)

                if not payload["ic"]:
                    ic_result = ic_score(factor_values, returns_df, periods=horizons)
                    for h in horizons:
                        h_data = ic_result.get(h, {})
                        ic_s = h_data.get("ic_series", pd.Series(dtype=float))
                        cum = ic_s.cumsum()
                        payload["ic"][str(h)] = {
                            "dates": ic_s.index.astype(str).tolist(),
                            "values": [float(v) if pd.notna(v) else 0 for v in ic_s.values],
                            "cumulative": [float(v) if pd.notna(v) else 0 for v in cum.values],
                            "ic_mean": h_data.get("ic_mean"),
                            "ic_ir": h_data.get("ic_ir"),
                        }
                    payload["summary"]["ic_mean"] = ic_result.get(horizons[0], {}).get("ic_mean")
                    payload["summary"]["icir"] = ic_result.get(horizons[0], {}).get("ic_ir")

                if not payload["groups"]:
                    for h in horizons:
                        g = grouping_test(factor_values, returns_df, n_groups=n_groups, forward_return_period=h)
                        gn = g.get("group_navs", pd.DataFrame())
                        ls = g.get("long_short_nav", pd.Series(dtype=float))
                        payload["groups"][str(h)] = {
                            "dates": gn.index.astype(str).tolist(),
                            "groups": {str(c): [float(v) if pd.notna(v) else 1 for v in gn[c].values] for c in gn.columns},
                            "long_short_nav": [float(v) if pd.notna(v) else 1 for v in ls.values] if hasattr(ls, 'values') else [],
                            "spread": g.get("spread"),
                            "monotonicity": g.get("monotonicity"),
                        }
                    payload["summary"]["monotonicity"] = payload["groups"].get(str(horizons[0]), {}).get("monotonicity")
        except Exception as e:
            print(f"[run_factor] 实时补算 IC/groups 失败: {e}")

    # 如果请求的 horizon 不在 cache 中, 用最接近的替代
    for h in horizons:
        h_str = str(h)
        if h_str not in payload["ic"] and payload["ic"]:
            closest = list(payload["ic"].keys())[0]
            payload["ic"][h_str] = payload["ic"][closest]
        if h_str not in payload["groups"] and payload["groups"]:
            closest = list(payload["groups"].keys())[0]
            payload["groups"][h_str] = payload["groups"][closest]

    return payload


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
