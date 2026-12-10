#!/usr/bin/env python3
"""us_cmm_research r1 — 项目层 backtest driver (薄包装, 不复制平台逻辑)。

背景 (SPEC.7.2.2): `run_params_from_spec.py` 只解析标量参数, 不解析 `FactorScoreBacktestParams`
的两个 dict 字段 `market_fields` / `lightbacktest_options`; 而美股 chain 轴 + lightbacktest 必须覆盖
行情字段 (默认是米筐 A 股) 与整手规则 (默认 cn_board)。本脚本只做一件事:
在调用平台 `run_backtest.py` 的 `main()` 之前, 把 SPEC.7.2.2 声明的两个 dict 注入解析出的
`FactorScoreBacktestParams` (dataclasses.replace), 其余 (产物 / 报告 / 谱系 / 回检) 全部复用平台脚本。

用法 (参数与平台 run_backtest.py 完全一致):
  .venv/bin/python3 exploration/run_backtest_r1.py --round-dir rounds/r1 --spec-md SPEC.md --factor-py exploration/factor.py [--workers 1] ...
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SKILL_SCRIPTS = PROJECT_ROOT / "agent" / "skills" / "factor" / "backtest" / "scripts"
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import run_backtest  # noqa: E402  (平台脚本)

# SPEC.7.2.2 (v0.1.1) — 唯一事实源是 SPEC, 这里逐字对应
MARKET_FIELDS = {
    "close": "gild_us_eq_stock_1d_close",
    "adj_factor": "gild_us_eq_stock_1d_adj_factor",
    "volume": "gild_us_eq_stock_1d_volume",
    "open": "gild_us_eq_stock_1d_open",
}
LIGHTBACKTEST_OPTIONS = {
    "lot_rule": "none",
    "corporate_actions": "adj_factor",
    "delist_liquidate": True,
    "price_type": "close",
}

_orig_params_from_args = run_backtest.params_from_args


def _params_with_us_overrides(args):
    run_params = _orig_params_from_args(args)
    bt = run_params.backtest
    if str(bt.engine).lower() != "lightbacktest":
        raise SystemExit(
            f"SPEC.7 engine={bt.engine!r}: 美股 chain 轴只能走 lightbacktest (RQAlpha 无法按 chain_id 建仓, 见 SPEC.7.2)"
        )
    patched = replace(bt, market_fields=dict(MARKET_FIELDS), lightbacktest_options=dict(LIGHTBACKTEST_OPTIONS))
    patched.validate()
    run_params = replace(run_params, backtest=patched)          # FactorRunParams 是 frozen dataclass
    run_params.sources["backtest.market_fields"] = "SPEC.7.2.2 (project driver run_backtest_r1.py)"
    run_params.sources["backtest.lightbacktest_options"] = "SPEC.7.2.2 (project driver run_backtest_r1.py)"
    print(f"[run_backtest_r1] 注入 market_fields={MARKET_FIELDS} lightbacktest_options={LIGHTBACKTEST_OPTIONS}", flush=True)
    return run_params


run_backtest.params_from_args = _params_with_us_overrides

# --workers N 时平台脚本用 `sys.executable <run_backtest.py> --filter-exact CODE` 起子进程, 子进程不经本 driver →
# 注入丢失 (r2 首跑实测: market_fields=None → 行情字段回退 A 股默认, 净值恒 0 而 IC 正常)。
# 这里把子进程命令里的平台脚本路径替换成本 driver (CLI 完全一致), 让子进程同样带注入。
_orig_child_command = run_backtest._child_command
_PLATFORM_SCRIPT = str(Path(run_backtest.__file__).resolve())
_DRIVER_SCRIPT = str(Path(__file__).resolve())


def _child_command_via_driver(args, factor_code):
    cmd = _orig_child_command(args, factor_code)
    return [_DRIVER_SCRIPT if part == _PLATFORM_SCRIPT else part for part in cmd]


run_backtest._child_command = _child_command_via_driver

if __name__ == "__main__":
    sys.exit(run_backtest.main())
