"""聚源 A 股身份轴: InnerCode → 米筐式 order_book_id (`000001.XSHE`)。

新 raw 是**聚源原表镜像** —— QT_DailyQuote / LC_DIndicesForValuation 这些表的
主键是 `InnerCode` (聚源内部编码), 而 matrix 的列轴、以及下游所有 factor /
strategy 用的都是 `000001.XSHE` 这种米筐式代码。两者之间唯一的桥是 `SecuMain`。

上一代 raw 把这层 JOIN 做在导出侧 (`SELECT ... JOIN SecuMain`), 代价是行数被
放大 (一个 CompanyCode 对应多个证券) 且列不全, 已判废。现在 JOIN 挪到 matrix
构建层, 由本模块统一提供 —— 23 个 gild matrix 类各写一遍是重复, 且口径一旦
不一致就会出现"同一因子换个 matrix 就少几百只股票"这种极难查的问题。

口径 (2026-09-15 迁移时按上一代 raw 的实际行为固化, 已逐点对账):
  · `SecuCategory == 1`  —— A 股 (排除 B 股 / 基金 / 债券 / 指数)
  · `SecuMarket in (83, 90)` —— 上交所 / 深交所, 含主板·创业板·科创板
  · 后缀 83 → `.XSHG`, 90 → `.XSHE`

  ★ 北交所 (`SecuMarket == 18`, 本地 SecuMain 里 860 只) **默认不含** —— 上一代
    raw 就不含, 迁移期保持一致才能逐点对账。要纳入得显式传 `markets=`, 那是
    一次 universe 口径变更, 会影响所有 A 股因子的截面, 应当单独决策而不是
    在迁移里顺手改。

对账结论 (QT_DailyQuote → gild_cn_eq_stock_quote_1d_close_price, 2023 年):
  本模块的映射 + pivot 复现出的数值, 与上一代 matrix 在 float32 精度下
  **逐点完全一致** (最大相对误差 5.7e-08, 超 1e-6 的单元格 0 个);
  唯一差异是 568 只科创板 (688/689) —— 它们来自 `LC_STIBDailyQuote`,
  该表当时还没登记进 gild_export, 不是本模块的问题。
"""

from __future__ import annotations

import pathlib

import pandas as pd

#: 聚源 SecuMarket → 米筐式后缀。取自 CT_SystemConst LB=201 (交易所):
#: 83 上海证券交易所 / 90 深圳证券交易所 / 18 北京证券交易所 / 81 三板市场
MARKET_SUFFIX: dict[int, str] = {83: ".XSHG", 90: ".XSHE", 18: ".BJSE"}

#: 迁移期默认口径 —— 与上一代 raw 一致, 不含北交所
DEFAULT_MARKETS: tuple[int, ...] = (83, 90)

#: 证券类别码 (SecuMain.SecuCategory): 1=A股, 41=存托凭证(CDR)
A_SHARE_CATEGORY = 1
CDR_CATEGORY = 41

#: 默认类别 —— A 股 + 科创板 CDR。
#: 上一代 raw 的口径就含 CDR (见下), 迁移期保持一致才能逐点对账; 只要纯 A 股
#: 显式传 `categories=(A_SHARE_CATEGORY,)`。
DEFAULT_CATEGORIES: tuple[int, ...] = (A_SHARE_CATEGORY, CDR_CATEGORY)

#: 含科创板 CDR。上一代 raw 的 cn_eq_stock_quote_1d 是
#: `QT_DailyQuote (按类别筛) ∪ LC_STIBDailyQuote (科创板表, 没筛类别)`,
#: 于是九号公司 689009 (CDR, SecuCategory=41) 跟着科创板那张表进来了。
#: 行情类要复现同一列轴就得带上它 —— 沪深两市 CDR 共 5 只, 另外 4 只是
#: C18001/C20001/C21001/C21002 这种非交易代码, 本来就没有行情数据。
CATEGORIES_WITH_CDR: tuple[int, ...] = (A_SHARE_CATEGORY, CDR_CATEGORY)


def read_table(root: pathlib.Path | str, table: str,
               columns: list[str] | None = None,
               years: list[int] | None = None) -> pd.DataFrame:
    """读原表镜像的一张表。

    ★ 不能用 `pd.read_parquet(<目录>)` —— 表目录里还有 harness 的 README.md,
      pyarrow 会拿它当 parquet 读然后报 "Parquet magic bytes not found"。
      必须显式 glob `*.parquet`。
    """
    d = pathlib.Path(root) / table
    files = ([d / f"{y}.parquet" for y in years] if years
             else sorted(d.glob("*.parquet")))
    files = [f for f in files if f.exists()]
    if not files:
        raise FileNotFoundError(f"{d} 下没有 parquet (表没导? 年份不对?)")
    return pd.concat([pd.read_parquet(f, columns=columns) for f in files],
                     ignore_index=True)


def a_share_symbol_map(secu_main: pd.DataFrame,
                       markets: tuple[int, ...] = DEFAULT_MARKETS,
                       categories: tuple[int, ...] = DEFAULT_CATEGORIES) -> pd.Series:
    """SecuMain → `InnerCode -> 米筐式代码` 的映射。

    Returns: index=InnerCode, values=`600000.XSHG` 这样的字符串。
    """
    need = {"innercode", "secucode", "secumarket", "secucategory"}
    missing = need - set(secu_main.columns)
    if missing:
        raise KeyError(f"SecuMain 缺列 {sorted(missing)}; 实际 {list(secu_main.columns)[:8]}")
    sel = secu_main[
        secu_main["secucategory"].isin(categories)
        & secu_main["secumarket"].isin(markets)
    ].copy()
    sfx = sel["secumarket"].astype(int).map(MARKET_SUFFIX)
    if sfx.isna().any():
        bad = sorted(sel.loc[sfx.isna(), "secumarket"].unique())
        raise KeyError(f"MARKET_SUFFIX 没有这些市场码的后缀: {bad}")
    sel["symbol"] = sel["secucode"].astype(str) + sfx
    # 同一 InnerCode 理应只有一行; 真出现重复宁可报错也不静默取第一条 ——
    # 代码轴错一个, 整张 matrix 的那一列就归错标的
    dup = sel["innercode"].duplicated().sum()
    if dup:
        raise ValueError(f"SecuMain 里 {dup} 个 InnerCode 重复, 代码轴无法唯一确定")
    return sel.set_index("innercode")["symbol"]


def load_a_share_symbols(root: pathlib.Path | str,
                         markets: tuple[int, ...] = DEFAULT_MARKETS,
                         categories: tuple[int, ...] = DEFAULT_CATEGORIES) -> pd.Series:
    """读 SecuMain 并返回 A 股代码映射 (上面两步的便捷组合)。"""
    sm = read_table(root, "SecuMain",
                    columns=["innercode", "secucode", "secumarket", "secucategory"])
    return a_share_symbol_map(sm, markets, categories)


def attach_symbol(frame: pd.DataFrame, symbol_map: pd.Series,
                  inner_col: str = "innercode") -> pd.DataFrame:
    """给原表数据贴上代码轴, 并**顺带把非 A 股的行筛掉** (inner join)。

    QT_DailyQuote 这类表收的是全资产 (2023 年 874 万行里只有 108 万行是 A 股),
    不筛就会把债券/基金/指数一起 pivot 进来。
    """
    if inner_col not in frame.columns:
        raise KeyError(f"缺 {inner_col}; 实际列 {list(frame.columns)[:10]}")
    out = frame.copy()
    out["symbol"] = out[inner_col].map(symbol_map)
    return out[out["symbol"].notna()]

def a_share_code_map(secu_main: pd.DataFrame,
                     markets: tuple[int, ...] = DEFAULT_MARKETS,
                     categories: tuple[int, ...] = DEFAULT_CATEGORIES) -> pd.Series:
    """`InnerCode -> 裸 6 位代码` (不带后缀)。

    上一代 raw 的 `secu_code` 就是裸 6 位, matrix 类再交给
    `quant_core.matrix.symbol_normalize.normalize_columns` 补后缀。迁移时沿用
    这条路径, 而不是在这里直接拼 `.XSHG` —— 少一处自造实现, 产物与旧路径
    走的是同一个规范化函数, 才好逐点对账。
    """
    sel = secu_main[
        secu_main["secucategory"].isin(categories)
        & secu_main["secumarket"].isin(markets)
    ]
    dup = sel["innercode"].duplicated().sum()
    if dup:
        raise ValueError(f"SecuMain 里 {dup} 个 InnerCode 重复, 代码轴无法唯一确定")
    return sel.set_index("innercode")["secucode"].astype(str).str.zfill(6)


def load_a_share_codes(root: pathlib.Path | str,
                       markets: tuple[int, ...] = DEFAULT_MARKETS,
                       categories: tuple[int, ...] = DEFAULT_CATEGORIES) -> pd.Series:
    sm = read_table(root, "SecuMain",
                    columns=["innercode", "secucode", "secumarket", "secucategory"])
    return a_share_code_map(sm, markets, categories)
