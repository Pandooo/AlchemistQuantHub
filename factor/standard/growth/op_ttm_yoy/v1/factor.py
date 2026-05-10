from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "OP_TTM_YOY"
    factor_name = "TTM营业收入同比增速"
    author = "lty"
    version = "0.1.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    description = "营业总收入相对上年同期的同比增速。"
    dependencies = (
        Dependency("op_ttm_yoy", window=1),
    )

    def calc(self, data):
        return data["op_ttm_yoy"].iloc[-1]
