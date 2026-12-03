"""六风格得分 / 风格指数日收益 / 风格指数成分权重 matrix (raw 直转)。

上游 raw: ``.data/raw/style/macro_style/{score,index_ret,constituent}`` (平台自算, 管线
``data/pipeline/sources/style/macro_style/``)。本文件只做长表 → 宽表成形, 不改数值:

- 得分: 月末 × 股票, 每个风格一个 matrix (float32, 股票范围之外为空);
- 指数日收益: 交易日 × 六风格, 不扣费 / 扣费各一个 (float64, 保留 raw 精度);
- 成分期初权重: 月末 × 股票, 每个风格一个 matrix (非成分为空)。

PIT: 得分与成分 ann_date = biz_date = 信号月末 (月末收盘后可得); 日收益 ann_date = biz_date = 交易日。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW = ".data/raw/style/macro_style/"
_CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}
_PIPE = "data/pipeline/sources/style/macro_style (cli rebuild / update)"
_DEF = {
    "lvd": "11 个特征 (股息率、预期股息率、残差波动(低)、Beta(低)、盈利波动(低)、净资产增长稳定性、分红比率、大市值、分红持续性、低换手、第一大股东国有), 权重 ∝ 过去 36 个月截面解释力",
    "micro": "6 个特征 (流通市值(小)、成交额(小)、残差波动(高)、无分析师覆盖、非流动性、散户交易占比), 权重 ∝ 过去 36 个月截面解释力",
    "valq": "11 个特征 (ROE、毛利率、ROE 稳定性、投入资本回报率、带息负债占比(低)、资产毛利率、重资产占比(低)、预收款占比、货币资金占总资产、毛利率波动(低)、自由现金流占总资产), 银行与非银金融不参与 (得分 0), 权重 ∝ 过去 36 个月截面解释力",
    "growth": "12 个特征 (Barra 成长、总资产同比、预期净利增速、收入增速、收入五年增长、研发强度、在建工程占比、预期收入增速、净利增速、预期净利三个月变化、盈利加速、下一年度预期净利增速), 权重 ∝ 过去 36 个月截面解释力",
    "nation": "制造业范围内 境外收入规模 + 占用上下游资金净额 + 占用上下游资金占收入, 各自排序标准化后等权; 制造业之外得分 0",
    "big": "Barra 规模暴露 (流通市值越大越高)",
}


def _score_md(s: str) -> dict:
    return {"transform_desc": f"{_CN[s]}风格得分: {_DEF[s]}; 股票范围内等权标准化 (均值 0、标准差 1)。raw 长表直转月末 × 股票。"}


def _weight_md(s: str) -> dict:
    return {"transform_desc": (f"{_CN[s]}风格指数每期成分的期初权重: 可选池 (流通市值累计覆盖 97.5%) 内取{_CN[s]}得分最高 10% (至少 20 只), "
                               "流通市值平方根加权; 信号月末定成分, 次月首个交易日收盘换仓。非成分为空。raw 长表直转。")}


class StyleMacroStyleScoreMatrix(BaseMatrix):
    """六风格得分 (月末 × 股票)。"""

    matrix_name = "style_cn_eq_stock_macro_style_1m_score_lvd"
    source = "style"
    author = "panyue"
    form = "OTV"
    matrix_source = "raw style/macro_style/score (平台自算六风格得分, 2009-12 起每个信号月末)"
    transform_desc = "长表 (signal_date, order_book_id, 六风格) → 每个风格一个 月末 × 股票 宽表; 数值原样 (float32)"
    derivation = ("定版口径见研究 strategy/panyue/tool/style_index_monitor/SPEC.md 4.16 / 4.30–4.33 / 4.45–4.51: 特征按经济含义定方向, "
                  "截面中位数 ± 3 倍绝对中位差去极值后标准化, 按过去 36 个月截面解释力滚动加权合成, 股票范围内等权标准化; 计算代码 " + _PIPE)
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build style_cn_eq_stock_macro_style_1m_score_lvd --force"
    scope = "全 A 股票范围: 上市满 120 个交易日、非 ST、信号日不停牌且有成交、流通市值 > 0; 范围之外为空"
    adjusted = "不涉及价格 (标准化得分)"
    frequency = "1m"
    known_limitations = (
        "信号日 = 每月最后一个交易日; 用到当日收盘数据, 只能用于其后的换仓 (月末信号、次月首个交易日收盘换仓)。",
        "得分是截面标准分 (每期均值 0、标准差 1), 只宜做同期比较; 不同风格之间可直接比大小 (同一标准化基准)。",
        "2026 年 6 月后部分来源停更, 由米筐接替 (流通/总市值、Barra 暴露、现金流量表、一致预期); 散户交易占比、预期股息率在来源停更超过容忍天数后缺失, 由其余特征按权重合成。",
        "价值: 申万银行、非银金融得分取 0 (不参与打分); 国家: 制造业之外取 0。",
    )
    outputs = (
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_lvd", md_overrides=_score_md("lvd")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_micro", md_overrides=_score_md("micro")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_valq", md_overrides=_score_md("valq")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_growth", md_overrides=_score_md("growth")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_nation", md_overrides=_score_md("nation")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_score_big", md_overrides=_score_md("big")),
    )
    dependencies = (
        MatrixDependency(ref=_RAW + "score", ref_type="raw",
                         fields=("signal_date", "order_book_id", "lvd", "micro", "valq", "growth", "nation", "big")),
    )

    def build(self, ctx):
        frames = {}
        raw = ctx.load_raw(self.dependencies[0])
        for out in self.outputs:
            s = out.matrix_name.removeprefix("style_cn_eq_stock_macro_style_1m_score_")
            df = raw[["signal_date", "order_book_id", s]].dropna(subset=[s])
            frames[out.matrix_name] = ctx.to_pit(df, symbol="order_book_id", value=s, ann_date="signal_date")
        return frames


class StyleMacroStyleIndexReturnMatrix(BaseMatrix):
    """六条风格指数日收益 (交易日 × 风格)。"""

    matrix_name = "style_cn_eq_index_macro_style_1d_ret_gross"
    source = "style"
    author = "panyue"
    form = "OTV"
    matrix_source = "raw style/macro_style/index_ret (平台自算六条风格指数日收益, 2010-01-05 起)"
    transform_desc = "长表 (date, style, ret_gross, ret_net) → 交易日 × 六风格 宽表; 数值原样 (float64)"
    derivation = ("每个信号月末从可选池 (可投股票按流通市值从大到小累计覆盖 97.5%) 取得分最高 10% (至少 20 只), 流通市值平方根加权, "
                  "次月首个交易日收盘换仓, 持有期内权重随价格漂移 (后复权价, 含分红再投); 扣费版在换仓日按 Σ|期初权重 − 上期期末权重| × 千 1.5 扣减, "
                  "记在新持有段第一天 (首期按单边换手 1 计, 扣 2 × 千 1.5)。研究 SPEC 4.47–4.49; 计算代码 " + _PIPE)
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build style_cn_eq_index_macro_style_1d_ret_gross --force"
    scope = "六条风格指数 (列 = lvd 低波红利 / micro 小微 / valq 价值 / growth 成长 / nation 国家 / big 大市值)"
    adjusted = "后复权价 (总收益口径, 不扣涨跌停与容量约束)"
    frequency = "1d"
    known_limitations = (
        "纸面组合: 不设涨跌停、停牌不可交易、容量约束; 退市股后复权价沿用最后价 (收益 0)。",
        "基准 (中证全指全收益) 不在本 matrix, 请用平台指数行情 matrix。",
        "最近一期持有期未走完时, 日收益只到数据截止日; 已发布的日收益在下一期也不会改变。",
    )
    outputs = (
        MatrixOutput(matrix_name="style_cn_eq_index_macro_style_1d_ret_gross",
                     md_overrides={"transform_desc": "六条风格指数日收益, 不扣费 (与研究存档 style_index_ret_daily.csv 逐日一致)。raw 长表直转 交易日 × 风格。"}),
        MatrixOutput(matrix_name="style_cn_eq_index_macro_style_1d_ret_net",
                     md_overrides={"transform_desc": "六条风格指数日收益, 扣指数自身调成分的换手费 (单边千 1.5, 记在换仓次日)。raw 长表直转 交易日 × 风格。"}),
    )
    dependencies = (
        MatrixDependency(ref=_RAW + "index_ret", ref_type="raw", fields=("date", "style", "ret_gross", "ret_net")),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        frames = {}
        for out in self.outputs:
            v = out.matrix_name.removeprefix("style_cn_eq_index_macro_style_1d_")
            frames[out.matrix_name] = ctx.to_pit(raw[["date", "style", v]], symbol="style", value=v, ann_date="date")
        return frames


class StyleMacroStyleWeightMatrix(BaseMatrix):
    """六条风格指数成分的期初权重 (月末 × 股票)。"""

    matrix_name = "style_cn_eq_stock_macro_style_1m_weight_lvd"
    source = "style"
    author = "panyue"
    form = "OTV"
    matrix_source = "raw style/macro_style/constituent (平台自算六条风格指数每期成分与权重)"
    transform_desc = "长表 (signal_date, style, order_book_id, weight_start, ...) → 每个风格一个 月末 × 股票 期初权重宽表; 非成分为空"
    derivation = "同 style_cn_eq_index_macro_style_1d_ret_gross 的成分规则; 期末漂移权重、换仓日与期末日只在 raw constituent 表里"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build style_cn_eq_stock_macro_style_1m_weight_lvd --force"
    scope = "每期各风格成分 (可选池只数的 10%, 至少 20 只); 每行权重和为 1"
    adjusted = "不涉及价格 (权重)"
    frequency = "1m"
    known_limitations = (
        "行 = 信号月末 (定成分日); 实际持有从次月首个交易日收盘起, 到再下个月首个交易日收盘止。",
        "期初权重按信号月末流通市值的平方根; 持有期内随价格漂移的期末权重见 raw constituent.weight_end。",
    )
    outputs = (
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_lvd", md_overrides=_weight_md("lvd")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_micro", md_overrides=_weight_md("micro")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_valq", md_overrides=_weight_md("valq")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_growth", md_overrides=_weight_md("growth")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_nation", md_overrides=_weight_md("nation")),
        MatrixOutput(matrix_name="style_cn_eq_stock_macro_style_1m_weight_big", md_overrides=_weight_md("big")),
    )
    dependencies = (
        MatrixDependency(ref=_RAW + "constituent", ref_type="raw",
                         fields=("signal_date", "style", "order_book_id", "weight_start")),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        frames = {}
        for out in self.outputs:
            s = out.matrix_name.removeprefix("style_cn_eq_stock_macro_style_1m_weight_")
            df = raw.loc[raw["style"] == s, ["signal_date", "order_book_id", "weight_start"]]
            frames[out.matrix_name] = ctx.to_pit(df, symbol="order_book_id", value="weight_start", ann_date="signal_date")
        return frames
