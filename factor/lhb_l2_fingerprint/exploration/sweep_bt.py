"""网格回测驱动 —— 一个进程里预热一次共享数据, 循环调用 quant_core 的标准回测函数。

(本文件由 factor/panyue/l2_cancel_rhythm/exploration/selection/sweep_bt.py 复制而来, 改了默认规约 / 前缀, 并加了矩阵读取的进程内缓存。)

为什么不用 run_backtest.py: 标准脚本单因子 103 秒 (关图表), 直调 quant_core 24 秒 —— 差的
80 秒是每次调用都重新加载 1140 个因子类、解析 SPEC、重建行情/成分/停牌面板与各类诊断产物。

★ 计算口径完全不变: 回测参数由 `run_params_from_spec.params_from_args` 从 SPEC.7 解析 (与标准
  脚本同一函数), 股票池由 `FactorRunner.load_target_universe_frame` 构造 (同一函数), 净值/IC 由
  `quant_core.factor.backtest.run_score_backtest` 计算 (同一函数)。只做两件减法:
  ① output_items 只留 summary / group_summary / group_nav / long_nav / ic_series
  ② 不写图表 PNG 与 runtime_inputs / preprocess_lineage / leakage_audit 等诊断产物

★ 落点在 logs/runs/ 而不是 scratchpad: 2026-09-18 机器 OOM 重启后 /private/tmp 被清空,
  驱动脚本连同可视化脚本一起丢失。长跑依赖的脚本必须放能扛重启的地方。

★ max_workers=1 是硬性的: run_score_backtest 默认 ProcessPoolExecutor 吃满全部核,
  每个分组 worker 0.7-1.3 GB, 本机 24 GB 上多分片并发必 OOM。

用法: sweep_bt.py --round-dir <轮次> --universe <域> --prefix L2C3_VG_ [--shard i/n]
"""
from __future__ import annotations

import argparse, sys, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path("/Volumes/panyue_ssd/Projects/AlchemistQuantHub")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agent/skills/factor/backtest/scripts"))

import pandas as pd
from quant_core.factor import FactorRunner
from quant_core.factor.backtest import run_score_backtest

OUT_ITEMS = ("summary", "group_summary", "group_nav", "long_nav", "ic_series")


def _install_matrix_cache() -> None:
    """进程内缓存 MatrixAdapter.get_matrix (2026-11-17, lhb_l2_fingerprint E25)。

    剖析: 单因子约 100 秒里 82 秒是 run_score_backtest 每次都重读同样的 12 个行情 / 状态矩阵 (逐日小文件),
    真正的计算只有十几秒。同一进程里同名同参数的矩阵只读一次, 每次返回深拷贝 (调用方就地改索引也不会污染缓存)。
    只省重复读盘, 不改任何计算; 已用同一因子缓存前后的分组净值逐值核对。
    """
    from quant_core.matrix import MatrixAdapter
    orig = MatrixAdapter.get_matrix
    cache: dict = {}

    def cached(self, name, *args, **kwargs):
        key = (name, repr(args), repr(sorted(kwargs.items())))
        if key not in cache:
            cache[key] = orig(self, name, *args, **kwargs)
        return cache[key].copy()

    MatrixAdapter.get_matrix = cached
DEFAULT_SPEC = "factor/panyue/lhb_l2_fingerprint/SPEC.md"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round-dir", required=True)
    ap.add_argument("--universe", required=True)
    ap.add_argument("--prefix", default="LHBFP_")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--spec-md", default=DEFAULT_SPEC)
    ap.add_argument("--skip-existing", action="store_true", default=True)
    # 跑满 N 个因子就退出, 由链路脚本重新拉起 —— 封住进程 RSS 随因子数增长 (2026-09-18
    # 实测三个分片 20 分钟从 0.7 GB 涨到 3.5-4 GB, 本机 24 GB 会被自己撑爆)。0 = 不限。
    ap.add_argument("--max-factors", type=int, default=0)
    ap.add_argument("--n-groups", type=int, default=None)
    ap.add_argument("--rebalance-mode", default="month_end", help="month_end (默认) / week_end; 双周 = week_end + 分数只保留隔周周末 (SPEC E26)")
    ap.add_argument("--rebalance-period", default="21", help="收益评价窗口 (交易日), month_end 21 / 周 5 / 双周 10")
    ap.add_argument("--bt-start", default=None,
                    help="回测起始日 (YYYY-MM-DD); 中证2000 域成分 2023-08-11 起才有, 必须传")
    a = ap.parse_args()

    # 用 run_params_from_spec 自己的解析器构造参数, 与标准脚本同一入口, 不手写默认值
    from quant_core.factor.analysis_build import UNIVERSE_SPECS  # noqa: E402
    _sp = dict(UNIVERSE_SPECS[a.universe])
    # 本研究线 SPEC §7.2 (2026-11-19 用户裁定): 全市场基准由万得全A 改为中证全指 (万得全A 只到 2026-09-14); 平台定义不动
    if a.universe == "all_market":
        _sp.update(benchmark="000985.SH", benchmark_field="ricequant_cn_eq_index_quote_1d_close", benchmark_col="000985.XSHG")
    _SPEC_BM = (_sp["benchmark"], _sp["benchmark_field"])
    _BM_COL = _sp.get("benchmark_col") or _sp["benchmark"]   # 列名与标签可能不同 (000300.SH vs 000300.XSHG)
    from run_params_from_spec import params_from_args as _pfa, _add_common_overrides  # noqa: E402
    import argparse as _ap
    _p = _ap.ArgumentParser(); _p.add_argument("spec_md"); _add_common_overrides(_p)
    ns = _p.parse_args([a.spec_md,
                        "--backtest-universe", a.universe,
                        "--rebalance-mode", a.rebalance_mode, "--rebalance-period", str(a.rebalance_period),
                        # 基准按域取平台定义 (沪深300=沪深300指数 …), 全市场按本研究 SPEC 用中证全指。
                        # 2026-09-19 之前这里对两个域都硬写了万得全A —— 用户指出后改。
                        "--benchmark", _SPEC_BM[0], "--benchmark-field", _SPEC_BM[1],
                        "--engine", "lightbacktest", "--barra-fields", "none"]
                       + (["--start", a.bt_start] if a.bt_start else []) + (["--n-groups", str(a.n_groups)] if a.n_groups else []))
    # 域声明了 min_start 却没传 --bt-start: 前段池为空, 回测要么报错要么产出一段全 NaN, 直接拦
    if _sp.get("min_start") and not a.bt_start:
        raise SystemExit(f"域 {a.universe} 成分自 {_sp['min_start']} 起才有, 必须传 --bt-start")
    rp = _pfa(ns)
    bt = rp.backtest
    round_dir = Path(a.round_dir)
    i, n = (int(x) for x in a.shard.split("/"))
    codes = sorted(d.name for d in (round_dir / "factors").iterdir()
                   if d.is_dir() and d.name.startswith(a.prefix) and (d / "score.parquet").exists())
    codes = [c for k, c in enumerate(codes) if k % n == i]
    if a.skip_existing:
        # 跳过「已出产物」与「已失败过」两类。后者必须跳 —— 网格里有一批结构性跑不出回测的
        # 格子 (稀疏到凑不出有效调仓日程), 永远不会有 summary.parquet; 不记账就会在分批回收的
        # 循环里被反复重试, 循环永不收敛。要重试它们, 删掉对应的 sweep_error.txt 即可。
        codes = [c for c in codes
                 if not (round_dir / "factors" / c / "summary.parquet").exists()
                 and not (round_dir / "factors" / c / "sweep_error.txt").exists()]
    total_left = len(codes)
    if a.max_factors and len(codes) > a.max_factors:
        codes = codes[:a.max_factors]
    print(f"[sweep] 域 {a.universe} 分片 {i}/{n}: 剩 {total_left} 个, 本轮跑 {len(codes)} 个", flush=True)
    if not codes:
        return 0

    _install_matrix_cache()
    runner = FactorRunner(user="sweep", factor_name="lhb_l2_fingerprint",
                          close_field=bt.close_field or "", adj_factor_field=bt.adj_factor_field)
    # ── 基准只在分片启动时取一次 ──────────────────────────────────────────────
    # 平台把万得全A 的单指数 matrix 并进了全指数收盘矩阵 (21118 × 12716 ≈ 2.1 GB),
    # MatrixAdapter 无进程内缓存 —— 每个因子都为取 881001.WI 一列重载整块。
    # run_score_backtest 的 benchmark_close 形参可直接收 Series, 传了就不会再去 load。
    from quant_core.data.matrix import MatrixAdapter
    _t = time.time()
    _raw = MatrixAdapter().get_matrix(bt.benchmark_field, columns=[_BM_COL], warn_stale=False)[_BM_COL]
    _raw.index = pd.to_datetime(_raw.index.get_level_values(-1) if _raw.index.nlevels > 1 else _raw.index)
    bmk = _raw[~_raw.index.duplicated(keep="last")].sort_index().astype(float)
    print(f"[sweep] 基准 {bt.benchmark} 预热完成 {time.time()-_t:.0f}s, {len(bmk)} 个交易日", flush=True)

    from dataclasses import replace as _replace
    bt = _replace(bt, output_items=OUT_ITEMS)
    t0 = time.time(); ctx = None
    for k, code in enumerate(codes, 1):
        fd = round_dir / "factors" / code
        try:
            score = pd.read_parquet(fd / "score.parquet"); score.index = pd.to_datetime(score.index)
            if ctx is None:
                ctx = runner.resolve_universe_context(factor=None, factor_code=code, universe=bt.universe)
            tu = runner.load_target_universe_frame(ctx, score.index, columns=score.columns) if bt.universe else None
            run_score_backtest(fd / "score.parquet", fd, bt, target_universe=tu,
                               benchmark_close=bmk,
                               write_legacy=False, write_charts=False, max_workers=1)
        except Exception as e:                       # 单因子失败不拖垮整片
            (fd / "sweep_error.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
            print(f"[sweep] ★ {code}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            continue
        if k % 10 == 0 or k == len(codes):
            el = time.time() - t0
            print(f"[sweep] {a.universe} {i}/{n}  {k}/{len(codes)}  {el:.0f}s ({el/k:.1f}s/因子)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
