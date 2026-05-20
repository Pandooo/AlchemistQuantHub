"""FactorRunner — 因子标准计算器 (端到端装配)

把 execute_factor + ic_score + grouping_test + ir_score 串成一条流水线, 输出
FactorResult(factor_values, forward_returns, ic, groups, ir, annualized_icir, coverage_series, metrics, cache_paths)。

P1: deterministic 计算落点; LLM 不直接做计算, 必走 runner。
P3: cache 落 .data/cache/<user>_factor_<name>/<indicator>.parquet (子目录式)。
P7: forward (此 runner) → align (auto-factor:align skill) → backward (experience 沉淀)。

核心能力: 逐日计算 + 多 horizon IC + 分组净值 + 绩效统计 + Universe 路由
        + ReplayCache 命中短路 + meta.md 4 节落地。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd

from quant_core.data.universe import Universe
from quant_core.factor.cache import ReplayCache
from quant_core.factor.dependency_graph import (
    FactorDAGError,
    assert_factor_no_self_loop,
    parse_factor_spec_data_env,
)
from quant_core.factor.execute import execute_factor
from quant_core.factor.legacy import BaseFactor
from quant_core.factor.registry import FactorRegistry
from quant_core.runtime import Runner, factor_cache_dir
from quant_core.scorer import grouping_test, ic_score


@dataclass
class FactorResult:
    """因子标准计算器的输出。"""

    factor_values: pd.DataFrame
    forward_returns: dict[int, pd.DataFrame]
    ic: dict[int, dict[str, Any]]
    groups: dict[int, dict[str, Any]]
    ir: dict[int, float]
    annualized_icir: dict[int, float]
    coverage_series: pd.Series
    metrics: dict[str, Any]
    cache_paths: dict[str, str] = field(default_factory=dict)
    post_processing_results: dict[str, pd.DataFrame] = field(default_factory=dict)
    from_cache: bool = False
    run_id: str = ""
    duration_ms: int = 0

    def to_summary(self) -> dict[str, Any]:
        """轻量摘要 (不含完整序列, 用于日志 / meta.md)。"""
        coverage_mean = float(self.coverage_series.mean(skipna=True)) if len(self.coverage_series) else 0.0
        return {
            "shape": [int(self.factor_values.shape[0]), int(self.factor_values.shape[1])],
            "coverage_mean": _safe_float(coverage_mean),
            "ic_mean": {h: _safe_float(v.get("ic_mean", float("nan"))) for h, v in self.ic.items()},
            "ic_std": {h: _safe_float(v.get("ic_std", float("nan"))) for h, v in self.ic.items()},
            "ir": {h: _safe_float(v) for h, v in self.ir.items()},
            "annualized_icir": {h: _safe_float(v) for h, v in self.annualized_icir.items()},
            "group_spread": {h: _safe_float(v.get("spread", float("nan"))) for h, v in self.groups.items()},
            "monotonicity": {h: _safe_float(v.get("monotonicity", float("nan"))) for h, v in self.groups.items()},
            "metrics": dict(self.metrics),
        }


def _safe_float(value: Any) -> float | None:
    try:
        f = float(value)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


def _parse_spec_dates(spec_md_path: str | Path) -> tuple[str | None, str | None]:
    """从 SPEC.md §2.1 提取 start_date_repro / end_date_repro (YYYY-MM-DD).

    支持模式:
      - 参数表格行: `| `start_date_repro` | 日期 | ... | 2012-01-01 | ...`
      - 显式声明: `start_date_repro: 2012-01-01`
      - 中文键: `复现起始: 2012-01-01` / `回测起始: 2012-01-01`
    找不到返回 (None, None).
    """
    import re
    try:
        text = Path(spec_md_path).read_text(encoding="utf-8")
    except Exception:
        return None, None

    def _find(keys: list[str]) -> str | None:
        for key in keys:
            # markdown 表格行: `| `key` | ... | YYYY-MM-DD | ...
            pat = rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat, text)
            if m:
                return m.group(1)
            # 行内 `key: YYYY-MM-DD` / `key：YYYY-MM-DD`
            pat2 = rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat2, text)
            if m:
                return m.group(1)
            # markdown bold: **key**: YYYY-MM-DD / **key**：YYYY-MM-DD
            pat3 = rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat3, text)
            if m:
                return m.group(1)
        return None

    start = _find(["start_date_repro", "复现起始", "复现开始", "回测起始"])
    end = _find(["end_date_repro", "复现截止", "复现结束", "回测截止"])
    return start, end


class FactorRunner(Runner):
    """因子标准计算器 — Runner 子类。

    用法:
        runner = FactorRunner(user="lty", factor_name="momentum_1m")
        result = runner.run(factor=MomentumFactor, start="2020-01-01", end="2024-12-31")
        # result.factor_values / result.ic / result.ir / result.cache_paths / result.from_cache
    """

    runner_name = "factor_runner"
    version = "3.1.0"  # v3.1: 严格逐 bar (移除 oneshot 路径, 前视攻击面零)

    def __init__(
        self,
        *,
        user: str = "default",
        factor_name: str | None = None,
        close_field: str = "gild_cn_eq_stock_quote_1d_close_price",
    ) -> None:
        """FactorRunner.

        Args:
            close_field: 用于计算 forward_returns 的 close matrix 全名
                (field_registry 已弃用 2026-05-12, 直接传 matrix 名).
                默认 gild 复权前收盘价; 复权场景注入自定义 data_loader 在 close
                字段做 close_price * adj_factor.
        """
        self.user = user
        self.factor_name = factor_name
        self.close_field = close_field
        self._last_result: FactorResult | None = None

    @property
    def last_result(self) -> FactorResult | None:
        """run() 之后可取 FactorResult。"""
        return self._last_result

    def run(
        self,
        factor: type[BaseFactor] | None = None,
        *,
        start: str = "",
        end: str = "",
        ids: list[str] | None = None,
        universe: Universe | str | None = None,
        horizons: Iterable[int] = (1, 5, 20),
        n_groups: int = 10,
        save_cache: bool = False,  # ★ 2026-05-12 改默认 False (责任分离: cache 第三层由 factor_standard pipeline 负责落, FactorRunner 不再顺手落避免孤儿 cache 污染)
        data_loader: Callable[[str], pd.DataFrame] | None = None,
        replay: bool = True,
        replay_cache: ReplayCache | None = None,
        replay_data_source: str | dict | None = None,
        force: bool = False,
        spec_md_path: str | Path | None = None,
        skip_post: set[str] | None = None,
        **_: Any,
    ) -> FactorResult:
        if factor is None:
            raise ValueError("FactorRunner.run 需要 factor 参数 (BaseFactor 子类)")
        if not (isinstance(factor, type) and issubclass(factor, BaseFactor)):
            raise TypeError(
                f"FactorRunner 仅接受 BaseFactor 子类, 收到 {type(factor).__name__}"
            )
        # ★ spec_md_path 注入: start/end 空时从 SPEC §2.1 自动解析
        if (not start or not end) and spec_md_path:
            spec_start, spec_end = _parse_spec_dates(spec_md_path)
            start = start or spec_start or ""
            end = end or spec_end or ""
        if not start or not end:
            raise ValueError(
                f"FactorRunner.run 需要 start / end 日期; 当前 start={start!r} end={end!r}; "
                f"spec_md_path={spec_md_path!r} 解析失败或缺 §2.1 start_date_repro/end_date_repro"
            )

        factor_code = self._resolve_factor_code(factor)
        horizons_t = tuple(int(h) for h in horizons)
        universe_obj = self._coerce_universe(universe)
        resolved_ids = self._resolve_ids(ids, universe_obj, start, end)

        # 依赖自环检测 (轻量, 单因子): 从 SPEC.md 读 data_env, 检 cache_inputs ∩ cache_outputs
        self._validate_self_loop(factor, factor_code, spec_md_path)

        outputs_dir = factor_cache_dir(self.user, self.factor_name or factor_code)
        run_id = uuid.uuid4().hex
        start_ts = time.perf_counter()

        # ReplayCache 命中短路
        cache_obj = replay_cache if replay_cache is not None else (ReplayCache() if replay else None)
        cache_entry = None
        if cache_obj is not None:
            cache_entry = cache_obj.resolve_entry(
                factor_path=factor_code,
                factor_source=json.dumps(self._serialize_factor(factor), ensure_ascii=False, sort_keys=True),
                pool=universe_obj.pool if universe_obj else ("ids" if resolved_ids else "ALL"),
                start_date=start,
                end_date=end,
                horizon=int(horizons_t[0]),
                data_source=replay_data_source,
            )

        cached_values: pd.DataFrame | None = None
        if cache_obj is not None and cache_entry is not None and not force:
            cached_values = cache_obj.load(cache_entry)

        # 1. 计算或复用因子值
        if cached_values is not None:
            factor_values = cached_values
            from_cache = True
        else:
            factor_values = execute_factor(
                factor,
                ids=resolved_ids,
                start=start,
                end=end,
                data_loader=data_loader,
            )
            from_cache = False
            if cache_obj is not None and cache_entry is not None:
                cache_obj.save(
                    cache_entry,
                    factor_values,
                    factor_path=factor_code,
                    pool=universe_obj.pool if universe_obj else ("ids" if resolved_ids else "ALL"),
                    start_date=start,
                    end_date=end,
                    horizon=int(horizons_t[0]),
                )

        # 2. PostProcessing 管线 (逐 bar 截面后处理)
        post_steps = getattr(factor, "post_processing", ())
        post_results: dict[str, pd.DataFrame] | None = None
        if post_steps:
            from quant_core.factor.post_process import apply_post_processing
            # 对每个 bar (日期) 逐行应用后处理
            processed_rows: dict[str, dict[str, pd.Series]] = {}
            for step in sorted(post_steps, key=lambda p: p.index):
                if skip_post and step.name in skip_post:
                    continue
                processed_rows[step.name] = {}
            processed_rows["raw"] = {}
            processed_rows["final"] = {}

            for date_str in factor_values.index:
                raw_row = factor_values.loc[date_str]
                # 构造 bar_data: 各 dep 取该日期行 (后处理 field 必须已在 dependency 中声明)
                bar_data_proxy: dict[str, pd.DataFrame] = {}
                if data_loader:
                    for step in post_steps:
                        pp_field = step.params.get("field", "")
                        if pp_field and pp_field not in bar_data_proxy:
                            try:
                                full = data_loader(pp_field)
                                bar_data_proxy[pp_field] = full
                            except Exception:
                                pass
                step_results = apply_post_processing(
                    raw_row, post_steps, bar_data_proxy, skip=skip_post,
                    history=factor_values.loc[:date_str],
                )
                for name, series in step_results.items():
                    if name not in processed_rows:
                        processed_rows[name] = {}
                    processed_rows[name][date_str] = series

            # 合并为 DataFrame (每个步骤一个)
            post_results = {}
            for name, rows in processed_rows.items():
                if rows:
                    post_results[name] = pd.DataFrame(rows).T
            # 最终因子值用 "final" 版本
            if "final" in post_results and not post_results["final"].empty:
                factor_values = post_results["final"]

        # 3. 加载收盘价做未来收益矩阵 (走公共函数 compute_forward_returns, 与 ModelRunner 共用)
        from quant_core.factor.forward_returns import (
            compute_forward_returns,
            compute_single_period_return,
        )
        close = self._load_close(data_loader, ids=resolved_ids, start=start, end=end)
        single_period_return = compute_single_period_return(close)
        forward_returns: dict[int, pd.DataFrame] = compute_forward_returns(close, horizons_t)

        # 4. IC + IR + 分组
        ic_results = ic_score(factor_values, single_period_return, periods=horizons_t)
        ir_dict = {h: float(ic_results[h]["ic_ir"]) for h in horizons_t}
        # annualized_icir 与 ir 同公式 (mean/std * sqrt(252/h)), 显式 alias 兼容传统命名
        annualized_icir = dict(ir_dict)
        group_results: dict[int, dict[str, Any]] = {}
        for horizon in horizons_t:
            group_results[horizon] = grouping_test(
                factor_values,
                single_period_return,
                n_groups=n_groups,
                forward_return_period=horizon,
            )

        # 每日 coverage 序列 (有效非 NaN 比例, 以 close 提供的 universe 为分母)
        coverage_series = self._coverage_series(factor_values, close)

        duration_ms = int((time.perf_counter() - start_ts) * 1000)
        metrics = {
            "n_dates": int(factor_values.shape[0]),
            "n_symbols": int(factor_values.shape[1]),
            "horizons": list(horizons_t),
            "n_groups": int(n_groups),
            "universe": universe_obj.pool if universe_obj else None,
            "from_replay_cache": from_cache,
        }
        result = FactorResult(
            factor_values=factor_values,
            forward_returns=forward_returns,
            ic=ic_results,
            groups=group_results,
            ir=ir_dict,
            annualized_icir=annualized_icir,
            coverage_series=coverage_series,
            metrics=metrics,
            post_processing_results=post_results or {},
            from_cache=from_cache,
            run_id=run_id,
            duration_ms=duration_ms,
        )

        # 4. cache 持久化 (parquet, 子目录式) + meta.md
        if save_cache:
            result.cache_paths = self._save_cache(outputs_dir, result, factor_code)

        self._last_result = result
        return result

    # ----- 内部 -----

    def run_many(
        self,
        factors: list[type[BaseFactor]],
        *,
        score_dir: Path,
        stage: str = "research",
        start: str = "",
        end: str = "",
        ids: list[str] | None = None,
        universe: Universe | str | None = None,
        horizons: Iterable[int] = (1, 5, 20),
        n_groups: int = 10,
        spec_md_path: str | Path | None = None,
        replay: bool = True,
        force: bool = False,
        registry: FactorRegistry | None = None,
        on_factor_done: Callable[[type[BaseFactor], FactorResult], None] | None = None,
    ) -> dict[str, FactorResult]:
        """★ v2: 多因子按依赖拓扑串行执行 (单进程, 进程级并行留后续 pstarmap 升级).

        - 内部按 Dependency 拓扑排序; 上游 factor (依赖中的 factor_code) 先跑
        - 每个 factor 的 score 落 score_dir/<FACTOR_CODE>/score.parquet
        - 下游 factor 跑时, data_loader 自动从 score_dir/<UPSTREAM_FC>/ 读取
        - 上游 factor 如果是已 standard 入库的, data_loader 自动 fallback .data/cache/<cat>/<FC>/

        Args:
            factors: BaseFactor 子类列表; 含全部 research_replication + matrix_derived
            score_dir: 当前 round 的 factors 目录 (e.g. rounds/r2/factors/)
            stage: "research" (默认) / "standard" — 决定 fallback 路径
            其他: 同 run()
            on_factor_done: 每个 factor 跑完的回调 (e.g. pipeline 写 quick_check / charts / sanity_check)

        Returns:
            dict[factor_code → FactorResult]
        """
        score_dir = Path(score_dir)
        score_dir.mkdir(parents=True, exist_ok=True)
        if registry is None:
            registry = FactorRegistry().discover()
        # 拓扑分层
        layers = topological_layers(factors, registry=registry)
        # data_loader (复用同一个, 内部缓存 registry; local_factor_codes 含本次全部, 必走 score_dir)
        local_codes = {f.factor_code for f in factors}
        loader = make_loader(
            stage=stage, score_dir=score_dir,
            registry=registry, local_factor_codes=local_codes,
        )

        results: dict[str, FactorResult] = {}
        for layer_idx, layer in enumerate(layers):
            for cls in layer:
                fc = cls.factor_code
                # 跑单 factor
                result = self.run(
                    factor=cls,
                    start=start, end=end,
                    ids=ids, universe=universe,
                    horizons=horizons, n_groups=n_groups,
                    save_cache=False,                  # cache 由调用方决定 (score_dir 自行落)
                    data_loader=loader,                 # ★ v2 loader
                    replay=replay, force=force,
                    spec_md_path=spec_md_path,
                )
                # 落 score 到 score_dir/<FC>/score.parquet
                fc_dir = score_dir / fc
                fc_dir.mkdir(parents=True, exist_ok=True)
                result.factor_values.to_parquet(fc_dir / "score.parquet")
                results[fc] = result
                if on_factor_done is not None:
                    on_factor_done(cls, result)
        return results

    def _resolve_factor_code(self, factor: type[BaseFactor]) -> str:
        return factor.factor_code or factor.__name__

    def _serialize_factor(self, factor: type[BaseFactor]) -> dict[str, Any]:
        meta = factor.metadata()
        definition = factor.definition()
        try:
            calc_source = inspect.getsource(factor.calc)
            class_source = inspect.getsource(factor)
        except (OSError, TypeError):
            calc_source = ""
            class_source = ""
        return {
            "type": "basefactor",
            "metadata": meta.__dict__,
            "dependencies": [
                {
                    "field": d.field,
                    "window": d.window,
                    "pit_anchor": d.pit_anchor,
                    "as_industry_dummy": d.as_industry_dummy,
                    "sparse_ffill": d.sparse_ffill,
                    "intraday_1min": d.intraday_1min,
                }
                for d in definition.dependencies
            ],
            "class_source_sha256": hashlib.sha256(class_source.encode("utf-8")).hexdigest(),
            "calc_source_sha256": hashlib.sha256(calc_source.encode("utf-8")).hexdigest(),
        }

    def _validate_self_loop(
        self,
        factor: type[BaseFactor],
        factor_code: str,
        spec_md_path: str | Path | None,
    ) -> None:
        """轻量自环检测: 从 SPEC.md 读 cache_inputs/outputs, 检 ∩ == ∅。

        - SPEC.md 缺失或没有 data_env: 静默通过 (无依赖声明)
        - cache_inputs ∩ cache_outputs ≠ ∅: 抛 FactorDAGError
        """
        # 自动探测同目录 SPEC.md (factor.py 是 module __file__)
        spec_path: Path | None = None
        if spec_md_path:
            spec_path = Path(spec_md_path)
        else:
            module_file = getattr(factor, "__module__", None)
            import sys
            mod = sys.modules.get(module_file) if module_file else None
            if mod is not None and getattr(mod, "__file__", None):
                candidate = Path(mod.__file__).parent / "SPEC.md"
                if candidate.exists():
                    spec_path = candidate

        if spec_path is None or not spec_path.exists():
            return  # 无 SPEC.md, 不做检测

        data_env = parse_factor_spec_data_env(str(spec_path))
        cache_inputs_raw = data_env.get("cache_inputs") or []
        cache_outputs_raw = data_env.get("cache_outputs") or []
        if not cache_inputs_raw and not cache_outputs_raw:
            return  # 无 cache 声明, 跳过

        from quant_core.factor.dependency_graph import _cache_paths_to_refs

        cache_inputs = _cache_paths_to_refs(cache_inputs_raw, default_user=self.user)
        cache_outputs = _cache_paths_to_refs(cache_outputs_raw, default_user=self.user)
        assert_factor_no_self_loop(
            user=self.user,
            factor_name=self.factor_name or factor_code,
            cache_inputs=cache_inputs,
            cache_outputs=cache_outputs,
        )

    def _coerce_universe(self, universe: Universe | str | None) -> Universe | None:
        if universe is None:
            return None
        if isinstance(universe, Universe):
            return universe
        # 字符串路径
        pool = str(universe).lower()
        if pool in {"hs300", "csi300"}:
            return Universe.hs300()
        if pool in {"csi500"}:
            return Universe.csi500()
        if pool in {"csi1000"}:
            return Universe.csi1000()
        if pool in {"all", "all_market", "all_data"}:
            return Universe.all_market()
        raise ValueError(
            f"未知 universe 关键字: {universe!r}; 支持 hs300 / csi500 / csi1000 / all_market 或传 Universe 实例"
        )

    def _resolve_ids(
        self,
        ids: list[str] | None,
        universe: Universe | None,
        start: str,
        end: str,
    ) -> list[str] | None:
        """ids 与 universe 二选一; universe 时取期间内所有日期成员的并集。"""
        if ids and universe:
            raise ValueError("ids 与 universe 二选一, 不能同时给")
        if universe is None:
            return list(ids) if ids else None
        if universe.pool == "all_market":
            return None  # 全市场
        if universe.pool == "custom":
            return list(universe.members)
        # 标准池: 取 [start, end] 内每日成员的并集 (后续按日做更细粒度)
        try:
            dates = pd.date_range(start, end, freq="B").strftime("%Y-%m-%d").tolist()
        except Exception:  # noqa: BLE001
            dates = [start, end]
        members_by_date = universe.members_for_dates(dates)
        union = sorted({s for syms in members_by_date.values() for s in syms})
        return union or None

    @staticmethod
    def _coverage_series(factor_values: pd.DataFrame, close: pd.DataFrame) -> pd.Series:
        """每日 coverage = (factor 非 NaN 且 close 非 NaN 的 symbol 数) / (close 非 NaN 的 symbol 数)。

        以 close 提供的 universe 为分母, 反映"应该有因子值的资产里实际算到了多少"。
        """
        if factor_values.empty:
            return pd.Series(dtype=float, name="coverage")
        close_on_dates = close.reindex(index=factor_values.index, columns=factor_values.columns)
        universe_mask = close_on_dates.notna()
        denominator = universe_mask.sum(axis=1).astype(float)
        valid = (factor_values.notna() & universe_mask).sum(axis=1).astype(float)
        coverage = valid.divide(denominator).where(denominator > 0).fillna(0.0)
        coverage.name = "coverage"
        coverage.index.name = "date"
        return coverage.round(4)

    def _load_close(
        self,
        data_loader: Callable[[str], pd.DataFrame] | None,
        *,
        ids: list[str] | None,
        start: str,
        end: str,
    ) -> pd.DataFrame:
        if data_loader is not None:
            df = data_loader(self.close_field)
        else:
            from quant_core.data.adapter.matrix_query import MatrixAdapter
            # ★ field_registry 已弃用: close_field 直接是 matrix 全名
            df = MatrixAdapter().get_matrix(self.close_field, warn_stale=False)
        df = df.copy()
        # ★ 双 index 处理: MultiIndex(ann_date, biz_date) → 扁平化
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df.reset_index(level="ann_date", drop=True)
            df = df[~df.index.duplicated(keep="last")]
        from quant_core.factor.execute import _normalize_date_index, _normalize_symbol_columns
        _normalize_date_index(df)
        _normalize_symbol_columns(df)
        df = df.sort_index().sort_index(axis=1)
        if ids:
            df = df.reindex(columns=ids)
        if start:
            df = df.loc[df.index >= str(start)]
        if end:
            df = df.loc[df.index <= str(end)]
        return df

    def _save_cache(
        self,
        out_dir: Path,
        result: FactorResult,
        factor_code: str,
    ) -> dict[str, str]:
        out_dir.mkdir(parents=True, exist_ok=True)
        paths: dict[str, str] = {}

        # 主结果
        score_path = out_dir / "score.parquet"
        result.factor_values.to_parquet(score_path)
        paths["score"] = str(score_path)

        # IC 序列 (按 horizon 合并)
        ic_frame_data: dict[str, pd.Series] = {}
        for horizon, payload in result.ic.items():
            ic_frame_data[f"ic_{horizon}d"] = payload["ic_series"]
        if ic_frame_data:
            ic_path = out_dir / "ic.parquet"
            pd.DataFrame(ic_frame_data).to_parquet(ic_path)
            paths["ic"] = str(ic_path)

        # 分组净值 (按 horizon 分文件)
        for horizon, payload in result.groups.items():
            navs: pd.DataFrame = payload["group_navs"]
            group_path = out_dir / f"groups_{horizon}d.parquet"
            navs.to_parquet(group_path)
            paths[f"groups_{horizon}d"] = str(group_path)

        # 每日 coverage 序列
        if len(result.coverage_series):
            cov_path = out_dir / "coverage.parquet"
            result.coverage_series.to_frame().to_parquet(cov_path)
            paths["coverage"] = str(cov_path)

        # 机读 meta.json
        meta_payload = {
            "factor_code": factor_code,
            "user": self.user,
            "factor_name": self.factor_name or factor_code,
            "from_replay_cache": result.from_cache,
            "summary": result.to_summary(),
        }
        meta_json_path = out_dir / "meta.json"
        meta_json_path.write_text(
            json.dumps(meta_payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        paths["meta"] = str(meta_json_path)

        # 人读 meta.md (4 节: 元信息 / 数据 / 指标 / 时间戳)
        meta_md_path = out_dir / "meta.md"
        meta_md_path.write_text(self._render_meta_md(factor_code, result), encoding="utf-8")
        paths["meta_md"] = str(meta_md_path)

        return paths

    def _render_meta_md(self, factor_code: str, result: FactorResult) -> str:
        summary = result.to_summary()
        rows, cols = summary["shape"]
        deps = []
        try:
            # 从 factor_values 列推不出依赖, 这里只能由调用方在 metrics 注入; 留空
            pass
        except Exception:  # noqa: BLE001
            pass
        lines: list[str] = []
        lines.append(f"# {self.user} · {self.factor_name or factor_code}")
        lines.append("")
        lines.append("## 1. 元信息")
        lines.append("")
        lines.append(f"- factor_code: `{factor_code}`")
        lines.append(f"- user: `{self.user}`")
        lines.append(f"- factor_name: `{self.factor_name or factor_code}`")
        lines.append(f"- runner: `factor_runner` v{self.version}")
        lines.append(f"- from_replay_cache: `{result.from_cache}`")
        lines.append("")
        lines.append("## 2. 数据规模")
        lines.append("")
        lines.append(f"- universe: `{summary['metrics'].get('universe')}`")
        lines.append(f"- n_dates × n_symbols: `{rows} × {cols}`")
        lines.append("")
        lines.append("## 3. 指标摘要")
        lines.append("")
        lines.append(f"- coverage_mean: `{_fmt(summary.get('coverage_mean'))}`")
        lines.append("")
        lines.append("| horizon | IC mean | IC std | IR | annualized_icir | group spread | monotonicity |")
        lines.append("|---|---|---|---|---|---|---|")
        for h in summary["ic_mean"]:
            lines.append(
                f"| {h}d | {_fmt(summary['ic_mean'].get(h))} | {_fmt(summary['ic_std'].get(h))} | "
                f"{_fmt(summary['ir'].get(h))} | {_fmt(summary['annualized_icir'].get(h))} | "
                f"{_fmt(summary['group_spread'].get(h))} | {_fmt(summary['monotonicity'].get(h))} |"
            )
        lines.append("")
        lines.append("## 4. 时间戳")
        lines.append("")
        lines.append(f"- saved_at: `{datetime.now().isoformat(timespec='seconds')}`")
        lines.append(f"- run_id: `{result.run_id}`")
        lines.append(f"- duration_ms: `{result.duration_ms}`")
        lines.append("")
        return "\n".join(lines)


def _fmt(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.4f}"


# ───────────────────────────────────────────────────────────────
# v2: data_loader 工厂 + 多因子拓扑跑 (run_many)
# ───────────────────────────────────────────────────────────────


def make_loader(
    *,
    stage: str = "research",
    score_dir: Path | None = None,
    registry: FactorRegistry | None = None,
    local_factor_codes: set[str] | None = None,
) -> Callable[[str], pd.DataFrame]:
    """data_loader v2 — 自动识别 factor_code vs matrix 名.

    Args:
        stage: "research" — 优先读 score_dir/<FC>/score.parquet, fallback .data/cache/<cat>/<FC>/
               "standard" — 仅读 .data/cache/<cat>/<FC>/score.parquet
        score_dir: research 阶段的 rounds/r[N]/factors/ 路径 (research 必填, standard 忽略)
        registry: 注入 FactorRegistry, 不传则自动 discover
        local_factor_codes: 本次 run_many 内的 factor codes — 这些 factor 必然走 score_dir
                            (不查 FactorRegistry, 也不读 cache; 因为本次正在跑, 未入 registry)

    Q6 优先级: local_factor_codes > FactorRegistry > MatrixCatalog (always);
              命中 factor_code 后, research 优先 rounds, standard 仅 cache.
    """
    from quant_core.data.adapter.matrix_query import MatrixAdapter
    if registry is None:
        registry = FactorRegistry().discover()
    reg = registry
    adapter = MatrixAdapter()
    local_codes = local_factor_codes or set()

    def loader(field: str) -> pd.DataFrame:
        # 1. 本次 run_many 内 factor (临时, 必走 score_dir)
        if field in local_codes:
            if score_dir is None:
                raise ValueError(
                    f"local factor {field!r} 但 score_dir=None"
                )
            round_path = Path(score_dir) / field / "score.parquet"
            if not round_path.exists():
                raise FileNotFoundError(
                    f"local factor {field!r} score 不存在: {round_path}; "
                    f"上游 factor 应在拓扑顺序中先跑 (run_many 内部 bug)"
                )
            return pd.read_parquet(round_path)
        # 2. FactorRegistry (跨项目 factor)
        try:
            entry = reg.get(field)
        except KeyError:
            entry = None
        if entry is not None:
            # research 阶段优先 rounds, fallback cache
            if stage == "research":
                if score_dir is not None:
                    round_path = Path(score_dir) / field / "score.parquet"
                    if round_path.exists():
                        return pd.read_parquet(round_path)
                cache_path = entry.cache_dir / "score.parquet"
                if cache_path.exists():
                    return pd.read_parquet(cache_path)
                raise FileNotFoundError(
                    f"factor {field!r} score 不存在: 既不在 rounds 也不在 cache ({entry.cache_dir})"
                )
            else:  # standard
                cache_path = entry.cache_dir / "score.parquet"
                if not cache_path.exists():
                    raise FileNotFoundError(
                        f"factor {field!r} cache 不存在: {cache_path} (standard 阶段不读 rounds)"
                    )
                return pd.read_parquet(cache_path)
        # 3. 否则 MatrixCatalog
        return adapter.get_matrix(field, warn_stale=False)
    return loader


def topological_layers(
    factors: list[type[BaseFactor]],
    *,
    registry: FactorRegistry | None = None,
) -> list[list[type[BaseFactor]]]:
    """对 factor 列表按 Dependency 拓扑排序, 返回分层列表 (同层无依赖关系, 可并行).

    Dependency.field 是 factor_code 时, 视为 factor 依赖; 是 matrix 名时视为叶子 (matrix 不在 DAG 内).

    Raises:
        FactorDAGError: 检测到环 / 自依赖
        KeyError: 引用了不在 factors 中的 factor_code (上游未提供)
    """
    if not factors:
        return []
    if registry is None:
        registry = FactorRegistry().discover()
    code_to_cls = {f.factor_code: f for f in factors}
    # 检 factor_code 内部唯一
    if len(code_to_cls) != len(factors):
        from collections import Counter
        dups = [k for k, v in Counter(f.factor_code for f in factors).items() if v > 1]
        raise ValueError(f"factor 列表 factor_code 重复: {dups}")

    # 建 DAG: factor → upstream factors (按 Dependency)
    edges: dict[str, set[str]] = {code: set() for code in code_to_cls}
    for cls in factors:
        defn = cls.definition()
        for dep in defn.dependencies:
            field = dep.field
            # 是 factor 依赖 (本组内 or FactorRegistry 全局已注册) → 加边
            if field in code_to_cls:
                if field == cls.factor_code:
                    raise FactorDAGError(f"{cls.factor_code} 自依赖")
                edges[cls.factor_code].add(field)
            # 否则视为 matrix 依赖 (叶子), 不加边
            # 注意: 如果 field 是 FactorRegistry 注册的但不在本组内 — 视为外部已就绪
            #       (research 期已有 cache, 或 standard 期已入库), 不阻塞本次跑

    # 拓扑排序 — Kahn 算法分层
    in_degree: dict[str, int] = {code: 0 for code in code_to_cls}
    reverse: dict[str, set[str]] = {code: set() for code in code_to_cls}
    for code, upstreams in edges.items():
        in_degree[code] = len(upstreams)
        for up in upstreams:
            reverse[up].add(code)

    layers: list[list[type[BaseFactor]]] = []
    remaining = dict(in_degree)
    while remaining:
        current_layer = [code for code, deg in remaining.items() if deg == 0]
        if not current_layer:
            cycle_nodes = list(remaining)
            raise FactorDAGError(f"factor 依赖图存在环: {cycle_nodes}")
        layers.append([code_to_cls[c] for c in sorted(current_layer)])
        for code in current_layer:
            del remaining[code]
            for down in reverse[code]:
                if down in remaining:
                    remaining[down] -= 1
    return layers
