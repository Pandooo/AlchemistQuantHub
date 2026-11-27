"""第一层 (c 聚合) · 逐笔类: 7z 归档里的 逐笔委托.csv + 逐笔成交.csv → 分钟流量 / 委托金额分档 / 成交双方分档 / 日级统计。

只读 7z (不依赖 al2 成交配对), 因为通联委托类因子必须用**全量委托** (含收盘仍挂着、既未成交也未撤的单; 配对表看不到, 约占笔数 6~8%)。
步骤: 7zz -so 解出一类文件 → grep A 股数据行 → pyarrow 分批写本地临时 parquet → DuckDB 聚合 → 删临时文件。

口径 (对通联真值反推, SPEC §13.9):
- 委托: 深市 委托类型 0 限价 / 1 市价 / U 本方最优; 沪市 A 新增 / D 撤单 (沪市撤单在委托流里)。「新增委托」= 非 D 行。
- 成交: 深市 成交代码 0 成交 / C 撤单 (撤单在成交流里, 委托号取非零的一侧); 沪市全部是成交 (代码字段为空字节)。
- 主动方 = 买卖委托号较大 (后到) 的一侧 (与 al2 成交配对同规则); 集合竞价成交也按此规则标注, 用时按时段区分。
- 分钟号 (事件类, 左闭右开): [09:30, 09:31) → 0 … [11:29, 11:30) → 119 (11:30 至 13:00 之间的零星事件并入 119);
  [13:00, 13:01) → 120 … [14:56, 14:57) → 236, 14:57 / 14:58 / 14:59 → 237 / 238 / 239, ≥ 15:00 → 240; 09:15 ~ 09:29 → −15 ~ −1, 更早 → −16。
- 委托金额档 b (元): 边界 1万 2万 4万 5万 10万 20万 30万 50万 100万 200万 500万 → 0..11; 市价委托 (无价格) 记 −1。
- 大单 (第 3 版起): 该委托全天累计成交额 ≥ 同方向 (买单 / 卖单分开) 全部有成交委托成交额的 均值 + 1 倍样本标准差 (通联「1P0」口径, SPEC §13.10)。
  产出: 大单分档表 trd_big (股票 × 粗时段 × 主动方 × 买方是否大单 × 卖方是否大单); 分钟流量表加 a_tk_bb / a_tk_sb
  (该分钟、该主动方的成交中 买方是大单 / 卖方是大单 的成交额)。
- 日表第 3 版加列: 前 1000 大委托成交额 top1000_B/S; 新增委托方向序列 (按 时刻, 委托号 排序, 买 +1 卖 −1) 的 1~10 阶滞后积和
  osgn_p1..p10 与有效对数 osgn_c1..c10、笔数 osgn_n、方向和 osgn_ss; 主动委托序列 (连续竞价, 同一主动委托的成交合并、时刻取首笔)
  的 孤立 (与前后相邻主动委托都不在同一毫秒) / 跟随 (与前或后一个主动委托同一秒) 买卖数 aggr_iso_B/S, aggr_fol_B/S 与总数 aggr_n。
- 第 4 版 (2026-11-23, 通联 B 组第二轮): 大单分档表再加 买方长 bl / 卖方长 sl 两个分组键 —— 长 = 委托成交跨度 (末笔 − 首笔成交毫秒, 全天含竞价)
  ≥ 同方向全部有成交委托跨度的 均值 + 1 倍样本标准差 (通联名字里的 S / L 短长位); 日表加 连续竞价每秒平均单笔成交额 (额 ÷ 笔) 的对数 1~4 阶和
  sec_av_l1..l4 与有成交秒数 sec_av_n (通联 SECTVAL_*)。
- 第 5 版 (同日): 日表加 孤立且该主动委托只成交 1 笔 的主动买 / 卖委托数 aggr_iso1_B/S (通联 TRADE_IMB_ISOLATE 0.946 → 0.979)。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pcsv
import pyarrow.parquet as pq

SEVENZ = "/opt/homebrew/bin/7zz"
NCH = 4                                    # 成交双方分档按股票哈希分块数
BIG_DAY = 180_000_000                      # 单日委托笔数超过此值, 分块数加倍
EDGES = [1e4, 2e4, 4e4, 5e4, 1e5, 2e5, 3e5, 5e5, 1e6, 2e6, 5e6]
# 粗时段 (委托金额分档 / 成交双方分档用): 名称 → [起, 止) 毫秒
SEGS = {"OP1": (33300000, 33600000), "OP2": (33600000, 33900000), "OP3": (33900000, 34200000), "AM1": (34200000, 36000000),
        "AM2": (36000000, 37800000), "AM3": (37800000, 46800000), "PM1": (46800000, 50400000), "PM2": (50400000, 52200000),
        "PM3": (52200000, 53820000), "CP": (53820000, 54000000), "AFT": (54000000, 86400000)}
ORD_NAMES = ["wind", "code", "date", "time", "no", "oid", "ty", "side", "price", "qty", "_end"]
TRD_NAMES = ["wind", "code", "date", "time", "tid", "tcode", "ocode", "bs", "price", "qty", "soid", "boid", "_end"]
MS = "((time // 10000000) * 3600000 + ((time // 100000) % 100) * 60000 + ((time // 1000) % 100) * 1000 + time % 1000)"
# 注意: DuckDB 整数 // 对负数向零截断, 竞价段必须先平移成正数再除 (2026-11-22 曾因此整体错位一分钟)
KMIN = ("CASE WHEN ms < 33300000 THEN -16 WHEN ms < 34200000 THEN -15 + (ms - 33300000) // 60000 "
        "WHEN ms < 41400000 THEN (ms - 34200000) // 60000 WHEN ms < 46800000 THEN 119 "
        "WHEN ms < 53820000 THEN 120 + (ms - 46800000) // 60000 WHEN ms < 54000000 THEN 237 + (ms - 53820000) // 60000 ELSE 240 END")


def _k2seg(k: pd.Series) -> pd.Series:
    """分钟号 → 粗时段名 (SEGS 的边界都落在整分钟上, 与 _seg 逐值一致)。"""
    bins = [-17, -16, -11, -6, -1, 29, 59, 119, 179, 209, 236, 239, 240]
    names = ["PRE", "OP1", "OP2", "OP3", "AM1", "AM2", "AM3", "PM1", "PM2", "PM3", "CP", "AFT"]
    return pd.cut(k, bins=bins, labels=names).astype(str)


def _bucket(col: str) -> str:
    return "CASE WHEN " + col + " IS NULL OR " + col + " <= 0 THEN -1 ELSE " + " + ".join(f"({col} >= {e:.0f})::INT" for e in EDGES) + " END"


def _seg(col: str) -> str:
    return "CASE " + " ".join(f"WHEN {col} >= {a} AND {col} < {b} THEN '{n}'" for n, (a, b) in SEGS.items()) + " ELSE 'PRE' END"


def extract(arc: Path, date: str, kind: str, out: Path, norm: bool = False) -> int:
    """kind = 逐笔委托 / 逐笔成交 → 本地 parquet (只留 A 股; 价格保留万分之一元整数)。返回行数。"""
    names = ORD_NAMES if kind == "逐笔委托" else TRD_NAMES
    base = names[:-1]   # 去掉行尾空列的实际字段
    # tr 删空字节: 2024-02-08 深市逐笔成交把本该留空的成交编号 / 买卖方向写成 \\0 (平时为空字段), 删掉即还原; 平时数据无空字节
    cmd = (f"{SEVENZ} x -so '{arc}' '{kind}.csv' -r 2>/dev/null | "
           "LC_ALL=C grep -aE '^(00|30|60|68)[0-9]{4}\\.(SZ|SH),' | tr -d '\\000'")
    if norm:   # 同一天沪深文件列数不一时截成实际字段数统一 (只在解析报列数不符后重读时用)
        cmd += f" | LC_ALL=C cut -d, -f1-{len(base)}"
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE)
    head = p.stdout.peek(1 << 16)
    if not head:
        p.wait()
        return 0
    nf = head.split(b"\n", 1)[0].rstrip(b"\r").count(b",") + 1
    if nf < len(base):
        p.kill()
        raise RuntimeError(f"{kind} 列数 {nf} 不支持 {date}")
    # 2021-09-06~08 逐笔委托末尾多一列落地时间 (12 列), 多出的列起占位名不读
    names = names[:nf] if nf <= len(names) else base + [f"_x{i}" for i in range(nf - len(base))]
    if kind == "逐笔委托":
        # 价格 / 数量按浮点读: 源文件偶有负价以无符号整数写出 (如 18446744073709541616 = −1 元, 深市市价委托), 聚合时 > 1e12 视为无价格
        keep = {"wind": pa.string(), "time": pa.int64(), "oid": pa.int64(), "ty": pa.string(), "side": pa.string(), "price": pa.float64(), "qty": pa.float64()}
    else:
        keep = {"wind": pa.string(), "time": pa.int64(), "tid": pa.int64(), "tcode": pa.string(), "bs": pa.string(), "price": pa.float64(),
                "qty": pa.float64(), "soid": pa.int64(), "boid": pa.int64()}
    ro = pcsv.ReadOptions(column_names=names, block_size=64 << 20)
    co = pcsv.ConvertOptions(include_columns=list(keep), column_types=keep)
    w, n = None, 0
    try:
        for b in pcsv.open_csv(p.stdout, read_options=ro, convert_options=co):
            if w is None:
                w = pq.ParquetWriter(out, b.schema, compression="zstd", compression_level=1)
            w.write_batch(b)
            n += b.num_rows
    except pa.ArrowInvalid as e:
        if norm or "Expected" not in str(e) or "columns" not in str(e):
            raise
        retry = True
    else:
        retry = False
    finally:
        if w is not None:
            w.close()
        p.stdout.close()
        p.wait()
    return extract(arc, date, kind, out, norm=True) if retry else n


def aggregate(op: Path, tp: Path, tmp: Path, mem: str = "2GB", threads: int = 3, prof: dict | None = None, nch: int = NCH) -> dict[str, pd.DataFrame]:
    import time

    prof = {} if prof is None else prof
    t0 = [time.time()]

    def lap(name: str) -> None:
        prof[name] = round(time.time() - t0[0], 1)
        t0[0] = time.time()

    con = duckdb.connect()
    con.execute(f"SET memory_limit='{mem}'")
    con.execute(f"SET threads={threads}")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET enable_progress_bar=false")
    con.execute(f"SET temp_directory='{tmp}'")
    has_o = op.exists() and pq.ParquetFile(op).metadata.num_rows > 0
    con.execute(f"""CREATE TEMP VIEW o AS SELECT wind, {MS} ms, oid, ty, side, CASE WHEN price > 0 AND price < 1e12 THEN price END price, qty,
                           CASE WHEN price > 0 AND price < 1e12 THEN qty * price / 10000.0 END a
                    FROM {f"'{op}'" if has_o else "(SELECT NULL::VARCHAR wind, 0::BIGINT time, 0::BIGINT oid, NULL::VARCHAR ty, NULL::VARCHAR side, 0::DOUBLE price, 0::DOUBLE qty WHERE false)"}
                    WHERE side IN ('B', 'S') AND qty > 0""")   # 2025 年起每文件多一行终止行 (价 = 量 = 0), 按委托量过滤 (格式无关)
    # 成交 (非 C) 与 深市撤单 (C)
    # 大表一律用视图直读本地临时 parquet (不物化; 实测物化成交表会把进程内存顶到 10 GB)
    con.execute(f"""CREATE TEMP VIEW f AS SELECT wind, {MS} ms, tid, price, qty, qty * price / 10000.0 a, boid, soid,
                    CAST(CASE WHEN boid > soid THEN 1 ELSE -1 END AS TINYINT) tk FROM '{tp}' WHERE coalesce(tcode, '') <> 'C' AND qty > 0 AND price > 0 AND price < 1e12""")
    con.execute(f"""CREATE TEMP VIEW cz AS SELECT wind, {MS} ms, CASE WHEN boid > 0 THEN 'B' ELSE 'S' END side, CASE WHEN boid > 0 THEN boid ELSE soid END oid, qty
                    FROM '{tp}' WHERE tcode = 'C'""")
    # 撤单统一表: 沪市 D 行 (自带价格) + 深市 C 行 (价格回查委托流)。
    # 回查要拿全部委托建哈希表 (2025 年起单日 1.6 亿笔, 2 GB 内存上限直接溢出), 故按股票哈希分块落临时 parquet, 后续步骤共用
    for i in range(nch):
        w = f"hash(wind) % {nch} = {i}"
        con.execute(f"""COPY (SELECT wind, ms, side, qty, a FROM o WHERE ty = 'D' AND {w}
            UNION ALL SELECT c.wind, c.ms, c.side, c.qty, c.qty * o.price / 10000.0 FROM (SELECT * FROM cz WHERE {w}) c
                LEFT JOIN (SELECT wind, oid, side, price FROM o WHERE ty <> 'D' AND wind LIKE '%.SZ' AND {w}) o
                ON c.wind = o.wind AND c.oid = o.oid AND c.side = o.side) TO '{tmp}/cx_{i}.parquet' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"CREATE TEMP VIEW cx AS SELECT * FROM read_parquet('{tmp}/cx_*.parquet')")
    lap("cancel_join")
    out = {}
    # ---- 1. 分钟流量: 新增委托 / 撤单 (笔数 + 量) / 主动成交 (笔数 + 量 + 额); 委托与撤单金额看委托金额分档表 ----
    out["flow_min"] = con.execute(f"""
        WITH a AS (SELECT wind, {KMIN} k, side, count(*) n_add, sum(qty) q_add FROM o WHERE ty <> 'D' GROUP BY ALL),
             c AS (SELECT wind, {KMIN} k, side, count(*) n_cxl, sum(qty) q_cxl FROM cx GROUP BY ALL),
             t AS (SELECT wind, {KMIN} k, CASE WHEN tk = 1 THEN 'B' ELSE 'S' END side, count(*) n_tk, sum(qty) q_tk, sum(a) a_tk FROM f GROUP BY ALL)
        SELECT * FROM a FULL OUTER JOIN c USING (wind, k, side) FULL OUTER JOIN t USING (wind, k, side) ORDER BY wind, k, side""").df()
    lap("flow_min")
    # ---- 2. 委托金额分档 (新增委托, 粗时段) ----
    out["ord_size"] = con.execute(f"""
        SELECT wind, {_seg('ms')} seg, side, CAST({_bucket('a')} AS TINYINT) b, count(*) n, sum(qty) q, sum(a) a,
               count(CASE WHEN ty IN ('1', 'U') THEN 1 END) n_mkt
        FROM o WHERE ty <> 'D' GROUP BY ALL ORDER BY wind, seg, side, b""").df()
    lap("ord_size")
    # ---- 4. 日级统计 ----
    day = con.execute("""
        SELECT wind, sum(qty) v, sum(a) amt, count(*) n_trd,
               sum(CASE WHEN ms < 34200000 THEN qty END) v_oa, sum(CASE WHEN ms < 34200000 THEN a END) a_oa,
               sum(CASE WHEN ms < 34201000 THEN qty END) v_open1s, sum(CASE WHEN ms < 34201000 THEN a END) a_open1s,
               sum(CASE WHEN ms >= 53820000 AND ms < 54060000 THEN qty END) v_ca, sum(CASE WHEN ms >= 53820000 AND ms < 54060000 THEN a END) a_ca,
               sum(CASE WHEN ms >= 54060000 THEN qty END) v_after
        FROM f GROUP BY 1""").df().set_index("wind")
    lap("day_base")
    # ---- 3. 成交双方分档 + 委托成交额分布: 按股票哈希分块 (一次性连接两张委托汇总表会超 3 GB 内存上限) ----
    pairs, stats, bigs = [], [], []
    for i in range(nch):
        w = f"hash(wind) % {nch} = {i}"
        # 委托汇总: 全天成交额 fa / 成交笔数 nf / 是否有竞价成交 auc / 成交跨度 sp (末笔 − 首笔成交毫秒, 第 4 版)
        con.execute(f"CREATE OR REPLACE TEMP TABLE fb AS SELECT wind, boid, sum(a) fa, count(*) nf, max(CASE WHEN ms < 34200000 OR ms >= 53820000 THEN 1 ELSE 0 END) auc, max(ms) - min(ms) sp FROM f WHERE {w} GROUP BY 1, 2")
        con.execute(f"CREATE OR REPLACE TEMP TABLE fs AS SELECT wind, soid, sum(a) fa, count(*) nf, max(CASE WHEN ms < 34200000 OR ms >= 53820000 THEN 1 ELSE 0 END) auc, max(ms) - min(ms) sp FROM f WHERE {w} GROUP BY 1, 2")
        pairs.append(con.execute(f"""
            SELECT f.wind, {_seg('f.ms')} seg, f.tk, CAST({_bucket('fb.fa')} AS TINYINT) bb, CAST({_bucket('fs.fa')} AS TINYINT) sb,
                   count(*) n, sum(f.qty) q, sum(f.a) a
            FROM f JOIN fb USING (wind, boid) JOIN fs USING (wind, soid) WHERE {w.replace('wind', 'f.wind')} GROUP BY ALL""").df())
        # 大单 (同方向 均值 + 1σ, 按委托全天成交额) 与 长单 (第 4 版: 同方向 均值 + 1σ, 按委托成交跨度):
        # 成交按 (分钟, 主动方, 买方大, 卖方大, 买方长, 卖方长) 汇总, 之后派生 大单分档表 与 分钟大单额
        bigs.append(con.execute(f"""
            WITH bs AS (SELECT wind, avg(fa) mu, stddev_samp(fa) sd, avg(sp) m, stddev_samp(sp) sg FROM fb GROUP BY 1),
                 ss AS (SELECT wind, avg(fa) mu, stddev_samp(fa) sd, avg(sp) m, stddev_samp(sp) sg FROM fs GROUP BY 1)
            SELECT f.wind, CAST({KMIN.replace('ms', 'f.ms')} AS SMALLINT) k, f.tk,
                   coalesce(fb.fa >= bs.mu + bs.sd, false) bb, coalesce(fs.fa >= ss.mu + ss.sd, false) sb,
                   coalesce(fb.sp >= bs.m + bs.sg, false) bl, coalesce(fs.sp >= ss.m + ss.sg, false) sl, count(*) n, sum(f.qty) q, sum(f.a) a
            FROM f JOIN fb USING (wind, boid) JOIN fs USING (wind, soid) JOIN bs ON f.wind = bs.wind JOIN ss ON f.wind = ss.wind
            WHERE {w.replace('wind', 'f.wind')} GROUP BY ALL""").df())
        # 委托成交额分布 (只含连续竞价成交、未参与集合竞价的委托): 笔数 / 一二三阶和 / 前 500 大之和 / 每笔成交额 80 分位 / 均值 + k 倍标准差以上之和
        st = None
        for sd, t in (("B", "fb"), ("S", "fs")):
            x = con.execute(f"""WITH x AS (SELECT wind, fa, nf FROM {t} WHERE auc = 0),
                  m AS (SELECT wind, avg(fa) mu, stddev_samp(fa) sd FROM x GROUP BY 1)
                SELECT wind, count(*) n_o{sd}, sum(fa) s1_{sd}, sum(fa * fa) s2_{sd}, sum(fa * fa * fa) s3_{sd},
                       list_sum(max(fa, 500)) top500_{sd}, list_sum(max(fa, 1000)) top1000_{sd}, quantile_cont(fa / nf, 0.8) apt80_{sd},
                       sum(CASE WHEN fa >= mu + 0.5 * sd THEN fa END) k05_{sd}, sum(CASE WHEN fa >= mu + sd THEN fa END) k10_{sd},
                       sum(CASE WHEN fa >= mu + 1.5 * sd THEN fa END) k15_{sd}, sum(CASE WHEN fa >= mu + 2 * sd THEN fa END) k20_{sd},
                       sum(CASE WHEN fa >= 20000 THEN fa END) w2_{sd}
                FROM x JOIN m USING (wind) GROUP BY 1""").df().set_index("wind")
            # 含集合竞价成交的全部有成交委托 (通联买 / 卖单笔数口径)
            x = x.join(con.execute(f"SELECT wind, count(*) n_oall_{sd}, sum(fa) s1all_{sd} FROM {t} GROUP BY 1").df().set_index("wind"), how="outer")
            st = x if st is None else st.join(x, how="outer")
        apt = con.execute("SELECT wind, quantile_cont(fa / nf, 0.8) apt80_all FROM (SELECT wind, fa, nf FROM fb WHERE auc = 0 UNION ALL SELECT wind, fa, nf FROM fs WHERE auc = 0) GROUP BY 1").df()
        stats.append(st.join(apt.set_index("wind"), how="outer"))
    con.execute("DROP TABLE IF EXISTS fb")
    con.execute("DROP TABLE IF EXISTS fs")
    out["trd_pair"] = pd.concat(pairs, ignore_index=True).sort_values(["wind", "seg", "tk", "bb", "sb"], ignore_index=True)
    day = day.join(pd.concat(stats), how="outer")
    lap("trd_pair")
    big = pd.concat(bigs, ignore_index=True)
    del bigs
    out["trd_big"] = (big.assign(seg=_k2seg(big.k)).groupby(["wind", "seg", "tk", "bb", "sb", "bl", "sl"], as_index=False)[["n", "q", "a"]].sum()
                      .sort_values(["wind", "seg", "tk", "bb", "sb", "bl", "sl"], ignore_index=True))
    # 分钟大单额挂在分钟流量表「该分钟 × 主动方」那一行 (该行必然存在: 有主动成交即有 n_tk), 原地加列不新增行
    mb = (big.assign(side=big.tk.map({1: "B", -1: "S"}), a_tk_bb=big.a.where(big.bb, 0.0), a_tk_sb=big.a.where(big.sb, 0.0))
          .groupby(["wind", "k", "side"], as_index=False)[["a_tk_bb", "a_tk_sb"]].sum())
    del big
    fm = out["flow_min"]
    out["flow_min"] = fm.merge(mb.astype({"k": fm["k"].dtype}), on=["wind", "k", "side"], how="left")
    assert len(out["flow_min"]) == len(fm), "分钟大单额挂表后行数变化"
    lap("trd_big")
    # 主动委托序列 (连续竞价): 同一主动委托的成交合并 (时刻 = 首笔), 按 (时刻, 成交编号) 排序;
    # 孤立 = 与前后相邻主动委托都不在同一毫秒; 跟随 = 与前或后一个主动委托同一秒; 第 5 版加 孤立且只成交 1 笔 aggr_iso1_B/S (通联 TRADE_IMB_ISOLATE 口径) (成交编号偶有整列为空, 同毫秒内次序不影响这两个判定)
    aggr = pd.concat([con.execute(f"""
        WITH x AS (SELECT wind, tk, CASE WHEN tk = 1 THEN boid ELSE soid END aoid, min(ms) ms, min(tid) tid, count(*) nt FROM f
                   WHERE ms >= 34200000 AND ms < 53820000 AND hash(wind) % {nch} = {i} GROUP BY 1, 2, 3),
             y AS (SELECT *, ms - lag(ms) OVER w gap, lead(ms) OVER w - ms ngap, ms // 1000 sec, lag(ms // 1000) OVER w psec, lead(ms // 1000) OVER w nsec
                   FROM x WINDOW w AS (PARTITION BY wind ORDER BY ms, tid))
        SELECT wind, count(*) aggr_n,
               count(CASE WHEN gap > 0 AND ngap > 0 AND tk = 1 THEN 1 END) aggr_iso_B, count(CASE WHEN gap > 0 AND ngap > 0 AND tk = -1 THEN 1 END) aggr_iso_S,
               count(CASE WHEN (sec = psec OR sec = nsec) AND tk = 1 THEN 1 END) aggr_fol_B, count(CASE WHEN (sec = psec OR sec = nsec) AND tk = -1 THEN 1 END) aggr_fol_S,
               count(CASE WHEN gap > 0 AND ngap > 0 AND nt = 1 AND tk = 1 THEN 1 END) aggr_iso1_B, count(CASE WHEN gap > 0 AND ngap > 0 AND nt = 1 AND tk = -1 THEN 1 END) aggr_iso1_S
        FROM y GROUP BY 1""").df().set_index("wind") for i in range(nch)])
    day = day.join(aggr, how="outer")
    lap("aggr_seq")
    # 第 4 版: 连续竞价每秒 平均单笔成交额 (成交额 ÷ 成交笔数) 取对数后的 1~4 阶和与有成交秒数 (通联 SECTVAL_* 原料)
    sec = pd.concat([con.execute(f"""
        WITH s AS (SELECT wind, ms // 1000 t, sum(a) a, count(*) n FROM f WHERE ms >= 34200000 AND ms < 53820000 AND hash(wind) % {nch} = {i} GROUP BY 1, 2),
             l AS (SELECT wind, ln(a / n) x FROM s WHERE a > 0)
        SELECT wind, count(*) sec_av_n, sum(x) sec_av_l1, sum(x * x) sec_av_l2, sum(x * x * x) sec_av_l3, sum(x * x * x * x) sec_av_l4
        FROM l GROUP BY 1""").df().set_index("wind") for i in range(nch)])
    day = day.join(sec, how="outer")
    lap("sec_av")
    if has_o:
        # 全天新增委托 / 市价委托 / 撤单 分方向合计 (量 + 额)
        tot = con.execute("""SELECT wind, side, sum(qty) q_add, sum(a) a_add, sum(CASE WHEN ty IN ('1', 'U') THEN qty END) q_mkt,
                                    count(CASE WHEN ty IN ('1', 'U') THEN 1 END) n_mkt FROM o WHERE ty <> 'D' GROUP BY 1, 2""").df().pivot(index="wind", columns="side")
        tot.columns = [f"{a}_{b}" for a, b in tot.columns]
        cxt = con.execute("SELECT wind, side, sum(qty) q_cxl, sum(a) a_cxl FROM cx GROUP BY 1, 2").df().pivot(index="wind", columns="side")
        cxt.columns = [f"{a}_{b}" for a, b in cxt.columns]
        day = day.join(tot, how="outer").join(cxt, how="outer")
        lap("totals")
        # 委托孤岛: 新增委托按 (时刻, 委托号) 排序后连续同向的游程; 全天 / 连续竞价各一份
        for nm, cond in (("day", "true"),):   # 通联口径 = 全天新增委托 (连续竞价版已验证更差, 不算以省 20 秒)
            isl = pd.concat([con.execute(f"""WITH x AS (SELECT wind, CASE WHEN side = 'B' THEN 1 ELSE -1 END s, ms, oid FROM o WHERE ty <> 'D' AND {cond} AND hash(wind) % {nch} = {i}),
                  y AS (SELECT wind, s, CASE WHEN s <> lag(s) OVER (PARTITION BY wind ORDER BY ms, oid) THEN 1 ELSE 0 END chg, ms, oid FROM x),
                  z AS (SELECT wind, s, sum(chg) OVER (PARTITION BY wind ORDER BY ms, oid ROWS UNBOUNDED PRECEDING) rid FROM y),
                  r AS (SELECT wind, any_value(s) s, count(*) len FROM z GROUP BY wind, rid)
                SELECT wind, count(CASE WHEN s = 1 THEN 1 END) isl_n_B_{nm}, sum(CASE WHEN s = 1 THEN len END) isl_s1_B_{nm}, sum(CASE WHEN s = 1 THEN len * len END) isl_s2_B_{nm},
                       count(CASE WHEN s = -1 THEN 1 END) isl_n_S_{nm}, sum(CASE WHEN s = -1 THEN len END) isl_s1_S_{nm}, sum(CASE WHEN s = -1 THEN len * len END) isl_s2_S_{nm}
                FROM r GROUP BY 1""").df().set_index("wind") for i in range(nch)])
            day = day.join(isl, how="outer")
            lap("island_" + nm)
        # 新增委托方向序列 (同孤岛的排序) 1~10 阶滞后积和: 去均值自相关 ρk = (p_k / c_k − m²) / (1 − m²), m = ss / n (LMS = ρ1..ρ10 均值)
        lags = ", ".join(f"lag(s, {k}) OVER w l{k}" for k in range(1, 11))
        prods = ", ".join(f"CAST(sum(s * l{k}) AS BIGINT) osgn_p{k}, count(l{k}) osgn_c{k}" for k in range(1, 11))
        osg = pd.concat([con.execute(f"""WITH x AS (SELECT wind, CASE WHEN side = 'B' THEN 1 ELSE -1 END s, ms, oid FROM o WHERE ty <> 'D' AND hash(wind) % {nch} = {i}),
                  z AS (SELECT wind, s, {lags} FROM x WINDOW w AS (PARTITION BY wind ORDER BY ms, oid))
                SELECT wind, count(*) osgn_n, CAST(sum(s) AS BIGINT) osgn_ss, {prods} FROM z GROUP BY 1""").df().set_index("wind") for i in range(nch)])
        day = day.join(osg, how="outer")
        lap("osgn")
        # 新增委托金额的一~四阶矩 (原值 / 对数), 分方向, 连续竞价
        mom = con.execute("""SELECT wind, side, count(*) n, sum(a) m1, sum(a*a) m2, sum(a*a*a) m3, sum(a*a*a*a) m4,
                                    sum(ln(a)) l1, sum(ln(a)^2) l2, sum(ln(a)^3) l3, sum(ln(a)^4) l4
                             FROM o WHERE ty <> 'D' AND a > 0 AND ms >= 34200000 AND ms < 53820000 GROUP BY 1, 2""").df()
        mom = mom.pivot(index="wind", columns="side")
        mom.columns = [f"om_{a}_{b}" for a, b in mom.columns]
        day = day.join(mom, how="outer")
        lap("moments")
    day["schema_v"] = 5   # 2 = 修正竞价分钟号之后; 3 = 加大单分档 / 分钟大单额 / 前 1000 大 / 委托方向滞后积 / 主动委托孤立跟随;
                          # 4 = 大单分档表加买方长 / 卖方长两键 + 秒级平均单笔额对数矩 sec_av_*; 5 = 孤立且只成交 1 笔的主动委托数 aggr_iso1_*
                          # (补列判定看 aggr_iso1_B, 见 build.SCHEMA_MARK)
    out["flow_day"] = day.reset_index()
    con.close()
    return out


def build(arc: Path, date: str, work: Path, slot=None) -> dict[str, pd.DataFrame]:
    """slot: 可选的上下文管理器工厂, 只套在聚合段 (解析段内存约 1 GB, 聚合段约 6 GB)。"""
    from contextlib import nullcontext

    work.mkdir(parents=True, exist_ok=True)
    op, tp, tmp = work / f"ord_{date}.parquet", work / f"trd_{date}.parquet", work / f"duck_{date}"
    tmp.mkdir(exist_ok=True)
    try:
        n_o = extract(arc, date, "逐笔委托", op)
        n_t = extract(arc, date, "逐笔成交", tp)
        if n_t == 0:
            raise RuntimeError(f"逐笔成交为空 {date}")
        # 分块数随当日委托笔数加倍 (按股票哈希分块, 只改每块大小不改结果): 2026 年单日 2.2~2.8 亿笔, 4 块时约三成天数溢出后退回单线程重跑 (慢 2~3 倍)
        nch = NCH if n_o < BIG_DAY else 2 * NCH
        out, prof = None, {}
        with (slot() if slot else nullcontext()):
            for k, (th, nc) in enumerate(((3, nch), (2, 2 * nch), (1, 2 * nch))):
                prof = {"nch": nc} if k == 0 else {"oom_retry": k, "nch": nc, "threads": th}
                try:
                    out = aggregate(op, tp, tmp, threads=th, prof=prof, nch=nc)
                    break
                except duckdb.OutOfMemoryException:
                    # 兜底: 分块再加倍、降线程重跑 (DuckDB 每线程各持一份哈希表, 降线程显著降峰值)
                    shutil.rmtree(tmp, ignore_errors=True)
                    tmp.mkdir()
                    if k == 2:
                        raise
        out["_rows"] = pd.DataFrame({"n_ord": [n_o], "n_trd": [n_t], **{k: [v] for k, v in prof.items()}})
        return out
    finally:
        op.unlink(missing_ok=True)
        tp.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)
