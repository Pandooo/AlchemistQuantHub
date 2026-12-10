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
# ── Nasdaq 第五位字母约定 (交易所官方标识规则, 非启发式) ────────────
# L=杂项(含优先股/baby bond) · M=第四优先股 · N=第三 · O=第二 · P=第一优先股
# 判定分两档, 共用前两个事实轴:
#   ① 后缀落在约定字母内且 ticker >= 5 位
#   ② 去掉后缀的 root ticker 存在且 companyName 规范化后与本证券完全相同
#      (同一发行人; 这正是既有 same_name_suffix_non_common 规则对 U/W/R 的做法)
# 档一 —— 后缀 ∈ {M,N,O,P}: ①② 即判定。这四个是专指优先股的码, 实测其全部候选
#         (M 12 / N 11 / O 23 / P 73) 中median价越过面值上限的为 0 只。
# 档二 —— 后缀 = L (杂项码, 优先股/baby bond 与个别普通股共用): 追加
#         ③ 清洗名义价中位 <= PAR_CEILING。优先股/baby bond 按 $25 面值发行且被赎回
#         价压住, 只能自面值向下走; 正股可在任意价位。实测 16 只 L 候选里恰好只有
#         ALPHABET 的 GOOGL (root=GOOG 同名) 越过上限 —— 它正是唯一的真正股。
#         价格证据不足 (< MIN_PAR_BARS) 时**不判定**。
# M/N/O/P 是**专指优先股**的码 (第四/第三/第二/第一优先股), 后缀 + 同发行人两个
# 事实即足以判定; 实测这四个后缀的全部候选中, 中位价越过面值上限的为 0 只。
NASDAQ_PREFERRED_SUFFIXES = ("M", "N", "O", "P")
# L 是"杂项"码 —— 既用于优先股/baby bond, 也被个别普通股占用 (ALPHABET 的 GOOGL)。
# 因此 L 必须additionally 通过面值上限, 且价格证据不足时不判定。
NASDAQ_MISC_SUFFIX = "L"
PAR_CEILING = 28.0            # $25 面值 + 12% 溢价上限
MIN_PAR_BARS = 20             # 少于此 bar 数不做 L 的价格轴判定 (证据不足)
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


def _normalize_company_name(value: object) -> str:
    """公司名规范化: 大写 + 去非字母数字 + 压缩空白 (与 fmp fetcher 的口径一致)。"""
    text = "" if value is None else str(value)
    if text.strip().lower() in {"", "nan", "none", "<na>"}:
        return ""
    out = []
    for ch in text.upper():
        out.append(ch if ch.isalnum() else " ")
    return " ".join("".join(out).split())


def _nasdaq_fifth_letter_preferred(
    symbols: list[str],
    name_series: pd.Series,
    cik_series: pd.Series,
    clean_close: pd.DataFrame,
) -> set[str]:
    """按 Nasdaq 第五位字母约定识别优先股 / baby bond (三轴同时成立)。

    用户 2026-09-03: "OXLCM 不是普通股, 它是 Oxford Lane Capital Corp 发行的定期
    优先股。基于此规则从 universe 中剔除类似的定期优先股"。

    这不是价格启发式 —— ①② 是交易所标识规则与发行人同一性两个事实, ③ 只作为把
    "多类别普通股"与"优先股"分开的必要判别 (见 PAR_CEILING 注释的 GOOGL 反例)。
    证据不足时 (价格 bar < MIN_PAR_BARS) **不判定**, 宁可漏收不可错收。
    """
    # 发行人键优先用 CIK (SEC 官方发行人标识符), 缺失时回退公司名规范化。
    # 名称匹配太脆: GAINL 是 "GLADSTONE INVESTMENT CORPORATION" 而 root GAIN 是
    # "...CORP"; NEWTL 保留旧名 "NEWTEK BUSINESS SERVICES CORP" 而 NEWT 已改名
    # "NEWTEKONE INC" —— 两者用名称都匹配不上, 用 CIK 都能联结。
    def issuer_key(symbol: str) -> str:
        raw = cik_series.get(symbol)
        text = "" if raw is None else str(raw).strip()
        if text and text.lower() not in {"nan", "none", "<na>"}:
            return f"cik:{text.zfill(10)}"
        name = _normalize_company_name(name_series.get(symbol))
        return f"name:{name}" if name else ""

    normalized = {str(symbol): issuer_key(str(symbol)) for symbol in symbols}
    frame = clean_close
    if isinstance(frame.index, pd.MultiIndex):
        levels = [lv for lv in frame.index.names if lv != "biz_date"]
        frame = frame.droplevel(levels) if levels else frame
    median = frame.median(axis=0, numeric_only=True)
    counts = frame.notna().sum(axis=0)

    hits: set[str] = set()
    for symbol in symbols:
        if len(symbol) < 5:
            continue
        is_preferred_code = symbol.endswith(NASDAQ_PREFERRED_SUFFIXES)
        is_misc_code = symbol.endswith(NASDAQ_MISC_SUFFIX)
        if not (is_preferred_code or is_misc_code):
            continue
        own = normalized.get(symbol, "")
        root = symbol[:-1]
        if not own or normalized.get(root, "") != own:
            continue                      # 非同一发行人 (CIK 或名称) -> 不判定
        if is_preferred_code:
            hits.add(symbol)              # 档一: M/N/O/P 专指优先股, 两轴即判
            continue
        # 档二: L 是杂项码, 必须过面值上限才判 (否则会误杀 GOOGL)
        bars = int(counts.get(symbol, 0) or 0)
        if bars < MIN_PAR_BARS:
            continue                      # 价格证据不足 -> 不判定
        level = median.get(symbol)
        if pd.isna(level) or float(level) > PAR_CEILING:
            continue                      # 中位价高于面值上限 -> 判为普通股 (GOOGL)
        hits.add(symbol)
    return hits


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
    owner_code = "data/matrix/fmp/us_security_profile.py"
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
        "★ 按 Nasdaq 第五位字母约定剔除优先股 / baby bond (用户 2026-09-03: OXLCM 是 "
        "Oxford Lane 的定期优先股, 不是普通股)。三轴同时成立才判: 后缀 ∈ {L,M,N,O,P} "
        "且 >=5 位 · 去后缀 root 存在且 companyName 规范化后完全相同 (同一发行人) · "
        "清洗名义价中位 <= $28 (优先股按 $25 面值发行且被赎回价压住, 只能自面值向下走)。"
        "第三轴不可省 —— 只用前两轴会把 ALPHABET 的 GOOGL (root=GOOG 同名) 误判为优先股; "
        "实测 23 只有价格的候选里恰好只有 GOOGL 中位价越过上限, 而它正是唯一的真正股。",
        "★ 该判据的**已知漏收**: ① NYSE 系优先股用连字符或其他后缀 (BPOPN/QRTEP/WTREP/"
        "GFNCP/AMTBB 等), 不落在 {L,M,N,O,P} ∩ root 同名的形态里; ② companyName 与 root "
        "不完全相同者 (provider 给的名字含票息/期限, 如 'Qwest Corp. NT 7% 25') 由 fetcher "
        "的 name_debt / name_preferred_security 名称规则承担; ③ 价格 bar < 20 的不判定。"
        "宁可漏收不可错收 —— 误剔真正股的代价远高于留几只优先股。",
        "★ 不能用「窄幅 + 贴 $25」这类纯价格判据: 实测会误伤次新股正股 (ALH/SARO/AVBH/IMS "
        "上市时间短、价格未展开, 看起来同样像面值锚定), 属与 8-A12B 同类的以统计替代事实。",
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
            ref="fmp_us_acs_eod_clean_1d_close",
            ref_type="matrix",
            fields=("close",),
        ),
        MatrixDependency(
            ref="fmp_us_security_profile_static_cik",
            ref_type="matrix",
            fields=("cik",),
        ),
        MatrixDependency(
            ref=".data/raw/fmp/global_symbol_change_event",
            ref_type="raw",
            fields=("date", "companyName", "oldSymbol", "newSymbol"),
        ),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        """按 ref 取依赖, 不用下标 —— 依赖顺序变动过一次就会静默错位。"""
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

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

        changes = ctx.load_raw(
            self._raw_dependency(".data/raw/fmp/global_symbol_change_event"),
            loader=_SYMBOL_CHANGE_LOADER,
            date_col="date",
        )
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

        cik_frame = ctx.load_matrix("fmp_us_security_profile_static_cik")
        preferred = _nasdaq_fifth_letter_preferred(
            [str(c) for c in view.columns],
            name_series,
            cik_frame.iloc[-1].astype("string") if not cik_frame.empty else pd.Series(dtype="string"),
            ctx.load_matrix("fmp_us_acs_eod_clean_1d_close", keep_ann=True),
        )

        excluded = shells | adr | otc_foreign | renamed_adr | illiquid | preferred
        hit = [c for c in view.columns if str(c) in excluded]
        if hit:
            view.loc[:, hit] = 0.0
        return view
