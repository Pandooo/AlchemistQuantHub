"""ricequant 注销回购金额日度宽表 (source_normalized, 稀疏宽表)。

孤儿消融迁移 (2026-07-02): 源脚本 ``build_event_stream_matrices.py`` 的
``_build_cancel_amount_wide`` 于管线收束时随脚本删除, 本文件自 git 历史
(d45e3335~1) 取回逻辑真搬 (口径复用 strategy persistent_buyback_cancel SPEC
v0.3.2 D1 已验证规则)。

- fact: write_off_date (注销登记日) 锚定 + 排除激励/业绩承诺 + percent>=0.5%
- int : 实施完成公告日 date 锚定 + 强注销文本 + 排除激励/条件性注销 + percent>=0.5%
  (✗作废口径, r6 巨潮对账证实双重前视, 仅留审计对照)

稀疏宽表 (无事件日 NaN 行), 密集化到 A 股交易日历 (非交易日事件顺延下一交易日,
可见性保守方向); ann==biz=事件日, 单层 biz_date index 落盘 (与现存产物一致)。
消费端: factor Dependency(window=N) 窗口切片后 sum 即滚动累计金额。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_symbol_series

_CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"


def _densify_to_calendar(wide: pd.DataFrame, cal_raw: pd.DataFrame) -> pd.DataFrame:
    """稀疏事件宽表 → A 股交易日历密集化 (原脚本逻辑原样搬运)。"""
    cal_df = cal_raw
    if isinstance(cal_df.index, pd.MultiIndex):
        cal_df = cal_df.copy()
        cal_df.index = pd.DatetimeIndex(cal_df.index.get_level_values("biz_date"))
    cal = pd.DatetimeIndex(cal_df[cal_df["cn"] == 1].index.unique()).sort_values()
    cal = cal[(cal >= wide.index.min()) & (cal <= max(wide.index.max(), cal[-1]))]
    off_cal = wide.index.difference(cal)
    if len(off_cal):
        next_td = pd.Series(cal, index=cal).reindex(wide.index.union(cal)).bfill().reindex(off_cal)
        mapped = wide.index.to_series()
        mapped.loc[off_cal] = next_td
        wide = wide.groupby(mapped.values).sum(min_count=1)
        wide.index = pd.DatetimeIndex(wide.index)
    wide = wide.reindex(cal)
    wide.index.name = "biz_date"
    return wide


class _CancelAmountBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_buy_back - 注销回购金额日度宽表"
    scope = "A 股全市场"
    adjusted = "不复权 (事件金额)"
    frequency = "1d (稀疏)"
    known_limitations = (
        "稀疏宽表: 仅事件日有值, 全 NaN 行不补 — 消费端窗口 sum 后 0 应转 NaN (事件池外)",
        "buy_back_value 单位元; 与 wind s_val_mv (万元) 运算需 ×1e4",
        "供应商 2019-2023 段为 2024 年批量回填, 回测有效, 实盘可得性需另验",
    )
    same_source_other = (
        {
            "path": "matrix/ricequant_cn_eq_stock_buy_back_event",
            "diff_desc": "事件长表 (全 procedure 行, 通用资产); 本宽表为其口径化派生, 供 factor Dependency 消费",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_buy_back",
            ref_type="raw",
            fields=(
                "secu_code",
                "date",
                "procedure",
                "purpose",
                "buy_back_value",
                "buy_back_percent",
                "write_off_date",
            ),
        ),
        MatrixDependency(ref=_CALENDAR_MATRIX, ref_type="matrix"),
    )

    _basis: str = ""

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        done = raw[raw["procedure"] == "实施完成"].copy()
        purpose = done["purpose"].fillna("")
        not_incentive = ~purpose.str.contains("激励对象|限制性股票")
        pct_ok = done["buy_back_percent"] >= 0.005
        if self._basis == "fact":
            sel = done[
                done["write_off_date"].notna()
                & not_incentive
                & ~purpose.str.contains("业绩承诺|业绩补偿")
                & pct_ok
            ].copy()
            sel["event_date"] = pd.to_datetime(sel["write_off_date"])
        else:  # int
            strong = purpose.str.contains("减少注册资本|用于注销|予以注销|全部注销|注销减资")
            cond_only = (
                purpose.str.contains("未能|逾期|尚未|未使用完毕|未转让|未出售")
                & purpose.str.contains("员工持股|股权激励")
                & ~purpose.str.contains("减少注册资本")
            )
            sel = done[strong & not_incentive & ~cond_only & pct_ok].copy()
            sel["event_date"] = pd.to_datetime(sel["date"])

        sel["symbol"] = normalize_symbol_series(sel["secu_code"], "stock")
        sel = sel[sel["buy_back_value"].notna() & (sel["buy_back_value"] > 0)]
        wide = (
            sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
        )
        cal_raw = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return _densify_to_calendar(wide, cal_raw)


class CancelAmountFactMatrix(_CancelAmountBase):
    matrix_name = "ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact"
    transform_desc = (
        "source_normalized 稀疏宽表: 事实口径: write_off_date (注销登记日) 锚定, "
        "排除激励对象/限制性股票/业绩承诺, percent>=0.5%; "
        "同日多事件金额求和 pivot 为 date×symbol; 无事件日为 NaN (消费端勿填 0 — 事件池语义); "
        "事件日=注销公告/登记日即可见日 (ann==biz, PIT 干净)。"
    )
    derivation = (
        "filter(procedure=='实施完成' & write_off_date notna & 排除激励/业绩承诺 & percent>=0.005) "
        "→ groupby(write_off_date,symbol).buy_back_value.sum() → pivot → reindex(交易日历)"
    )
    _basis = "fact"


class CancelAmountIntMatrix(_CancelAmountBase):
    matrix_name = "ricequant_cn_eq_stock_buyback_1d_cancel_amount_int"
    transform_desc = (
        "source_normalized 稀疏宽表: 意图口径 ✗作废 (r6 巨潮对账): date 实为方案首公告日 "
        "(非完成公告日), 完成行 procedure/buy_back_value 为终态回填 → 本口径=方案公告日使用"
        "终态金额=双重前视; 强注销文本匹配, 排除激励/条件性注销, percent>=0.5%; "
        "★事件日=方案首公告日, 行内金额为终态回填 — 非 PIT, 消费即前视 (仅留审计对照)。"
    )
    derivation = (
        "filter(procedure=='实施完成' & 强注销文本 & 排除激励/条件性注销 & percent>=0.005) "
        "→ groupby(date,symbol).buy_back_value.sum() → pivot → reindex(交易日历)"
    )
    known_limitations = _CancelAmountBase.known_limitations + (
        "✗作废口径 (双重前视), 禁止新因子消费; 仅留历史审计对照",
    )
    _basis = "int"
