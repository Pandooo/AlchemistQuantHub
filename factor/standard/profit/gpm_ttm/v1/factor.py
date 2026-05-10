from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "GPM_TTM"
    factor_name = "TTM毛利率"
    author = "lty"
    version = "0.1.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    description = "营业总收入减营业总成本后再除以营业总收入。"
    dependencies = (
        Dependency("gpm_ttm", window=1),
    )

    def calc(self, data):
        return data["gpm_ttm"].iloc[-1]
