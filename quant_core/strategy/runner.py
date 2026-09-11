"""StrategyRunner — 策略回测调度器 (对标 FactorRunner)

编排层: 解析 SPEC 参数 → 调 prepare() → 委托 RQAlphaPlusRunner → 包装 StrategyResult.

层次:
- StrategyRunner (本模块) — 编排, 对标 FactorRunner
- RQAlphaPlusRunner (rqalpha_runner.py) — 低级引擎, 对标 execute_factor

用法:
    from quant_core.strategy import StrategyRunner
    result = StrategyRunner().run(MyStrategy, spec_md_path="SPEC.md")
"""

from __future__ import annotations

import ast
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.rqalpha_runner import BacktestResult, RQAlphaPlusRunner
from quant_core.strategy.strategy_base import StrategyBase


class _PlanCarrier:
    """把策略实例的目标持仓事件流交给 LightBacktestPlanEngine (保留 strategy_code 供结果包装)。"""

    def __init__(self, instance: Any, plan: Any) -> None:
        self.strategy_code = getattr(instance, "strategy_code", type(instance).__name__)
        self.holding_plan = plan
        self.source = instance


@dataclass
class StrategyResult:
    """策略回测产物 — 包装 BacktestResult + 扩展指标."""

    backtest_result: BacktestResult
    strategy_code: str
    metrics: dict[str, Any] = field(default_factory=dict)
    run_id: str = ""
    duration_ms: int = 0

    @property
    def nav(self) -> NavFrame:
        return self.backtest_result.nav

    @property
    def portfolio(self) -> pd.DataFrame:
        return self.backtest_result.portfolio

    @property
    def summary(self) -> dict[str, Any]:
        return self.backtest_result.summary

    @property
    def positions(self) -> pd.DataFrame:
        return self.backtest_result.positions

    @property
    def trades(self) -> pd.DataFrame:
        return self.backtest_result.trades


class StrategyRunner:
    """策略回测调度器.

    Flow:
    1. _parse_spec_params(spec_md_path) → 填充 dates/cash/benchmark/universe/constraints
    2. strategy_instance = strategy()
    3. strategy_instance.prepare(context_dict)
    4. RQAlphaPlusRunner().run(strategy_instance, ...)
    5. 包装 StrategyResult + 扩展指标
    """

    runner_name = "strategy_runner"

    def run(
        self,
        strategy: type[StrategyBase],
        *,
        spec_md_path: str | Path | None = None,
        start_date: str = "",
        end_date: str = "",
        initial_cash: float = 0,
        benchmark: str | None = None,
        universe: list[str] | None = None,
        constraints: Any = None,
        # RQAlphaPlusRunner 透传
        frequency: str = "1d",
        matching_type: str = "current_bar",
        slippage_model: str = "PriceRatioSlippage",
        single_side_cost: float | None = None,
        use_flat_rate_cost: bool = True,
        commission_multiplier: float = 1.0,
        tax_multiplier: float = 1.0,
        stock_t1: bool = True,
        log_level: str = "error",
        matrix_root: str | None = None,
        stock_fields: dict | None = None,
        index_fields: dict | None = None,
        extra_config: dict | None = None,
        extra_mods: dict | None = None,
        engine: str = "rqalpha",
        **extra: Any,
    ) -> StrategyResult:
        """跑一次策略回测.

        engine : "rqalpha" (默认, 事件驱动逐单撮合) | "lightbacktest" (quant_core.lightbacktest 向量化轻量引擎)。
            lightbacktest 只执行**目标持仓**: 策略实例 prepare() 后必须提供 ``holding_plan`` 属性或
            ``holding_plan()`` 方法 (返回 quant_core.strategy.HoldingPlan); 纯 handle_bar 策略会明确报错。

        Parameters
        ----------
        strategy : type[StrategyBase]
            策略类 (非实例). Runner 内部实例化并调用 prepare().
        spec_md_path : 可选, SPEC.md 路径. 自动提取 SPEC.5/6/7/9 参数填充缺省值.
        start_date / end_date : 回测区间 (空字符串时从 SPEC 提取).
        initial_cash : 初始资金 (0 时从 SPEC 提取, 默认 1_000_000).
        benchmark : 基准 obid.
        universe : 限定加载的 obid 列表.
        constraints : BacktestConstraints | dict | None.
        """
        run_id = uuid.uuid4().hex[:12]
        t0 = time.time()

        # 1. 解析 SPEC 参数
        spec_params: dict[str, Any] = {}
        if spec_md_path:
            spec_params = _parse_spec_params(Path(spec_md_path))

        # 2. 合并: 显式参数 > SPEC 参数 > 默认值
        start_date = start_date or spec_params.get("start_date", "2020-01-01")
        end_date = end_date or spec_params.get("end_date", "2024-12-31")
        initial_cash = initial_cash or spec_params.get("initial_cash", 1_000_000)
        benchmark = benchmark if benchmark is not None else spec_params.get("benchmark")
        if universe is None:
            universe = spec_params.get("universe")
        if constraints is None:
            constraints = spec_params.get("constraints") or _resolve_constraints(
                spec_params.get("constraints_mode")
            )
        if stock_fields is None:
            stock_fields = spec_params.get("stock_fields")
        if index_fields is None:
            index_fields = spec_params.get("index_fields")
        if index_fields is None and benchmark:
            index_fields = _auto_discover_index_fields(benchmark, matrix_root)
        frequency = frequency if frequency != "1d" else spec_params.get("frequency", "1d")
        matching_type = (
            matching_type if matching_type != "current_bar"
            else spec_params.get("matching_type", "current_bar")
        )
        if commission_multiplier == 1.0 and "commission_multiplier" in spec_params:
            commission_multiplier = spec_params["commission_multiplier"]
        if tax_multiplier == 1.0 and "tax_multiplier" in spec_params:
            tax_multiplier = spec_params["tax_multiplier"]
        if extra_mods is None and "extra_mods" in spec_params:
            extra_mods = spec_params["extra_mods"]
        elif extra_mods is not None and "extra_mods" in spec_params:
            merged = dict(spec_params["extra_mods"])
            for k, v in extra_mods.items():
                merged.setdefault(k, {}).update(v)
            extra_mods = merged

        # 3. 实例化策略 + prepare()
        instance = strategy()
        prepare_context = {
            "spec_params": {
                **spec_params,
                "start_date": start_date,
                "end_date": end_date,
                "initial_cash": initial_cash,
                "benchmark": benchmark,
                "universe": universe,
                "constraints": constraints,
            },
            "matrix_root": matrix_root,
        }
        instance.prepare(prepare_context)

        # prepare() 可能设置 universe
        if universe is None and hasattr(instance, "_universe_obids"):
            universe = instance._universe_obids

        # 3b. benchmark 可用性前置检查 — rqalpha 内部吞掉 benchmark 缺失异常导致空结果
        if benchmark:
            _bench_ok = False
            if index_fields:
                # 显式 index_fields → 通过 MatrixAdapter 检查 routed matrix 是否存在
                from quant_core.data.matrix import MatrixAdapter as _MatrixAdapter

                _adapter = _MatrixAdapter(
                    matrix_root=Path(matrix_root or ".data/matrix"),
                    auto_update=False,
                )
                _bench_ok = any(_adapter.exists(v) for v in index_fields.values())
            else:
                # 无显式 index_fields → 依赖 auto_discover 结果
                _discovered = _auto_discover_index_fields(benchmark, matrix_root)
                _bench_ok = _discovered is not None
                if _discovered:
                    index_fields = _discovered
            if not _bench_ok:
                import logging as _lg
                _lg.getLogger(__name__).warning(
                    "Benchmark %s 对应的 index matrix 不可用, 降级为 benchmark=None", benchmark
                )
                benchmark = None

        # 4. 引擎执行 (rqalpha 事件驱动 / lightbacktest 目标持仓向量化)
        engine_name = str(engine or "rqalpha").strip().lower()

        def _carry_plan(inst: Any) -> Any:
            from quant_core.strategy.holding_plan import HoldingPlan

            plan_attr = getattr(inst, "holding_plan", None)
            plan = plan_attr() if callable(plan_attr) and not isinstance(plan_attr, HoldingPlan) else plan_attr
            if not isinstance(plan, HoldingPlan):
                raise TypeError(
                    f"engine=lightbacktest 需要策略 {inst.strategy_code} 在 prepare() 后提供 holding_plan "
                    "(HoldingPlan 目标持仓事件流); 事件驱动 handle_bar 策略请用 engine=rqalpha"
                )
            return _PlanCarrier(inst, plan)

        if engine_name == "lightbacktest":
            from quant_core.lightbacktest.plan_engine import LightBacktestPlanEngine

            instance = _carry_plan(instance)
            engine = LightBacktestPlanEngine()
        elif engine_name == "rqalpha":
            engine = RQAlphaPlusRunner()
        else:
            raise ValueError(f"未知回测引擎 {engine!r}; 可选 rqalpha / lightbacktest")
        run_kwargs = dict(
            start_date=start_date,
            end_date=end_date,
            initial_cash=float(initial_cash),
            benchmark=benchmark,
            universe=universe,
            constraints=constraints,
            frequency=frequency,
            matching_type=matching_type,
            slippage_model=slippage_model,
            single_side_cost=single_side_cost,
            use_flat_rate_cost=use_flat_rate_cost,
            commission_multiplier=commission_multiplier,
            tax_multiplier=tax_multiplier,
            stock_t1=stock_t1,
            log_level=log_level,
            matrix_root=matrix_root,
            stock_fields=stock_fields,
            index_fields=index_fields,
            extra_config=extra_config,
            extra_mods=extra_mods,
        )
        try:
            backtest_result = engine.run(instance, **run_kwargs)
        except RuntimeError as e:
            if benchmark and "benchmark" in str(e).lower():
                import logging
                logging.getLogger(__name__).warning(
                    "Benchmark %s 不可用, 降级为 benchmark=None 重跑: %s",
                    benchmark, e,
                )
                run_kwargs["benchmark"] = None
                instance = strategy()
                instance.prepare(prepare_context)
                if engine_name == "lightbacktest":
                    instance = _carry_plan(instance)
                backtest_result = engine.run(instance, **run_kwargs)
            else:
                raise

        # 5. 包装 StrategyResult
        duration_ms = int((time.time() - t0) * 1000)
        metrics = _compute_metrics(backtest_result)

        return StrategyResult(
            backtest_result=backtest_result,
            strategy_code=instance.strategy_code,
            metrics=metrics,
            run_id=run_id,
            duration_ms=duration_ms,
        )

    def run_many(
        self,
        strategies: list[type[StrategyBase]],
        *,
        strat_dir: Path,
        spec_md_path: str | Path | None = None,
        on_strategy_done: Callable[[type[StrategyBase], StrategyResult], None]
        | None = None,
        **kwargs: Any,
    ) -> dict[str, StrategyResult]:
        """顺序执行多个 Strategy 类, 每个完成后调 callback.

        ⚠ 同进程多次 run_func 之间 rqalpha 进程级全局态会残留 (~0.5% nav 漂移).
        批量回测应优先用 subprocess 隔离 (Pool + maxtasksperchild=1).
        """
        results: dict[str, StrategyResult] = {}
        for cls in strategies:
            result = self.run(cls, spec_md_path=spec_md_path, **kwargs)
            results[result.strategy_code] = result
            if on_strategy_done is not None:
                on_strategy_done(cls, result)
        return results


# ---- SPEC 解析 (整合 scaffold.py 三个 extract 函数) ------------------


_RQALPHA_STOCK_FIELDS = frozenset({
    "open", "high", "low", "close", "volume",
    "total_turnover", "prev_close", "adj_factor",
})
_RQALPHA_INDEX_FIELDS = frozenset({
    "open", "high", "low", "close", "volume",
    "total_turnover", "prev_close",
})


def _parse_spec_params(spec_path: Path) -> dict[str, Any]:
    """从 SPEC.md 提取 SPEC.5/6/7/9 参数, 覆盖 run() 全部透传字段.

    SPEC 章节用纯整数顶级编号 (无前缀):
      - SPEC.5 数据合约 — universe + 字段映射
      - SPEC.6 回测约束 — BacktestConstraints + commission/tax/extra_mods
      - SPEC.7 rqalpha 集成 — frequency / matching_type 兜底
      - SPEC.9 回测区间与预期 — start/end/initial_cash/benchmark/frequency
    """
    if not spec_path.exists():
        return {}
    txt = spec_path.read_text(encoding="utf-8")
    params: dict[str, Any] = {}

    # SPEC.9 回测区间 + 资金 + 基准 + frequency
    sec9 = _extract_section(txt, 9)
    if sec9:
        # start_date: 多种格式 — "起止时间: A ~ B" / 表格行 "`start_date` | A" / "起始日期 | A"
        m = re.search(
            r"起止时间[:：\s]*(\d{4}-\d{2}-\d{2})\s*[~～到\-]+\s*(\d{4}-\d{2}-\d{2})",
            sec9,
        )
        if m:
            params["start_date"] = m.group(1)
            params["end_date"] = m.group(2)
        else:
            for pat in (
                r"(?:`?start_date`?|起始日期|起始)\s*[|:：]\s*(\d{4}-\d{2}-\d{2})",
            ):
                ms = re.search(pat, sec9)
                if ms:
                    params["start_date"] = ms.group(1)
                    break
            for pat in (
                r"(?:`?end_date`?|结束日期|结束)\s*[|:：]\s*(\d{4}-\d{2}-\d{2})",
            ):
                me = re.search(pat, sec9)
                if me:
                    params["end_date"] = me.group(1)
                    break

        # initial_cash
        m = re.search(r"(?:初始资金|`?initial_cash`?)\s*[|:：]\s*([\d,_]+)", sec9)
        if m:
            params["initial_cash"] = int(m.group(1).replace(",", "").replace("_", ""))

        # benchmark: "基准: 000922.XSHG" / 表格行含 obid / "benchmark: 000300.XSHG (desc)"
        m = re.search(r"(?:基准|`?benchmark`?)\s*[|:：]\s*[^|\n]*?(\d{6}\.[A-Z]{4,5})", sec9)
        if m:
            params["benchmark"] = m.group(1)

        # frequency: "`frequency` | 1d" 或 "频率 | 1d"
        m = re.search(r"(?:`frequency`|频率)\s*\|\s*`?(\w+)`?", sec9)
        if m:
            params["frequency"] = m.group(1)

    # SPEC.5 数据合约: universe + stock_fields + index_fields
    sec5 = _extract_section(txt, 5)
    if sec5:
        universe = _parse_universe(sec5)
        if universe:
            params["universe"] = universe
        stock_fields, index_fields = _parse_field_mapping_table(sec5)
        if stock_fields:
            params["stock_fields"] = stock_fields
        if index_fields:
            params["index_fields"] = index_fields

    # SPEC.6 回测约束: 完整 BacktestConstraints + commission/tax
    sec6 = _extract_section(txt, 6)
    if sec6:
        constraints = _parse_constraints_section(sec6)
        if constraints is not None:
            params["constraints"] = constraints
        cm = re.search(r"commission_multiplier\s*[=:：]\s*`?([\d.]+)`?", sec6)
        if cm:
            params["commission_multiplier"] = float(cm.group(1))
        tm = re.search(r"tax_multiplier\s*[=:：]\s*`?([\d.]+)`?", sec6)
        if tm:
            params["tax_multiplier"] = float(tm.group(1))
        extra_mods = _parse_extra_mods(sec6)
        if extra_mods:
            params["extra_mods"] = extra_mods

    # SPEC.7 集成细节: frequency / matching_type / commission (补漏)
    sec7 = _extract_section(txt, 7)
    if sec7:
        if "frequency" not in params:
            m = re.search(r"frequency\s*[=:]\s*[\"'`](\w+)[\"'`]", sec7)
            if m:
                params["frequency"] = m.group(1)
        if "matching_type" not in params:
            m = re.search(r"matching_type\s*[=:]\s*[\"'`](\w+)[\"'`]", sec7)
            if m:
                params["matching_type"] = m.group(1)
        if "commission_multiplier" not in params:
            m = re.search(r"commission_multiplier\s*[=:]\s*`?([\d.]+)`?", sec7)
            if m:
                params["commission_multiplier"] = float(m.group(1))

    return params


def _parse_universe(sec5_text: str) -> list[str] | None:
    """从 SPEC.5 提取 universe obid 列表.

    只在 SPEC.5.1 或 SPEC.5.4 的 universe 声明上下文中提取, 不盲扫全文避免把
    benchmark / 字段映射表中的 obid 误当成 universe.
    """
    for line in sec5_text.splitlines():
        low = line.lower()
        if "universe" not in low and "股票池" not in line:
            continue
        if "沪深" in line and "a 股" in low or "a股" in line:
            return None
        if "全市场" in line:
            return None
        obids = re.findall(r"(\d{6}\.[A-Z]{4,5})", line)
        if obids:
            return sorted(set(obids))
    return None


def _parse_field_mapping_table(sec5_text: str) -> tuple[dict[str, str] | None, dict[str, str] | None]:
    """从 SPEC.5 表格提取 rqalpha 字段 → matrix unique_name 映射."""
    stock_fields: dict[str, str] = {}
    index_fields: dict[str, str] = {}

    for line in sec5_text.splitlines():
        if "|" not in line or line.strip().startswith("|---"):
            continue
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c]
        if len(cells) < 3:
            continue
        usage = cells[0].lower()
        rq_field_raw = cells[1]
        matrix_raw = cells[2]

        rq_field = re.sub(r"[`*]", "", rq_field_raw).strip()
        matrix_name = re.sub(r"[`*]", "", matrix_raw).strip()
        matrix_name = re.sub(r"\s*\(.*?\)\s*$", "", matrix_name).strip()

        if not matrix_name or matrix_name.startswith("—") or "需确认" in matrix_name:
            continue

        is_index = "index" in usage or "indx" in usage or "基准" in usage or "benchmark" in usage
        if is_index and rq_field in _RQALPHA_INDEX_FIELDS:
            canonical = rq_field.split("_")[0] if "_index" in rq_field else rq_field
            if canonical in _RQALPHA_INDEX_FIELDS:
                index_fields[canonical] = matrix_name
        elif rq_field in _RQALPHA_STOCK_FIELDS:
            stock_fields[rq_field] = matrix_name

    return stock_fields or None, index_fields or None


def _parse_constraints_section(sec6_text: str) -> Any:
    """从 SPEC.6 结构化 bullet 点构造 BacktestConstraints 实例.

    按 SPEC.6.X 子节拆分, 每个约束在自己的子节内提取, 防止正则跨子节污染.
    """
    from quant_core.data.rqalpha_bridge.constraints import (
        BacktestConstraints,
        DelistConfig,
        DividendConfig,
        PriceLimitConfig,
        SplitConfig,
        STConfig,
        SuspensionConfig,
    )

    def _val(pattern: str, text: str) -> str | None:
        m = re.search(pattern, text)
        return m.group(1).strip() if m else None

    def _subsection(text: str, config_name: str) -> str:
        """提取包含 config_name 的 SPEC.6.X 子节文本."""
        pat = re.compile(
            rf"^###\s*6\.\d+\s*.*{re.escape(config_name)}.*$",
            re.MULTILINE | re.IGNORECASE,
        )
        m = pat.search(text)
        if not m:
            return ""
        rest = text[m.end():]
        next_h = re.search(r"^###\s", rest, re.MULTILINE)
        return rest[:next_h.start()] if next_h else rest

    # SPEC.6.1 price_limit
    pl_sub = _subsection(sec6_text, "PriceLimitConfig")
    pl_mode = _val(r"mode:\s*`(\w+)`", pl_sub) or "off"
    pl_kwargs: dict[str, Any] = {"mode": pl_mode}
    if pl_mode == "matrix":
        lhf = _val(r"limit_hit_field:\s*`([^`]+)`", pl_sub)
        luf = _val(r"limit_up_field:\s*`([^`]+)`", pl_sub)
        ldf = _val(r"limit_down_field:\s*`([^`]+)`", pl_sub)
        if luf:
            pl_kwargs["limit_up_field"] = luf
        if ldf:
            pl_kwargs["limit_down_field"] = ldf
        if lhf and not luf and not ldf:
            pl_kwargs["limit_up_field"] = lhf
            pl_kwargs["limit_down_field"] = lhf
    # ★ buy_check / sell_check (非对称限价)
    buy_chk = _val(r"buy_check:\s*`(\w+)`", pl_sub)
    sell_chk = _val(r"sell_check:\s*`(\w+)`", pl_sub)
    if buy_chk is not None:
        pl_kwargs["buy_check"] = buy_chk.lower() not in ("false", "0", "no", "off")
    if sell_chk is not None:
        pl_kwargs["sell_check"] = sell_chk.lower() not in ("false", "0", "no", "off")

    # SPEC.6.2 suspension + volume_limit + slippage
    撮合_sub = _subsection(sec6_text, "SuspensionConfig")
    sus_mode = _val(r"suspension[\.\s]*mode:\s*`(\w+)`", 撮合_sub) or "off"
    sus_field = _val(r"suspension[\.\s]*field:\s*`([^`]+)`", 撮合_sub)
    if sus_mode != "off" and not sus_field:
        sus_field = _val(r"field:\s*`([^`]+)`", 撮合_sub)
    vlp = _val(r"volume_limit_pct:\s*`?([\d.]+)`?", 撮合_sub)
    slp = _val(r"slippage_bps:\s*`?([\d.]+)`?", 撮合_sub)

    # SPEC.6.3 st + delist
    filter_sub = _subsection(sec6_text, "STConfig")
    st_mode = _val(r"st[\.\s]*mode:\s*`(\w+)`", filter_sub) or "off"
    st_field = _val(r"st[\s\S]*?field:\s*`([^`]+)`", filter_sub) if st_mode != "off" else None
    delist_mode = _val(r"delist[\.\s]*mode:\s*`(\w+)`", filter_sub) or "off"
    delist_field = _val(r"delist[\s\S]*?field:\s*`([^`]+)`", filter_sub) if delist_mode != "off" else None

    # SPEC.6.4 dividend + split
    corp_sub = _subsection(sec6_text, "DividendConfig")
    div_mode = _val(r"dividend[\.\s]*mode:\s*`(\w+)`", corp_sub) or "off"
    div_matrix = _val(r"dividend[\s\S]*?matrix_name:\s*`([^`]+)`", corp_sub) if div_mode != "off" else None
    split_mode = _val(r"split[\.\s]*mode:\s*`(\w+)`", corp_sub) or "off"
    split_matrix = _val(r"split[\s\S]*?matrix_name:\s*`([^`]+)`", corp_sub) if split_mode != "off" else None

    return BacktestConstraints(
        price_limit=PriceLimitConfig(**pl_kwargs),
        suspension=SuspensionConfig(mode=sus_mode, field=sus_field),
        st=STConfig(mode=st_mode, field=st_field),
        delist=DelistConfig(mode=delist_mode, field=delist_field),
        dividend=DividendConfig(mode=div_mode, matrix_name=div_matrix),
        split=SplitConfig(mode=split_mode, matrix_name=split_matrix),
        volume_limit_pct=float(vlp) if vlp else None,
        slippage_bps=float(slp) if slp else 0.0,
    )


def _auto_discover_index_fields(
    benchmark_obid: str, matrix_root: str | None = None
) -> dict[str, str] | None:
    """根据 benchmark obid 自动搜索包含该指数的 close matrix."""
    import logging

    try:
        from quant_core.data.matrix import MatrixAdapter, MatrixCatalog
        from quant_core.data.rqalpha_bridge.field_mapping import to_obid
    except ImportError:
        return None

    obid = to_obid(benchmark_obid)
    root = Path(matrix_root or ".data/matrix")
    candidates = [
        name
        for name in MatrixCatalog(root).list()
        if ("index" in name or "indx" in name) and "close" in name
    ]

    adapter = MatrixAdapter(matrix_root=root)
    for name in sorted(candidates):
        try:
            df = adapter.get_matrix(name, warn_stale=False)
            if obid in df.columns:
                logging.getLogger(__name__).info(
                    "Auto-discovered index close matrix for %s: %s", obid, name
                )
                return {"close": name}
        except Exception:  # noqa: BLE001
            continue
    return None


def _parse_extra_mods(sec_text: str) -> dict[str, dict[str, Any]] | None:
    """从 SPEC.6 的 extra_mods 代码块提取 mod 覆盖配置.

    Expects a Python code block containing ``extra_mods = { ... }``.
    Uses ast.literal_eval for safe parsing (no exec).
    """
    m = re.search(
        r"```python\s*\n\s*extra_mods\s*=\s*(\{.*?\})\s*\n```",
        sec_text,
        re.DOTALL,
    )
    if not m:
        return None
    try:
        val = ast.literal_eval(m.group(1))
        if isinstance(val, dict):
            return val
    except (ValueError, SyntaxError):
        pass
    return None


def _extract_section(txt: str, section_num: int) -> str | None:
    """提取 SPEC.N (纯整数顶级编号) 到下一个 ## / # 之间的文本."""
    pattern = rf"^#{{1,3}}\s*{section_num}\s*[\.、]?\s+"
    sec_m = re.search(pattern, txt, re.MULTILINE)
    if not sec_m:
        return None
    rest = txt[sec_m.end():]
    next_m = re.search(r"^#{1,2}\s+", rest, re.MULTILINE)
    return rest[: next_m.start()] if next_m else rest


def _resolve_constraints(mode: str | None) -> Any:
    """把 constraints_mode 字符串转为 BacktestConstraints 实例."""
    if mode is None:
        return None
    try:
        from quant_core.data.rqalpha_bridge import BacktestConstraints

        factory = getattr(BacktestConstraints, mode, None)
        if factory and callable(factory):
            return factory()
    except ImportError:
        pass
    return None


def _compute_metrics(result: BacktestResult) -> dict[str, Any]:
    """从 BacktestResult 提取扩展指标."""
    metrics: dict[str, Any] = {}
    try:
        nav_summary = result.nav.summary()
        metrics.update(nav_summary)
    except Exception:  # noqa: BLE001
        pass
    metrics["trades_count"] = len(result.trades)
    metrics["portfolio_rows"] = len(result.portfolio)
    for k in ("annualized_returns", "total_returns", "turnover"):
        if k in result.summary:
            metrics[k] = result.summary[k]
    return metrics
