"""FMP Profile Bulk 当前证券身份与 ADR 标记 matrices。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_SYMBOL_CHANGE_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_history",
    "select_columns": ["date", "companyName", "oldSymbol", "newSymbol"],
}

_RAW_REF = ".data/raw/fmp/us_security_profile_snapshot"
_LIMITATIONS = (
    "NON_PIT current snapshot；CIK/CUSIP/ISIN/ADR 标记不得回填为历史证券身份。",
    "profile bulk 对已退市证券覆盖不足，缺失保持未知。",
)


class FmpUsSecurityProfileStaticIsAdrMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_profile_static_is_adr"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_profile_snapshot"
    raw_cache_dir = "fmp/us_security_profile_snapshot"
    matrix_source = "fmp.us_security_profile_snapshot - isAdr"
    transform_desc = "OV current profile bulk; provider tri-state ADR flag"
    scope = "FMP 全证券主表中 profile bulk 有覆盖的证券"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isAdr"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isAdr"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isAdr")),
    )


class FmpUsSecurityProfileStaticCikMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_profile_static_cik"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_profile_snapshot"
    raw_cache_dir = "fmp/us_security_profile_snapshot"
    matrix_source = "fmp.us_security_profile_snapshot - cik"
    transform_desc = "OV current profile bulk; provider CIK projection"
    scope = "FMP 全证券主表中 profile bulk 有覆盖的证券"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "cik"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "cik"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "cik")),
    )


class FmpUsSecurityProfileStaticCusipMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_profile_static_cusip"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_profile_snapshot"
    raw_cache_dir = "fmp/us_security_profile_snapshot"
    matrix_source = "fmp.us_security_profile_snapshot - cusip"
    transform_desc = "OV current profile bulk; provider CUSIP projection"
    scope = "FMP 全证券主表中 profile bulk 有覆盖的证券"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "cusip"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "cusip"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "cusip")),
    )


class FmpUsSecurityProfileStaticIsinMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_profile_static_isin"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_profile_snapshot"
    raw_cache_dir = "fmp/us_security_profile_snapshot"
    matrix_source = "fmp.us_security_profile_snapshot - isin"
    transform_desc = "OV current profile bulk; provider ISIN projection"
    scope = "FMP 全证券主表中 profile bulk 有覆盖的证券"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isin"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isin"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isin")),
    )


class FmpUsSecurityProfileStaticAsOfMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_profile_static_as_of"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_profile_snapshot"
    raw_cache_dir = "fmp/us_security_profile_snapshot"
    matrix_source = "fmp.us_security_profile_snapshot - as_of_date"
    transform_desc = "OV profile bulk snapshot collection date"
    scope = "FMP 全证券主表中 profile bulk 有覆盖的证券"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "as_of_date"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "as_of_date"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "as_of_date")),
    )


def build_primary_common_non_adr_view(
    common_candidate: pd.DataFrame,
    is_adr: pd.DataFrame,
) -> pd.DataFrame:
    """合并两份三态快照：1=可纳入，0=明确排除，NaN=身份仍未知。"""
    if common_candidate.empty or is_adr.empty:
        raise MatrixBuildError("证券类型合并的上游快照为空")
    common = common_candidate.iloc[-1]
    adr = is_adr.iloc[-1]
    symbols = common.index.union(adr.index)
    common = common.reindex(symbols).astype("boolean")
    adr = adr.reindex(symbols).astype("boolean")
    result = pd.Series(np.nan, index=symbols, dtype="float32")
    result.loc[common.eq(False)] = 0.0
    result.loc[common.eq(True) & adr.eq(True)] = 0.0
    result.loc[common.eq(True) & adr.eq(False)] = 1.0
    snapshot = common_candidate.index[-1]
    return pd.DataFrame(
        [result],
        index=pd.Index([snapshot], name=common_candidate.index.name or "snapshot"),
        columns=symbols,
        dtype="float32",
    )


# ══════════════════════════════════════════════════════════════════════════
# 未并购 SPAC / 空壳公司的身份层判据 (2026-09-02 用户裁定)
# ══════════════════════════════════════════════════════════════════════════
# provider 在 us_security_master_snapshot.industry 上给出确定性标签, 无需名称模糊
# 匹配。普通股轴内命中 1,100 只 (997 只有价格), 是轴内最大的单一 industry
# (超过 Biotechnology 906)。SPAC 的 Class A 普通股在技术定义上确实是普通股,
# 所以上游 common_stock_filter 只排除了它的单位/权证/权利
# (spac_suffix_unit_warrant_right 共 691 只), 没有排除股本身。
#
# 取代了原 538 个硬编码尺度异常清单: 实测那张清单 286 只 (53.2%) 名义价完全
# 干净 (AIG/ABEO/AAIC 等), 因为判据把市值层错误与价格层错误混在了一起。真实
# 的价格污染改由 fmp_us_acs_eod_clean_* 的 bar 级清洗在数据层消除。
SHELL_INDUSTRY_LABEL = "Shell Companies"

# ── ADR / OTC 外国股的补充判据 (provider isAdr 在轴内全为 False, 不可信) ──
# MTP 的 ADR 证据只出现在 symbol_change 的 companyName 里
# ("Biodexa Pharmaceuticals plc American Depositary Shs"), master 的 isAdr=False。
# 改名记录只有在旧代码确实在该日期前后停止交易时才可信 —— 否则会误伤:
#   COIN -> CS  "Credit Suisse Group American Depositary Shares" (2021-03-08)
#     Coinbase 2021-04-14 才上市, 该记录属该 ticker 前任持有者
#   EVTC -> EVO "Evotec SE American Depositary Shares" (2021-11-04)
#     EVERTEC 至今仍在交易、从未改名, FMP 记录本身错误
ADR_NAME_PATTERN = (
    r"American Depositary|Amer Dep|\bADR\b|\bADS\b|"
    r"Depositary Receipt|Depositary Sh"
)
# 5 位且以 F/Y 结尾是 OTC 外国股/未保荐 ADR 的代码惯例 (AWEVF/CBSTF/FSLUF/JCTCF),
# 尽管 provider 把它们标在 NASDAQ/NYSE/AMEX 上。
OTC_FOREIGN_SUFFIX_PATTERN = r"^[A-Z]{4}[FY]$"
DELIST_MATCH_TOLERANCE_DAYS = 20

# ── 数据质量门: 既薄又常常无成交的证券 (2026-09-02 用户裁定, 方案 1) ──
# 这类标的的价格序列无法验证 —— 极端波动既不能证真也不能证伪, 且 Yahoo 等外部源
# 对已退市者一律 404, 交叉验证也做不到。
# 门槛取两条的**交集**而非并集: 单用日均成交额 < $30 万会连带剔掉 1,561 只正常证券
# (占轴 25.9%), 而交集只剔 159 只 (2.5%)。
# 为什么不按"是否产生极端值"剔除: 极端波动标的 155 只里有 68 只是流动性正常的真
# 公司 (Intercept $36.5M/日、fuboTV $35.3M/日、Madrigal $6.1M/日), 它们的
# +250~280% 是 FDA 二元事件与 meme 行情的真实区间, 剔掉就是"残缺语义"。
MIN_MEDIAN_TURNOVER = 3e5      # 全历史日成交额中位数下限 (美元)
MAX_ZERO_VOLUME_FRACTION = 0.20  # 零成交日占比上限


class FmpUsSecurityStaticIsPrimaryCommonNonAdrMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_primary_common_non_adr"
    source = "fmp"
    author = "panyue"
    form = "OV"
    matrix_source = "derived from FMP broad security classification + profile ADR flag"
    transform_desc = "tri-state: 1 common non-ADR; 0 explicit special/ADR; NaN unresolved identity"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    dependencies = (
        MatrixDependency(
            ref="fmp_us_security_static_is_common_stock_candidate",
            ref_type="matrix",
            fields=("value",),
        ),
        MatrixDependency(
            ref="fmp_us_security_profile_static_is_adr",
            ref_type="matrix",
            fields=("value",),
        ),
    )

    def build(self, ctx):
        common = ctx.load_matrix(
            "fmp_us_security_static_is_common_stock_candidate",
        )
        adr = ctx.load_matrix(
            "fmp_us_security_profile_static_is_adr",
        )
        return build_primary_common_non_adr_view(common, adr)


class FmpUsSecurityStaticIsPrimaryCommonNonAdrCleanMatrix(BaseMatrix):
    """在普通股轴之上剔除未并购 SPAC / 空壳公司, 供所有下游消费。

    只做单调收窄: 原值为 1 且非空壳 -> 1, 其余照抄原值 (0 保持 0, NaN 保持 NaN)。
    身份层只承担"这不是一只可建模的运营公司"这一类判断; 价格/市值的数量级污染
    由 fmp_us_acs_eod_clean_* 与 fmp_us_acs_mkt_cap_clean_* 的 bar 级清洗处理。

    SPAC 为何不可建模 (全历史实测, 1,051 只有价格的空壳 vs 6,608 只其他证券):
      日波动率中位            0.59%  vs  3.66%   (1/6)
      收益恰好为零的交易日占  36.4%  vs  5.8%
      名义价在 $9.0~$11.5 的  83.5%  vs  5.8%    (信托净值钉价)
    36% 的零收益会让 rank_cdf 在并列值上按 argsort 位置破平, 等于给 12.4% 的
    截面发随机标签。
    """

    matrix_name = "fmp_us_security_static_is_primary_common_non_adr_clean"
    source = "fmp"
    author = "panyue"
    form = "OV"
    matrix_source = "primary common non-ADR axis minus provider-labelled shell companies"
    transform_desc = (
        "tri-state passthrough with shell exclusion: 1 operating common non-ADR; "
        "0 explicit special/ADR or shell company; NaN unresolved identity"
    )
    derivation = 'upstream axis AND industry != "Shell Companies"'
    owner_code = "matrix/fmp/us_security_profile.py"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_security_static_is_primary_common_non_adr_clean --force"
    )
    scope = "US ABCM 训练/回测的运营普通股轴 (剔除未并购 SPAC/空壳)"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "行业标签为当前快照, NON_PIT: 一只 SPAC 在并购前后共用一个 ticker, "
        "并购完成后 industry 变为实体行业, 本判据只能剔除至今仍是空壳的证券。",
        "已并购 SPAC 的并购前信托钉价区间仍留在数据里 (实测约 386 只证券含 >60 个"
        "疑似钉价 bar), 需补 FMP mergers-acquisitions 事实源后按并购日截断。",
        "数据质量门剔除'日均成交额 < $30 万 **且** 零成交日 > 20%'的证券 (159 只 / 2.5%)。"
        "取交集而非并集: 单用成交额门槛会连带剔掉 1,561 只正常证券 (25.9%)。"
        "★ 不按'是否产生极端波动'剔除 —— 极端组 155 只里 68 只是流动性正常的真公司, "
        "其 +250~280% 属 FDA 二元事件/meme 行情的真实区间。",
        "★ 已退市证券**不**整体剔除: 轴内已退市 2,078 只 (32.9%, 占 bar 25.9%), "
        "整体剔出会引入生存者偏差 —— 2019 年截面里当时在交易、后来才退市的标的被事后"
        "删掉, 系统性高估策略收益。",
        "价格与市值的数量级污染不在本矩阵处理: 见 fmp_us_acs_eod_clean_1d_close "
        "与 fmp_us_acs_mkt_cap_clean_1d_market_cap 的 bar 级清洗。",
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_security_static_is_primary_common_non_adr",
            ref_type="matrix",
            fields=("value",),
        ),
        MatrixDependency(
            ref="fmp_us_security_static_industry",
            ref_type="matrix",
            fields=("industry",),
        ),
        MatrixDependency(
            ref="fmp_us_security_static_company_name",
            ref_type="matrix",
            fields=("companyName",),
        ),
        MatrixDependency(
            ref="fmp_us_security_static_delisted_date",
            ref_type="matrix",
            fields=("delistedDate",),
        ),
        MatrixDependency(
            ref="fmp_us_acs_liquidity_static_median_turnover",
            ref_type="matrix",
            fields=("median_turnover",),
        ),
        MatrixDependency(
            ref="fmp_us_acs_liquidity_static_zero_volume_fraction",
            ref_type="matrix",
            fields=("zero_volume_fraction",),
        ),
        MatrixDependency(
            ref=".data/raw/fmp/global_symbol_change_event",
            ref_type="raw",
            fields=("date", "companyName", "oldSymbol", "newSymbol"),
        ),
    )

    def build(self, ctx):
        view = ctx.load_matrix(
            "fmp_us_security_static_is_primary_common_non_adr",
        ).copy()
        industry = ctx.load_matrix("fmp_us_security_static_industry")
        if industry.empty:
            raise MatrixBuildError("行业快照为空, 无法识别空壳公司")
        labels = industry.iloc[-1].astype("string").str.strip()
        shells = set(labels.index[labels.eq(SHELL_INDUSTRY_LABEL)].astype(str))

        names = ctx.load_matrix("fmp_us_security_static_company_name")
        delisted = ctx.load_matrix("fmp_us_security_static_delisted_date")
        name_series = names.iloc[-1].astype("string")
        delisted_series = pd.to_datetime(delisted.iloc[-1], errors="coerce")
        adr = set(
            name_series.index[
                name_series.str.contains(ADR_NAME_PATTERN, case=False, na=False, regex=True)
            ].astype(str)
        )
        otc_foreign = set(
            str(col)
            for col in view.columns
            if pd.Series([str(col)]).str.match(OTC_FOREIGN_SUFFIX_PATTERN).iat[0]
        )

        changes = ctx.load_raw(self.dependencies[-1], loader=_SYMBOL_CHANGE_LOADER, date_col="date")
        chg = changes.loc[:, ["date", "companyName", "oldSymbol"]].copy()
        chg["date"] = pd.to_datetime(chg["date"], errors="coerce").dt.normalize()
        chg["oldSymbol"] = chg["oldSymbol"].astype("string").str.strip().str.upper()
        chg = chg.dropna(subset=["date", "oldSymbol"])
        adr_named = chg[
            chg["companyName"].astype("string").str.contains(
                ADR_NAME_PATTERN, case=False, na=False, regex=True
            )
        ]
        renamed_adr: set[str] = set()
        for old_symbol, change_date in adr_named[["oldSymbol", "date"]].itertuples(index=False):
            key = str(old_symbol)
            stop = delisted_series.get(key)
            if pd.isna(stop):
                continue      # 仍在交易 -> 改名记录被现实否证 (EVTC 型误伤)
            if abs((pd.Timestamp(stop) - pd.Timestamp(change_date)).days) <= DELIST_MATCH_TOLERANCE_DAYS:
                renamed_adr.add(key)

        turnover = ctx.load_matrix("fmp_us_acs_liquidity_static_median_turnover")
        zero_frac = ctx.load_matrix("fmp_us_acs_liquidity_static_zero_volume_fraction")
        turnover_series = pd.to_numeric(turnover.iloc[-1], errors="coerce")
        zero_series = pd.to_numeric(zero_frac.iloc[-1], errors="coerce")
        thin = turnover_series.lt(MIN_MEDIAN_TURNOVER)
        rarely_traded = zero_series.gt(MAX_ZERO_VOLUME_FRACTION)
        illiquid = set(
            turnover_series.index[thin.fillna(False) & rarely_traded.fillna(False)].astype(str)
        )

        excluded = shells | adr | otc_foreign | renamed_adr | illiquid
        hit = [c for c in view.columns if str(c) in excluded]
        if hit:
            view.loc[:, hit] = 0.0
        return view
