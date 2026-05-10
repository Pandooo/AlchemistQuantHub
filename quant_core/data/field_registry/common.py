"""字段定义辅助 — raw_field_spec 工厂。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from quant_core.data.field_registry.spec import DataFieldSpec

if TYPE_CHECKING:
    pass


_MARKET_CODES = {
    "open", "close", "high", "low", "volume", "amount", "vwap", "prev_close",
    "raw_close", "adj_factor", "adj_volume",
    "is_st", "is_suspended", "is_delisted",
    "total_share", "float_share", "float_a_share",
    "total_mkt_cap", "float_mkt_cap", "free_float_mkt_cap",
    "turnover_d", "free_turnover_d",
    "cash_dividend_per_share_pre_tax", "dividend_rate",
}
_MONEYFLOW_CODES = {
    "buy_amount_xl", "buy_amount_l", "buy_amount_m", "buy_amount_s",
    "sell_amount_xl", "sell_amount_l", "sell_amount_m", "sell_amount_s",
    "net_amount_xl", "net_amount_l", "net_amount_m", "net_amount_s", "net_amount_main",
    "net_pct_xl", "net_pct_l", "net_pct_m", "net_pct_s", "net_pct_main",
}
_SECTOR_CODES = {"citics_l1", "citics_l2", "citics_l3", "sw_l1", "sw_l2", "sw_l3"}


def _primary_matrix_name(code: str) -> str:
    """主选源 (gild) 的 matrix 命名。"""
    if code in _MARKET_CODES:
        return f"gild_cn_eq_index_quote_1d_{code}"
    if code in _MONEYFLOW_CODES:
        return f"gild_cn_eq_index_moneyflow_1d_{code}"
    if code in _SECTOR_CODES:
        return f"gild_cn_eq_industry_classify_1d_{code}"
    return f"gild_cn_eq_misc_1d_{code}"


def _alternative_matrix_names(code: str) -> tuple[str, ...]:
    """同字段的备选源 matrix 命名 (与 .md 4 节"替代方向"联动)。

    主选: gild; 备选: tushare / wind / ricequant (按业务可获得性)
    """
    if code in _MARKET_CODES:
        return (
            f"tushare_cn_eq_index_quote_1d_{code}",
            f"wind_cn_eq_index_quote_1d_{code}",
            f"ricequant_cn_eq_index_quote_1d_{code}",
        )
    if code in _MONEYFLOW_CODES:
        return (f"wind_cn_eq_index_moneyflow_1d_{code}",)
    if code in _SECTOR_CODES:
        return (f"wind_cn_eq_industry_classify_1d_{code}",)
    return ()


def raw_field_spec(
    *,
    code: str,
    name: str,
    category: str,
    unit: str = "未定义",
    definition: str,
    notes: str,
    frequency: str = "daily",
    shape: str = "date x symbol matrix",
) -> DataFieldSpec:
    primary = _primary_matrix_name(code)
    return DataFieldSpec(
        code=code,
        name=name,
        category=category,
        unit=unit,
        frequency=frequency,
        shape=shape,
        definition=definition,
        notes=notes,
        matrix_name=primary,
        primary_matrix_name=primary,
        alternative_matrix_names=_alternative_matrix_names(code),
        load_matrix=None,
    )
