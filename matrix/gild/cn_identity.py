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
import re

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


#: 可交易代码的判据 = **6 位纯数字**。
#: SecuMain 里 SecuCategory=1 且沪深两市的记录, 有 2287 条是 `X01001` / `C18001`
#: 这类非交易占位码 (上市前登记编号、CDR 内部编号)。它们在 QT_DailyQuote 里一条
#: 行情都没有, 所以行情类 matrix 不受影响; 但按 companycode 关联的表 (如行业分类)
#: 会把它们带进列轴 —— 一张 A 股行业矩阵里冒出 `X01001` 这种列, 下游按代码取数
#: 必然对不上。
#:
#: ★ 判据是"纯数字"而不是前缀白名单 (00x/30x/60x/68x 那种)。上一代用的就是前缀
#:   白名单, 而它会误杀历史代码 —— 实测 `990018` (上港集箱, 2000 上市 / 2006 被
#:   上港集团吸收合并退市) 是真实 A 股, 旧 matrix 里有 1506 天行情, 却不匹配任何
#:   现行前缀。占位码与真代码的真正结构差别是"含字母 vs 纯数字", 按这个判就不会
#:   随交易所新增代码段而失效。
_TRADABLE_CODE = re.compile(r"^\d{6}$")


def _tradable(codes: pd.Series) -> pd.Series:
    """布尔掩码: 这一串是不是可交易的 6 位数字代码。"""
    return codes.astype(str).str.match(_TRADABLE_CODE)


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
                       categories: tuple[int, ...] = DEFAULT_CATEGORIES,
                       tradable_only: bool = True) -> pd.Series:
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
    if tradable_only:
        sel = sel[_tradable(sel["secucode"])]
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
                         categories: tuple[int, ...] = DEFAULT_CATEGORIES,
                         tradable_only: bool = True) -> pd.Series:
    """读 SecuMain 并返回 A 股代码映射 (上面两步的便捷组合)。"""
    sm = read_table(root, "SecuMain",
                    columns=["innercode", "secucode", "secumarket", "secucategory"])
    return a_share_symbol_map(sm, markets, categories, tradable_only)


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
                     categories: tuple[int, ...] = DEFAULT_CATEGORIES,
                     tradable_only: bool = True) -> pd.Series:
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
    if tradable_only:
        sel = sel[_tradable(sel["secucode"])]
    dup = sel["innercode"].duplicated().sum()
    if dup:
        raise ValueError(f"SecuMain 里 {dup} 个 InnerCode 重复, 代码轴无法唯一确定")
    return sel.set_index("innercode")["secucode"].astype(str).str.zfill(6)


def load_a_share_codes(root: pathlib.Path | str,
                       markets: tuple[int, ...] = DEFAULT_MARKETS,
                       categories: tuple[int, ...] = DEFAULT_CATEGORIES,
                       tradable_only: bool = True) -> pd.Series:
    sm = read_table(root, "SecuMain",
                    columns=["innercode", "secucode", "secumarket", "secucategory"])
    return a_share_code_map(sm, markets, categories, tradable_only)


# ── 公司轴: CompanyCode → A 股代码 ────────────────────────────────────────

#: 按 companycode 组织的表 (财务 PIT / 行业分类 / 业绩预告 …) 默认含北交所。
#: 行情类表按 InnerCode 走 `DEFAULT_MARKETS` (不含北交所) —— 两者口径不同是
#: 有意的: 行情类要与上一代逐点对账, 而 companycode 类上一代用的是会误杀的
#: 正则白名单, 本来就要改口径。
COMPANY_MARKETS: tuple[int, ...] = (83, 90, 18)


def a_share_company_map(secu_main: pd.DataFrame,
                        markets: tuple[int, ...] = COMPANY_MARKETS,
                        categories: tuple[int, ...] = DEFAULT_CATEGORIES,
                        ) -> pd.Series:
    """`CompanyCode -> 裸 6 位 A 股代码`, **允许一对多**。

    聚源里一个 CompanyCode 可以对应多只证券 (A 股 + B 股 + H 股 + 历史换码)。
    这里只留 A 股/CDR 且沪深北三市的 6 位数字代码; 换码类 (601268 / 601399)
    保留全部对应关系 —— 事件型数据每个代码各占一列, 互不覆盖。

    ★ 返回值可能有重复 index, 所以**只能用 merge, 不能用 Series.map**
      (map 遇到重复 index 直接抛 InvalidIndexError)。
    """
    need = {"companycode", "secucode", "secumarket", "secucategory"}
    missing = need - set(secu_main.columns)
    if missing:
        raise KeyError(f"SecuMain 缺列 {sorted(missing)}; 实际 {list(secu_main.columns)[:8]}")
    sel = secu_main[
        secu_main["secucategory"].isin(categories)
        & secu_main["secumarket"].isin(markets)
    ].copy()
    sel = sel[_tradable(sel["secucode"])]
    return sel.set_index("companycode")["secucode"].astype(str)


# ── 指数轴: InnerCode → 指数代码 ──────────────────────────────────────────

#: 境内指数所在的 SecuMarket。83/90/18 是交易所挂牌指数; 84 是"其他"——
#: 中证 (930/931/932…) / 申万 (801/851…) / 天相 (998…) 这些**场外发布**的指数
#: 都登记在这里, 中证 2000 (932000) 即是。
INDEX_MARKETS: tuple[int, ...] = (83, 90, 18, 84)

#: 证券类别 4 = 指数
INDEX_CATEGORY = 4

#: 指数列轴的后缀 —— **Wind 式**, 与其他 matrix 的列轴一致 (个股类走
#: `normalize_columns` 也是产 `.SH/.SZ`)。84 市场没有条目 → 裸码。
INDEX_MARKET_SUFFIX: dict[int, str] = {83: ".SH", 90: ".SZ", 18: ".BJ"}


def index_symbol_map(secu_main: pd.DataFrame,
                     markets: tuple[int, ...] = INDEX_MARKETS) -> pd.Series:
    """`InnerCode -> 指数代码` (交易所挂牌的带后缀, 场外的用裸码)。

    ★★ 交易所后缀读 `SecuMain.SecuMarket` 的**真值**, 不按代码段猜。
      `normalize_columns` 的两套猜法用在指数上都会出错:

        asset_cat="stock" (0/2/3 → .SZ, 6/9 → .SH)
            沪深300 000300 实际在上交所 → 猜成 000300.SZ  ✗
        asset_cat="index" (399 开头 → .SZ, 其余 → .SH)
            国证芯片 980017 实际在**深交所** → 猜成 980017.SH  ✗
            申万化学制药 801151 **场外发布, 没有交易所** → 猜成 801151.SH  ✗

      上一代 `gild_cn_eq_index_valuation_1d_free_float_mv` 走的是后者, 于是
      21 只深市国证指数、2 只北交所指数、2904 只场外指数的后缀都是错的
      (沪深两市挂牌的宽基碰巧被猜对)。

    场外指数 (SecuMarket=84) 保留裸码: 聚源没有给它们交易所归属, 编一个
    `.CSI` 后缀会把申万/天相的指数也标成中证, 比裸码更糟。
    """
    need = {"innercode", "secucode", "secumarket", "secucategory"}
    missing = need - set(secu_main.columns)
    if missing:
        raise KeyError(f"SecuMain 缺列 {sorted(missing)}; 实际 {list(secu_main.columns)[:8]}")
    sel = secu_main[
        (secu_main["secucategory"] == INDEX_CATEGORY)
        & secu_main["secumarket"].isin(markets)
    ].copy()
    sfx = sel["secumarket"].astype(int).map(INDEX_MARKET_SUFFIX).fillna("")
    sel["symbol"] = sel["secucode"].astype(str) + sfx
    dup = sel["innercode"].duplicated().sum()
    if dup:
        raise ValueError(f"SecuMain 里 {dup} 个指数 InnerCode 重复, 代码轴无法唯一确定")
    clash = sel["symbol"].duplicated().sum()
    if clash:
        bad = sel.loc[sel["symbol"].duplicated(keep=False), "symbol"].unique()[:5]
        raise ValueError(f"{clash} 个指数代码轴撞列 (如 {list(bad)}), 会互相覆盖")
    return sel.set_index("innercode")["symbol"]
