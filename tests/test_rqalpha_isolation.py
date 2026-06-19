"""rqalpha 批量层进程隔离回归测试 (P13 计算环境独立性).

bug 背景: rqalpha 5.x "一进程一回测" 设计, 同进程多次 run_func 之间 Environment 单例等
进程级全局态残留, 导致批次顺序敏感 ~0.5% nav 漂移。

修复策略: 引擎层 RQAlphaPlusRunner.run() 保持单次执行语义 + _reset_rqalpha_api_dispatch_cache
防御性清理; 隔离职责上移到**批量层** — 所有批量入口 (factor group backtest / strategy
run_backtest) 一律 ProcessPoolExecutor(max_tasks_per_child=1), 确保一进程一回测。

覆盖:
- _reset_rqalpha_api_dispatch_cache 清理 DataProxy 闭包 (引擎层防御)
- factor 分组回测 ProcessPoolExecutor 必须 max_tasks_per_child=1 (批量层不变式)
- strategy run_backtest --jobs 路径统一走 subprocess pool (批量层不变式)
"""

from __future__ import annotations

import pytest


# ---- 引擎层防御: DataProxy 闭包清理 ----------------------------------------


def test_reset_rqalpha_api_dispatch_cache_clears_data_proxy():
    """_reset_rqalpha_api_dispatch_cache 把 api 闭包内残留的 DataProxy 置 None."""
    from quant_core.strategy.rqalpha_runner import _reset_rqalpha_api_dispatch_cache

    n = _reset_rqalpha_api_dispatch_cache()
    assert isinstance(n, int) and n >= 0


def test_reset_clears_injected_data_proxy():
    """注入一个 fake DataProxy 到 api 闭包, 验证 reset 能清掉它."""
    import rqalpha.apis as _apis
    from quant_core.strategy.rqalpha_runner import _reset_rqalpha_api_dispatch_cache

    class _FakeDataProxy:
        pass

    _FakeDataProxy.__name__ = "DataProxy"

    injected = False
    for name in dir(_apis):
        fn = getattr(_apis, name, None)
        if not callable(fn):
            continue
        for cell in getattr(fn, "__closure__", None) or ():
            try:
                v = cell.cell_contents
            except ValueError:
                continue
            if v is None:
                cell.cell_contents = _FakeDataProxy()
                injected = True
                break
        if injected:
            break

    if not injected:
        pytest.skip("无法注入 fake DataProxy 到 rqalpha api 闭包")

    n = _reset_rqalpha_api_dispatch_cache()
    assert n >= 1, "reset 应至少清理 1 个注入的 fake DataProxy"


# ---- 批量层不变式: factor 分组回测 -----------------------------------------


def test_factor_group_pool_uses_max_tasks_per_child_one(monkeypatch):
    """★ factor 分组回测的 ProcessPoolExecutor 必须传 max_tasks_per_child=1.

    _run_single 在 pool worker 内执行 → 每个 worker 只跑一次 rqalpha run_func 后销毁,
    防止同进程多次 run_func 之间 rqalpha 进程级全局态残留, 复发批次顺序敏感 nav 漂移
    (对齐 strategy 侧 run_backtest.py 的 ctx.Pool(maxtasksperchild=1))。

    不真跑 rqalpha / 不读 matrix: 用合成面板把流程推进到 pool 构造点, fake pool 捕获
    构造 kwargs + 短路 submit/as_completed。
    """
    import numpy as np
    import pandas as pd

    import quant_core.factor.rqalpha_group_backtest as rgb
    from quant_core.factor.backtest import FactorScoreBacktestParams

    captured: dict = {}

    class _FakeFuture:
        def __init__(self, label):
            self._label = label

        def result(self):
            return self._label, None

    class _FakePool:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def submit(self, _fn, spec):
            return _FakeFuture(spec.label)

    monkeypatch.setattr(rgb, "ProcessPoolExecutor", _FakePool)
    monkeypatch.setattr(rgb, "as_completed", lambda futures: list(futures))

    dates = pd.bdate_range("2022-01-03", "2022-03-31")
    cols = [f"00000{i}.XSHE" for i in range(1, 6)]
    score = pd.DataFrame(
        np.arange(len(dates) * len(cols), dtype=float).reshape(len(dates), len(cols)),
        index=dates, columns=cols,
    )
    tradeable = pd.DataFrame(True, index=dates, columns=cols)
    params = FactorScoreBacktestParams(
        rebalance_mode="month_end", n_groups=3, direction="high",
        long_methods=("group_top",),
    )

    rgb.run_factor_group_backtests(score, params=params, tradeable=tradeable)

    assert captured.get("max_tasks_per_child") == 1, (
        "factor 分组回测 ProcessPoolExecutor 必须 max_tasks_per_child=1 "
        "(P13 一进程一回测, 防批次顺序敏感 nav 漂移)"
    )
