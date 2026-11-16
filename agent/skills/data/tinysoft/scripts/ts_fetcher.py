#!/usr/bin/env python3
"""天软 Level-1 取数核心 — 连接池 + 快照/日线落 parquet。

架构 (参考 ricequant 的 NAS 托管):
  NAS 定时跑 update_all.py → /volume2/market/tinysoft/<dataset>/... → 本机 symlink 读

落地布局:
  <dataset>/<YYYY>/<YYYYMMDD>.parquet   3 秒快照 (按日分文件, 单日 A股约 1.4 GB)
  <dataset>/<YYYY>.parquet              日线 (按年分文件)

★ 三条硬约束 (实测得出, 别绕):
  1. 服务器地址必须带 .cn — 写成 tsl.tinysoft.com 登录失败且 last_error 返回 [0, '']
  2. login() 成功返回 1 (不是 0=成功的 C 约定)
  3. 并发上限 4 个连接, 第 5 个报 [2, 'Relogin refused!']
"""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Iterable, Iterator, Sequence

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]

SERVER = "tsl.tinysoft.com.cn"
PORT = 443
MAX_CONNECTIONS = 4          # 实测硬上限, 第 5 个连接被服务端拒绝 ([2, 'Relogin refused!'])
# 编排层自己要占 1 条连接 (取板块成分/交易日历), 所以并发 worker 只能开 3 条。
# 加满 4 条 worker = 总共 5 条 → 整个数据集直接失败, 不是降速而是报错。
WORKER_LIMIT = MAX_CONNECTIONS - 1

# 快照表里 7 个 sectional_* 列经实测是对应明细列的 cumsum (逐点偏差为 0), 纯派生故不落盘;
# 其余 sectional_* (open/high/low/close/yclose/w_buy/w_sale/wb) 是「当日 OHLC 快照」不是累计, 必须保留。
DERIVED_COLS = [
    "sectional_vol", "sectional_amount", "sectional_cjbs",
    "sectional_buy_vol", "sectional_buy_amount",
    "sectional_sale_vol", "sectional_sale_amount",
]
# StockName 每行重复且可由证券主表反查, 不落盘 (省空间, 也避免改名造成的历史不一致)
DROP_COLS = DERIVED_COLS + ["StockName"]


# ───────────────────────────────────────────────────── 数据集注册

# ★ 采集口径 (用户 2026-09-18 裁定):
#   · 只采 **3 秒快照** —— 日线已有米筐等多个源覆盖, 天软日线不再更新 (已落地的保留不删)
#   · **期权全部不采** —— 历史与每日增量都不要 (2.6 万合约, 占总量 2/3)
#   · **历史回填一律暂停** —— 以后按研究需要单独启动, 不做全量铺底
#   enabled=False 的数据集不进每日增量, 但定义保留, 将来要用时改回来即可。
#
# board: 天软板块名 (getbk 取成分, 可给列表取并集); codes: 显式代码 (板块取不到的宽基指数)
# kind : snapshot(3秒快照) / daily(日线)
# ★ 坑: getbk('沪深300指数') 返回的是**股指期货合约** (IF2609...) 不是指数本身 ——
#   宽基指数没有对应板块, 只能显式列代码。板块名带"指数"二字不代表内容是指数。

# A 股主要宽基指数 (均实测有 3 秒快照, 单日约 4,746 行)
BROAD_INDEX_CODES = [
    "SH000001",  # 上证指数
    "SH000300",  # 沪深300
    "SH000905",  # 中证500
    "SH000852",  # 中证1000
    "SH000016",  # 上证50
    "SH000688",  # 科创50
    "SH000906",  # 中证800
    "SH000010",  # 上证180
    "SZ399001",  # 深证成指
    "SZ399006",  # 创业板指
    "SZ399005",  # 中小板指
    "SZ399905",  # 中证500 (深)
    "SZ399852",  # 中证1000 (深)
]

DATASETS: dict[str, dict[str, Any]] = {
    # ── A 股 (含北交所) ──
    "cn_eq_stock_snap_3s":   {"board": "A股",      "kind": "snapshot", "priority": 1},
    "cn_eq_stock_quote_1d":  {"board": "A股",      "kind": "daily",    "priority": 1},
    # ── 可转债 ──
    "cn_cb_snap_3s":         {"board": "可转债",    "kind": "snapshot", "priority": 2},
    "cn_cb_quote_1d":        {"board": "可转债",    "kind": "daily",    "priority": 2},
    # ── 场内基金 (ETF / LOF, 沪深两市分别取再合并) ──
    "cn_fund_etf_snap_3s":   {"board": ["上证ETF", "深证ETF"], "kind": "snapshot", "priority": 2},
    "cn_fund_etf_quote_1d":  {"board": ["上证ETF", "深证ETF"], "kind": "daily",    "priority": 2},
    "cn_fund_lof_snap_3s":   {"board": ["上证LOF", "深证LOF"], "kind": "snapshot", "priority": 3},
    "cn_fund_lof_quote_1d":  {"board": ["上证LOF", "深证LOF"], "kind": "daily",    "priority": 3},
    # ── 指数 (申万行业 + 宽基) ──
    "cn_idx_snap_3s":        {"board": "申万指数", "codes": BROAD_INDEX_CODES, "kind": "snapshot", "priority": 2},
    "cn_idx_quote_1d":       {"board": "申万指数", "codes": BROAD_INDEX_CODES, "kind": "daily",    "priority": 2},
    # ── 期货 ──
    "cn_fut_snap_3s":        {"board": "上市期货",  "kind": "snapshot", "priority": 3},
    "cn_fut_quote_1d":       {"board": "上市期货",  "kind": "daily",    "priority": 3},
    # ── 港股 ──
    "hk_eq_stock_snap_3s":   {"board": "港股",      "kind": "snapshot", "priority": 3},
    "hk_eq_stock_quote_1d":  {"board": "港股",      "kind": "daily",    "priority": 3},
    # ── B 股 / 回购 / 新三板 (量小, 顺带) ──
    "cn_eq_bshare_snap_3s":  {"board": "B股",       "kind": "snapshot", "priority": 4},
    "cn_eq_bshare_quote_1d": {"board": "B股",       "kind": "daily",    "priority": 4},
    "cn_repo_snap_3s":       {"board": "质押式回购", "kind": "snapshot", "priority": 4},
    "cn_repo_quote_1d":      {"board": "质押式回购", "kind": "daily",    "priority": 4},
    # ── 期权: 用户 2026-09-18 裁定不需要 (历史与每日增量都不要), 保留定义仅备将来 ──
    "cn_opt_snap_3s":        {"board": "上市期权",  "kind": "snapshot", "priority": 9, "enabled": False},
    "cn_opt_quote_1d":       {"board": "上市期权",  "kind": "daily",    "priority": 9, "enabled": False},
}


def data_root() -> Path:
    """raw 落点。NAS worker 上 .data/raw/tinysoft 是指向 /volume2/market/tinysoft 的 symlink。"""
    return Path(os.environ.get("AQH_TINYSOFT_ROOT") or (PROJECT_ROOT / ".data" / "raw" / "tinysoft"))


# ───────────────────────────────────────────────────── 连接

_cfg_cache: dict[str, Any] | None = None


def _history_cfg() -> dict[str, Any]:
    global _cfg_cache
    if _cfg_cache is not None:
        return _cfg_cache
    import yaml
    cfg: dict[str, Any] = {}
    for name in ("settings.example.yaml", "settings.yaml"):
        p = PROJECT_ROOT / "config" / name
        if not p.exists():
            continue
        loaded = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        sec = ((loaded.get("data_sources") or {}).get("tinysoft") or {}).get("history")
        if isinstance(sec, dict):
            cfg.update(sec)
    for k, env in (("username", "AQH__DATA_SOURCES__TINYSOFT__HISTORY__USERNAME"),
                   ("password", "AQH__DATA_SOURCES__TINYSOFT__HISTORY__PASSWORD")):
        if os.environ.get(env):
            cfg[k] = os.environ[env]
    if not cfg.get("username"):
        raise RuntimeError("天软凭据缺失 — 填 config/settings.yaml 的 data_sources.tinysoft.history")
    _cfg_cache = cfg
    return cfg


def connect():
    """建一条天软连接并登录。调用方负责 logout。"""
    import pyTSL
    cfg = _history_cfg()
    cli = pyTSL.Client(cfg["username"], cfg["password"],
                       str(cfg.get("server") or SERVER), int(cfg.get("port") or PORT))
    if not cli.login():          # 成功返回 1, 失败返回 0
        raise RuntimeError(f"天软登录失败: {cli.last_error()} "
                           f"(err=[0,''] 多半是服务器地址没带 .cn)")
    return cli


@contextmanager
def session() -> Iterator[Any]:
    cli = connect()
    try:
        yield cli
    finally:
        try:
            cli.logout()
        except Exception:
            pass


# ───────────────────────────────────────────────────── 取数原语

def tsl_value(cli, tsl: str, timeout: int = 600_000) -> Any:
    r = cli.exec(tsl, timeout=timeout)
    if r.error():
        raise RuntimeError(f"TSL 失败: {r.message()[:200]}\n--- {tsl[:200]}")
    return r.value()


def board_members(cli, board: str | Sequence[str] | None,
                  extra_codes: Sequence[str] | None = None) -> list[str]:
    """取板块成分 + 显式代码, 去重后返回。

    多个板块名时取并集 (如沪深两市 ETF 分列两个板块)。
    extra_codes 用于板块取不到的标的 (宽基指数)。
    """
    out: list[str] = []
    seen: set[str] = set()
    names = [] if board is None else ([board] if isinstance(board, str) else list(board))
    for nm in names:
        for code in tsl_value(cli, f"return getbk('{nm}');") or []:
            if isinstance(code, str) and code not in seen:
                seen.add(code)
                out.append(code)
    for code in extra_codes or []:
        if code not in seen:
            seen.add(code)
            out.append(code)
    return out


def members_asof(cli, board: str, day: str) -> list[str]:
    """★ 取 day 当日在市的成分 — 防幸存者偏差。

    getbk() 只给当前在市的标的, 2020 年以来退市的 220 只 A 股会整体缺失。
    GetAbkbyDate 给的是时点成分, 逐日取数必须用它。
    """
    y, m, d = day[:4], day[4:6], day[6:8]
    v = tsl_value(cli, f"return GetAbkbyDate('{board}', {y}{m}{d}T);")
    codes: list[str] = []
    for row in v or []:
        if isinstance(row, str):
            codes.append(row)
        elif isinstance(row, dict) and row:
            first = next(iter(row.values()))
            if isinstance(first, str):
                codes.append(first)
    return codes


def fetch_snapshot(cli, code: str, day: str) -> pd.DataFrame:
    """单票单日五档快照 (3 秒原生)。

    ★ 只 select 需要的列 —— `select *` 实测慢 3 倍 (2.6s vs 0.8s)。
    时间上界必须带 +18/24, 否则只到当日 00:00 取空。
    """
    cols = ("['date'],['price'],['open'],['close'],['high'],['low'],['vol'],['amount'],['cjbs'],"
            "['yclose'],['syl1'],['syl2'],"
            "['buy1'],['buy2'],['buy3'],['buy4'],['buy5'],"
            "['sale1'],['sale2'],['sale3'],['sale4'],['sale5'],"
            "['bc1'],['bc2'],['bc3'],['bc4'],['bc5'],"
            "['sc1'],['sc2'],['sc3'],['sc4'],['sc5'],"
            "['wb'],['lb'],['zmm'],"
            "['buy_vol'],['buy_amount'],['sale_vol'],['sale_amount'],['w_buy'],['w_sale'],"
            "['sectional_w_buy'],['sectional_w_sale'],['sectional_yclose'],['sectional_open'],"
            "['sectional_close'],['sectional_high'],['sectional_low'],['sectional_wb']")
    tsl = (f"return select {cols} from tradetable "
           f"datekey {day}T to {day}T+18/24 of '{code}' end;")
    rows = tsl_value(cli, tsl)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df.insert(0, "secu_code", code)
    return df


def fetch_daily(cli, codes: Sequence[str], beg: str, end: str) -> pd.DataFrame:
    """批量日线。query 支持多票, 全市场单日实测 1.1 秒。"""
    r = cli.query(stock=list(codes), cycle="日线", begin_time=int(beg), end_time=int(end),
                  fields="StockID,date,open,high,low,close,price,vol,amount,cjbs,yclose",
                  timeout=600_000)
    if r.error():
        raise RuntimeError(f"日线 query 失败: {r.message()[:200]}")
    rows = r.value()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).rename(columns={"StockID": "secu_code"})
    return df


# ───────────────────────────────────────────────────── 落盘

_write_lock = Lock()


def _tsdate_to_ts(col: pd.Series) -> pd.Series:
    """天软日期是 Excel 序列号浮点 (1899-12-30 起算)。

    ★ 必须 round 到秒: 浮点天数换算有精度损失, 原始 08:43:00 会变成
      08:42:59.999999814, 直接落盘会让下游的时点对齐与 groupby 全部错位。
      快照原生就是整秒 (3 秒一笔), round 不丢信息; 若将来接 L2 毫秒级逐笔, 这里要改成 '1ms'。
    """
    if col.dtype.kind in "iuf":
        return pd.to_datetime(col, unit="D", origin="1899-12-30").dt.round("1s")
    return pd.to_datetime(col)


def write_parquet(df: pd.DataFrame, path: Path, dedup_keys: Sequence[str],
                  mode: str = "merge") -> int:
    """落 parquet。

    mode="merge"     已存在则合并 + 按 dedup_keys 去重后重写 (日线按年追加用)。
    mode="overwrite" 直接整体覆盖, 不读旧文件不去重 (快照按日写用)。

    ★ 快照必须用 overwrite, 不能按 (secu_code, date) 去重 ——
      **上交所同一秒内会推多笔快照** (不同成交价), 深交所每秒唯一。
      用 (代码,时间) 当去重键会把沪市的真实成交删掉: 实测 SH600000 单日 4,905 行
      被删成 4,803 行, 快照成交量加总比日线少 7–9%; 深市则分毫不差, 所以只测深市发现不了。
      快照按日存, 一个文件就是一天的完整切片, 重跑整体替换即可, 本来也不需要合并。
    """
    if df.empty:
        return 0
    df = df.drop(columns=[c for c in DROP_COLS if c in df.columns], errors="ignore")
    if "date" in df.columns:
        df["date"] = _tsdate_to_ts(df["date"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        if mode == "merge" and path.exists():
            try:
                old = pd.read_parquet(path)
                df = pd.concat([old, df], ignore_index=True)
            except Exception as exc:          # 坏文件不吞: 重写前先备份, 免得静默丢历史
                bak = path.with_suffix(".parquet.corrupt")
                path.rename(bak)
                print(f"    ⚠ 旧文件损坏已改名 {bak.name}: {exc}", file=sys.stderr)
        if mode == "merge":
            keys = [k for k in dedup_keys if k in df.columns]
            if keys:
                df = df.drop_duplicates(subset=keys, keep="last")
        if "date" in df.columns:
            # kind="stable": 沪市同一秒的多笔快照要保持交易所推送的原始先后
            df = df.sort_values([c for c in ("secu_code", "date") if c in df.columns],
                                kind="stable")
        tmp = path.with_suffix(".parquet.tmp")
        df.to_parquet(tmp, compression="zstd", compression_level=9, index=False)
        os.replace(tmp, path)                 # 原子替换, 中断不留半截文件
    return len(df)


def snapshot_path(dataset: str, day: str) -> Path:
    return data_root() / dataset / day[:4] / f"{day}.parquet"


def daily_path(dataset: str, year: str) -> Path:
    return data_root() / dataset / f"{year}.parquet"


# ───────────────────────────────────────────────────── 并发抓取

def fetch_snapshot_day(dataset: str, day: str, codes: Sequence[str],
                       workers: int = WORKER_LIMIT, quiet: bool = False) -> tuple[int, int]:
    """一个交易日的全部标的快照 → 单个 parquet。返回 (行数, 失败标的数)。

    每个 worker 独占一条天软连接 (上限 4)。
    """
    workers = max(1, min(workers, WORKER_LIMIT))
    chunks: list[list[str]] = [list(codes[i::workers]) for i in range(workers)]
    frames: list[pd.DataFrame] = []
    failed = 0
    t0 = time.time()

    def run(chunk: list[str]) -> tuple[list[pd.DataFrame], int]:
        got: list[pd.DataFrame] = []
        bad = 0
        with session() as cli:
            for code in chunk:
                try:
                    d = fetch_snapshot(cli, code, day)
                    if not d.empty:
                        got.append(d)
                except Exception:
                    bad += 1
        return got, bad

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run, ch) for ch in chunks if ch]
        for f in as_completed(futs):
            got, bad = f.result()
            frames.extend(got)
            failed += bad

    if not frames:
        return 0, failed
    df = pd.concat(frames, ignore_index=True)
    n = write_parquet(df, snapshot_path(dataset, day), dedup_keys=[], mode="overwrite")
    if not quiet:
        print(f"    {dataset} {day}: {n:,} 行 / {len(frames)} 标的 / 失败 {failed} / "
              f"{time.time()-t0:.0f}s")
    return n, failed
