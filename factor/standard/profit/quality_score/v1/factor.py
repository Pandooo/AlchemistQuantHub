from quant_core.factor.legacy import BaseFactor, Dependency

MAT_ROE = "ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm"
MAT_GPM = "ricequant_cn_eq_stock_profitability_1d_gross_profit_margin_ttm"
MAT_NPM = "ricequant_cn_eq_stock_profitability_1d_net_profit_margin_ttm"


class Factor(BaseFactor):
    factor_code = "QUALITY_SCORE"
    factor_name = "质量综合评分"
    author = "lty"
    version = "0.2.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "ROE + GPM + NPM 截面 zscore 等权合成."
    dependencies = (
        Dependency(MAT_ROE, window=1),
        Dependency(MAT_GPM, window=1),
        Dependency(MAT_NPM, window=1),
    )

    def calc(self, data):
        def _zscore(s):
            mu, std = s.mean(), s.std()
            return (s - mu) / std if std > 0 else s * 0

        roe = _zscore(data[MAT_ROE].iloc[-1])
        gpm = _zscore(data[MAT_GPM].iloc[-1])
        npm = _zscore(data[MAT_NPM].iloc[-1])
        return (roe + gpm + npm) / 3
