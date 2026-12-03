"""cn_eq_stock_l2_minute_flow 加工核心: NAS al2_store 成交配对 + 撤单对 → 股票 × 分钟的主动成交 / 新增委托 / 撤单。

一行 = 股票 × 分钟 k (与米筐 1m 同网格: k = 0…239, bar 末锚定; 9:25 开盘集合竞价成交并入 k = 0, 15:00 收盘集合竞价并入 k = 239;
9:30 前的下单 / 撤单记 k = −1, 成交不进 −1)。列按买 b / 卖 s 两侧展开:
    taker_{b,s}_vol / _amt / _n   主动成交 (吃单): 连续竞价内成交; 一侧委托缺失 (沪市即时成交单不进委托流) → 缺失侧为主动;
                                  两侧都在 → 委托号较大 (后到) 的一侧为主动
    auction_vol / _amt            集合竞价成交 (无主动方)
    new_{b,s}_vol / _amt / _n     新增委托, 按下单时刻归分钟。委托集合 = 有成交的委托 (取其第一笔成交那一行) ∪ 从未成交就整笔撤掉的委托
                                  (撤单量 ≥ 委托量); 挂到收盘既未成交也未撤的委托两表都没有 (覆盖率约 94%, 对照 order_stat)
                                  占位价委托 (深市市价 / 本方最优) 的金额用其首笔成交价
    cxl_{b,s}_vol / _amt / _n     撤单, 按撤单时刻归分钟; 金额 = 委托价 × 撤单量 (委托价 ≤ 0 的占位价委托金额记 0)
    cxlfast_{b,s}_vol             其中存活 (撤单 − 下单) < 10 秒的股数
类型: 量 BIGINT / 笔数 INTEGER / 金额 FLOAT; 无事件记 0。

存放 (用户 2026-11-20 裁定): **只存 NAS** (`/volume2/market/derived/<数据集>/`); 本机加工时先写本地
`.data/raw/derived/<数据集>/`, 推到 NAS 并逐文件核对后由 `prune` 删除本地副本; 本地要用时 `pull` 按日期下载。
上游只读: 原样 ssh cat 整个文件 (实测 43-96 MB/s, 受 Wi-Fi 限制), 本地 DuckDB 按列读。
来源: 研究项目 factor/panyue/xy_hf10_anomaly_dispersion (SPEC §10.1) 的第一层分钟流量表, 2026-11-20 迁入本管线, 逻辑不变。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

import duckdb
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DATASET = "cn_eq_stock_l2_minute_flow"
LOCAL_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / DATASET
STREAM_ROOT = PROJECT_ROOT / ".data" / "tmp" / f"{DATASET}_stream"      # 上游整文件的临时落脚处, 用完即删
NAS_VOLUME = "/volume2/market"
NAS_AL2 = f"{NAS_VOLUME}/al2_store/derived"                              # AlchemistLevel2 产出, 只读
NAS_DIR = f"{NAS_VOLUME}/derived/{DATASET}"
NAS_POOL_REL = f"derived/{DATASET}"                                       # rsync daemon 模块内相对路径
FIRST_DAY = "20210723"                                                    # 上交所逐笔委托首日
SSH_CIPHER = "aes128-gcm@openssh.com"
MEMORY = "3GB"            # 单进程 DuckDB 上限; 两个分片合计 6 GB, 远小于整机 24 GB
MIN_MEM_LEVEL = 25        # kern.memorystatus_level 低于此值时先等待
MIN_FREE_GB = 60          # 本地剩余空间低于此值停

AM0, AM1, PM0, PM1, CLOSE = 34_200_000, 41_400_000, 46_800_000, 54_000_000, 53_820_000
VOL_COLS = ["taker_b_vol", "taker_s_vol", "auction_vol", "new_b_vol", "new_s_vol", "cxl_b_vol", "cxl_s_vol",
            "cxlfast_b_vol", "cxlfast_s_vol"]
N_COLS = ["taker_b_n", "taker_s_n", "new_b_n", "new_s_n", "cxl_b_n", "cxl_s_n"]
AMT_COLS = ["taker_b_amt", "taker_s_amt", "auction_amt", "new_b_amt", "new_s_amt", "cxl_b_amt", "cxl_s_amt"]


def _nas_target() -> str:
    cfg_path = PROJECT_ROOT / "config" / "settings.yaml"
    u = (yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}).get("data_sources", {}).get("ugreen", {})
    return f"{u.get('username', 'panyue10')}@{u.get('host', '192.168.31.127')}"


def ssh(cmd: str, timeout: int = 300, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "-c", SSH_CIPHER, _nas_target(), cmd],
                          timeout=timeout, **kw)


def minute(col: str) -> str:
    """自午夜毫秒 → 分钟格 k (bar 末锚定, 与米筐 1m 同网格)。9:30 前 = −1; 午休归 119; 15:00 及以后 = 239。"""
    return (f"CASE WHEN {col} < {AM0} THEN -1 WHEN {col} < {AM1} THEN ({col} - {AM0}) // 60000 "
            f"WHEN {col} < {PM0} THEN 119 WHEN {col} < {PM1} THEN 120 + ({col} - {PM0}) // 60000 ELSE 239 END")


def cont(col: str) -> str:
    return f"(({col} >= {AM0} AND {col} < {AM1}) OR ({col} >= {PM0} AND {col} < {CLOSE}))"


# ───────────────────────────── NAS 列表 / 传输 ─────────────────────────────

def al2_days(first: str = FIRST_DAY, last: str = "99991231") -> list[str]:
    """al2_store 成交配对与撤单对都有的交易日。"""
    r = ssh(f"ls {NAS_AL2}/trade_pair {NAS_AL2}/cancel_pair", capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"NAS 列目录失败: {r.stderr[-200:]}")
    tp = {x[len("trade_pair_"):-8] for x in r.stdout.split() if x.startswith("trade_pair_") and x.endswith(".parquet")}
    cp = {x[len("cancel_pair_"):-8] for x in r.stdout.split() if x.startswith("cancel_pair_") and x.endswith(".parquet")}
    return sorted(d for d in tp & cp if first <= d <= last)


def nas_files() -> dict[str, int]:
    """NAS 上本数据集的文件 → 字节数 (目录不存在时为空)。"""
    r = ssh(f"[ -d {NAS_DIR} ] && cd {NAS_DIR} && stat -c '%n %s' * || true", capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"NAS 列目录失败: {r.stderr[-200:]}")
    out = {}
    for line in r.stdout.splitlines():
        name, _, size = line.rpartition(" ")
        if name and size.isdigit():
            out[name] = int(size)
    return out


def local_days() -> list[str]:
    return sorted(p.stem for p in LOCAL_DIR.glob("*.parquet"))


def md5_local(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_nas(names: list[str]) -> dict[str, str]:
    if not names:
        return {}
    r = ssh(f"cd {NAS_DIR} && md5sum " + " ".join(names), capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        raise RuntimeError(f"NAS md5 失败: {r.stderr[-200:]}")
    return {ln.split()[1]: ln.split()[0] for ln in r.stdout.splitlines() if len(ln.split()) == 2}


def pull_file(name: str) -> Path:
    """从 NAS 下载单个文件到本地数据集目录 (原子写)。"""
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    dst = LOCAL_DIR / name
    tmp = dst.with_name(dst.name + ".tmp")
    with open(tmp, "wb") as fh:
        r = ssh(f"cat {NAS_DIR}/{name}", stdout=fh, stderr=subprocess.PIPE, timeout=3600)
    if r.returncode != 0 or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"NAS 下载失败 {name}: {r.stderr.decode()[-300:]}")
    tmp.replace(dst)
    return dst


# ───────────────────────────── 单日加工 ─────────────────────────────

def fetch(table: str, date: str, stream: Path) -> tuple[Path, float, float]:
    stream.mkdir(parents=True, exist_ok=True)
    dst = stream / f"{table}_{date}.parquet"
    t0 = time.time()
    if not dst.exists():
        tmp = dst.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            r = ssh(f"cat {NAS_AL2}/{table}/{table}_{date}.parquet", stdout=fh, stderr=subprocess.PIPE, timeout=3600)
        if r.returncode != 0 or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"NAS 读取失败 {table} {date}: {r.stderr.decode()[-300:]}")
        tmp.replace(dst)
    return dst, time.time() - t0, dst.stat().st_size / 1e6


def qc_of(out: Path, date: str) -> dict:
    """质检: 分市场 行数 / 标的数 / 主动 + 集合竞价成交额 / 新增委托与撤单笔数 / 有主动成交的分钟格数。"""
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT right(thscode, 2) AS mkt, count(*) AS n_rows, count(DISTINCT thscode) AS n_symbols,
               sum(taker_b_amt + taker_s_amt + auction_amt) AS trade_amt, sum(new_b_n + new_s_n) AS new_n,
               sum(cxl_b_n + cxl_s_n) AS cxl_n,
               count(DISTINCT CASE WHEN k >= 0 AND taker_b_n + taker_s_n > 0 THEN k END) AS minutes_with_taker
        FROM '{out}' GROUP BY 1 ORDER BY 1""").fetchall()
    con.close()
    cols = ["n_rows", "n_symbols", "trade_amt", "new_n", "cxl_n", "minutes_with_taker"]
    by_mkt = {m: dict(zip(cols, [int(v) if c != "trade_amt" else float(v) for c, v in zip(cols, r)])) for m, *r in rows}
    return {"date": date, "dataset": DATASET, "markets": by_mkt,
            "n_rows": sum(v["n_rows"] for v in by_mkt.values()), "n_symbols": sum(v["n_symbols"] for v in by_mkt.values())}


def build_day(date: str, stream: Path, keep_stream: bool = False) -> dict:
    """加工一个交易日 → LOCAL_DIR/<date>.parquet + <date>.qc.json (都原子写)。返回运行统计。"""
    stat: dict = {"date": date}
    out = LOCAL_DIR / f"{date}.parquet"
    f_tp, s1, m1 = fetch("trade_pair", date, stream)
    f_cp, s2, m2 = fetch("cancel_pair", date, stream)
    stat.update(read_sec=round(s1 + s2, 1), read_mb=round(m1 + m2))
    t0 = time.time()
    spill = stream / "_spill"
    spill.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads=4; SET memory_limit='{MEMORY}'; SET temp_directory='{spill}'; SET preserve_insertion_order=false")
    agg = (f"CASE WHEN NOT {cont('trade_time_ms')} THEN 0 "
           "WHEN buy_order_missing AND NOT sell_order_missing THEN 1 WHEN sell_order_missing AND NOT buy_order_missing THEN -1 "
           "WHEN buy_order_id > sell_order_id THEN 1 WHEN sell_order_id > buy_order_id THEN -1 ELSE 0 END")
    con.execute(f"""
        CREATE TEMP TABLE p_taker AS
        SELECT thscode, greatest({minute('trade_time_ms')}, 0) AS k,
               sum(CASE WHEN g=1 THEN trade_quantity END) AS taker_b_vol, sum(CASE WHEN g=1 THEN a END) AS taker_b_amt, count(CASE WHEN g=1 THEN 1 END) AS taker_b_n,
               sum(CASE WHEN g=-1 THEN trade_quantity END) AS taker_s_vol, sum(CASE WHEN g=-1 THEN a END) AS taker_s_amt, count(CASE WHEN g=-1 THEN 1 END) AS taker_s_n,
               sum(CASE WHEN g=0 THEN trade_quantity END) AS auction_vol, sum(CASE WHEN g=0 THEN a END) AS auction_amt
        FROM (SELECT thscode, trade_time_ms, trade_quantity, trade_price * trade_quantity AS a, {agg} AS g FROM '{f_tp}')
        GROUP BY ALL""")
    # 委托集合: 有成交的委托取第一笔成交那一行 (不需要对全部成交去重); 从未成交的委托取整笔撤单
    con.execute(f"""
        CREATE TEMP TABLE od AS
        SELECT thscode, 1 AS side, buy_order_time_ms AS ot, buy_order_quantity AS oq,
               buy_order_quantity * CASE WHEN buy_placeholder THEN trade_price ELSE buy_order_price END AS oa
          FROM '{f_tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing AND buy_order_id IS NOT NULL
        UNION ALL
        SELECT thscode, -1, sell_order_time_ms, sell_order_quantity,
               sell_order_quantity * CASE WHEN sell_placeholder THEN trade_price ELSE sell_order_price END
          FROM '{f_tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing AND sell_order_id IS NOT NULL
        UNION ALL
        SELECT thscode, direction, order_time_ms, order_quantity, CASE WHEN order_price > 0 THEN order_price * order_quantity ELSE 0 END
          FROM '{f_cp}' WHERE cancel_quantity >= order_quantity""")
    stat["orders_reconstructed"] = con.execute("SELECT count(*) FROM od").fetchone()[0]
    con.execute(f"""
        CREATE TEMP TABLE p_new AS
        SELECT thscode, {minute('ot')} AS k,
               sum(CASE WHEN side=1 THEN oq END) AS new_b_vol, sum(CASE WHEN side=1 THEN oa END) AS new_b_amt, count(CASE WHEN side=1 THEN 1 END) AS new_b_n,
               sum(CASE WHEN side=-1 THEN oq END) AS new_s_vol, sum(CASE WHEN side=-1 THEN oa END) AS new_s_amt, count(CASE WHEN side=-1 THEN 1 END) AS new_s_n
        FROM od GROUP BY ALL""")
    con.execute(f"""
        CREATE TEMP TABLE p_cxl AS
        SELECT thscode, {minute('cancel_time_ms')} AS k,
               sum(CASE WHEN direction=1 THEN cancel_quantity END) AS cxl_b_vol,
               sum(CASE WHEN direction=1 AND order_price > 0 THEN order_price * cancel_quantity END) AS cxl_b_amt,
               count(CASE WHEN direction=1 THEN 1 END) AS cxl_b_n,
               sum(CASE WHEN direction=-1 THEN cancel_quantity END) AS cxl_s_vol,
               sum(CASE WHEN direction=-1 AND order_price > 0 THEN order_price * cancel_quantity END) AS cxl_s_amt,
               count(CASE WHEN direction=-1 THEN 1 END) AS cxl_s_n,
               sum(CASE WHEN direction=1 AND cancel_time_ms - order_time_ms < 10000 THEN cancel_quantity END) AS cxlfast_b_vol,
               sum(CASE WHEN direction=-1 AND cancel_time_ms - order_time_ms < 10000 THEN cancel_quantity END) AS cxlfast_s_vol
        FROM '{f_cp}' WHERE cancel_time_ms >= order_time_ms GROUP BY ALL""")
    sel = ", ".join([f"coalesce({c}, 0)::BIGINT AS {c}" for c in VOL_COLS] + [f"coalesce({c}, 0)::INTEGER AS {c}" for c in N_COLS]
                    + [f"coalesce({c}, 0)::FLOAT AS {c}" for c in AMT_COLS])
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    con.execute(f"""
        COPY (SELECT thscode, k::SMALLINT AS k, {sel}
              FROM p_taker FULL OUTER JOIN p_new USING (thscode, k) FULL OUTER JOIN p_cxl USING (thscode, k)
              ORDER BY thscode, k) TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD)""")
    con.close()
    tmp.replace(out)
    stat["agg_sec"] = round(time.time() - t0, 1)
    stat["out_mb"] = round(out.stat().st_size / 1e6, 1)
    write_qc(out, date, run=stat)
    if not keep_stream:
        f_tp.unlink(missing_ok=True)
        f_cp.unlink(missing_ok=True)
    shutil.rmtree(spill, ignore_errors=True)
    return stat


def write_qc(out: Path, date: str, run: dict | None = None) -> Path:
    qc = qc_of(out, date)
    if run:
        qc["run"] = run
    qc["upstream"] = {"trade_pair": f"{NAS_AL2}/trade_pair/trade_pair_{date}.parquet",
                      "cancel_pair": f"{NAS_AL2}/cancel_pair/cancel_pair_{date}.parquet"}
    p = out.with_suffix(".qc.json")
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return p
