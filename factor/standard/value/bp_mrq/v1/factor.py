from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "BP_MRQ"
    factor_name = "账面市值比"
    author = "lty"
    version = "0.1.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    description = "对 MRQ 市净率取倒数得到的价值信号。"
    dependencies = (
        Dependency("bp_mrq", window=1),
    )

    def calc(self, data):
        return data["bp_mrq"].iloc[-1]
