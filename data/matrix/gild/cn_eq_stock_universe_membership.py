"""gild 指数成分 universe membership matrix (source_normalized, class-base)。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_index_members`` 改为
原表镜像 ``LC_IndexComponent`` + ``SecuMain`` (指数轴 + 股票轴)。原表的指数与
成分股都只记 InnerCode, 上一代在导出侧 JOIN 出 indexcode / stockcode /
stockexchange, 这层 JOIN 挪到构建层; 区间语义 [indate, outdate) 与事件生成、
日历 as-of 全部不变。北交所成分现在落 `.BJ` (上一代的 stockexchange 只有
SH/SZ 两种取值)。

考证源 (原 quant_core/data/universe_membership.py 的 build_gild_index_membership_matrix,
逻辑真搬进 build(), 不 import 落盘段):
- 事件生成段 ``gild_index_membership_events`` (区间行 indate=1 / outdate=0 → enter/exit
  事件长表) 与日历 ``load_calendar`` 是 quant_core 公共 helper — 保留不动, 本文件直接
  import 调用;
- 落盘段 (原 ``convert_membership_events`` → ``build_from_raw``) 的 OTV pivot + 交易日历
  backward as-of + fillna(0) 用同一实现 (``OTVHandler().fit`` + ``normalize_columns``) 在
  build() 内显式内联, 与旧 build_gild_index_membership_matrix 口径一致。

与 ricequant universe (matrix/ricequant/cn_eq_stock_universe_membership.py) 的差异:
- 源不同: gild ``cn_eq_index_members`` (区间进出记录 OOTV) vs ricequant ``cn_indx_component``
  (逐日/月末完整成分快照);
- 算法不同: gild 从半开区间 [indate, outdate) 直接生成 enter/exit 事件 (稀疏), ricequant
  从相邻快照 diff 生成事件; 两者随后都经交易日历 as-of 展开为日度 0/1;
- 两源各自落自己的 matrix, 命名前缀区分 raw 源 (matrix 是忠于 raw 的事实层, 不选 canonical)。

产物 (共享 _GildIndexMemberBase, 逐指数字面量类; matrix_name 严格对齐
``quant_core.data.universe.gild_index_membership_matrix_name`` 的 slug):
- gild_cn_eq_stock_universe_1d_csi_all_member   ← 000985.XSHG 中证全指
- gild_cn_eq_stock_universe_1d_hs300_member     ← 000300.XSHG 沪深300
- gild_cn_eq_stock_universe_1d_csi500_member    ← 000905.XSHG 中证500
- gild_cn_eq_stock_universe_1d_csi1000_member   ← 000852.XSHG 中证1000
- gild_cn_eq_stock_universe_1d_csi800_member    ← 000906.XSHG 中证800
- gild_cn_eq_stock_universe_1d_csi2000_member   ← 932000.INDX 中证2000
- gild_cn_eq_stock_universe_1d_sse50_member     ← 000016.XSHG 上证50
- gild_cn_eq_stock_universe_1d_csi_a500_member  ← 000510.XSHG 中证A500
- gild_cn_eq_stock_universe_1d_index_399006_member  ← 399006.XSHE 创业板指 (2026-10-15, 撤单择时 SPEC E31)
- gild_cn_eq_stock_universe_1d_index_000688_member  ← 000688.XSHG 科创50 (2026-10-15, 撤单择时 SPEC E31)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from data.matrix.gild.cn_identity import DEFAULT_CATEGORIES, a_share_code_map, index_symbol_map
from quant_core.data.universe_membership import (
    gild_index_membership_events,
    load_calendar,
)
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_CAL_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"

_MEMBERS_DEP = MatrixDependency(
    ref=".data/raw/gild/LC_IndexComponent",
    ref_type="raw",
    fields=("indexinnercode", "secuinnercode", "indate", "outdate"),
)
_SECU_DEP = MatrixDependency(
    ref=".data/raw/gild/SecuMain",
    ref_type="raw",
    fields=("innercode", "secucode", "secumarket", "secucategory"),
)
_CAL_DEP = MatrixDependency(ref=_CAL_MATRIX, ref_type="matrix")

#: 成分股所属交易所的字面量 (gild_index_membership_events 认这三种)
_EXCHANGE = {83: "SH", 90: "SZ", 18: "BJ"}


class _GildIndexMemberBase(BaseMatrix):
    """共享落盘配方: gild 区间进出事件 → OTV pivot → 交易日历 backward as-of + fillna(0)。"""

    source = "gild"
    author = "panyue"
    scope = "A股全市场"
    adjusted = "不复权"
    frequency = "1d"
    transform_desc = (
        "per-index OTV membership: gild interval rows (indate=1, outdate=0) "
        "→ enter/exit events → trading-calendar as-of → date × symbol 0/1"
    )
    derivation = (
        "source_normalized: LC_IndexComponent 半开区间 [indate, outdate) → indate 入池(1) "
        "/ outdate 出池(0) 事件长表 → OTV pivot → 交易日历 backward as-of + fillna(0) "
        f"→ date × symbol 0/1 (日历锚 {_CAL_MATRIX})"
    )
    known_limitations = (
        "GILD LC_IndexComponent 按 indate <= T < outdate 解释成分区间",
        "★ 2026-09-16 起北交所成分落 .BJ —— 上一代的 stockexchange 只有 SH/SZ 两种取值。",
        f"日历锚使用 {_CAL_MATRIX}",
        "matrix 物理列为 Wind 格式, MatrixAdapter 出口按 code_style 自动翻译",
        "每个 gild 指数代码单独落 matrix, 不生成 index × symbol OOTV 超宽表",
    )
    dependencies = (_MEMBERS_DEP, _SECU_DEP, _CAL_DEP)

    # 子类覆盖: matrix_name / matrix_source / scope / _index_code (order_book_id)
    _index_code: str = ""

    def _members_frame(self, ctx) -> pd.DataFrame:
        """LC_IndexComponent 原表 → `gild_index_membership_events` 认的那四列。

        ★ 先按目标指数把 1,020 万行的全资产成分表筛到几千行, 再贴股票代码轴 ——
          反过来先 join 会白白映射 1,000 万行, 8 个指数各跑一遍就是几分钟。
        """
        members_dep, secu_dep, _ = self.dependencies
        raw = ctx.load_raw(members_dep, loader={"select_columns": list(members_dep.fields)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})

        index_code = self._index_code.split(".", 1)[0].zfill(6)
        idx_map = index_symbol_map(secu)
        inner = [ic for ic, sym in idx_map.items() if sym.split(".")[0] == index_code]
        if not inner:
            raise ValueError(f"指数 {self._index_code} 不在 SecuMain 的指数轴里")
        sel = raw[raw["indexinnercode"].isin(inner)]
        if sel.empty:
            raise ValueError(f"指数 {self._index_code} 在 LC_IndexComponent 中无成分记录")

        stocks = secu[secu["secucategory"].isin(DEFAULT_CATEGORIES)].drop_duplicates("innercode")
        code = stocks.set_index("innercode")["secucode"]
        mkt = stocks.set_index("innercode")["secumarket"]
        out = pd.DataFrame({
            "indexcode": index_code,
            "stockcode": sel["secuinnercode"].map(code),
            "stockexchange": sel["secuinnercode"].map(mkt).map(_EXCHANGE),
            "indate": sel["indate"],
            "outdate": sel["outdate"],
        })
        return out[out["stockcode"].notna()]

    def build(self, ctx):
        events = gild_index_membership_events(self._members_frame(ctx), self._index_code)
        calendar = load_calendar(project_root=ctx.project_root, matrix_root=ctx.matrix_root)
        fitted = OTVHandler().fit(
            events,
            {
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "secu_code",
                "field": "member",
                "calendar_dates": calendar,
                "fill_value": 0.0,
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))


class GildCsiAllMemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi_all_member"
    matrix_source = "gild.LC_IndexComponent — 中证全指 000985.XSHG"
    scope = "A股 中证全指 (000985.XSHG) 历史成分"
    _index_code = "000985.XSHG"


class GildHs300MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_hs300_member"
    matrix_source = "gild.LC_IndexComponent — 沪深300 000300.XSHG"
    scope = "A股 沪深300 (000300.XSHG) 历史成分"
    _index_code = "000300.XSHG"


class GildCsi500MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi500_member"
    matrix_source = "gild.LC_IndexComponent — 中证500 000905.XSHG"
    scope = "A股 中证500 (000905.XSHG) 历史成分"
    _index_code = "000905.XSHG"


class GildCsi1000MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi1000_member"
    matrix_source = "gild.LC_IndexComponent — 中证1000 000852.XSHG"
    scope = "A股 中证1000 (000852.XSHG) 历史成分"
    _index_code = "000852.XSHG"


class GildCsi800MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi800_member"
    matrix_source = "gild.LC_IndexComponent — 中证800 000906.XSHG"
    scope = "A股 中证800 (000906.XSHG) 历史成分"
    _index_code = "000906.XSHG"


class GildCsi2000MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi2000_member"
    matrix_source = "gild.LC_IndexComponent — 中证2000 932000.INDX"
    scope = "A股 中证2000 (932000.INDX) 历史成分"
    _index_code = "932000.INDX"


class GildSse50MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_sse50_member"
    matrix_source = "gild.LC_IndexComponent — 上证50 000016.XSHG"
    scope = "A股 上证50 (000016.XSHG) 历史成分"
    _index_code = "000016.XSHG"


class GildCsiA500MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi_a500_member"
    matrix_source = "gild.LC_IndexComponent — 中证A500 000510.XSHG"
    scope = "A股 中证A500 (000510.XSHG) 历史成分"
    _index_code = "000510.XSHG"


class GildIndex399006MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_index_399006_member"
    matrix_source = "gild.LC_IndexComponent — 创业板指 399006.XSHE"
    scope = "A股 创业板指 (399006.XSHE) 历史成分"
    _index_code = "399006.XSHE"


class GildIndex000688MemberMatrix(_GildIndexMemberBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_index_000688_member"
    matrix_source = "gild.LC_IndexComponent — 科创50 000688.XSHG"
    scope = "A股 科创50 (000688.XSHG) 历史成分"
    _index_code = "000688.XSHG"


_ST_ON_TYPES = {1, 3, 5, 7, 8, 9, 10, 12, 14}
_ST_OFF_TYPES = {2, 4, 6, 11, 13, 15}


class GildTradableIpo365MemberMatrix(BaseMatrix):
    """标准全 A 可交易股票池 matrix (非停牌 + 非 ST/*ST + 上市满 365 自然日)。

    设计目的:
      - 为深度学习训练 (特征样本准入 + 标签截面标准化) 与标准回测提供统一可复用股票池掩码;
      - 严格与全 A 原始行情/特征 matrix 解耦, 不改动任何标准全 A 基础 matrix, 保留其他研究场景复用性。
    """

    matrix_name = "gild_cn_eq_stock_universe_1d_tradable_ipo365_member"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "gild.QT_DailyQuote ∪ LC_STIBDailyQuote + SecuMain(listeddate) + LC_SpecialTrade(PIT ST)"
    )
    scope = "A股全市场 (沪深主板/创业板/科创板, 剔除停牌、ST/*ST 与上市不满 365 自然日新股)"
    adjusted = "不复权"
    frequency = "1d"
    transform_desc = (
        "OTV 0/1 tradable mask: valid quote & volume>0 (non-suspended) "
        "& PIT non-ST (LC_SpecialTrade state machine) & (trading_day - listed_date >= 365 calendar days)"
    )
    derivation = (
        "source_normalized: 合并 QT_DailyQuote 与 LC_STIBDailyQuote 筛有效交易日 "
        "(open/high/low/close/volume 均>0 视为非停牌), 叠加 LC_SpecialTrade PIT ST 状态机剔除 ST/*ST, "
        "再按 SecuMain.listeddate 剔除上市不满 365 自然日的新股 (listeddate 缺失时退化用首有效行情日 + 365d), "
        "输出 OTV 双 index (ann==biz=trading_day) × 规范代码 0.0/1.0 宽表"
    )
    known_limitations = (
        "不含北交所与 B 股 (与 gild_cn_eq_stock_quote_1d_* 口径一致: SecuCategory IN (1,41), SecuMarket IN (83,90))",
        "上市满 1 年按 365 自然日 (trading_day - listed_date >= 365 days) 判定, 对齐 FactorScoreBacktestParams.min_listing_days=365",
        "独立股票池 matrix, 不修改任何全 A 行情/特征基础 matrix",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/QT_DailyQuote",
            ref_type="raw",
            fields=("innercode", "tradingday", "openprice", "highprice", "lowprice", "closeprice", "turnovervolume"),
        ),
        MatrixDependency(
            ref=".data/raw/gild/LC_STIBDailyQuote",
            ref_type="raw",
            fields=("innercode", "tradingday", "openprice", "highprice", "lowprice", "closeprice", "turnovervolume"),
        ),
        MatrixDependency(
            ref=".data/raw/gild/SecuMain",
            ref_type="raw",
            fields=("innercode", "secucode", "secumarket", "secucategory", "listeddate"),
        ),
        MatrixDependency(
            ref=".data/raw/gild/LC_SpecialTrade",
            ref_type="raw",
            fields=("id", "innercode", "specialtradetime", "specialtradetype"),
        ),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep, st_dep = self.dependencies
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})
        codes = a_share_code_map(secu)
        valid_ics = set(codes.keys())

        # 上市日期映射 (secu_code -> Timestamp)
        secu_a = secu[secu["innercode"].isin(valid_ics)].copy()
        secu_a["secu_code"] = secu_a["innercode"].map(codes)
        secu_a["listeddate"] = pd.to_datetime(secu_a["listeddate"], errors="coerce").dt.normalize()
        listed_map: dict[str, pd.Timestamp] = (
            secu_a.dropna(subset=["listeddate"]).groupby("secu_code")["listeddate"].min().to_dict()
        )

        # 合并主板/创业板 + 科创板日行情, 筛有效非停牌交易记录 (截断至主板 QT_DailyQuote 末日, 防科创板多出几天导致单边截面)
        main_df = ctx.load_raw(main_dep, loader={"select_columns": list(main_dep.fields)})
        main_df = main_df[main_df["innercode"].isin(valid_ics)]
        main_max_dt = pd.to_datetime(main_df["tradingday"], errors="coerce").dt.normalize().max()
        stib_df = ctx.load_raw(stib_dep, loader={"select_columns": list(stib_dep.fields)})
        stib_df = stib_df[stib_df["innercode"].isin(valid_ics)]
        q_parts = [df for df in (main_df, stib_df) if not df.empty]
        quote = pd.concat(q_parts, ignore_index=True)
        quote["secu_code"] = quote["innercode"].map(codes)
        quote["trading_day"] = pd.to_datetime(quote["tradingday"], errors="coerce").dt.normalize()
        quote = quote.dropna(subset=["secu_code", "trading_day"])
        if pd.notna(main_max_dt):
            quote = quote[quote["trading_day"] <= main_max_dt]

        ok_quote = np.ones(len(quote), dtype=bool)
        for col in ("openprice", "highprice", "lowprice", "closeprice", "turnovervolume"):
            vals = pd.to_numeric(quote[col], errors="coerce").to_numpy(dtype=np.float64)
            ok_quote &= np.isfinite(vals) & (vals > 0.0)
        quote = quote.loc[ok_quote, ["trading_day", "secu_code"]].drop_duplicates()

        dates = pd.DatetimeIndex(sorted(quote["trading_day"].unique()))
        symbols = sorted(quote["secu_code"].unique().tolist())
        D, S = len(dates), len(symbols)
        d_map = {dt: i for i, dt in enumerate(dates)}
        s_map = {sy: i for i, sy in enumerate(symbols)}

        # 1) 非停牌有效交易矩阵
        tradable = np.zeros((D, S), dtype=bool)
        di = quote["trading_day"].map(d_map).to_numpy(dtype=np.int64)
        si = quote["secu_code"].map(s_map).to_numpy(dtype=np.int64)
        tradable[di, si] = True

        # 2) 上市满 365 自然日掩码 (显式用 datetime64[D] 兼容 pandas 2/3, listeddate 缺失以首有效交易日兜底)
        first_valid = np.where(tradable.any(axis=0), tradable.argmax(axis=0), D)
        date_days = dates.to_numpy(dtype="datetime64[D]").astype(np.int64)
        listed_ok = np.zeros((D, S), dtype=bool)
        for j, sym in enumerate(symbols):
            ld = listed_map.get(sym)
            if ld is not None and pd.notna(ld):
                ld_day = int(np.datetime64(ld.strftime("%Y-%m-%d"), "D").astype(np.int64))
            elif first_valid[j] < D:
                ld_day = int(date_days[first_valid[j]])
            else:
                continue
            listed_ok[:, j] = (date_days - ld_day) >= 365

        # 3) PIT ST / *ST 状态机 (LC_SpecialTrade)
        st_raw = ctx.load_raw(st_dep, loader={"select_columns": list(st_dep.fields)})
        st_raw = st_raw[st_raw["innercode"].isin(valid_ics)].copy()
        st_raw["secu_code"] = st_raw["innercode"].map(codes)
        st_raw = st_raw[st_raw["secu_code"].isin(s_map)]
        st_raw["dt"] = pd.to_datetime(st_raw["specialtradetime"], errors="coerce").dt.normalize()
        st_raw["tp"] = pd.to_numeric(st_raw["specialtradetype"], errors="coerce")
        st_raw = st_raw.dropna(subset=["dt", "tp"]).sort_values(["secu_code", "dt", "id"])

        is_st = np.zeros((D, S), dtype=bool)
        dates_ns = dates.asi8
        for sym, grp in st_raw.groupby("secu_code", sort=False):
            col_j = s_map[sym]
            cur_st = False
            prev_p = 0
            dts = grp["dt"].to_numpy(dtype="datetime64[ns]").view("int64")
            tps = grp["tp"].to_numpy(dtype=np.int64)
            for dt_ns, tp in zip(dts, tps):
                p = int(np.searchsorted(dates_ns, dt_ns, side="left"))
                if cur_st and p > prev_p:
                    is_st[prev_p : min(p, D), col_j] = True
                if tp in _ST_ON_TYPES:
                    cur_st = True
                elif tp in _ST_OFF_TYPES:
                    cur_st = False
                prev_p = max(prev_p, min(p, D))
            if cur_st and prev_p < D:
                is_st[prev_p:D, col_j] = True

        member = (tradable & listed_ok & (~is_st)).astype(np.float32)
        idx = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        wide = pd.DataFrame(member, index=idx, columns=symbols)
        return normalize_columns(wide, parse_asset_cat(self.matrix_name))
