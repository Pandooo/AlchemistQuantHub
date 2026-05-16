from quant_core.factor.legacy import BaseFactor, Dependency

MAT_PE = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
MAT_PB = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"
MAT_DIV = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"


class Factor(BaseFactor):
    factor_code = "VALUE_BLEND"
    factor_name = "价值综合评分"
    author = "lty"
    version = "0.2.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "EP(1/PE) + BP(1/PB) + 股息率 截面 zscore 等权合成."
    dependencies = (
        Dependency(MAT_PE, window=1),
        Dependency(MAT_PB, window=1),
        Dependency(MAT_DIV, window=1),
    )

    def calc(self, data):
        def _zscore(s):
            mu, std = s.mean(), s.std()
            return (s - mu) / std if std > 0 else s * 0

        ep = _zscore(1.0 / data[MAT_PE].iloc[-1])
        bp = _zscore(1.0 / data[MAT_PB].iloc[-1])
        div = _zscore(data[MAT_DIV].iloc[-1])
        return (ep + bp + div) / 3
