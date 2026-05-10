from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "NP_TTM_YOY"
    factor_name = "TTM扣非归母净利润同比增速"
    author = "lty"
    version = "0.1.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    description = "扣非归母净利润相对上年同期的同比增速。"
    dependencies = (
        Dependency("np_ttm_yoy", window=1),
    )

    def calc(self, data):
        return data["np_ttm_yoy"].iloc[-1]
