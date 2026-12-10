"""FMP 美股全证券主表当前快照 matrices。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.ov_handler import OVHandler
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_REF = ".data/raw/fmp/us_security_master_snapshot"
_RAW_DATASET = "fmp_us_security_master_snapshot"
_LIMITATIONS = (
    "NON_PIT current snapshot；不得把当前分类回填到历史日期。",
    "退市端点未提供证券类型时保持未知，不把未知误写为普通股。",
    "当前快照按 provider isAdr 与证券全名排除 ADR/ADS；历史时点仍需永久证券标识与 PIT 身份源。",
)

# ── 孤儿退市日守卫合并 ────────────────────────────────────────
#
# 主表 (`us_security_master_snapshot`, as_of 2026-08-31) 的退市日只来自当次
# `delisted-companies` 端点回包; 更早的 `us_acs_info` 快照 (as_of 2026-07-09) 里
# 有 12 只标的带退市日而主表为空 —— provider 的退市目录分页并不稳定, 旧快照留下
# 了主表这次没回的事实。
#
# 这些"孤儿退市日"**不能直接采信**: 退市日是挂在 **ticker** 上的, 而 ticker 会被
# 回收再分配。旧快照说 "ATTO 于 2023-07-21 退市" 说的是 Atento S.A.; 今天 ATTO 上
# 是 2026-08-05 上市的 Attovia Therapeutics。直接合并会让支持区间 [listed, delisted]
# 变成空集, 把一只活着的证券整列清空。
#
# 因此按下述守卫逐条裁定, 全部通过才采纳 (fail-closed —— 判据不足时保持现状,
# 让支持区间保持开口, 而不是错误地截断)。四种已观测到的失败模式各由一条守卫兜住:
#
#   G0 只补空不改写   —— symbol 必须在主表内且主表退市日为空 (PMNT 主表无此行)
#   G1 支持区间非空   —— delisted > listed (ATTO / ARIA / CSRA: ticker 被新主体回收,
#                        主表上市日晚于旧快照的退市日)
#   G2 无改名腾挪     —— 退市日之后该 ticker 无换码事件 (CIGL: 2026-04-13 改名 YOOV、
#                        2026-07-21 又改回, 旧快照恰好落在空档期, 把"改名腾挪"读成了退市)
#   G3 provider 现状非交易 —— 主表 isActivelyTrading 严格为 False (AGPXX / OXLCM:
#                        provider 当前仍认为在交易)
#   G4 退市后无真实成交 —— 退市日之后无 volume > 0 的 bar (OXLCM: 2024-06-28 赎回后
#                        空窗 711 天, 2026-06-16 起同 ticker 上是新发行的另一只证券,
#                        49 根真实成交 bar; 发行人与公司名都相同, 只有量价能分辨)
#   G5 尾迹不过长     —— 末根 bar 距退市日 <= 5 个 session (AGPXX: 货币基金, 恒零成交
#                        使 G4 空洞通过, 但退市日后还有 675 个 session 的报价)
#
# G4/G5 放行的是 provider 停牌后的 carry-forward 尾迹 —— 冻结在最后一个真实收盘价、
# 成交量为 0 的几根假 bar (ECYT 退市日后 3 根恒 23.99、LVTX 4 根恒 1.74)。合并退市日
# 恰好把这些假 bar 挡在支持区间外, 是数据质量的净收益。
_INFO_RAW_REF = ".data/raw/fmp/us_acs_info"
_SYMBOL_CHANGE_RAW_REF = ".data/raw/fmp/global_symbol_change_event"
_NOMINAL_VOLUME_MATRIX = "fmp_us_acs_eod_nominal_1d_volume"

#: G2 改名窗口向前放宽的自然日 —— provider 报的换码日常晚于 ticker 实际腾挪日
#: (CIGL 退市日 2026-04-10 vs 换码日 2026-04-13)
_RENAME_GRACE_DAYS = 10

#: G5 停牌后 carry-forward 尾迹的 session 上界。标定自主表内 3,018 条已采信退市日:
#: 末 bar 落在退市日之后 <= 5 个 session 者占 76.9% (<= 0 占 65.1%), 更长的尾巴即
#: "这个退市日不描述该 ticker 当前占用者"的信号。
_MAX_TAIL_SESSIONS = 5

_MASTER_MERGE_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_snapshot",
    "select_columns": ["symbol", "delistedDate", "ipoDate", "isActivelyTrading"],
    "drop_duplicates_subset": ["symbol"],
}
_INFO_MERGE_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_snapshot",
    "select_columns": ["symbol", "delistedDate"],
    "drop_duplicates_subset": ["symbol"],
}
_SYMBOL_CHANGE_MERGE_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_snapshot",
    "select_columns": ["date", "oldSymbol", "newSymbol"],
}


def _symbol_series(frame: pd.DataFrame, column: str, name: str) -> pd.Series:
    """raw 表 -> 以 symbol 为 index 的单字段 Series (symbol 唯一)。"""
    for required in ("symbol", column):
        if required not in frame.columns:
            raise MatrixBuildError(f"{name} 缺字段 {required}")
    view = frame[["symbol", column]].copy()
    view["symbol"] = view["symbol"].astype("string").str.strip()
    view = view.loc[view["symbol"].notna() & view["symbol"].ne("")]
    view = view.drop_duplicates("symbol")
    return pd.Series(view[column].to_numpy(), index=pd.Index(view["symbol"].astype(str), name="symbol"))


def merge_orphan_delisted_dates(
    master: pd.DataFrame,
    info: pd.DataFrame,
    symbol_change: pd.DataFrame,
    nominal_volume: pd.DataFrame,
) -> tuple[pd.Series, list[dict], dict[str, int]]:
    """把只有旧 `us_acs_info` 快照有、主表为空的退市日按 G0-G5 守卫合并进主表。

    返回 ``(合并后的退市日 Series, 逐条裁定记录, 审计计数)``。裁定记录只作构建期
    可见性 (打印 / 断言), 不落盘 —— 落盘的只有退市日本身。
    """
    delisted = pd.to_datetime(_symbol_series(master, "delistedDate", "主表"), errors="coerce")
    listed = pd.to_datetime(_symbol_series(master, "ipoDate", "主表"), errors="coerce")
    active = _symbol_series(master, "isActivelyTrading", "主表")
    orphan = pd.to_datetime(_symbol_series(info, "delistedDate", "us_acs_info"), errors="coerce").dropna()

    # 换码事件按 ticker 归并 (作为 old 或 new 都算这个 ticker 被腾挪过)
    changes = symbol_change.copy()
    changes["date"] = pd.to_datetime(changes["date"], errors="coerce")
    changes = changes.loc[changes["date"].notna()]
    rename_dates: dict[str, list[pd.Timestamp]] = {}
    for column in ("oldSymbol", "newSymbol"):
        tickers = changes[column].astype("string").str.strip()
        for ticker, when in zip(tickers, changes["date"], strict=True):
            if not pd.isna(ticker) and str(ticker).strip():
                rename_dates.setdefault(str(ticker), []).append(when)

    volume = nominal_volume
    if isinstance(volume.index, pd.MultiIndex):
        levels = [n for n in volume.index.names if n != "biz_date"]
        volume = volume.droplevel(levels)
    sessions = pd.DatetimeIndex(volume.index).normalize()
    if sessions.has_duplicates or not sessions.is_monotonic_increasing:
        raise MatrixBuildError(f"{_NOMINAL_VOLUME_MATRIX} 日期轴必须唯一且单调递增")

    decisions: list[dict] = []
    for symbol in sorted(orphan.index):
        when = orphan[symbol]
        in_master = symbol in delisted.index
        # G0: 只补空, 不改写主表已有事实, 也不新增主表没有的标的
        g0 = bool(in_master and pd.isna(delisted.get(symbol, pd.NaT)))
        listed_on = listed.get(symbol, pd.NaT) if in_master else pd.NaT
        # G1: 支持区间 [listed, delisted] 非空
        g1 = bool(pd.notna(listed_on) and when > listed_on)
        # G2: 退市日 (放宽 _RENAME_GRACE_DAYS) 之后该 ticker 无换码事件
        cutoff = when - pd.Timedelta(days=_RENAME_GRACE_DAYS)
        renames = [d for d in rename_dates.get(symbol, ()) if d >= cutoff]
        g2 = not renames
        # G3: provider 当前视角严格为"非交易"
        flag = active.get(symbol, None) if in_master else None
        g3 = bool(flag is not None and not pd.isna(flag) and bool(flag) is False)
        # G4 / G5: 退市日之后的行情形态
        post_volume_bars, tail_sessions = _post_delisting_shape(volume, sessions, symbol, when)
        g4 = post_volume_bars == 0
        g5 = tail_sessions <= _MAX_TAIL_SESSIONS

        adopt = all((g0, g1, g2, g3, g4, g5))
        decisions.append(
            {
                "symbol": symbol,
                "delisted_date": when,
                "listed_date": listed_on,
                "is_actively_trading": flag,
                "rename_after": [str(d.date()) for d in sorted(renames)],
                "post_volume_bars": post_volume_bars,
                "tail_sessions": tail_sessions,
                "G0_master_slot_empty": g0,
                "G1_support_non_empty": g1,
                "G2_no_rename": g2,
                "G3_not_active": g3,
                "G4_no_post_volume": g4,
                "G5_short_tail": g5,
                "adopt": adopt,
            }
        )
        if adopt:
            delisted.loc[symbol] = when

    # 本次采纳的每一条都必须让支持区间严格非空 (G1 的落库后复核)
    adopted = [d["symbol"] for d in decisions if d["adopt"]]
    if adopted:
        adopted_listed = listed.reindex(adopted)
        adopted_delisted = delisted.reindex(adopted)
        broken = sorted(
            str(sym)
            for sym, listed_on, delisted_on in zip(
                adopted, adopted_listed, adopted_delisted, strict=True
            )
            if pd.isna(listed_on) or pd.isna(delisted_on) or delisted_on <= listed_on
        )
        if broken:
            raise MatrixBuildError(f"采纳的孤儿退市日产生空支持区间: {broken}")

    # 主表存量事实不在守卫射程内, 只做可见性计数 (见 known_limitations)
    paired = delisted.notna() & listed.reindex(delisted.index).notna()
    listed_paired = listed.reindex(delisted.index)[paired]
    delisted_paired = delisted[paired]

    audit = {
        "master_symbols": int(delisted.size),
        "master_delisted_before": int(
            pd.to_datetime(_symbol_series(master, "delistedDate", "主表"), errors="coerce").notna().sum()
        ),
        "orphan_candidates": len(decisions),
        "orphan_adopted": len(adopted),
        "orphan_rejected": len(decisions) - len(adopted),
        "master_delisted_after": int(delisted.notna().sum()),
        "preexisting_delisted_before_listed": int((delisted_paired < listed_paired).sum()),
        "preexisting_delisted_equals_listed": int((delisted_paired == listed_paired).sum()),
    }
    return delisted, decisions, audit


def _post_delisting_shape(
    volume: pd.DataFrame,
    sessions: pd.DatetimeIndex,
    symbol: str,
    delisted_on: pd.Timestamp,
) -> tuple[int, int]:
    """返回 ``(退市日之后 volume>0 的 bar 数, 末根 bar 距退市日的 session 数)``。

    无任何 bar 时尾迹记为极小值 —— 没有行情就无从反驳退市日, 交由其余守卫裁定。
    """
    if symbol not in volume.columns:
        return 0, -(10**6)
    series = volume[symbol].to_numpy()
    present = ~np.isnan(series)
    if not present.any():
        return 0, -(10**6)
    last_pos = int(len(sessions) - 1 - np.argmax(present[::-1]))
    anchor = int(sessions.searchsorted(np.datetime64(delisted_on.to_datetime64()), side="right")) - 1
    post = series[anchor + 1 :]
    post_volume_bars = int(np.nansum(post > 0))
    return post_volume_bars, last_pos - anchor


class FmpUsSecurityStaticIsEtfMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_etf"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isEtf"
    transform_desc = "OV current snapshot; provider tri-state ETF flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isEtf"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isEtf"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isEtf")),
    )


class FmpUsSecurityStaticIsFundMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_fund"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isFund"
    transform_desc = "OV current snapshot; provider tri-state fund flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isFund"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isFund"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isFund")),
    )


class FmpUsSecurityStaticIsActivelyTradingMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_actively_trading"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isActivelyTrading"
    transform_desc = "OV current snapshot; provider tri-state active flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isActivelyTrading"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isActivelyTrading"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isActivelyTrading")),
    )


class FmpUsSecurityStaticIsCommonStockCandidateMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_common_stock_candidate"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isCommonStockCandidate"
    transform_desc = "OV current snapshot; parameter-free classification result, unknown preserved"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isCommonStockCandidate"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isCommonStockCandidate"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=_RAW_REF,
            ref_type="raw",
            fields=("symbol", "isCommonStockCandidate"),
        ),
    )


class FmpUsSecurityStaticFilterReasonMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_filter_reason"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - common_stock_filter_reason"
    transform_desc = "OV current snapshot; exact deterministic exclusion reason"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "common_stock_filter_reason"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "common_stock_filter_reason"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=_RAW_REF,
            ref_type="raw",
            fields=("symbol", "common_stock_filter_reason"),
        ),
    )


class FmpUsSecurityStaticListedDateMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_listed_date"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - ipoDate"
    transform_desc = "OV current snapshot; provider-reported listing date"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "ipoDate"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "ipoDate"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "ipoDate")),
    )


class FmpUsSecurityStaticDelistedDateMatrix(BaseMatrix):
    """退市日 = 主表 delistedDate + 旧 `us_acs_info` 快照孤儿退市日的守卫合并。

    主表 (`us_security_master_snapshot`) 是退市日的事实源; 旧 `us_acs_info` 快照
    只作**补空**输入 —— 它带着主表这次退市目录没回的 12 条退市日, 但其中多数挂在
    已被回收再分配的 ticker 上。模块头 `merge_orphan_delisted_dates` 的 G0-G5
    守卫逐条裁定, 全部通过才采纳; 判据不足一律保持主表原样 (fail-closed)。
    """

    matrix_name = "fmp_us_security_static_delisted_date"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = (
        "fmp.us_security_master_snapshot - delistedDate (主事实源) + "
        "fmp.us_acs_info - delistedDate (孤儿退市日, 经 G0-G5 守卫补空)"
    )
    transform_desc = (
        "OV current snapshot; provider-reported delisting date; 旧快照孤儿退市日"
        "须同时通过 支持区间非空 / 无改名腾挪 / provider 现状非交易 / 退市后无真实"
        "成交 / 尾迹 <= 5 session 才补入"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_security_master.py"
    rebuild_hint = (
        "依赖 fmp_us_acs_eod_nominal_1d_volume (守卫用), 须先有该 matrix 再 build "
        "本名; 退市日变动会连带影响 fmp_us_security_static_is_modelable 与所有 "
        "fmp_us_acs_*_mdl_1d_* 产出的支持区间, 须一并重建"
    )
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "退市日挂在 **ticker** 上, 而 ticker 会被回收再分配。旧 `us_acs_info` 快照"
        "(as_of 2026-07-09) 的孤儿退市日多数属于该 ticker 的**前任占用者** "
        "(ATTO 的 2023-07-21 是 Atento S.A. 的, 今天 ATTO 上是 2026-08-05 上市的 "
        "Attovia Therapeutics), 故经 G0-G5 守卫过滤后才补空; 12 条候选采纳 5 条。",
        "G3 直接采信 provider 的 isActivelyTrading。provider 若把一只真退市证券误"
        "标为在交易, 本层选择保持退市日为空 (支持区间开口) 而不是错误截断 —— "
        "漏采是可接受的失败方向, 误采不是。",
        "主表自身的 5,375 条退市日**未**经这套守卫复核 (它们是 provider 当次退市目录"
        "的直接回包): 其中 478 只在退市日之后仍有真实成交 bar, 1.9% 的末根 bar 距"
        "退市日超过 250 个 session。守卫只约束新补入的事实, 不追溯清洗存量。",
    )
    fields_spec = {"symbol_col": "symbol", "field": "delistedDate"}
    dependencies = (
        MatrixDependency(
            ref=_RAW_REF,
            ref_type="raw",
            fields=("symbol", "delistedDate", "ipoDate", "isActivelyTrading"),
        ),
        MatrixDependency(
            ref=_INFO_RAW_REF, ref_type="raw", fields=("symbol", "delistedDate")
        ),
        MatrixDependency(
            ref=_SYMBOL_CHANGE_RAW_REF,
            ref_type="raw",
            fields=("date", "oldSymbol", "newSymbol"),
        ),
        MatrixDependency(
            ref=_NOMINAL_VOLUME_MATRIX, ref_type="matrix", fields=("volume",)
        ),
    )

    def build(self, ctx):
        deps = self.definition().dependencies
        master = ctx.load_raw(deps[0], loader=_MASTER_MERGE_LOADER)
        info = ctx.load_raw(deps[1], loader=_INFO_MERGE_LOADER)
        symbol_change = ctx.load_raw(deps[2], loader=_SYMBOL_CHANGE_MERGE_LOADER)
        nominal_volume = ctx.load_matrix(_NOMINAL_VOLUME_MATRIX)

        merged, decisions, audit = merge_orphan_delisted_dates(
            master, info, symbol_change, nominal_volume
        )
        # 1,194 条候选里绝大多数只是主表已有同一事实 (G0 挡下), 无须逐条播报;
        # 只打印真正的孤儿 —— 主表该格为空、需要裁定的那些。
        for decision in (d for d in decisions if d["G0_master_slot_empty"]):
            verdict = "采纳" if decision["adopt"] else "否决"
            failed = [
                key.split("_", 1)[0]
                for key in (
                    "G0_master_slot_empty",
                    "G1_support_non_empty",
                    "G2_no_rename",
                    "G3_not_active",
                    "G4_no_post_volume",
                    "G5_short_tail",
                )
                if not decision[key]
            ]
            print(
                f"  [孤儿退市日] {decision['symbol']:<8s} "
                f"{decision['delisted_date'].date()} {verdict}"
                + (f" (未过: {', '.join(failed)})" if failed else "")
            )
        print(f"  [孤儿退市日] 审计: {audit}")
        if audit["orphan_adopted"] == 0:
            print("  [孤儿退市日] 本次无采纳 (守卫全否决), 主表退市日保持原样")

        merged = merged.sort_index()
        frame = pd.DataFrame(
            {"symbol": merged.index.astype(str), "delistedDate": merged.to_numpy()}
        )
        return OVHandler().fit(frame, self.fields_spec)


class FmpUsSecurityStaticAsOfMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_as_of"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - as_of_date"
    transform_desc = "OV snapshot collection date"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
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


class FmpUsSecurityStaticIndustryMatrix(BaseMatrix):
    """provider 行业标签；SPAC/空壳识别的确定性判据 (industry == "Shell Companies")。"""

    matrix_name = "fmp_us_security_static_industry"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - industry"
    transform_desc = "OV current snapshot; provider industry label"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "行业为当前快照标签: 已完成并购的 SPAC 显示的是并购后实体行业, "
        "其并购前的信托钉价区间无法由本字段识别, 需 mergers-acquisitions 事实源。",
    )
    fields_spec = {"symbol_col": "symbol", "field": "industry"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "industry"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "industry")),
    )


class FmpUsSecurityStaticCompanyNameMatrix(BaseMatrix):
    """provider 证券全名; ADR/优先股等非普通股的名称证据来源。"""

    matrix_name = "fmp_us_security_static_company_name"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - companyName"
    transform_desc = "OV current snapshot; provider security full name"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "证券全名是当前快照: 改名后只保留新名, 历史名称见 global_symbol_change_event。",
    )
    fields_spec = {"symbol_col": "symbol", "field": "companyName"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "companyName"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "companyName")),
    )
