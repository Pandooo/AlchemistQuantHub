"""
{module_description}

此模块是 quant_core/factor/ops/ 的代码组件 (高门槛毕业算子, AQH 中极少).
通过 /auto-factor-replicate:ops skill 维护. 默认形态是 operators/<NAME>.md 公式 markdown,
仅满足 SKILL §4.2 毕业条件 (≥5 因子重复 + 数值一致性 + 公式复杂 + 6mo 稳定)
才进入本目录.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# version: 1
def compute_example(
    data: pd.DataFrame | pd.Series,
    window: int,
    *,
    min_periods: int | None = None,
    # 新增参数放在这里, 必须有默认值
) -> pd.DataFrame | pd.Series:
    """一句话描述函数功能.

    数学公式:
        Result_t = f(data[t-window+1 : t])

    引用来源 (P8 §0.1 收录追溯, frontmatter sources 字段同步):
        - 教科书 / 研报 / 算子库引用

    Args:
        data       : 输入数据 (支持 Series 单品种或 DataFrame 多品种)
        window     : 计算窗口 (bar 数, 调用方负责频率换算)
        min_periods: 最小有效数据量 (默认 = window)

    Returns:
        与输入同类型同 shape 的计算结果

    Example:
        >>> atr = compute_example(close_df, window=20)
    """
    if min_periods is None:
        min_periods = window

    result = data.rolling(window=window, min_periods=min_periods).mean()

    return result
