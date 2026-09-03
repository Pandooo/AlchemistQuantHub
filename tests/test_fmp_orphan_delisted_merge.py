"""FMP 孤儿退市日守卫合并回归门 (`matrix/fmp/us_security_master.py`)。

主表 `us_security_master_snapshot` 的退市日只来自当次 `delisted-companies` 回包;
更早的 `us_acs_info` 快照留着主表这次没回的退市日。这些"孤儿"不能直接采信 ——
退市日挂在 **ticker** 上, 而 ticker 会被回收再分配, 盲目合并会把支持区间
`[listed, delisted]` 变成空集, 抹掉一只活着的证券。

本测试用**合成数据**逐条钉住 G0-G5 六条守卫各自负责的失败模式, 每条对应一个
线上实测到的真实样本 (见函数 docstring)。跑::

    .venv/bin/pytest tests/test_fmp_orphan_delisted_merge.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from matrix.fmp.us_security_master import (  # noqa: E402
    _MAX_TAIL_SESSIONS,
    merge_orphan_delisted_dates,
)

SESSIONS = pd.bdate_range("2020-01-01", "2020-12-31")


def _master(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": r["symbol"],
                "delistedDate": pd.Timestamp(r["delisted"]) if r.get("delisted") else pd.NaT,
                "ipoDate": pd.Timestamp(r["listed"]) if r.get("listed") else pd.NaT,
                "isActivelyTrading": r.get("active"),
            }
            for r in rows
        ]
    )


def _info(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"symbol": r["symbol"], "delistedDate": pd.Timestamp(r["delisted"])} for r in rows]
    )


def _changes(rows: list[dict] | None = None) -> pd.DataFrame:
    return pd.DataFrame(
        rows or [],
        columns=["date", "oldSymbol", "newSymbol"],
    ).astype({"date": "datetime64[ns]"} if rows else {})


def _volume(spec: dict[str, list[tuple[str, float]]]) -> pd.DataFrame:
    """``{symbol: [(日期, 成交量), ...]}`` -> 以 SESSIONS 为轴的宽表。"""
    frame = pd.DataFrame(np.nan, index=SESSIONS, columns=sorted(spec))
    frame.index.name = "biz_date"
    for symbol, bars in spec.items():
        for day, volume in bars:
            frame.loc[pd.Timestamp(day), symbol] = volume
    return frame


def _verdicts(master, info, changes, volume) -> dict[str, dict]:
    _, decisions, _ = merge_orphan_delisted_dates(master, info, changes, volume)
    return {d["symbol"]: d for d in decisions}


def test_clean_orphan_is_adopted():
    """ECYT/KLR/LVTX 型: 退市后只剩几根零成交的 carry-forward 假 bar -> 采纳。"""
    master = _master([{"symbol": "ECYT", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "ECYT", "delisted": "2020-06-15"}])
    volume = _volume(
        {
            "ECYT": [("2020-06-15", 2_340_222.0)]
            # 停牌后 provider 冻结报价: 有 bar 但成交量为 0
            + [(d, 0.0) for d in ("2020-06-16", "2020-06-17", "2020-06-18")]
        }
    )
    merged, decisions, audit = merge_orphan_delisted_dates(master, info, _changes(), volume)
    assert decisions[0]["adopt"] is True
    assert merged["ECYT"] == pd.Timestamp("2020-06-15")
    assert audit["orphan_adopted"] == 1


def test_g0_rejects_symbol_absent_from_master():
    """PMNT 型: 主表根本没有这一行 -> 不新增标的。"""
    master = _master([{"symbol": "AAA", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "PMNT", "delisted": "2020-06-15"}])
    merged, decisions, _ = merge_orphan_delisted_dates(
        master, info, _changes(), _volume({"AAA": [("2020-02-03", 1.0)]})
    )
    assert decisions[0]["G0_master_slot_empty"] is False
    assert "PMNT" not in merged.index


def test_g0_never_overwrites_an_existing_master_fact():
    """主表已有退市日时, 旧快照不得改写它。"""
    master = _master(
        [{"symbol": "AAA", "listed": "2020-01-01", "delisted": "2020-03-02", "active": False}]
    )
    info = _info([{"symbol": "AAA", "delisted": "2020-06-15"}])
    merged, decisions, _ = merge_orphan_delisted_dates(
        master, info, _changes(), _volume({"AAA": [("2020-03-02", 1.0)]})
    )
    assert decisions[0]["G0_master_slot_empty"] is False
    assert merged["AAA"] == pd.Timestamp("2020-03-02")


def test_g1_rejects_ticker_reused_by_a_later_listing():
    """ATTO/ARIA/CSRA 型: 主表上市日晚于旧快照退市日 -> 支持区间会成空集。"""
    master = _master([{"symbol": "ATTO", "listed": "2020-08-03", "active": True}])
    info = _info([{"symbol": "ATTO", "delisted": "2020-03-02"}])
    verdict = _verdicts(master, info, _changes(), _volume({"ATTO": [("2020-08-03", 5.0)]}))["ATTO"]
    assert verdict["G1_support_non_empty"] is False
    assert verdict["adopt"] is False


def test_g2_rejects_rename_vacancy():
    """CIGL 型: 改名腾挪出的 ticker 空档被 provider 记成了退市。"""
    master = _master([{"symbol": "CIGL", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "CIGL", "delisted": "2020-06-15"}])
    changes = _changes(
        [
            {"date": pd.Timestamp("2020-06-18"), "oldSymbol": "CIGL", "newSymbol": "YOOV"},
            {"date": pd.Timestamp("2020-09-21"), "oldSymbol": "YOOV", "newSymbol": "CIGL"},
        ]
    )
    volume = _volume({"CIGL": [("2020-06-15", 1.0), ("2020-06-16", 0.0)]})
    verdict = _verdicts(master, info, changes, volume)["CIGL"]
    assert verdict["G2_no_rename"] is False
    assert verdict["adopt"] is False


def test_g2_ignores_renames_predating_the_delisting():
    """KLR 型: 2018/2019 的历史换码不该否决 2023 的退市日。"""
    master = _master([{"symbol": "KLR", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "KLR", "delisted": "2020-06-15"}])
    changes = _changes([{"date": pd.Timestamp("2020-02-03"), "oldSymbol": "GIG", "newSymbol": "KLR"}])
    volume = _volume({"KLR": [("2020-06-15", 9.0)]})
    verdict = _verdicts(master, info, changes, volume)["KLR"]
    assert verdict["G2_no_rename"] is True
    assert verdict["adopt"] is True


def test_g3_rejects_symbol_provider_still_calls_active():
    master = _master([{"symbol": "AAA", "listed": "2020-01-01", "active": True}])
    info = _info([{"symbol": "AAA", "delisted": "2020-06-15"}])
    verdict = _verdicts(master, info, _changes(), _volume({"AAA": [("2020-06-15", 1.0)]}))["AAA"]
    assert verdict["G3_not_active"] is False
    assert verdict["adopt"] is False


def test_g3_rejects_unknown_active_flag():
    """三态字段的未知值不算"非交易" —— fail-closed。"""
    master = _master([{"symbol": "AAA", "listed": "2020-01-01", "active": None}])
    info = _info([{"symbol": "AAA", "delisted": "2020-06-15"}])
    verdict = _verdicts(master, info, _changes(), _volume({"AAA": [("2020-06-15", 1.0)]}))["AAA"]
    assert verdict["G3_not_active"] is False


def test_g4_rejects_real_trading_after_the_delisting():
    """OXLCM 型: 同发行人、同公司名, 只有量价能分辨 ticker 上换了一只新证券。"""
    master = _master([{"symbol": "OXLCM", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "OXLCM", "delisted": "2020-03-02"}])
    volume = _volume(
        {
            "OXLCM": [("2020-03-02", 1_925.0)]
            + [(d, 0.0) for d in ("2020-03-03", "2020-03-04")]
            # 长空窗后同 ticker 上新发行的另一只证券: 真实成交
            + [("2020-11-02", 11_713.0), ("2020-11-03", 38_300.0)]
        }
    )
    verdict = _verdicts(master, info, _changes(), volume)["OXLCM"]
    assert verdict["post_volume_bars"] == 2
    assert verdict["G4_no_post_volume"] is False
    assert verdict["adopt"] is False


def test_g5_rejects_long_tail_when_volume_is_uninformative():
    """AGPXX 型: 货币基金恒零成交, G4 会空洞通过, 由尾迹长度兜住。"""
    master = _master([{"symbol": "AGPXX", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "AGPXX", "delisted": "2020-03-02"}])
    tail = [(d, 0.0) for d in SESSIONS[SESSIONS > pd.Timestamp("2020-03-02")]]
    volume = _volume({"AGPXX": [("2020-03-02", 0.0), *tail]})
    verdict = _verdicts(master, info, _changes(), volume)["AGPXX"]
    assert verdict["post_volume_bars"] == 0
    assert verdict["tail_sessions"] > _MAX_TAIL_SESSIONS
    assert verdict["G5_short_tail"] is False
    assert verdict["adopt"] is False


def test_adopted_dates_always_leave_a_non_empty_support_window():
    """采纳集合上的结构不变式 —— 违反即构建失败, 不静默落盘。"""
    master = _master(
        [
            {"symbol": "AAA", "listed": "2020-01-01", "active": False},
            {"symbol": "BBB", "listed": "2020-08-03", "active": False},
        ]
    )
    info = _info(
        [{"symbol": "AAA", "delisted": "2020-06-15"}, {"symbol": "BBB", "delisted": "2020-03-02"}]
    )
    volume = _volume({"AAA": [("2020-06-15", 1.0)], "BBB": [("2020-08-03", 1.0)]})
    merged, decisions, audit = merge_orphan_delisted_dates(master, info, _changes(), volume)
    listed = pd.Series(
        {"AAA": pd.Timestamp("2020-01-01"), "BBB": pd.Timestamp("2020-08-03")}
    )
    adopted = [d["symbol"] for d in decisions if d["adopt"]]
    assert adopted == ["AAA"]
    assert audit["orphan_rejected"] == 1
    for symbol in adopted:
        assert merged[symbol] > listed[symbol]


@pytest.mark.parametrize("column", ["symbol", "delistedDate"])
def test_missing_raw_column_fails_closed(column):
    master = _master([{"symbol": "AAA", "listed": "2020-01-01", "active": False}])
    info = _info([{"symbol": "AAA", "delisted": "2020-06-15"}]).drop(columns=[column])
    with pytest.raises(Exception, match="缺字段"):
        merge_orphan_delisted_dates(master, info, _changes(), _volume({"AAA": [("2020-06-15", 1.0)]}))
