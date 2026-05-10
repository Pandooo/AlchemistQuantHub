from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "ROE_TTM_YOY"
    factor_name = "TTM净资产收益率同比增速"
    author = "lty"
    version = "0.1.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    description = "ROE 相对上年同期 ROE 的同比增速。"
    dependencies = (
        Dependency("roe_ttm_yoy", window=1),
    )

    def calc(self, data):
        return data["roe_ttm_yoy"].iloc[-1]
