from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "EP_TTM"
    factor_name = "TTM市盈率倒数"
    author = "lty"
    version = "0.1.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    description = "对 TTM 市盈率取倒数得到的价值信号。"
    dependencies = (
        Dependency("ep_ttm", window=1),
    )

    def calc(self, data):
        return data["ep_ttm"].iloc[-1]
