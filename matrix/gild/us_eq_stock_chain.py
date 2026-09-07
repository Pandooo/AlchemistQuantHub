"""聚源美股身份轴: innercode → chain_id 缝合。

## 为什么不用 ticker / ISIN / companycode 做列键 (用户 2026-09-04 裁定)

对四个候选键做了两项硬要求的实测 —— **连续性** (同一主体换票/换所/改名后历史不断)
与 **区分性** (不同主体复用同一 ticker 时必须分开):

| 键 | 连续性 | 区分性 | 覆盖 | PIT 可重建 |
|---|---|---|---|---|
| ticker | ✗ | ✗ | 100% | ✗ |
| isin | 75% (仍需缝合) | **✗** 借壳同码 + 36 处区间重叠会静默互相覆盖 | 98.8% | **✗ 无历史表** |
| companycode | ✓ | **✗** 借壳同码 | 100% | ✓ |
| **innercode** | 需缝合 (本模块) | **✓** | **100%** | ✓ |

决定性反例 —— SPAC 借壳 Bite Acquisition → Above Food, 两者 **ISIN 与 companycode 全同**
(`CA00373V1004` / `124323395`), 只有 innercode 分得开 (7126598 vs 7135033)。而 ISIN 还有
36 处**区间重叠**撞码, 例如 AMN Healthcare 的 AHS(2001-2016) 与 AMN(2001-2026) 共用
`US0017441017` 并存 15 年 —— 用 ISIN 做列键会让其中一条在 pivot 时被静默覆盖。

ISIN 另有两处致命伤: ① 9,775 只有行情的普通股里 120 只**没有 ISIN** (含 Noble Corp
5,160 日 / Magnetek 5,089 日 / Intelsat 等在市大票), 做列键即无键可用; ② gild 的 ISIN
是 basicinfo 里的**单值快照字段**, 全库没有 ISIN 历史表 —— 公司迁册换 ISIN 时该行被就地
刷新, 列轴会在下一次拉数后静默改名且事后无法发现。

## innercode 的连续性缺口与缝合规则

innercode 在**改名/换 ticker** 时保持不变 (2,467 起 1201 事件中 88.2% 两侧同码有数据),
但在**换交易所 / 公司重组**时 gild 会另开新码 —— 实测 368 处断裂 (732 个 innercode,
普通股 188 对, 2019 年后 141 对), 散在 327 个不同日期, 非供应商批量换库。断裂命中的是
Campbell's / Cheniere / Cooper Companies / 8x8 / CAE 这类大票, 不缝就等于把它们的历史
在断点处腰斩 (CPB 与 COO 缝合后各接回 9,2xx 根 bar, 回溯到 1990 年)。

缝合判据 —— **关联证据 ≥1 且无任一阻断项**, 宁可漏缝不可错缝 (漏缝=历史截断, 保守且
可恢复; 错缝=伪造一根收益率, 事后不可发现):

关联证据 (任一)
  E1 同 companycode
  E2 同 ISIN (非空)
  E3 `us_eq_stock_code_rel` codedefine=2 交易所/板块关联 (聚源官方声明)

阻断项 (任一即拒)
  B1 区间重叠            —— 并存证券 (股份类别 / 双重上市), 不是接续
  B2 间隔 > 5 个交易日    —— 隔太久不是同一次事件
  B3 |ln(新首日/旧末日)| > max(ln 1.05, 6σ_robust)  —— 价格不连续
  B4 旧段名匹配空壳特征    —— SPAC, 用户明确要求借壳分开
  B5 旧段价格呈 SPAC 形态  —— 中位价 ∈ [9, 11.5] 且 σ_robust < 1.2% (信托价贴 $10)

### σ 一律用 MAD 稳健估计, 不用 std

gild 存在**粘滞哨兵价**: GigCapital (ic=7011998) 有 88 天收盘卡在 3.07, 制造 96 次
±115% 的伪跳变, 把 std 撑到 0.5419 —— 后果是双向的: B3 阈值被撑松导致该缝的不缝/不该缝
的缝上, B5 也因 σ 虚高而漏判。改用 `MAD × 1.4826` 后该段 σ=0.0015, GigCapital → Kaleyra
这桩借壳被 B5 正确拦下。

B3 阈值经金标标定: 取同 ISIN + 同名 + 同 ticker 的 94 对 (必然合法) 实测, `max(5%, 6σ)`
通过率 100%, 是让金标全过的最紧设置; 固定 ±5% 会错杀 10 对 (Kinsale / NexGen /
Blue Apron / Senseonics 这类日波动本就大的票)。

### 合并必须是重叠感知的, 不能用朴素 union-find

三路证据各自只配相邻对, 但**不同证据给出的配对方式不同**, 传递闭包会把本该分开的并到
一起: U-Haul 的 UHAL 与 UHAL.B (投票权/无投票权两个股份类别) 就因此被并成一条链 ——
两条并存序列落到同一列, pivot 时一条被静默覆盖。故按证据强度贪心加边, **任何会导致链内
区间重叠的边直接拒掉**, 拒因记进 audit 表。

> **已知局限 (未消除)**: 368 处断裂是用 companycode 分组扫出来的, 故 "companycode 覆盖
> 全部断裂" 属循环论证。本模块另加 ISIN 邻接与 code_rel 两路候选交叉补漏, 但若存在
> companycode / ISIN / code_rel **三者皆变**的断裂, 仍会漏检 —— 表现为该主体历史被截成
> 两条链, 属保守失效。audit 表保留全部候选对与拒因, 可据此人工补录。
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

COMMON_CATEGORY = 74
MAIN_BOARD_MARKETS = (76, 77, 78)          # AMEX / NASDAQ / NYSE

MAX_GAP_TRADING_DAYS = 5                   # B2
PRICE_JUMP_FLOOR = float(np.log(1.05))     # B3 下限
PRICE_JUMP_SIGMA = 6.0                     # B3 稳健 σ 倍数 (金标 94/94 的最紧值)
FALLBACK_SIGMA = 0.03                      # 段太短算不出 σ 时的兜底

SPAC_PRICE_BAND = (9.0, 11.5)              # B5 信托价区间
SPAC_SIGMA_MAX = 0.012                     # B5 波动上限 (同价位正常股 σ 为 1.4%-3.7%)

# B4: 空壳/SPAC 名称。只在普通股域 (cat==74) 内生效, 权证/权利/单位本就不在域内。
# 不收 "Capital Corp" —— 正经 BDC 与金融公司大量以此命名, 会误伤; 这类由 B5 价格判据兜底。
SHELL_NAME_RE = re.compile(
    r"acquisition\s+(?:corp|corporation|company|co\.|ltd|limited|holdings)"
    r"|blank\s+check"
    r"|\bspac\b",
    re.IGNORECASE,
)

PRICE_FLOOR = 1e-6                         # 哨兵 -9223372036.8548 与 0 价
PRICE_CEIL = 1e7

_EVIDENCE_RANK = {"E3_code_rel": 3, "E2_isin": 2, "E1_companycode": 1}


def _clean_price(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce")
    return values.where((values > PRICE_FLOOR) & (values < PRICE_CEIL))


def robust_sigma(prices: pd.Series) -> float:
    """MAD × 1.4826 —— 粘滞哨兵价会把 std 撑大两个数量级, std 不可用。"""
    returns = np.log(prices).diff().dropna()
    if len(returns) < 5:
        return float("nan")
    return float(np.median(np.abs(returns - np.median(returns))) * 1.4826)


def common_stock_universe(basic: pd.DataFrame) -> pd.DataFrame:
    """主板普通股 innercode 及其身份属性。"""
    frame = basic.rename(columns={"isin": "isin_code"}).copy()
    frame = frame[
        frame["secucategory"].eq(COMMON_CATEGORY)
        & frame["secumarket"].isin(MAIN_BOARD_MARKETS)
    ]
    frame["isin_key"] = (
        frame["isin_code"].astype("string").str.strip().replace({"": pd.NA})
    )
    keep = ["innercode", "secucode", "engname", "companycode", "isin_key",
            "secucategory", "secumarket"]
    return frame[keep].drop_duplicates("innercode").set_index("innercode")


def segment_stats(quote: pd.DataFrame) -> pd.DataFrame:
    """每个 innercode 的行情区间端点、端点价、中位价与稳健波动率。"""
    frame = quote[["innercode", "tradingday", "close"]].copy()
    frame["tradingday"] = pd.to_datetime(frame["tradingday"], errors="coerce")
    frame["close"] = _clean_price(frame["close"])
    frame = frame.dropna(subset=["tradingday"]).sort_values(["innercode", "tradingday"])
    grouped = frame.groupby("innercode")
    stats = grouped.agg(start=("tradingday", "min"), end=("tradingday", "max"),
                        bars=("tradingday", "size"))
    stats["px_first"] = grouped.close.first()
    stats["px_last"] = grouped.close.last()
    stats["px_median"] = grouped.close.median()
    stats["sigma"] = grouped.close.apply(robust_sigma)
    return stats


def _candidate_pairs(
    meta: pd.DataFrame, stats: pd.DataFrame, code_rel: pd.DataFrame | None
) -> pd.DataFrame:
    """三路证据各扫一遍相邻对, 合并去重。"""
    joined = stats.join(meta, how="inner")
    rows: list[tuple[int, int, str]] = []

    for key, evidence in (("companycode", "E1_companycode"), ("isin_key", "E2_isin")):
        frame = joined.dropna(subset=[key])
        for _, group in frame.groupby(key):
            if len(group) < 2:
                continue
            codes = group.sort_values("start").index.to_numpy()
            for i in range(len(codes) - 1):
                rows.append((int(codes[i]), int(codes[i + 1]), evidence))

    if code_rel is not None and len(code_rel):
        declared = code_rel[code_rel["codedefine"].eq(2)].copy()
        declared["relatedinnercode"] = pd.to_numeric(
            declared["relatedinnercode"], errors="coerce"
        )
        for record in declared.dropna(subset=["relatedinnercode"]).itertuples(index=False):
            a, b = int(record.innercode), int(record.relatedinnercode)
            if a not in stats.index or b not in stats.index:
                continue
            if stats.at[a, "start"] > stats.at[b, "start"]:
                a, b = b, a
            rows.append((a, b, "E3_code_rel"))

    if not rows:
        return pd.DataFrame(columns=["old", "new", "evidence"])
    pairs = pd.DataFrame(rows, columns=["old", "new", "evidence"])
    return (
        pairs.groupby(["old", "new"], as_index=False)
        .evidence.agg(lambda s: "+".join(sorted(set(s))))
    )


def trading_day_axis(quote: pd.DataFrame) -> np.ndarray:
    """gild 自身的交易日轴。

    不用 FMP 日历 —— 它 2005 年才起, 会白扔 gild 的 1990-2004 共 15 年历史。
    gild 交易日实测每年 252-253 天、无周末; 7 个稀疏日全是**休市日**
    (2001-09-12 停市 / 2012-10-30 桑迪飓风 / MLK / 总统日 / 耶稣受难日 /
    独立日 / 阵亡将士日), 正常日最少也有 362 只报价, 阈值 100 干净切开。
    """
    days = pd.to_datetime(quote["tradingday"], errors="coerce").dropna()
    counts = days.value_counts()
    return np.sort(np.asarray(counts[counts >= 100].index, dtype="datetime64[ns]"))


def judge_pairs(
    pairs: pd.DataFrame, meta: pd.DataFrame, stats: pd.DataFrame, calendar: np.ndarray
) -> pd.DataFrame:
    """对每个候选对逐项判 B1-B5, 产出可审计的裁决表。"""
    if pairs.empty:
        return pairs.assign(accepted=pd.Series(dtype=bool))
    out = pairs.copy()
    old, new = stats.loc[out.old], stats.loc[out.new]
    out["end_old"] = old["end"].to_numpy()
    out["start_new"] = new["start"].to_numpy()
    out["px_end"] = old["px_last"].to_numpy()
    out["px_start"] = new["px_first"].to_numpy()
    out["px_median_old"] = old["px_median"].to_numpy()
    out["sigma"] = old["sigma"].to_numpy()
    out["name_old"] = meta.reindex(out.old)["engname"].astype(str).to_numpy()
    out["name_new"] = meta.reindex(out.new)["engname"].astype(str).to_numpy()

    out["B1_overlap"] = out.end_old >= out.start_new
    out["gap_days"] = np.searchsorted(
        calendar, out.start_new.to_numpy("datetime64[ns]")
    ) - np.searchsorted(calendar, out.end_old.to_numpy("datetime64[ns]"))
    out["B2_far"] = (out.gap_days > MAX_GAP_TRADING_DAYS) & ~out.B1_overlap

    with np.errstate(divide="ignore", invalid="ignore"):
        out["log_ratio"] = np.log(out.px_start / out.px_end)
    out["jump_threshold"] = np.maximum(
        PRICE_JUMP_FLOOR, PRICE_JUMP_SIGMA * out.sigma.fillna(FALLBACK_SIGMA)
    )
    out["B3_jump"] = ~(out.log_ratio.abs() <= out.jump_threshold)   # NaN 视为不通过

    out["B4_shell"] = out.name_old.str.contains(SHELL_NAME_RE, na=False)
    out["B5_spac_price"] = (
        out.px_median_old.between(*SPAC_PRICE_BAND) & (out.sigma < SPAC_SIGMA_MAX)
    )
    out["accepted"] = ~(
        out.B1_overlap | out.B2_far | out.B3_jump | out.B4_shell | out.B5_spac_price
    )
    return out


def _merge_chains(
    nodes: list[int], audit: pd.DataFrame, stats: pd.DataFrame
) -> tuple[dict[int, int], set[tuple[int, int]]]:
    """按证据强度贪心合并; 会造成链内区间重叠的边一律拒掉 (见模块头)。"""
    parent = {n: n for n in nodes}
    spans = {n: [(stats.at[n, "start"], stats.at[n, "end"])] for n in nodes}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    accepted = audit[audit.accepted].copy()
    if accepted.empty:
        return {n: n for n in nodes}, set()
    accepted["rank"] = accepted.evidence.map(
        lambda e: sum(_EVIDENCE_RANK.get(part, 0) for part in e.split("+"))
    )
    accepted = accepted.sort_values(["rank", "gap_days"], ascending=[False, True])

    blocked: set[tuple[int, int]] = set()
    for record in accepted.itertuples(index=False):
        left, right = find(int(record.old)), find(int(record.new))
        if left == right:
            continue
        merged = sorted(spans[left] + spans[right])
        if any(merged[i][1] >= merged[i + 1][0] for i in range(len(merged) - 1)):
            blocked.add((int(record.old), int(record.new)))
            continue
        parent[right] = left
        spans[left] = merged
        del spans[right]
    return {n: find(n) for n in nodes}, blocked


def resolve_identity_chains(
    basic: pd.DataFrame,
    quote: pd.DataFrame,
    code_rel: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """innercode → chain_id 缝合。

    Returns
    -------
    segments : 一行一个 (chain_id, innercode, 区间, ticker, seg_index)
    audit    : 全部候选对的逐项裁决 (含被拒对与拒因), 供人工复核与补录
    """
    meta = common_stock_universe(basic)
    quote = quote[quote["innercode"].isin(meta.index)]
    stats = segment_stats(quote)
    stats = stats[stats.index.isin(meta.index)]

    audit = judge_pairs(
        _candidate_pairs(meta, stats, code_rel), meta, stats, trading_day_axis(quote)
    )
    nodes = [int(code) for code in stats.index]
    roots, blocked = _merge_chains(nodes, audit, stats)
    if not audit.empty:
        audit["B6_would_overlap"] = [
            (int(a), int(b)) in blocked for a, b in zip(audit.old, audit.new)
        ]
        audit["accepted"] = audit.accepted & ~audit.B6_would_overlap

    segments = stats.reset_index()
    segments["root"] = segments.innercode.map(roots)
    # chain_id 锚定链内**最早开始**的 innercode —— 上市日不会往前长, 故该锚稳定。
    anchor = (
        segments.sort_values(["root", "start", "innercode"])
        .groupby("root")
        .innercode.first()
    )
    segments["chain_id"] = "g" + segments.root.map(anchor).astype("int64").astype(str)
    segments["ticker"] = segments.innercode.map(meta["secucode"]).astype(str)
    segments = segments.sort_values(["chain_id", "start"]).reset_index(drop=True)
    segments["seg_index"] = segments.groupby("chain_id").cumcount()
    return segments.drop(columns=["root"]), audit


__all__ = [
    "MAX_GAP_TRADING_DAYS",
    "PRICE_JUMP_FLOOR",
    "PRICE_JUMP_SIGMA",
    "SHELL_NAME_RE",
    "SPAC_PRICE_BAND",
    "common_stock_universe",
    "judge_pairs",
    "resolve_identity_chains",
    "robust_sigma",
    "segment_stats",
    "trading_day_axis",
]
