from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "ROA_TTM"
    factor_name = "TTM总资产收益率"
    author = "lty"
    version = "0.1.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    description = "扣非归母净利润除以总资产。"
    dependencies = (
        Dependency("roa_ttm", window=1),
    )

    def calc(self, data):
        return data["roa_ttm"].iloc[-1]
