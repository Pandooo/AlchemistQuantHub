"""字段注册表 — 自动扫描 items/ 子模块汇总 DataFieldSpec。"""

from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules

from quant_core.data.field_registry.spec import DataFieldSpec

VISIBLE_DATA_FIELD_CODES = {
    "adj_factor", "adj_volume", "amount", "cash_dividend_per_share_pre_tax", "close",
    "float_mkt_cap", "float_share", "float_a_share", "free_float_mkt_cap", "free_turnover_d",
    "is_suspended", "high", "is_delisted", "is_st",
    "citics_l1", "citics_l2", "citics_l3",
    "low",
    "buy_amount_xl", "sell_amount_xl", "buy_amount_l", "sell_amount_l",
    "buy_amount_m", "sell_amount_m", "buy_amount_s", "sell_amount_s",
    "net_amount_main", "net_amount_xl", "net_pct_xl", "net_amount_l", "net_pct_l",
    "net_amount_m", "net_pct_m", "net_amount_s", "net_pct_s", "net_pct_main",
    "open", "prev_close", "raw_close",
    "sw_l1", "sw_l2", "sw_l3",
    "total_share", "total_mkt_cap", "turnover_d", "volume", "vwap",
}


def list_data_field_specs() -> list[DataFieldSpec]:
    return [spec for code, spec in _data_field_specs().items() if code in VISIBLE_DATA_FIELD_CODES]


def list_all_data_field_specs() -> list[DataFieldSpec]:
    return list(_data_field_specs().values())


def get_data_field_spec(code: str) -> DataFieldSpec | None:
    return _data_field_specs().get(code)


def _data_field_specs() -> dict[str, DataFieldSpec]:
    if not hasattr(_data_field_specs, "_cache"):
        package_name = f"{__package__}.items"
        package = import_module(package_name)
        specs: dict[str, DataFieldSpec] = {}
        for module_info in sorted(iter_modules(package.__path__), key=lambda item: item.name):
            module = import_module(f"{package_name}.{module_info.name}")
            spec = getattr(module, "FIELD", None)
            if spec is None:
                continue
            if spec.code in specs:
                raise ValueError(f"duplicate data field code: {spec.code}")
            specs[spec.code] = spec
        _data_field_specs._cache = specs  # type: ignore[attr-defined]
    return _data_field_specs._cache  # type: ignore[attr-defined]
