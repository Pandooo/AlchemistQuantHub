"""FMP 美股**可建模池** (modelable universe) 行情层 —— 下游消费的唯一入口。

FMP 美股原始数据质量差 (provider 复权链与自建事件因子在 428 只证券上矛盾、十进制
尺度错位、SPAC/ADR 混入、ticker 复用跨主体拼接)。经多轮清洗后, 全轴 23,054 只证券
收敛为 **6,074 只可建模标的**; 本模块把清洗链的产物投影到这个池上, 使**所有给下游
的日度市场数据集长得完全一样**:

* 同 columns —— 池内 6,074 只, 一只不多一只不少
* 同 index —— 同一条交易日轴
* 同支持区间 —— 每只标的的有效期一律 [max(listedDate, 轴起点), delistedDate], 由
  本模块统一施加, 不再由各消费者各自 reindex

与中间层的分工 (SPEC 0.3.38):

    eod_nominal (清洗前名义价, 全轴)
      └─ eod_clean (清洗后名义价, 全轴) ─┬─ liquidity_static ─┐
                                          │                    ├─ 身份轴 clean
                                          │  security_static ──┘        │
                                          │                              ▼
                                          └──────────────────────→ **可建模池**
                                                                         │
                                            ┌────────────────────────────┘
                                            ▼
                                       eod_mdl_1d_* (本模块, 下游唯一入口)

**为什么不能把 eod_clean 原地收窄**: eod_clean 是池定义的输入 (→ liquidity → 身份轴
→ 池), 原地收窄会成环。故池层必须是独立的下游投影层, eod_clean 降级为中间层。

**复权仍在消费层做** (SPEC 0.3.37 用户裁定 "matrix 不做业务的事情"): 本层给
as-traded 名义价与全收益因子, 消费者自行 `名义价 x 因子`。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

from matrix.fmp.us_acs_quote_clean import build_clean_total_return_views

# ── 上游中间层 ───────────────────────────────────────────────
_IDENTITY = "fmp_us_security_static_is_primary_common_non_adr_clean"
_LISTED = "fmp_us_security_static_listed_date"
_DELISTED = "fmp_us_security_static_delisted_date"
_CLEAN_CLOSE = "fmp_us_acs_eod_clean_1d_close"
_CLEAN_OPEN = "fmp_us_acs_eod_clean_1d_open"
_CLEAN_HIGH = "fmp_us_acs_eod_clean_1d_high"
_CLEAN_LOW = "fmp_us_acs_eod_clean_1d_low"
_CLEAN_VOLUME = "fmp_us_acs_eod_clean_1d_volume"
_CLEAN_SPLIT_FACTOR = "fmp_us_acs_eod_clean_1d_split_adj_factor"
_CASH_DIVIDEND = "fmp_us_acs_distribution_1d_cash_dividend"
_CAP_CLEAN = "fmp_us_acs_mkt_cap_clean_1d_market_cap"

_MODELABLE_AXIS = "fmp_us_security_static_is_modelable"

# 池规模下限: 低于此值说明上游身份轴或清洗价格出了系统性问题, fail-closed
MIN_POOL_SYMBOLS = 5_000


def _as_biz_frame(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    """统一成单层 biz_date 索引, 并校验唯一单调。"""
    if frame.empty:
        raise MatrixBuildError(f"{name} 为空")
    view = frame
    if isinstance(view.index, pd.MultiIndex):
        if "biz_date" not in (view.index.names or ()):
            raise MatrixBuildError(f"{name} 缺 biz_date 索引层")
        levels = [lv for lv in view.index.names if lv != "biz_date"]
        view = view.droplevel(levels)
    idx = pd.DatetimeIndex(view.index).normalize()
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise MatrixBuildError(f"{name} 日期轴必须唯一且单调递增")
    out = view.copy()
    out.index = idx
    return out


def _latest_static(frame: pd.DataFrame, name: str) -> pd.Series:
    if frame.empty:
        raise MatrixBuildError(f"{name} 静态快照为空")
    return frame.iloc[-1]


def resolve_modelable_pool(
    identity: pd.DataFrame,
    listed: pd.DataFrame,
    delisted: pd.DataFrame,
    clean_close: pd.DataFrame,
) -> tuple[list[str], dict[str, int]]:
    """可建模池 = 身份轴==1 ∩ 有 listedDate ∩ 全轴任意处有清洗价格 (三者均 fail-closed)。

    身份轴自身已在上游单调收窄 (剔未并购 SPAC 1,100 只 / provider 漏标 ADR 与 OTC
    外国股 34 只 / 既薄又常无成交 159 只), 已退市证券**保留** —— 轴内占 32.8%,
    整体剔出会引入生存者偏差。

    ★ 第三个条件是「**全轴任意处**有值」而非「支持区间内有值」(用户 2026-09-03 裁定):
    matrix 是团队共享基础资产, 消费方不止本研究项目, 其他消费的时间周期可能与本项目
    的 5,445 天轴不一致 —— 池成员资格应表达「这是一个可建模的证券身份」, 不应被某一条
    具体时间轴上的取值情况决定。逐消费周期的 PIT 列切割由 `MatrixAdapter` 负责, 未来
    上市标的在历史时点为空值不构成未来信息泄漏。

    代价 (已知并接受): 在本项目当前轴上, 有 21 只标的的价格 bar 全部落在退市日之后
    (JW-A 退市 2022-04-01 却在 2025-04-24 有一根 bar, RDS-A 同日 —— provider 批量幻影
    报价), 施加支持区间后成为全 NaN 列。审计字段 `all_nan_after_support` 记录该数量,
    消费端如需非空列自行 dropna(axis=1, how="all")。
    """
    ident = pd.to_numeric(_latest_static(identity, _IDENTITY), errors="coerce")
    listed_s = pd.to_datetime(_latest_static(listed, _LISTED), errors="coerce")
    delisted_s = pd.to_datetime(_latest_static(delisted, _DELISTED), errors="coerce")

    close = _as_biz_frame(clean_close, _CLEAN_CLOSE)
    priced = set(close.columns[close.notna().any(axis=0)].astype(str))
    confirmed = set(ident.index[ident.eq(1.0)].astype(str))
    dated = set(listed_s.index[listed_s.notna()].astype(str))

    pool = sorted(confirmed & dated & priced)
    if not pool:
        raise MatrixBuildError("身份轴 ∩ listedDate ∩ 有清洗价格 为空")

    # 诊断: 施加支持区间后会变成全 NaN 的列数 (不影响池成员资格, 只做可见性)
    dates = close.index
    date_v = dates.to_numpy(dtype="datetime64[ns]")[:, None]
    listed_v = listed_s.reindex(pool).to_numpy(dtype="datetime64[ns]")[None, :]
    delisted_v = delisted_s.reindex(pool).to_numpy(dtype="datetime64[ns]")[None, :]
    support = (date_v >= listed_v) & (
        np.isnat(delisted_v) | (date_v <= delisted_v)
    )
    has_bar = (close[pool].notna().to_numpy() & support).any(axis=0)

    audit = {
        "identity_axis_total": int(ident.size),
        "identity_confirmed": len(confirmed),
        "identity_explicit_zero": int(ident.eq(0.0).sum()),
        "identity_unknown": int(ident.isna().sum()),
        "has_listed_date": len(dated),
        "has_clean_price_anywhere": len(priced),
        "pool_symbols": len(pool),
        "all_nan_after_support": int((~has_bar).sum()),
    }
    if len(pool) < MIN_POOL_SYMBOLS:
        raise MatrixBuildError(f"可建模池过小: {audit}")
    return pool, audit


def resolve_support_mask(
    dates: pd.DatetimeIndex,
    pool: list[str],
    listed: pd.DataFrame,
    delisted: pd.DataFrame,
) -> tuple[np.ndarray, dict[str, int]]:
    """统一支持区间掩码 [max(listedDate, 轴起点), delistedDate]。

    这是「每只标的有效期都一样」这条契约的载体 —— 池内所有日度产出共用这一份掩码,
    消费端不必也不应再自行施加 listed/delisted 门。
    """
    listed_s = pd.to_datetime(_latest_static(listed, _LISTED), errors="coerce").reindex(pool)
    delisted_s = pd.to_datetime(
        _latest_static(delisted, _DELISTED), errors="coerce"
    ).reindex(pool)
    if listed_s.isna().any():
        missing = sorted(listed_s.index[listed_s.isna()].astype(str))[:10]
        raise MatrixBuildError(f"池内标的缺 listedDate (应已在池定义处剔除): {missing}")

    listed_v = listed_s.to_numpy(dtype="datetime64[ns]")[None, :]
    delisted_v = delisted_s.to_numpy(dtype="datetime64[ns]")[None, :]
    date_v = dates.to_numpy(dtype="datetime64[ns]")[:, None]

    support = (date_v >= listed_v) & (
        np.isnat(delisted_v) | (date_v <= delisted_v)
    )
    audit = {
        "pool_symbols": len(pool),
        "sessions": int(len(dates)),
        "supported_stock_days": int(support.sum()),
        "total_stock_days": int(support.size),
        "delisted_present": int(delisted_s.notna().sum()),
        "listed_before_axis_start": int((listed_s < dates[0]).sum()),
    }
    return support, audit


def project_to_pool(
    frames: dict[str, pd.DataFrame],
    pool: list[str],
    support: np.ndarray,
    dates: pd.DatetimeIndex,
) -> dict[str, pd.DataFrame]:
    """把中间层宽表投影到 (dates x pool) 并施加统一支持区间。"""
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    out: dict[str, pd.DataFrame] = {}
    for name, frame in frames.items():
        view = _as_biz_frame(frame, name).reindex(index=dates, columns=pool)
        values = view.to_numpy(dtype="float64", copy=True)
        values[~support] = np.nan
        out[name] = pd.DataFrame(
            values.astype("float32"), index=index, columns=pool
        )
    return out


_POOL_LIMITATIONS = (
    "★ 本层是下游**唯一**消费入口。中间层 (eod_nominal / eod_clean / mkt_cap 链 / "
    "身份与流动性静态轴) 保留只为溯源与重建, 不得直接进因子或策略 —— 它们是全轴 "
    "7,659 列且未施加统一支持区间。",
    "池定义为 NON_PIT 当前快照 (身份轴快照 + listedDate/delistedDate 当前值), 不得"
    "回填为历史时点的可投资域。研究中作为固定 universe 使用, 不宜用于严格 PIT 的"
    "实盘可交易性判断。",
    "★ OTC→主板转板日仍不精确: FMP 的 ipoDate 对转板证券给的是 OTC 时代上市日 "
    "(PRTG 记为 2002-01-02 而实际 2021-02 登陆 Nasdaq), 支持区间因此会把那段 OTC "
    "历史算进来。曾试图用 SEC Form 8-A12B 判定主板上市日, 两版均已证伪并回退 "
    "(按申报份数计数会把 1962 年上市的波音截掉 20 年; 按类别判定则因'窗口内最早的"
    "权益类申报 ≠ 主板上市日', Yahoo 交叉验证 424/432 过度截断、gap 中位 5,597 天)。"
    "正确判据需申报正文 'Title of each class to be so registered' 或 CRSP 交易所"
    "代码历史, 待接入。这是**日期精度**的残留缺陷, 不影响本层「所有下游数据集同"
    "columns / 同 index / 同支持区间」这条结构契约。",
    "并购换股对价与退市终止对价未纳入全收益因子 —— 需 FMP mergers-acquisitions 事实"
    "源, 该端点只给主体关联, 无换股比例与完成日。已退市标的的末段收益因此偏保守。",
    "多股份类别 (同 CIK 多 ticker) 在池内并存, 市值口径存在重复计数 (同 CIK 配对的 "
    "21.3%)。做市值加总类研究时须自行按 CIK 去重。",
)


class FmpUsSecurityStaticIsModelableMatrix(BaseMatrix):
    """可建模池成员标记 —— 池边界的机读事实源。"""

    # ★ 必须是字符串字面量 —— find_matrix_file 靠 AST 扫描定位 (P2 事实源纪律),
    #   写成 _MODELABLE_AXIS 变量会让 class-first 分派整个漏掉本类。
    matrix_name = "fmp_us_security_static_is_modelable"
    source = "fmp"
    author = "panyue"
    form = "OV"
    matrix_source = (
        "fmp_us_security_static_is_primary_common_non_adr_clean ∩ "
        "fmp_us_acs_eod_clean_1d_close (有效 bar) ∩ fmp_us_security_static_listed_date"
    )
    transform_desc = (
        "1 = 可建模池成员 (下游日度数据集的 columns 轴), 0 = 池外; "
        "三个条件均 fail-closed, 未知一律判 0"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_modelable.py"
    rebuild_hint = (
        "先重建身份轴 fmp_us_security_static_is_primary_common_non_adr_clean 与 "
        "fmp_us_acs_eod_clean_1d_close, 再 build 本名; 池变动会连带影响所有 "
        "fmp_us_acs_*_mdl_1d_* 产出, 须一并重建"
    )
    scope = "FMP 全证券轴上的可建模池标记"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = (
        "NON_PIT 当前快照, 不得回填为历史可投资域。",
        "池 = 身份轴==1 ∩ 有 listedDate ∩ 全轴任意处有清洗价格; 三者任一未知即判 0 "
        "(fail-closed), 因此池是**偏保守**的下界。",
        "第三个条件按**全轴任意处**判定 (用户 2026-09-03 裁定): matrix 是团队共享资产, "
        "消费方的时间周期可能与某个项目的轴不一致, 池成员资格不应被单条轴上的取值决定; "
        "逐消费周期的 PIT 列切割由 MatrixAdapter 负责。代价是本项目轴上有 21 只施加支持"
        "区间后成为全 NaN 列 (价格 bar 全部落在退市日之后, provider 幻影报价), "
        "审计字段 all_nan_after_support 记录该数量。",
        "身份轴自身的已知缺陷会传导到池: provider 漏标的 ADR 需退市日印证才采信, "
        "个别 ADR (如 CEO/中海油) 仍可能漏在池内。",
    )
    dependencies = (
        MatrixDependency(ref=_IDENTITY, ref_type="matrix", fields=("is_primary_common_non_adr_clean",)),
        MatrixDependency(ref=_LISTED, ref_type="matrix", fields=("ipoDate",)),
        MatrixDependency(ref=_DELISTED, ref_type="matrix", fields=("delistedDate",)),
        MatrixDependency(ref=_CLEAN_CLOSE, ref_type="matrix", fields=("close",)),
    )

    def build(self, ctx):
        identity = ctx.load_matrix(_IDENTITY)
        listed = ctx.load_matrix(_LISTED)
        close = ctx.load_matrix(_CLEAN_CLOSE, keep_ann=True)
        delisted = ctx.load_matrix(_DELISTED)
        pool, audit = resolve_modelable_pool(identity, listed, delisted, close)

        template = identity.iloc[[-1]]
        flag = pd.Series(0.0, index=template.columns.astype(str), dtype="float32")
        flag.loc[flag.index.isin(pool)] = 1.0
        out = pd.DataFrame(
            [flag.to_numpy()], index=template.index, columns=template.columns
        ).astype("float32")
        if int(out.iloc[-1].sum()) != len(pool):
            raise MatrixBuildError(f"池标记与池清单不一致: {audit}")
        return out


def _mdl_output(matrix_name: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        md_overrides={
            "matrix_source": (
                "fmp_us_acs_eod_clean_1d_* (清洗链) 投影到可建模池 + 统一支持区间"
            ),
            "transform_desc": description,
            "extract_snippet": (
                "columns = 可建模池 (身份轴==1 ∩ 有清洗价格 ∩ 有 listedDate); "
                "掩码 = [max(listedDate, 轴起点), delistedDate]"
            ),
        },
    )


class FmpUsAcsEodMdlMatrix(BaseMatrix):
    """可建模池日度行情 —— 同 columns / 同 index / 同支持区间。"""

    matrix_name = "fmp_us_acs_eod_mdl_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "fmp_us_acs_eod_clean_1d_* 投影到可建模池"
    transform_desc = "清洗后 as-traded 名义 OHLCV, 池约束 + 统一支持区间"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_modelable.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_clean_1d_* 与 fmp_us_security_static_"
        "{is_primary_common_non_adr_clean,listed_date,delisted_date}, 再 build 任一"
        "声明产出名; 六个产出同源同掩码, 必须一起重建"
    )
    scope = "FMP 美股可建模池 (当前 6,074 只); **下游唯一消费入口**"
    adjusted = (
        "未复权 (as-traded)。复权在消费层做: `名义价 x "
        "fmp_us_acs_eod_mdl_1d_total_return_adj_factor`"
    )
    frequency = "1d"
    known_limitations = _POOL_LIMITATIONS
    outputs = (
        _mdl_output("fmp_us_acs_eod_mdl_1d_close", "池约束清洗名义收盘价 (as-traded)"),
        _mdl_output("fmp_us_acs_eod_mdl_1d_open", "池约束清洗名义开盘价; 掩码同 close"),
        _mdl_output("fmp_us_acs_eod_mdl_1d_high", "池约束清洗名义最高价; 掩码同 close"),
        _mdl_output("fmp_us_acs_eod_mdl_1d_low", "池约束清洗名义最低价; 掩码同 close"),
        _mdl_output("fmp_us_acs_eod_mdl_1d_volume", "池约束清洗成交量; 掩码同 close"),
        _mdl_output(
            "fmp_us_acs_eod_mdl_1d_is_active",
            "统一支持区间掩码 1/0 —— [max(listedDate, 轴起点), delistedDate]; "
            "与四价/成交量的 NaN 边界一致, 但不含个别停牌日的 bar 级缺失",
        ),
    )
    dependencies = (
        MatrixDependency(ref=_CLEAN_CLOSE, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_CLEAN_OPEN, ref_type="matrix", fields=("open",)),
        MatrixDependency(ref=_CLEAN_HIGH, ref_type="matrix", fields=("high",)),
        MatrixDependency(ref=_CLEAN_LOW, ref_type="matrix", fields=("low",)),
        MatrixDependency(ref=_CLEAN_VOLUME, ref_type="matrix", fields=("volume",)),
        MatrixDependency(ref=_IDENTITY, ref_type="matrix", fields=("is_primary_common_non_adr_clean",)),
        MatrixDependency(ref=_LISTED, ref_type="matrix", fields=("ipoDate",)),
        MatrixDependency(ref=_DELISTED, ref_type="matrix", fields=("delistedDate",)),
    )

    def build(self, ctx):
        identity = ctx.load_matrix(_IDENTITY)
        listed = ctx.load_matrix(_LISTED)
        delisted = ctx.load_matrix(_DELISTED)
        close = ctx.load_matrix(_CLEAN_CLOSE, keep_ann=True)

        pool, _ = resolve_modelable_pool(identity, listed, delisted, close)
        dates = _as_biz_frame(close, _CLEAN_CLOSE).index
        support, _ = resolve_support_mask(dates, pool, listed, delisted)

        views = project_to_pool(
            {
                "fmp_us_acs_eod_mdl_1d_close": close,
                "fmp_us_acs_eod_mdl_1d_open": ctx.load_matrix(_CLEAN_OPEN, keep_ann=True),
                "fmp_us_acs_eod_mdl_1d_high": ctx.load_matrix(_CLEAN_HIGH, keep_ann=True),
                "fmp_us_acs_eod_mdl_1d_low": ctx.load_matrix(_CLEAN_LOW, keep_ann=True),
                "fmp_us_acs_eod_mdl_1d_volume": ctx.load_matrix(_CLEAN_VOLUME, keep_ann=True),
            },
            pool,
            support,
            dates,
        )
        index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        views["fmp_us_acs_eod_mdl_1d_is_active"] = pd.DataFrame(
            support.astype("float32"), index=index, columns=pool
        )
        return views


class FmpUsAcsEodMdlTotalReturnMatrix(BaseMatrix):
    """可建模池全收益复权因子 —— 分红分母用池约束 close。"""

    matrix_name = "fmp_us_acs_eod_mdl_1d_total_return_adj_factor"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "validated self-built split factor x self-built cash dividend factor "
        "on pool-restricted cleaned nominal close"
    )
    transform_desc = (
        "全收益后复权乘数: split cumprod x cumprod(1 + D/P); "
        "**D 与 P 同为 as-traded, P 取池约束 close**; 每只标的支持区间内首个有效 bar 锚为 1"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_modelable.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_mdl_1d_close、fmp_us_acs_eod_clean_1d_split_adj_factor "
        "与 fmp_us_acs_distribution_1d_cash_dividend; 累计因子必须全历史重建"
    )
    scope = "FMP 美股可建模池; 研究用后复权乘数"
    adjusted = (
        "全收益后复权乘数本体; 消费层用 `池约束名义价 x 本因子` 得复权价, "
        "total_return(t1->t2) = P(t2)A(t2) / (P(t1)A(t1)) - 1"
    )
    frequency = "1d"
    known_limitations = _POOL_LIMITATIONS + (
        "分母改用池约束 close (SPEC 0.3.38 用户裁定 \"分红项的分母改用可建模版本的价格"
        "数据\")。落在支持区间外的分红事件因此取不到分母而不计入 —— 这是有意的: 池外"
        "时段不属于本层的收益口径。",
        "覆盖 splits-calendar 明确给出比例的 split / stock dividend / spin-off / "
        "rights / bonus issue / ADR change, 加 FMP raw dividend 现金分红。",
        "清洗名义 close 被 bar 层置空的事件日取不到分母, 相应分红不进入因子, 该标的"
        "累计全收益会少计这部分现金。",
        "单次分红 >= 当日价格的记录按脏数据丢弃; 单日全收益 |r| > +1000% 的 bar 置空 "
        "(真实股票单日收益有物理上限, 超过者实测全部是登记比例与价格矛盾)。",
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_acs_eod_mdl_1d_close", ref_type="matrix", fields=("close",)
        ),
        MatrixDependency(
            ref=_CLEAN_SPLIT_FACTOR, ref_type="matrix", fields=("split_adj_factor",)
        ),
        MatrixDependency(ref=_CASH_DIVIDEND, ref_type="matrix", fields=("dividend",)),
    )

    def build(self, ctx):
        return build_clean_total_return_views(
            ctx.load_matrix("fmp_us_acs_eod_mdl_1d_close", keep_ann=True),
            ctx.load_matrix(_CLEAN_SPLIT_FACTOR, keep_ann=True),
            ctx.load_matrix(_CASH_DIVIDEND, keep_ann=True),
            close_label="fmp_us_acs_eod_mdl_1d_close",
            output_name="fmp_us_acs_eod_mdl_1d_total_return_adj_factor",
        )


class FmpUsAcsMktCapMdlMatrix(BaseMatrix):
    """可建模池日度市值 —— 结构与行情一致 (同 columns / 同 index / 同支持区间)。"""

    matrix_name = "fmp_us_acs_mkt_cap_mdl_1d_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "fmp_us_acs_mkt_cap_clean_1d_market_cap 投影到可建模池"
    transform_desc = "清洗后日度市值, 池约束 + 与行情同一支持区间"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_modelable.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_mkt_cap_clean_1d_market_cap 与 fmp_us_acs_eod_mdl_1d_close, "
        "再 build 本名"
    )
    scope = "FMP 美股可建模池日度市值"
    adjusted = "市值是不复权经济量 (price x shares), 不适用复权"
    frequency = "1d"
    known_limitations = _POOL_LIMITATIONS + (
        "★ **只读诊断, 不得用于生成信号**: 市值清洗用了居中窗中位数做离群判定, 含有意"
        "的前视 (仅用于数据修复, 不进特征)。",
        "结构与行情一致但覆盖不一致 —— 池内有约 42 只标的 provider 侧确实没有历史市值 "
        "(41 只全部返回 marketCap=0 占位值, CRA 无任何记录), 其列在支持区间内亦为 NaN; "
        "另有 11 只 raw 有正值但被尺度修复或价格掩码剔除 (CEO/中海油 ADR 市值被放大约 "
        "100 倍; ATTO 2026-08 才上市而 raw 市值落在上市前)。",
        "provider 的 historical-market-capitalization 端点单次响应硬上限 5,000 行且"
        "**静默丢弃最早部分**。旧的单请求写法曾使 1,917 只标的的早期市值被削掉 "
        "(1,664 只起点被统一顶到 2006-08-22)。已改为按 8 年窗分段拉取 (见 "
        "data/pipeline/sources/fmp/config.yaml#us_acs_mkt_cap.symbol_window_days), "
        "窗内撞上限即报错。",
        "多股份类别在池内并存, 同 CIK 市值重复计数 —— 市值加总类研究须自行按 CIK 去重。",
    )
    dependencies = (
        MatrixDependency(ref=_CAP_CLEAN, ref_type="matrix", fields=("market_cap",)),
        MatrixDependency(
            ref="fmp_us_acs_eod_mdl_1d_close", ref_type="matrix", fields=("close",)
        ),
        MatrixDependency(ref=_IDENTITY, ref_type="matrix", fields=("is_primary_common_non_adr_clean",)),
        MatrixDependency(ref=_LISTED, ref_type="matrix", fields=("ipoDate",)),
        MatrixDependency(ref=_DELISTED, ref_type="matrix", fields=("delistedDate",)),
    )

    def build(self, ctx):
        mdl_close = _as_biz_frame(
            ctx.load_matrix("fmp_us_acs_eod_mdl_1d_close", keep_ann=True),
            "fmp_us_acs_eod_mdl_1d_close",
        )
        pool = [str(c) for c in mdl_close.columns]
        dates = mdl_close.index
        support, _ = resolve_support_mask(
            dates, pool, ctx.load_matrix(_LISTED), ctx.load_matrix(_DELISTED)
        )
        views = project_to_pool(
            {"fmp_us_acs_mkt_cap_mdl_1d_market_cap": ctx.load_matrix(_CAP_CLEAN, keep_ann=True)},
            pool,
            support,
            dates,
        )
        return views["fmp_us_acs_mkt_cap_mdl_1d_market_cap"]


__all__ = [
    "FmpUsAcsEodMdlMatrix",
    "FmpUsAcsEodMdlTotalReturnMatrix",
    "FmpUsAcsMktCapMdlMatrix",
    "FmpUsSecurityStaticIsModelableMatrix",
    "project_to_pool",
    "resolve_modelable_pool",
    "resolve_support_mask",
]
