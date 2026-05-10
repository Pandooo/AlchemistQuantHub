from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "ROE_TTM"
    factor_name = "TTM净资产收益率"
    author = "lty"
    version = "0.1.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    description = "扣非归母净利润除以股东权益。"
    dependencies = (
        Dependency("roe_ttm", window=1),
    )

    def calc(self, data):
        return data["roe_ttm"].iloc[-1]
