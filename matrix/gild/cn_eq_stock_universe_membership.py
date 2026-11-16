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

import pandas as pd

from matrix.gild.cn_identity import DEFAULT_CATEGORIES, index_symbol_map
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
