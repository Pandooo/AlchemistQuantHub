#!/usr/bin/env python3
"""run_checkpoints.py — construct 阶段 CP0-2 smoke 校验

★ 新边界 (sync /auto-factor-replicate:construct §4.4):
  construct 阶段**不跑**全区间 FactorRunner (那是 backtest score 计算阶段的硬任务).
  这里只跑 3 个 smoke 级 CP — 验证代码合规 + 数据可加载 + calc 跑通 5 bar.

  CP0 validate_factor: AST 静态扫描 (8 字段 / calc 签名 / DISALLOWED imports / .shift 负数 / bfill / merge)
  CP1 数据 dry-load:  对每个 dependency, MatrixAdapter.get_matrix 取 5 bar 验 shape > 0 + universe 覆盖
  CP2 5-bar smoke:    execute_factor 短区间跑通, factor_values 非空 + 横截面 std≠0

  ★ 不验: 数值是否对 / IC 是否高 / 分组是否单调 — 归 backtest score+analysis 阶段.

用法:
    .venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py \\
        factor/{user}/{name} \\
        [--smoke-bars 5] \\
        [--smoke-start YYYY-MM-DD --smoke-end YYYY-MM-DD] \\
        [--ids-file path/to/ids.txt --max-ids N]

退出码: 0=3/3 PASS / 1=因子目录不存在 / 2=load Factor 失败 / 3=有 FAIL
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

# ★ 全部用 quant_core.factor 顶层 API, 不自写 importlib
from quant_core.factor import (  # noqa: E402
    BaseFactor,
    FactorClassRegistry,
    execute_factor,
    load_factor_classes,
    validate_factor,
)
from quant_core.factor.runner import make_loader, topological_layers  # noqa: E402
from quant_core.utils.round_manager import (  # noqa: E402
    get_current_round_dir,
    next_round_dir,
    save_round_metadata,
)


def _infer_smoke_window(
    factor_classes: list[type[BaseFactor]],
    spec_path: Path,
    smoke_bars: int,
    registry: FactorClassRegistry,
) -> tuple[str, str]:
    """用 leaf dependencies 可用交易日推断短区间, 避免 construct 阶段跑完整 SPEC.

    返回的是 execute_factor 的原始 start/end, 不是最终输出行数窗口:
    - start 保留在共同可用日期的最早端, 给 lookback/window 预热留空间
    - end 至少覆盖本文件拓扑链路、dependency.window 与因子 frequency 后的 smoke_bars 个输出 bar
    """
    spec_start, spec_end = _parse_spec_dates(spec_path)
    requested_start = spec_start or ""
    requested_end = spec_end or ""
    local_codes = {cls.factor_code for cls in factor_classes}

    try:
        from quant_core.data.matrix import MatrixAdapter
        adapter = MatrixAdapter()
        common: set[str] | None = None
        for cls in factor_classes:
            for dep in cls.definition().dependencies:
                if dep.field in local_codes or getattr(dep, "intraday_1min", False):
                    continue
                if getattr(dep, "sparse_ffill", False) or getattr(dep, "calendar_fill_value", None) is not None:
                    continue
                df = None
                try:
                    entry = registry.get(dep.field)
                except KeyError:
                    entry = None
                if entry is not None:
                    score_path = entry.cache_dir / "score.parquet"
                    if score_path.exists():
                        df = pd.read_parquet(score_path)
                if df is None:
                    df = adapter.get_matrix(dep.field, warn_stale=False)
                idx = [pd.Timestamp(v).strftime("%Y-%m-%d") for v in df.index]
                if requested_start:
                    idx = [d for d in idx if d >= requested_start]
                if requested_end:
                    idx = [d for d in idx if d <= requested_end]
                idx_set = set(idx)
                common = idx_set if common is None else common & idx_set
        dates = sorted(common or [])
        if dates:
            n = max(int(smoke_bars), 1)
            warmups = _required_warmup_bars(factor_classes)
            end_pos = 0
            for cls in factor_classes:
                warmup_pos = min(max(warmups.get(cls.factor_code, 1) - 1, 0), len(dates) - 1)
                cls_end = _end_pos_for_frequency(dates, warmup_pos, n, cls.frequency)
                end_pos = max(end_pos, cls_end)
            return dates[0], dates[min(end_pos, len(dates) - 1)]
    except Exception:
        pass

    start = requested_start or pd.Timestamp.today().strftime("%Y-%m-%d")
    dates = pd.bdate_range(start=start, periods=max(int(smoke_bars), 1))
    return dates[0].strftime("%Y-%m-%d"), dates[-1].strftime("%Y-%m-%d")


def _parse_spec_dates(spec_md_path: str | Path) -> tuple[str | None, str | None]:
    """construct skill 本地 SPEC 日期解析; runner 不读取 SPEC.md。"""
    try:
        text = Path(spec_md_path).read_text(encoding="utf-8")
    except Exception:
        return None, None

    def _find(keys: list[str]) -> str | None:
        for key in keys:
            patterns = [
                rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})",
                rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
                rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
            ]
            for pattern in patterns:
                match = re.search(pattern, text)
                if match:
                    return match.group(1)
        return None

    start = _find(["start_date_repro", "backtest_start", "复现起始", "复现开始", "回测起始"])
    end = _find(["end_date_repro", "backtest_end", "复现截止", "复现结束", "回测截止"])
    return start, end


def _parse_explicit_smoke_window(
    start: str | None,
    end: str | None,
) -> tuple[str, str] | None:
    """校验成对提供的显式 smoke 窗口并规范为 ISO 日期。"""
    if (start is None) != (end is None):
        raise ValueError("--smoke-start 与 --smoke-end 必须成对提供")
    if start is None:
        return None
    try:
        start_ts = pd.Timestamp(start).normalize()
        end_ts = pd.Timestamp(end).normalize()
    except (TypeError, ValueError) as error:
        raise ValueError(f"显式 smoke 日期无效: {error}") from error
    if end_ts < start_ts:
        raise ValueError("--smoke-end 不得早于 --smoke-start")
    return str(start_ts.date()), str(end_ts.date())


def _read_ids_file(
    path: str | Path,
    *,
    max_ids: int | None = None,
) -> tuple[str, ...]:
    """读取逗号或空白分隔的 symbol，保序并拒绝重复值。"""
    source = Path(path).expanduser().resolve()
    tokens = tuple(
        token
        for token in re.split(r"[,\s]+", source.read_text(encoding="utf-8"))
        if token
    )
    if not tokens:
        raise ValueError(f"ids-file 为空: {source}")
    if len(set(tokens)) != len(tokens):
        raise ValueError(f"ids-file 含重复 symbol: {source}")
    if max_ids is not None:
        if max_ids <= 0:
            raise ValueError("--max-ids 必须为正整数")
        tokens = tokens[:max_ids]
    return tokens


def _required_local_score_warmups(
    layers: list[list[type[BaseFactor]]],
) -> dict[str, int]:
    """计算显式 smoke 时各本地因子 score 需要向前保留的交易日数。

    execute_factor 会以所有依赖可用区间的交集构造执行日历。因此只要下游含本地
    factor 依赖，该本地 score 就必须覆盖下游的 ``max(dependency.window)`` 整段，
    而不只是它自身在下游声明的窗口；再沿本地拓扑向上递归传播。
    """
    classes = [factor_cls for layer in layers for factor_cls in layer]
    local_codes = {factor_cls.factor_code for factor_cls in classes}
    warmups = {factor_cls.factor_code: 0 for factor_cls in classes}
    for layer in reversed(layers):
        for factor_cls in layer:
            dependencies = factor_cls.definition().dependencies
            consumer_warmup = max(
                (max(int(dependency.window), 1) for dependency in dependencies),
                default=1,
            ) - 1
            consumer_offset = warmups[factor_cls.factor_code]
            for dependency in dependencies:
                if dependency.field not in local_codes:
                    continue
                warmups[dependency.field] = max(
                    warmups[dependency.field],
                    consumer_offset + consumer_warmup,
                )
    return warmups


def _factor_run_starts(
    layers: list[list[type[BaseFactor]]],
    smoke_start: str,
    calendar_dates: pd.DatetimeIndex,
) -> dict[str, str]:
    """把本地拓扑预热交易日数映射为每个 Factor 的实际执行起点。"""
    calendar = (
        pd.DatetimeIndex(pd.to_datetime(calendar_dates))
        .normalize()
        .unique()
        .sort_values()
    )
    requested = pd.Timestamp(smoke_start).normalize()
    anchor_pos = int(calendar.searchsorted(requested, side="left"))
    if anchor_pos >= len(calendar):
        raise ValueError(f"显式 smoke 起点晚于交易日历水位: {requested.date()}")
    warmups = _required_local_score_warmups(layers)
    starts: dict[str, str] = {}
    for factor_code, bars in warmups.items():
        if anchor_pos < bars:
            raise ValueError(
                f"显式 smoke 缺少本地拓扑预热历史: factor={factor_code}, "
                f"required={bars}, available={anchor_pos}"
            )
        starts[factor_code] = str(calendar[anchor_pos - bars].date())
    return starts


def _load_construct_trading_calendar(
    factor_classes: list[type[BaseFactor]],
) -> pd.DatetimeIndex:
    """按 Factor.market 加载 construct 预热使用的标准交易日历。"""
    markets = {str(factor_cls.market).upper() for factor_cls in factor_classes}
    if markets and all(market.startswith("CN") for market in markets):
        region = "cn"
    elif markets and all(market.startswith("HK") for market in markets):
        region = "hk"
    else:
        raise ValueError(f"显式 smoke 暂不支持混合/未知市场交易日历: {sorted(markets)}")
    from quant_core.data.matrix import MatrixAdapter

    field = f"ricequant_{region}_all_market_trading_calendar_1d_is_open"
    calendar = MatrixAdapter().load_panel(field)
    if calendar.empty:
        raise ValueError(f"标准交易日历为空: {field}")
    return pd.DatetimeIndex(pd.to_datetime(calendar.index)).normalize()


def _required_warmup_bars(factor_classes: list[type[BaseFactor]]) -> dict[str, int]:
    """估算每个本文件 factor 的最小预热长度, 覆盖本地 factor 依赖链."""
    code_to_cls = {cls.factor_code: cls for cls in factor_classes}
    memo: dict[str, int] = {}
    visiting: set[str] = set()

    def walk(code: str) -> int:
        if code in memo:
            return memo[code]
        if code in visiting:
            return 1
        visiting.add(code)
        cls = code_to_cls[code]
        required = 1
        for dep in cls.definition().dependencies:
            window = max(int(getattr(dep, "window", 1) or 1), 1)
            if dep.field in code_to_cls:
                required = max(required, walk(dep.field) + window)
            else:
                required = max(required, window)
        visiting.remove(code)
        memo[code] = required
        return required

    return {code: walk(code) for code in code_to_cls}


def _frequency_output_dates(dates: list[str], frequency: str | None) -> set[str]:
    """复刻 execute_factor 的 frequency 语义, 仅用于选择 smoke end."""
    if not dates:
        return set()
    freq = (frequency or "").lower().strip()
    if freq in {"", "d", "1d", "daily"}:
        return set(dates)
    ts = pd.to_datetime(dates)
    if freq in {"w", "1w", "weekly"}:
        periods = ts.to_period("W")
    elif freq in {"m", "1mo", "1m", "monthly"}:
        periods = ts.to_period("M")
    elif freq in {"q", "1q", "quarterly"}:
        periods = ts.to_period("Q")
    elif freq in {"y", "1y", "yearly"}:
        periods = ts.to_period("Y")
    else:
        return set(dates)
    df = pd.DataFrame({"date": dates, "period": periods})
    return set(df.groupby("period")["date"].last().sort_values().tolist())


def _end_pos_for_frequency(
    dates: list[str],
    warmup_pos: int,
    smoke_bars: int,
    frequency: str | None,
) -> int:
    """找到覆盖指定 frequency 输出 bar 数的最短 end_pos."""
    output_dates = _frequency_output_dates(dates, frequency)
    seen = 0
    end_pos = warmup_pos
    for pos in range(warmup_pos, len(dates)):
        end_pos = pos
        if dates[pos] in output_dates:
            seen += 1
            if seen >= smoke_bars:
                break
    return end_pos


def _round_has_backtest_outputs(round_dir: Path) -> bool:
    return any(
        (round_dir / name).exists()
        for name in ("factors", "strategies", "BACKTEST_REPORT.md")
    )


def _ensure_construct_round(factor_dir: Path) -> Path:
    """复用未进入 backtest 的 latest round, 否则创建下一轮。"""
    current = get_current_round_dir(factor_dir)
    if current is not None and current.exists() and not _round_has_backtest_outputs(current):
        return current
    return next_round_dir(factor_dir)


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def cp1_dry_load(factor_values: pd.DataFrame, factor_cls, errors: list, warns: list) -> str:
    """数据加载 dry-load: shape > 0 + universe 覆盖 + 非全 NaN."""
    fv = factor_values
    if fv is None or fv.empty:
        errors.append("CP1 factor_values 为空 (dependencies 全部 load 失败)")
        return "FAIL"
    n_dates, n_symbols = fv.shape
    if n_dates < 1:
        errors.append(f"CP1 factor_values 日期数 {n_dates} < 1")
        return "FAIL"
    if n_symbols < 10:
        warns.append(f"CP1 universe 覆盖偏低: {n_symbols} symbols")
    non_null_rate = fv.notna().mean().mean()
    if non_null_rate < 0.5:
        warns.append(f"CP1 非空覆盖率偏低: {non_null_rate*100:.1f}%")
    return f"PASS (shape={fv.shape}, non_null={non_null_rate*100:.1f}%)"


def cp2_smoke_calc(factor_values: pd.DataFrame, factor_cls, errors: list, warns: list) -> str:
    """5-bar smoke calc: 横截面 std≠0 + null% < 100%."""
    fv = factor_values
    cs_std = fv.std(axis=1)
    if (cs_std == 0).all():
        errors.append("CP2 因子横截面 std 全为 0 (常数因子 — calc 退化)")
        return "FAIL"
    null_pct = fv.isna().mean().mean() * 100
    if null_pct >= 100:
        errors.append("CP2 factor_values 全 NaN (calc 实现异常)")
        return "FAIL"
    if (cs_std == 0).mean() > 0.5:
        warns.append(f"CP2 {(cs_std == 0).mean()*100:.0f}% 日期横截面 std=0")
    fv_mean, fv_std = fv.stack().mean(), fv.stack().std()
    return f"PASS (cs_std avg={cs_std.mean():.4f}, null%={null_pct:.1f}, mean={fv_mean:.4f}, std={fv_std:.4f})"


def main() -> None:
    parser = argparse.ArgumentParser(description="construct 阶段 CP0-2 smoke 校验 (不跑全区间)")
    parser.add_argument("factor_dir", help="因子目录路径 (含 exploration/factor.py)")
    parser.add_argument("--smoke-bars", type=int, default=5,
                        help="CP2 smoke 区间 bar 数 (默认 5; 从 SPEC start 起取首 N 个可用 bar)")
    parser.add_argument(
        "--smoke-start",
        default=None,
        help="显式 smoke 起始日；模型类因子可对齐首个真实 artifact 服务月",
    )
    parser.add_argument(
        "--smoke-end",
        default=None,
        help="显式 smoke 截止日；必须与 --smoke-start 成对提供",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--universe", default=None, help="universe 名 (留空=全市场)")
    scope.add_argument(
        "--ids-file",
        default=None,
        help="逗号或空白分隔的 symbol 文件；适合动态/外部同源 universe",
    )
    parser.add_argument(
        "--max-ids",
        type=int,
        default=None,
        help="仅对 --ids-file 保序取前 N 个 symbol，控制 smoke 成本",
    )
    args = parser.parse_args()
    if args.max_ids is not None and args.ids_file is None:
        parser.error("--max-ids 只能与 --ids-file 一起使用")

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    factor_py = factor_dir / "exploration" / "factor.py"
    if not factor_py.exists():
        print(f"❌ factor.py 不存在: {factor_py}", file=sys.stderr)
        sys.exit(1)

    # construct smoke 模式: 让因子代码自动切换到缩短的 lookback window
    os.environ.setdefault("AQH_SMOKE", "1")
    os.environ.setdefault("AQH_RNN_SMOKE", "1")

    # ★ 多因子模式: load_factor_classes 取所有 BaseFactor 子类, 逐个跑
    try:
        factor_classes = load_factor_classes(factor_py)
    except Exception as e:
        print(f"❌ load Factor 失败: {e}", file=sys.stderr)
        sys.exit(2)

    source_code = factor_py.read_text(encoding="utf-8")
    print(f"=== run_checkpoints — factor.py 含 {len(factor_classes)} 个 Factor 类 (CP0-2 smoke) ===")
    print(f"  factor.py: {factor_py}")
    print(f"  smoke bars: {args.smoke_bars}")

    # CP0: 对所有类逐一 validate_factor (合并报错)
    print(f"\n=== CP0 validate_factor (P11 + 代码安全), {len(factor_classes)} 类 ===")
    all_validate_errors: list[str] = []
    for cls in factor_classes:
        errs = validate_factor(source_code, cls)
        if errs:
            all_validate_errors.extend([f"[{cls.__name__}] {e}" for e in errs])
    if all_validate_errors:
        print(f"❌ CP0 FAIL ({len(all_validate_errors)} 项):", file=sys.stderr)
        for e in all_validate_errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(2)
    print(f"  ✅ PASS (所有 {len(factor_classes)} 类无违规 import / 8 字段齐 / calc 签名规范)")

    registry = FactorClassRegistry().discover()
    try:
        layers = topological_layers(factor_classes, registry=registry)
    except Exception as e:
        print(f"❌ factor 拓扑校验失败: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(3)

    try:
        registry.assert_no_matrix_collision()
    except Exception as e:
        print(f"❌ factor_code 与 matrix 命名冲突: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(3)

    try:
        explicit_smoke_window = _parse_explicit_smoke_window(
            args.smoke_start,
            args.smoke_end,
        )
    except ValueError as error:
        parser.error(str(error))
    if explicit_smoke_window is None:
        smoke_start, smoke_end = _infer_smoke_window(
            factor_classes,
            factor_dir / "SPEC.md",
            args.smoke_bars,
            registry,
        )
    else:
        smoke_start, smoke_end = explicit_smoke_window
    factor_run_starts = {
        factor_cls.factor_code: smoke_start for factor_cls in factor_classes
    }
    if explicit_smoke_window is not None:
        try:
            factor_run_starts = _factor_run_starts(
                layers,
                smoke_start,
                _load_construct_trading_calendar(factor_classes),
            )
        except ValueError as error:
            parser.error(str(error))
    print("\n=== CP1-2 execute_factor smoke ===")
    print(f"  smoke window: {smoke_start} ~ {smoke_end}")
    print(f"  topology layers: {[[cls.factor_code for cls in layer] for layer in layers]}")
    ids: list[str] | None = None
    ids_file: Path | None = None
    if args.ids_file:
        ids_file = Path(args.ids_file).expanduser().resolve()
        try:
            ids = list(_read_ids_file(ids_file, max_ids=args.max_ids))
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"  ids file: {ids_file} ({len(ids)} symbols)")
    elif args.universe:
        from quant_core.data import Universe
        ids = Universe(args.universe).members_for_date(smoke_start) or None
        if ids is None:
            print(f"  ⚠️  universe={args.universe!r} 未解析出成员, smoke 使用全市场")

    # 按拓扑跑 CP1-2 (smoke 短区间); 临时 score_dir 只服务本次本文件内部 factor 依赖.
    per_factor_results: dict[str, dict] = {}
    local_codes = {cls.factor_code for cls in factor_classes}
    with tempfile.TemporaryDirectory(prefix="aqh_construct_smoke_") as tmp:
        score_dir = Path(tmp) / "factors"
        loader = make_loader(
            stage="research",
            score_dir=score_dir,
            registry=registry,
            local_factor_codes=local_codes,
        )
        for layer in layers:
            for cls in layer:
                print(f"\n--- 跑 {cls.factor_code} ({cls.__name__}) ---")
                print(f"  frequency: {cls.frequency or '(default=D)'}")
                run_start = factor_run_starts[cls.factor_code]
                if run_start != smoke_start:
                    print(f"  local-score warmup: {run_start} ~ {smoke_start}")
                deps = [d.field for d in cls.definition().dependencies]
                print(f"  deps: {deps}")
                try:
                    universe_arg = None
                    if getattr(cls, "inject_universe", False):
                        from quant_core.data import Universe
                        uni_code = getattr(cls, "universe", None) or "csi_all"
                        universe_arg = Universe(uni_code)
                    factor_values = execute_factor(
                        cls,
                        ids=ids,
                        start=run_start,
                        end=smoke_end,
                        data_loader=loader,
                        universe=universe_arg,
                    )
                    fc_dir = score_dir / cls.factor_code
                    fc_dir.mkdir(parents=True, exist_ok=True)
                    factor_values.to_parquet(fc_dir / "score.parquet")
                except Exception as e:
                    print(f"  ❌ execute_factor smoke 失败: {type(e).__name__}: {e}", file=sys.stderr)
                    per_factor_results[cls.factor_code] = {
                        "factor_class": cls.__name__,
                        "run_start": run_start,
                        "checkpoints": {"execute_factor": f"FAIL: {type(e).__name__}: {e}"},
                        "n_pass": 0, "n_fail": 1, "n_warn": 0,
                    }
                    continue

                output_dates = pd.DatetimeIndex(pd.to_datetime(factor_values.index)).normalize()
                audit_values = factor_values.loc[
                    (output_dates >= pd.Timestamp(smoke_start))
                    & (output_dates <= pd.Timestamp(smoke_end))
                ]
                errs: list[str] = []
                wrns: list[str] = []
                cps = {
                    "CP1_dry_load": cp1_dry_load(audit_values, cls, errs, wrns),
                    "CP2_smoke_calc": cp2_smoke_calc(audit_values, cls, errs, wrns),
                }
                for cp, status in cps.items():
                    print(f"  {cp}: {status}")
                if wrns:
                    for w in wrns:
                        print(f"  ⚠️  {w}")
                if errs:
                    for e in errs:
                        print(f"  ❌ {e}")
                n_p = sum(1 for v in cps.values() if v.startswith("PASS"))
                n_f = sum(1 for v in cps.values() if v.startswith("FAIL"))
                per_factor_results[cls.factor_code] = {
                    "factor_class": cls.__name__,
                    "frequency": cls.frequency,
                    "run_start": run_start,
                    "checkpoints": cps,
                    "warns": wrns,
                    "errors": errs,
                    "n_pass": n_p, "n_fail": n_f, "n_warn": len(wrns),
                }

    # 汇总
    total_pass = sum(r["n_pass"] for r in per_factor_results.values())
    total_fail = sum(r["n_fail"] for r in per_factor_results.values())
    total_warn = sum(r["n_warn"] for r in per_factor_results.values())
    print(f"\n=== 多因子 CP1-2 汇总 ({len(factor_classes)} 类) ===")
    print(f"{'factor_code':<35} {'CP1':<8} {'CP2':<8}")
    for code, r in per_factor_results.items():
        cps = r.get("checkpoints", {})
        line = f"{code:<35}"
        for k in ["CP1_dry_load", "CP2_smoke_calc"]:
            v = cps.get(k, "N/A")
            mark = "✅" if v.startswith("PASS") else ("⚠️" if v.startswith("WARN") else "❌")
            line += f" {mark:<7}"
        print(f"  {line}")
    print(f"\n总判定: {total_pass} PASS, {total_fail} FAIL, {total_warn} WARN (跨 {len(factor_classes)} 类)")
    print("\n★ 注: 因子值 / IC / 分组 / 8 字段产物归 /auto-factor-replicate:backtest score+analysis 阶段.")

    # 落 _checkpoints.json
    out_path = factor_dir / "exploration" / "_checkpoints.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "factor.py": str(factor_py.relative_to(ROOT) if factor_py.is_relative_to(ROOT) else factor_py),
        "n_factor_classes": len(factor_classes),
        "smoke_bars": args.smoke_bars,
        "smoke_start": smoke_start,
        "smoke_end": smoke_end,
        "factor_run_starts": factor_run_starts,
        "ids_file": _rel(ids_file) if ids_file is not None else None,
        "smoke_id_count": len(ids) if ids is not None else None,
        "topology_layers": [[cls.factor_code for cls in layer] for layer in layers],
        "per_factor": per_factor_results,
        "summary": f"{total_pass} PASS / {total_fail} FAIL / {total_warn} WARN 跨 {len(factor_classes)} 类 (CP0-2 smoke)",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n📋 已落 {out_path}")

    if total_fail:
        sys.exit(3)

    round_dir = _ensure_construct_round(factor_dir)
    meta_path = save_round_metadata(
        round_dir,
        phases={"construct": "done"},
        factor_codes=[cls.factor_code for cls in factor_classes],
        construct_checkpoints=_rel(out_path),
        construct_smoke={
            "smoke_bars": args.smoke_bars,
            "smoke_start": smoke_start,
            "smoke_end": smoke_end,
            "ids_file": _rel(ids_file) if ids_file is not None else None,
            "smoke_id_count": len(ids) if ids is not None else None,
            "factor_run_starts": factor_run_starts,
            "n_factor_classes": len(factor_classes),
            "summary": f"{total_pass} PASS / {total_fail} FAIL / {total_warn} WARN",
        },
    )
    print(f"✅ construct round ready: {_rel(round_dir)}")
    print(f"   metadata: {_rel(meta_path)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
