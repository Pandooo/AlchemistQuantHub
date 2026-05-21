"""Mask 框架单测.

验证:
1. masks=() 默认不影响旧因子行为
2. 全局 mask (applies_to=()) 把命中 (date, symbol) 在所有 dep 中改 NaN
3. applies_to 限定只 mask 部分字段
4. mask 字段不出现在 calc 接收的 data dict 里
5. callable rule 工作
6. 各种 rule method (eq / ne / gt / isin / notna) 语义正确
7. mask field 与 Dependency.field 同名时报错
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.factor.base import BaseFactor, Dependency, Mask
from quant_core.factor.execute import execute_factor


def _make_loader(frames: dict[str, pd.DataFrame]):
    def loader(field: str) -> pd.DataFrame:
        return frames[field].copy()

    return loader


@pytest.fixture
def base_frames() -> dict[str, pd.DataFrame]:
    """4 日 × 3 股的合成数据.

    close 全部正常; st_flag 在 (d2, 000002) 标 1; trade_status 在 (d3, 000003) 是 'suspended'.
    """
    dates = pd.bdate_range("2024-01-02", periods=4).strftime("%Y-%m-%d").tolist()
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    close = pd.DataFrame(
        np.array(
            [
                [10.0, 20.0, 30.0],
                [11.0, 21.0, 31.0],
                [12.0, 22.0, 32.0],
                [13.0, 23.0, 33.0],
            ]
        ),
        index=dates,
        columns=symbols,
    )
    high = close + 1.0
    st_flag = pd.DataFrame(
        np.array(
            [
                [0, 0, 0],
                [0, 1, 0],
                [0, 1, 0],
                [0, 1, 0],
            ]
        ),
        index=dates,
        columns=symbols,
        dtype=float,
    )
    trade_status = pd.DataFrame(
        [
            ["trading", "trading", "trading"],
            ["trading", "trading", "trading"],
            ["trading", "trading", "suspended"],
            ["trading", "trading", "trading"],
        ],
        index=dates,
        columns=symbols,
    )
    return {"close": close, "high": high, "st_flag": st_flag, "trade_status": trade_status}


# ─── 1. 默认无 mask 不影响旧因子 ─────────────────────────────────────────────

class _NoMaskFactor(BaseFactor):
    factor_code = "NO_MASK"
    dependencies = (Dependency("close", window=2),)

    def calc(self, data):
        return data["close"].iloc[-1]


def test_no_mask_default_unchanged(base_frames):
    out = execute_factor(_NoMaskFactor, data_loader=_make_loader(base_frames))
    # 4 期 dep window=2 → 输出 4 行 (含 d1); 但 _build_window_data 切窗能拿到 d1 (window=2 的 d1 切到 [d1, d1])
    assert out.shape == (4, 3)
    assert out.notna().all().all(), "无 mask 时不应有任何 NaN"
    pd.testing.assert_series_equal(
        out.iloc[-1], base_frames["close"].iloc[-1], check_names=False,
    )


# ─── 2. 全局 mask: applies_to=() 默认套到所有 dep ──────────────────────────────

class _GlobalMaskFactor(BaseFactor):
    factor_code = "GLOBAL_MASK"
    dependencies = (Dependency("close", window=2), Dependency("high", window=2))
    masks = (Mask(field="st_flag", rule="eq", value=1, name="st"),)
    last_calc_data: dict | None = None

    def calc(self, data):
        type(self).last_calc_data = {k: v.copy() for k, v in data.items()}
        return data["close"].iloc[-1]


def test_global_mask_nans_all_deps(base_frames):
    _GlobalMaskFactor.last_calc_data = None
    out = execute_factor(_GlobalMaskFactor, data_loader=_make_loader(base_frames))
    # d4 (最后一日): (d4, 000002) st_flag==1 → close 该位置应该是 NaN
    assert pd.isna(out.iloc[-1]["000002.SZ"]), "ST 股最后一日因子值应为 NaN"
    assert not pd.isna(out.iloc[-1]["000001.SZ"]), "非 ST 股不应被 mask"
    assert not pd.isna(out.iloc[-1]["000003.SZ"])
    # 验证 calc 拿到的 data 字段 — 既包含 close 也包含 high, 都已经被 NaN 化, mask 字段不在
    last = _GlobalMaskFactor.last_calc_data
    assert set(last.keys()) == {"close", "high"}, "mask 字段不应出现在 calc data 里"
    assert pd.isna(last["close"].iloc[-1]["000002.SZ"])
    assert pd.isna(last["high"].iloc[-1]["000002.SZ"]), "全局 mask 应同时 mask high 字段"


# ─── 3. applies_to 限定: 只 mask 指定字段 ──────────────────────────────────────

class _LimitedMaskFactor(BaseFactor):
    factor_code = "LIMITED_MASK"
    dependencies = (Dependency("close", window=2), Dependency("high", window=2))
    masks = (Mask(field="st_flag", rule="eq", value=1, applies_to=("close",)),)
    last_calc_data: dict | None = None

    def calc(self, data):
        type(self).last_calc_data = {k: v.copy() for k, v in data.items()}
        return data["close"].iloc[-1]


def test_applies_to_limits_scope(base_frames):
    _LimitedMaskFactor.last_calc_data = None
    execute_factor(_LimitedMaskFactor, data_loader=_make_loader(base_frames))
    last = _LimitedMaskFactor.last_calc_data
    assert pd.isna(last["close"].iloc[-1]["000002.SZ"]), "close 应被 mask"
    assert not pd.isna(last["high"].iloc[-1]["000002.SZ"]), "high 不在 applies_to 里, 不应被 mask"


# ─── 4. mask 字段不进 calc data dict ───────────────────────────────────────────

def test_mask_field_invisible_to_calc(base_frames):
    _GlobalMaskFactor.last_calc_data = None
    execute_factor(_GlobalMaskFactor, data_loader=_make_loader(base_frames))
    assert "st_flag" not in _GlobalMaskFactor.last_calc_data
    assert "trade_status" not in _GlobalMaskFactor.last_calc_data


# ─── 5. callable rule ────────────────────────────────────────────────────────

class _CallableMaskFactor(BaseFactor):
    factor_code = "CALLABLE_MASK"
    dependencies = (Dependency("close", window=2),)
    # callable rule: 接收 mask 字段切片, 返回 bool DataFrame
    masks = (Mask(field="st_flag", rule=lambda df: df > 0, name="any_positive"),)

    def calc(self, data):
        return data["close"].iloc[-1]


def test_callable_rule(base_frames):
    out = execute_factor(_CallableMaskFactor, data_loader=_make_loader(base_frames))
    # st_flag > 0 仅 (d2/d3/d4, 000002) — 末日 000002 应 NaN, 其余正常
    assert pd.isna(out.iloc[-1]["000002.SZ"])
    assert not pd.isna(out.iloc[-1]["000001.SZ"])


# ─── 6. 各 rule method 语义 ──────────────────────────────────────────────────


def test_rule_isin(base_frames):
    class F(BaseFactor):
        factor_code = "ISIN"
        dependencies = (Dependency("close", window=2),)
        masks = (Mask(field="trade_status", rule="isin", value=("suspended", "halt")),)

        def calc(self, data):
            return data["close"].iloc[-1]

    out = execute_factor(F, data_loader=_make_loader(base_frames))
    # d3 (000003, suspended) 被 mask, d4 已 trading 不 mask
    assert pd.isna(out.loc[out.index[2]]["000003.SZ"])
    assert not pd.isna(out.iloc[-1]["000003.SZ"])


def test_rule_ne(base_frames):
    class F(BaseFactor):
        factor_code = "NE"
        dependencies = (Dependency("close", window=2),)
        masks = (Mask(field="trade_status", rule="ne", value="trading"),)

        def calc(self, data):
            return data["close"].iloc[-1]

    out = execute_factor(F, data_loader=_make_loader(base_frames))
    # d3 (000003) trade_status='suspended' != 'trading' → mask
    assert pd.isna(out.loc[out.index[2]]["000003.SZ"])


def test_rule_gt(base_frames):
    class F(BaseFactor):
        factor_code = "GT"
        dependencies = (Dependency("close", window=2),)
        masks = (Mask(field="st_flag", rule="gt", value=0),)

        def calc(self, data):
            return data["close"].iloc[-1]

    out = execute_factor(F, data_loader=_make_loader(base_frames))
    assert pd.isna(out.iloc[-1]["000002.SZ"])


# ─── 7. mask field 与 dependency field 重名报错 ──────────────────────────────

def test_mask_field_conflict_with_dep(base_frames):
    class F(BaseFactor):
        factor_code = "CONFLICT"
        dependencies = (Dependency("close", window=2),)
        masks = (Mask(field="close", rule="eq", value=0),)

        def calc(self, data):
            return data["close"].iloc[-1]

    with pytest.raises(ValueError, match="重名"):
        execute_factor(F, data_loader=_make_loader(base_frames))


# ─── 8. 输出结构不变 (left-join right 项不破坏 columns/index) ──────────────────

def test_mask_preserves_structure(base_frames):
    """关键不变量: mask 仅改值, 不改 columns / index 结构."""
    no_mask_out = execute_factor(_NoMaskFactor, data_loader=_make_loader(base_frames))
    masked_out = execute_factor(_GlobalMaskFactor, data_loader=_make_loader(base_frames))
    # column 与 index 应当完全一致
    pd.testing.assert_index_equal(no_mask_out.index, masked_out.index)
    pd.testing.assert_index_equal(no_mask_out.columns, masked_out.columns)
