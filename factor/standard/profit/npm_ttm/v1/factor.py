from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "NPM_TTM"
    factor_name = "TTM扣非归母净利率"
    author = "lty"
    version = "0.1.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    description = "扣非归母净利润除以营业总收入。"
    dependencies = (
        Dependency("npm_ttm", window=1),
    )

    def calc(self, data):
        return data["npm_ttm"].iloc[-1]
