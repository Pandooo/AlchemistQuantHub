from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from quant_core.factor.backtest import DEFAULT_RQ_ADJ_FACTOR_FIELD


def _load_run_params_module():
    path = Path("agent/skills/factor/backtest/scripts/run_params_from_spec.py")
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("run_params_from_spec_for_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _spec(adj_value: str = "None") -> str:
    return f"""
# SPEC

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2020-01-01` | 必填 | test | score 计算起点 | — |
| `end` | `2020-12-31` | 必填 | test | score 计算终点 | — |
| `universe` | `all_market` | 必填 | test | 股票池 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | test | 对齐价格 | — |
| `adj_factor_field` | `{adj_value}` | 非默认时必填 | test | score 阶段复权口径 | — |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | test | 收益窗口 | — |
| `entry_lag` | `1` | `1` | 建议显式 | test | 建仓延迟 | — |
| `n_groups` | `10` | `10` | 建议显式 | test | 分组 | — |
| `direction` | `high` | `high` | 建议显式 | test | 方向 | — |
| `universe` | `all_market` | `None` | 非默认时必填 | test | 股票池 | — |
| `start` | `2020-01-01` | `None` | 非默认时必填 | test | 起点 | — |
| `end` | `2020-12-31` | `None` | 非默认时必填 | test | 终点 | — |
| `fuzzy_rebalance_start` | `false` | `true` | 非默认时必填 | test | 起点 | — |
| `winsorize_sigma` | `None` | `3.0` | 必填 | test | 截面去极值 | 显式 no-op |
| `standardize` | `none` | `rank_pct` | 必填 | test | 截面标准化 | 显式 no-op |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | test | 交易过滤 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | test | 收益价格 | — |
| `adj_factor_field` | `{adj_value}` | 同左 | 非默认时必填 | test | 收益复权 | — |

### 7.4 runtime / artifact inputs

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `none` | 必填 | test | 运行模式 | — |

## 8 Backtest预期
"""


def test_spec_none_adj_factor_uses_default_adjusted_close() -> None:
    module = _load_run_params_module()
    params = module.build_factor_run_params_from_spec(_spec("None"))

    assert params.score.adj_factor_field == DEFAULT_RQ_ADJ_FACTOR_FIELD
    assert params.backtest.adj_factor_field == DEFAULT_RQ_ADJ_FACTOR_FIELD
    assert params.sources["score.adj_factor_field"] == "AQH default:ricequant adjusted close"
    assert params.sources["backtest.adj_factor_field"] == "AQH default:ricequant adjusted close"
    params.require_valid()


def test_spec_raw_adj_factor_disables_adjustment() -> None:
    module = _load_run_params_module()
    params = module.build_factor_run_params_from_spec(_spec("不复权"))

    assert params.score.adj_factor_field is None
    assert params.backtest.adj_factor_field is None
    assert params.sources["score.adj_factor_field"] == "SPEC.7:explicit_no_adjust"
    assert params.sources["backtest.adj_factor_field"] == "SPEC.7:explicit_no_adjust"
    params.require_valid()


def test_cli_disable_adj_factor_still_disables_adjustment() -> None:
    module = _load_run_params_module()
    params = module.build_factor_run_params_from_spec(_spec(), disable_adj_factor=True)

    assert params.score.adj_factor_field is None
    assert params.backtest.adj_factor_field is None
    assert params.sources["score.adj_factor_field"] == "CLI:--disable-adj-factor"
    assert params.sources["backtest.adj_factor_field"] == "CLI:--disable-adj-factor"
    params.require_valid()
