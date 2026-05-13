from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "QUALITY_SCORE"
    factor_name = "质量得分"
    author = "lty"
    version = "0.1.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    description = "ROE、毛利率、净利率三个盈利指标做截面 zscore 后等权合成。"
    dependencies = (
        Dependency("roe_ttm", window=1),
        Dependency("gpm_ttm", window=1),
        Dependency("npm_ttm", window=1),
    )

    def calc(self, data):
        roe = data["roe_ttm"].iloc[-1]
        gpm = data["gpm_ttm"].iloc[-1]
        npm = data["npm_ttm"].iloc[-1]

        def zscore(s):
            valid = s.dropna()
            if len(valid) < 2:
                return s * 0  # 全 NaN 返回 0
            std = valid.std(ddof=0)
            if std == 0 or std != std:
                return s * 0
            return (s - valid.mean()) / std

        return (zscore(roe) + zscore(gpm) + zscore(npm)) / 3
