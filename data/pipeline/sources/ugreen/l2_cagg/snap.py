"""第一层 (c 聚合) · 快照类: NAS 7z 归档里的十档快照 (行情.csv, 连续竞价约 3 秒一笔) → 分钟摘要 / 竞价快照 / 日内关键时点。

流式: 7zz -so 解出全部 行情.csv → grep 只留 A 股数据行 (去表头 / 基金 / 债券) → pyarrow 分批解析 → 每批只处理已读完整的股票
(全天一次性读入约 8.5 GB, 分批后常驻 < 1 GB)。价格单位: 文件内为万分之一元, 这里统一换成元。全部向量化 (按股票×分钟键分段归约)。

分钟号与米筐 1 分钟线同网格: (09:30, 09:31] → 0 … (11:29, 11:30] → 119, (13:00, 13:01] → 120 … (14:56, 14:57] → 236;
14:57 之后的收盘集合竞价快照 (含 15:00 收盘撮合) 统一记 239; 09:30 前 / 午休 → 不进分钟表。
分钟量额 (vol / amt / n) = 本分钟末累计 − 上一笔快照累计: 第 0 分钟只含连续竞价 (米筐第 0 分钟另含开盘集合竞价量, 竞价量见 snap_auc / snap_day)。
对账 (2024-05-20, 米筐 2022 年起即快照口径分钟线): 收盘价逐格一致 99.8%, 成交量 98.9%, 最高/最低 95.6%; 开盘价是「分钟内首张快照的最新价」, 与米筐 (分钟内首笔成交) 一致 81%。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

SEVENZ = "/opt/homebrew/bin/7zz"
# 走 .data 链接 (由 ugreen_nas.py connect 对齐到实际挂载点; 挂载点会随挂载方式变, 不写死)
RAW7Z = Path(__file__).resolve().parents[5] / ".data" / "raw" / "level2_xianyu"
COLS = (["wind", "code", "date", "time", "price", "vol", "amt", "n", "iopv", "tflag", "bsflag", "cumvol", "cumamt", "high", "low", "open", "preclose"]
        + [f"ap{i}" for i in range(1, 11)] + [f"av{i}" for i in range(1, 11)] + [f"bp{i}" for i in range(1, 11)] + [f"bv{i}" for i in range(1, 11)]
        + ["wask", "wbid", "totask", "totbid", "idx", "n_all", "n_up", "n_dn", "n_flat", "_end"])
KEEP = (["wind", "time", "price", "vol", "amt", "cumvol", "cumamt", "n", "high", "low", "open", "preclose"] + [f"ap{i}" for i in range(1, 11)]
        + [f"av{i}" for i in range(1, 11)] + [f"bp{i}" for i in range(1, 11)] + [f"bv{i}" for i in range(1, 11)] + ["wask", "wbid", "totask", "totbid"])
PX = ["price", "high", "low", "open", "preclose", "wask", "wbid"] + [f"ap{i}" for i in range(1, 11)] + [f"bp{i}" for i in range(1, 11)]
MS = lambda h, m, s=0: ((h * 60 + m) * 60 + s) * 1000
T_AUC0, T_OPEN, T_AM_END, T_PM, T_CAUC, T_END = MS(9, 15), MS(9, 30), MS(11, 30), MS(13, 0), MS(14, 57), MS(15, 0, 30)
# 日内关键时点 (分钟表做不出的亚分钟点): 名称 → 毫秒; 取该时点及以前最后一笔快照 (as-of)
KEYT = {"0930_03": MS(9, 30, 3), "0930_15": MS(9, 30, 15), "0930_30": MS(9, 30, 30), "0930_45": MS(9, 30, 45),
        "1456_15": MS(14, 56, 15), "1456_30": MS(14, 56, 30), "1456_45": MS(14, 56, 45), "1457_00": MS(14, 57)}


def roots() -> list[Path]:
    """7z 归档根: 主归档 (到 2026-03) + 2026 年续存归档 (2026-01 起, 与主归档重叠的日子以主归档为准)。"""
    return [RAW7Z, RAW7Z.resolve().parent / "level2_xianyu_2026"]


# 同一天有两份归档时指定用哪份 (2026-11-28 核对), 值 = (roots() 下标, 文件名):
# - 20260707: 续存归档 20260707.7z (10-24 重导, 4.4 GB) 快照累计成交额被截在 32 位整数下限, 较早的 20260707(1).7z (08-10, 5.7 GB) 快照完好,
#   两份逐笔委托 / 成交逐笔一致; 20260701(1).7z 与正本字节数、时间相同, 不必指定
# - 20260210: 主归档这天快照累计成交额被截在下限, 且主归档 2026 年部分不带每张快照的本期量额 (无法用本期量额累加修复), 改用续存归档;
#   逐笔产物是早先从主归档建的, 未重建
PICK = {"20260707": (1, "20260707(1).7z"), "20260210": (1, "20260210.7z")}


def archive(date: str) -> Path:
    """月目录名 2022 年起 yyyymm, 2017~2021 为 mm; 主归档没有就去 2026 续存归档找。"""
    if date in PICK:
        i, name = PICK[date]
        for p in sorted((roots()[i] / date[:4]).glob(f"*/{name}")):
            return p
    for root in roots():
        for m in (date[:6], date[4:6]):
            p = root / date[:4] / m / f"{date}.7z"
            if p.exists():
                return p
    for root in roots():   # 个别归档放错月目录 (如 20211129.7z 在 2021/12/ 下), 兜底查当年所有月目录
        for p in sorted((root / date[:4]).glob(f"*/{date}.7z")):
            return p
    return RAW7Z / date[:4] / date[:6] / f"{date}.7z"


def _to_ms(t: np.ndarray) -> np.ndarray:
    t = t.astype(np.int64)
    # 时间列平时为 HHMMSSmmm (9 位); 个别交易日沪市快照只有 HHMMSS (6 位, 如 2024-02-06 / 02-08), 补成毫秒。
    # 两种写法不重叠: 9 位的交易时段时间 ≥ 07:00:00.000 = 70000000, 6 位最大 235959
    t = np.where((t > 0) & (t < 1_000_000), t * 1000, t)
    return MS(t // 10000000, (t // 100000) % 100, (t // 1000) % 100) + t % 1000


def minute_k(tms: np.ndarray) -> np.ndarray:
    k = np.full(tms.shape, -1, np.int16)
    am = (tms > T_OPEN) & (tms < T_AM_END + 60000)   # 11:30 之后到 11:31 的收尾快照 (携带 11:30 前最后几笔成交) 归入上午最后一分钟
    k[am] = np.minimum(np.ceil((tms[am] - T_OPEN) / 60000.0) - 1, 119)
    k[tms == T_OPEN] = 0
    pm = (tms > T_PM) & (tms <= T_CAUC)
    k[pm] = 119 + np.ceil((tms[pm] - T_PM) / 60000.0)
    k[(tms > T_CAUC) & (tms <= T_END)] = 239
    return k


def _stream(date: str, block: int = 64 << 20, arc: Path | None = None, norm: bool = False):
    cmd = (f"{SEVENZ} x -so '{arc or archive(date)}' '行情.csv' -r 2>/dev/null | "
           "LC_ALL=C grep -aE '^(00|30|60|68)[0-9]{4}\\.(SZ|SH),'")
    if norm:   # 同一天沪深列数不一 (2020-02-25 沪 67 / 深 66) 时截前 66 列统一; cut 约 50 MB/s, 只在解析报列数不符后重读时用
        cmd += " | LC_ALL=C cut -d, -f1-66"
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE)
    # 列数随年份漂移: 2020-01 为 66 列 (无行尾逗号), 2021 起 67 列 (行尾多一个空列); 2017 只有 10 列 (无盘口, 不支持)
    head = p.stdout.peek(1 << 16)
    if not head:
        p.wait()
        raise RuntimeError(f"快照为空 {date}")
    nf = head.split(b"\n", 1)[0].rstrip(b"\r").count(b",") + 1
    if nf < 66:
        p.kill()
        raise RuntimeError(f"快照列数 {nf} 不支持 {date} (需 66 列及以上十档快照)")
    # 前 66 列各年一致; 个别交易日末尾多列: 2020-09-22 / 09-28 加涨停价 / 跌停价 (69 列), 2021-09-06~08 再加落地时间 (70 列), 多出的列起占位名不读
    names = COLS[:nf] if nf <= 67 else COLS[:66] + [f"_x{i}" for i in range(nf - 66)]
    ro = pcsv.ReadOptions(column_names=names, block_size=block)
    co = pcsv.ConvertOptions(include_columns=KEEP, column_types={c: pa.string() if c == "wind" else pa.float64() for c in KEEP})
    carry = None
    try:
        for b in pcsv.open_csv(p.stdout, read_options=ro, convert_options=co):
            t = pa.Table.from_batches([b])
            if carry is not None:
                t = pa.concat_tables([carry, t])
            w = t.column("wind")
            cut = pc.index(w, w[len(w) - 1].as_py()).as_py()   # 最后一只股票可能还没读完, 留到下一批
            carry = t.slice(cut)
            if cut > 0:
                yield t.slice(0, cut)
        if carry is not None and carry.num_rows:
            yield carry
    finally:
        p.stdout.close()
        p.wait()


def _seg(key: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    start = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    return start, np.r_[start[1:], len(key)] - 1


def _red(x: np.ndarray, start: np.ndarray, how: str) -> np.ndarray:
    f = np.isfinite(x)
    if how == "sum":
        return np.add.reduceat(np.where(f, x, 0.0), start)
    if how == "cnt":
        return np.add.reduceat(f.astype(np.int32), start)
    if how == "mean":
        n = np.add.reduceat(f.astype(np.int32), start)
        with np.errstate(all="ignore"):
            return np.where(n > 0, np.add.reduceat(np.where(f, x, 0.0), start) / n, np.nan)
    fill = -np.inf if how == "max" else np.inf
    r = (np.maximum if how == "max" else np.minimum).reduceat(np.where(f, x, fill), start)
    return np.where(np.isfinite(r), r, np.nan)


FFT_K = (1, 2, 3, 5, 10, 20, 50, 100, 200, 500)
FFT_SEQ = ("rows_v", "trade_v", "grid_v", "rows_a")   # 0 快照行成交量 (含 0) / 1 只取有成交的快照行 / 2 3 秒网格成交量 (无快照补 0) / 3 快照行成交额
FFT_STAT = ("amp", "amp_nz", "pow_dm", "low")          # 0 全频振幅降序累计占比 (含零频) / 1 同 (不含零频) / 2 去均值功率降序累计占比 / 3 前 K 个低频 (1..K) 去均值功率占比 (单边)
GRID_AM, GRID_N = 2400, 4740                          # 3 秒网格: 09:30~11:30 共 2400 格, 13:00~14:57 共 2340 格


def _shares(x: np.ndarray) -> np.ndarray:
    """一条序列 → (4 种统计, K 档) 的累计占比; 序列短于 K 时取全长 (= 1)。"""
    out = np.full((len(FFT_STAT), len(FFT_K)), np.nan)
    n = len(x)
    if n == 0 or not np.any(x):
        return out
    kk = np.asarray(FFT_K)
    a = np.abs(np.fft.fft(x))
    ca = np.cumsum(np.sort(a)[::-1])
    out[0] = ca[np.minimum(kk, n) - 1] / ca[-1]
    if n > 1:
        cz = np.cumsum(np.sort(a[1:])[::-1])
        if cz[-1] > 0:
            out[1] = cz[np.minimum(kk, n - 1) - 1] / cz[-1]
    xd = x - x.mean()
    pw = np.abs(np.fft.fft(xd)) ** 2
    if pw.sum() > 0:
        cp = np.cumsum(np.sort(pw)[::-1])
        out[2] = cp[np.minimum(kk, n) - 1] / cp[-1]
        q = np.abs(np.fft.rfft(xd))[1:] ** 2
        if len(q) and q.sum() > 0:
            cq = np.cumsum(q)
            out[3] = cq[np.minimum(kk, len(q)) - 1] / cq[-1]
    return out


def _fft_table(syms: np.ndarray, sid: np.ndarray, tms: np.ndarray, v: np.ndarray, a: np.ndarray) -> pd.DataFrame:
    """连续竞价快照行 (已按 股票, 时刻 排序) → 每股票 × 序列 × 统计 一行: 序列长度 n / 非零个数 nz / K 档累计占比 c1..c500。"""
    st, en = _seg(sid)
    ns, nq = len(st), len(FFT_SEQ) * len(FFT_STAT)
    val = np.full((ns * nq, len(FFT_K)), np.nan)
    ln = np.zeros((ns * nq, 2), np.int32)
    for j, (i0, i1) in enumerate(zip(st, en + 1)):
        vv, tt = v[i0:i1], tms[i0:i1]
        slot = np.where(tt <= T_AM_END + 60000, np.clip((tt - T_OPEN - 1) // 3000, 0, GRID_AM - 1),
                        GRID_AM + np.clip((tt - T_PM - 1) // 3000, 0, GRID_N - GRID_AM - 1))
        seqs = (vv, vv[vv > 0], np.bincount(slot.astype(np.int64), weights=vv, minlength=GRID_N), a[i0:i1])
        for q, x in enumerate(seqs):
            r0 = (j * len(FFT_SEQ) + q) * len(FFT_STAT)
            val[r0:r0 + len(FFT_STAT)] = _shares(np.asarray(x, np.float64))
            ln[r0:r0 + len(FFT_STAT)] = (len(x), int(np.count_nonzero(x)))
    out = pd.DataFrame({"symbol": np.repeat(syms[sid[st]], nq),
                        "seq": np.tile(np.repeat(np.arange(len(FFT_SEQ), dtype=np.int8), len(FFT_STAT)), ns),
                        "stat": np.tile(np.arange(len(FFT_STAT), dtype=np.int8), ns * len(FFT_SEQ)),
                        "n": ln[:, 0], "nz": ln[:, 1]})
    for c, kv in enumerate(FFT_K):
        out[f"c{kv}"] = val[:, c].astype(np.float32)
    return out


SEG64 = ("p_s1", "p_s2", "m_s1", "m_s2", "pv", "pa", "mv", "ma", "pm")
# 快照阶段版本 (日表 snap_v 列; 第 4 版 = 加半小时段表 / 价位分布表 / 频谱表; 第 5 版 (2026-11-28) = 累计量缺陷修复 + 日末状态取 15:00:30 前,
# 正常日与第 4 版逐值相同, 只重建了累计量有缺陷的 49 天, 见 README「快照累计量缺陷」)
SNAP_V = 5


def _seg_table(syms, sid, k, pz, mid, vz, az, nz, up, down, brk_up, brk_dn, r3, r3l, dm, dml, dvl) -> pd.DataFrame:
    """股票 × 半小时段 的 ① 主买 / 主卖 ② 吃穿档数 ⑤ 3 秒序列矩 (一~四阶和 + 交叉积 + 一阶滞后积; 量价水平和用于拼价格水平相关)。
    r = 最新价 3 秒收益, dm = 中间价 3 秒收益, v / a = 快照间成交量 / 额 (无成交 = 0), p = 最新价, m = 中间价; 计数列 *_n = 有效样本数。"""
    w = (k >= 0) & (k <= 236)
    key = sid[w].astype(np.int64) * 8 + k[w] // 30
    s, _ = _seg(key)
    g = lambda x: np.asarray(x, np.float64)[w]
    S = lambda x, how="sum": _red(g(x), s, how)
    v, a, r, d, p, m = vz, az, r3, dm, pz, mid
    out = {"symbol": syms[key[s] // 8], "seg": (key[s] % 8).astype(np.int8), "n_snap": np.add.reduceat(np.ones(len(key), np.int32), s),
           # ① 主买 / 主卖
           "vol_b": S(v * up), "vol_s": S(v * down), "amt_b": S(a * up), "amt_s": S(a * down), "n_b": S(nz * up), "n_s": S(nz * down),
           "ns_b": S(up), "ns_s": S(down),
           # ② 吃穿档数
           "brk_up": S(brk_up), "brk_dn": S(brk_dn), "brk_ns_up": S(brk_up > 0), "brk_ns_dn": S(brk_dn > 0),
           "brk_max_up": S(brk_up, "max"), "brk_max_dn": S(brk_dn, "max"), "brk_vup": S(v * brk_up), "brk_vdn": S(v * brk_dn)}
    # ⑤ 各变量一~四阶和 (v / a 只到二阶)
    for nm, x, hi in (("r", r, 4), ("dm", d, 4), ("v", v, 2), ("a", a, 2), ("p", p, 2), ("m", m, 2)):
        out[f"{nm}_n"] = S(x, "cnt")
        for o in range(1, hi + 1):
            out[f"{nm}_s{o}"] = S(x ** o)
    for nm, x in (("rv", r * v), ("ra", r * a), ("arv", np.abs(r) * v), ("rdm", r * d), ("dmv", d * v), ("dma", d * a),
                  ("pv", p * v), ("pa", p * a), ("mv", m * v), ("ma", m * a), ("pm", p * m)):
        out[nm] = S(x)
    out.update({"rr1": S(r * r3l), "rr1_n": S(r * r3l, "cnt"), "dd1": S(d * dml), "dd1_n": S(d * dml, "cnt"),
                "vv1": S(v * np.where(dvl > 0, dvl, 0.0))})
    df = pd.DataFrame(out)
    cnt = [c for c in df.columns if c.endswith("_n") or c.startswith(("ns_", "brk_ns_", "brk_max_"))]
    return df.astype({c: np.int32 for c in cnt})


U32 = 4294967296.0


def _repair_cum(cum: np.ndarray, inc: np.ndarray, sid: np.ndarray, tms: np.ndarray) -> tuple[np.ndarray, dict]:
    """快照累计成交量 / 额的归档缺陷修复 (2026-11-28 全历史对米筐日线核对, 见 README「快照累计量缺陷」):
    ① 截在 32 位有符号下限 −2147483648 (2025-09/10 七天、2026-02-10、2026-07-06 正本) ② 32 位无符号绕回 (2026-01-30~03-30 主归档, 约 42.9 亿处回落)
    ③ 9 位定宽截尾 (2024 年 6 天: 满 10 亿存 真值 // 10, 满 100 亿存 // 100; 2024-02 那几天连本期额也是截尾后累计的差分)。
    检测: 15:00:30 前出现负值或任何回落的股票 (之后的盘后固定价格交易快照从 0 重新累计, 不看)。逐只依次试三种还原, 取第一个复查通过的:
      inc = 回落前「累计 − 本期累加」偏移 + 本期量额累加 (与米筐差 ≤ 40 元)
      u32 = 每次约 2^32 的回落补回 2^32 (精确)
      dec = 每次回落到上一值的 0.09~0.5 倍处乘回 10 (误差 < 10^截掉位数 元; 回落比 = 越界后真值 ÷ 越界前真值 ÷ 10, 越界那张若碰上大成交可到 0.115)
    复查只认负值与腰斩以上的回落为没修好 (本期额偶有负值更正, 会带来小幅回落); 截在下限的值本身无信息, 不经 inc 修不回; 三种都不通过的从首个坏点起置空。
    返回 (修复后序列, {方法: 股票数})。"""
    w = tms <= T_END
    x = np.where(w, cum, np.nan)
    nsym, idx = int(sid.max()) + 1, np.arange(len(x))

    def prev_valid(v):
        return pd.Series(v).groupby(sid).ffill().groupby(sid).shift(1).to_numpy()

    def first_bad(v, strict):
        p_ = prev_valid(v)
        with np.errstate(invalid="ignore"):
            b = w & ((v < 0) | ((v < p_ - 0.5) if strict else (v < 0.5 * p_)))
        fb_ = np.full(nsym, len(v))
        np.minimum.at(fb_, sid[b], idx[b])
        return fb_

    fb = first_bad(x, True)
    isb = fb < len(x)
    if not isb.any():
        return cum, {}
    p = prev_valid(x)
    rows = isb[sid] & w & (idx >= fb[sid])
    cnt = lambda m: pd.Series(m).groupby(sid).cumsum().to_numpy()  # noqa: E731
    incw = np.where(w & np.isfinite(inc), inc, 0.0)
    cs = pd.Series(incw).groupby(sid).cumsum().to_numpy()
    pre = np.where(w & (idx < fb[sid]) & np.isfinite(x), x - cs, np.nan)
    off = pd.Series(pre).groupby(sid).last().reindex(range(nsym)).fillna(0.0).to_numpy()
    sat = x == -2147483648.0
    with np.errstate(invalid="ignore", divide="ignore"):
        cand = [("inc", off[sid] + cs, np.bincount(sid, weights=np.abs(incw), minlength=nsym) > 0),
                ("u32", np.where(sat, np.nan, x + cnt(w & (x - p < -U32 / 2)) * U32), np.ones(nsym, bool)),
                ("dec", np.where(sat, np.nan, x * 10.0 ** cnt(w & (x / p > 0.09) & (x / p < 0.5))), np.ones(nsym, bool))]
    out = cum.astype(np.float64).copy()
    left, st = isb.copy(), {}
    for name, c, ok in cand:
        y = np.where(rows, c, x)
        lost = np.bincount(sid, weights=(rows & np.isfinite(x) & ~np.isfinite(y)).astype(float), minlength=nsym) > 0
        good = left & ok & ~lost & (first_bad(y, False) >= len(x))
        m = rows & good[sid]
        out[m] = c[m]
        left &= ~good
        st[name] = int(good.sum())
    out[left[sid] & w & (idx >= fb[sid])] = np.nan
    st["nan"] = int(left.sum())
    return out, st


def _batch(t: pa.Table) -> tuple[pd.DataFrame, ...]:
    tms = _to_ms(t.column("time").to_numpy())
    wind = t.column("wind").to_numpy(zero_copy_only=False)
    order = np.lexsort((tms, wind))
    tms, wind = tms[order], wind[order]
    col = lambda c, s=1.0: t.column(c).to_numpy()[order] / s
    syms, sid = np.unique(wind, return_inverse=True)
    new = np.r_[True, sid[1:] != sid[:-1]]

    def lag(x):
        y = np.empty_like(x)
        y[0] = np.nan
        y[1:] = x[:-1]
        y[new] = np.nan
        return y

    price, cumvol, cumamt, cumn = col("price", 1e4), col("cumvol"), col("cumamt"), col("n")
    cumvol, fix_v = _repair_cum(cumvol, col("vol"), sid, tms)
    cumamt, fix_a = _repair_cum(cumamt, col("amt"), sid, tms)
    fix = {f"fix_{nm}_{m}": n for nm, f in (("vol", fix_v), ("amt", fix_a)) for m, n in f.items()}
    hi_d, lo_d = col("high", 1e4), col("low", 1e4)
    ap = np.column_stack([col(f"ap{i}", 1e4) for i in range(1, 11)])
    bp = np.column_stack([col(f"bp{i}", 1e4) for i in range(1, 11)])
    av = np.column_stack([col(f"av{i}") for i in range(1, 11)])
    bv = np.column_stack([col(f"bv{i}") for i in range(1, 11)])
    totbid, totask, wbid, wask = col("totbid"), col("totask"), col("wbid", 1e4), col("wask", 1e4)
    k = minute_k(tms)

    # ---- 竞价快照: 开盘 09:15~09:30 + 收盘 14:57 之后 (竞价期 买一=卖一=虚拟成交价, 一档量=虚拟成交量, 二档量=买/卖未成交量) ----
    am = ((tms >= T_AUC0) & (tms < T_OPEN)) | ((tms > T_CAUC) & (tms <= T_END))
    auc = pd.DataFrame({"symbol": syms[sid[am]], "t_ms": tms[am].astype(np.int32), "ip": ap[am, 0], "bp1": bp[am, 0],
                        "av1": av[am, 0], "bv1": bv[am, 0], "av2": av[am, 1], "bv2": bv[am, 1], "price": price[am],
                        "cumvol": cumvol[am], "cumamt": cumamt[am], "cumn": cumn[am]})

    # ---- 逐笔快照特征 (连续竞价) ----
    with np.errstate(all="ignore"):
        ok = (ap[:, 0] > 0) & (bp[:, 0] > 0) & (ap[:, 0] > bp[:, 0])
        mid = np.where(ok, (ap[:, 0] + bp[:, 0]) / 2, np.nan)
        spr = np.where(ok, (ap[:, 0] - bp[:, 0]) / mid, np.nan)
        oir1 = (bv[:, 0] - av[:, 0]) / (bv[:, 0] + av[:, 0])
        b5, a5, b10, a10 = bv[:, :5].sum(1), av[:, :5].sum(1), bv.sum(1), av.sum(1)
        oir5, oir10 = (b5 - a5) / (b5 + a5), (b10 - a10) / (b10 + a10)
        pb, pa_, qb, qa = lag(bp[:, 0]), lag(ap[:, 0]), lag(bv[:, 0]), lag(av[:, 0])
        voi = (np.where(bp[:, 0] < pb, 0, np.where(bp[:, 0] == pb, bv[:, 0] - qb, bv[:, 0]))
               - np.where(ap[:, 0] < pa_, av[:, 0], np.where(ap[:, 0] == pa_, av[:, 0] - qa, 0)))
        voi[~(ok & lag(ok.astype(float)).astype(bool))] = np.nan
        # 五档 VOI (各档按同一规则求和; 通联 VOI ≈ 其日均, 2026-11-22 加列)
        voi5 = np.zeros(len(tms))
        for i in range(5):
            pbi, pai, qbi, qai = lag(bp[:, i]), lag(ap[:, i]), lag(bv[:, i]), lag(av[:, i])
            voi5 += (np.where(bp[:, i] < pbi, 0, np.where(bp[:, i] == pbi, bv[:, i] - qbi, bv[:, i]))
                     - np.where(ap[:, i] < pai, av[:, i], np.where(ap[:, i] == pai, av[:, i] - qai, 0)))
        voi5[~(ok & lag(ok.astype(float)).astype(bool))] = np.nan
        dv, da = cumvol - lag(cumvol), cumamt - lag(cumamt)
        tp = np.where(dv > 0, da / dv, np.nan)
        mprev = lag(mid)
        mpb = tp - (mid + mprev) / 2
        es = 2 * np.abs(tp - mprev) / mprev   # 有效价差 (有成交的快照)
        dm = mid / mprev - 1
        # 分钟内最高/最低: 价格采样 ∪ 日内最高/最低刷新点 (刷新说明区间内创了新高/新低, 刷新值即区间极值)
        hnew = np.where(hi_d > lag(hi_d), hi_d, np.nan)
        lnew = np.where((lo_d < lag(lo_d)) & (lo_d > 0), lo_d, np.nan)
        pz = np.where(price > 0, price, np.nan)
        # ---- 第 4 版 (2026-11-23, 通联 A 组): 主买 / 主卖 · 吃穿档数 · 3 秒序列矩 的逐快照量 (汇总进半小时段表, 分钟表不加列) ----
        dn_ = cumn - lag(cumn)
        trade = dv > 0
        up = trade & (price >= lag(ap[:, 0]))     # 主买: 最新价 ≥ 上一张卖一 (上一张卖一为 0 = 涨停无卖盘时也记主买, 同 A 组单日验证口径)
        down = trade & (price <= lag(bp[:, 0]))   # 主卖: 最新价 ≤ 上一张买一
        vz, az, nz = np.where(trade, dv, 0.0), np.where(trade, da, 0.0), np.where(trade, dn_, 0.0)
        brk_up = np.zeros(len(tms), np.int16)
        brk_dn = np.zeros(len(tms), np.int16)
        for i in range(10):                       # 吃穿档数: 最新价越过上一张第 i 档 (该档有价) 的档数
            pai, pbi = lag(ap[:, i]), lag(bp[:, i])
            brk_up += trade & (pai > 0) & (price >= pai)
            brk_dn += trade & (pbi > 0) & (price <= pbi)
        r3 = pz / lag(pz) - 1                     # 最新价 3 秒收益 (相邻快照)
        r3l, dvl, dml = lag(r3), lag(dv), lag(dm)
    m = k >= 0
    key = sid[m].astype(np.int64) * 240 + k[m]
    s, e = _seg(key)
    g = lambda x: x[m]
    last = lambda x: g(x)[e]
    im = np.flatnonzero(m)
    pi = im[s] - 1
    pv = (pi >= 0) & (sid[np.maximum(pi, 0)] == sid[im[s]])

    def inc(x):  # 分钟增量 = 本分钟末累计 − 上一笔快照累计 (第 0 分钟相对开盘集合竞价后, 即只含连续竞价)
        return last(x) - np.where(pv, x[np.maximum(pi, 0)], 0.0)
    mins = pd.DataFrame({
        "symbol": syms[(key[s] // 240)], "k": (key[s] % 240).astype(np.int16),
        "o": g(pz)[s], "h": np.fmax(_red(g(pz), s, "max"), _red(g(hnew), s, "max")),
        "l": np.fmin(_red(g(pz), s, "min"), _red(g(lnew), s, "min")), "c": last(pz),
        "vol": inc(cumvol), "amt": inc(cumamt), "n": inc(cumn),
        "bp1": last(bp[:, 0]), "ap1": last(ap[:, 0]), "bv1": last(bv[:, 0]), "av1": last(av[:, 0]),
        "spr": _red(g(spr), s, "mean"), "oir1": _red(g(oir1), s, "mean"), "oir5": _red(g(oir5), s, "mean"), "oir10": _red(g(oir10), s, "mean"),
        "d1": _red(g(bv[:, 0] + av[:, 0]), s, "mean"), "d5": _red(g(b5 + a5), s, "mean"), "d10": _red(g(b10 + a10), s, "mean"),
        "voi": _red(g(voi), s, "sum"), "voi5": _red(g(voi5), s, "sum"), "mpb": _red(g(mpb), s, "sum"), "mpb_n": _red(g(mpb), s, "cnt"),
        "es": _red(g(es), s, "sum"),
        # 3 秒中间价收益的分钟内矩: 存 2/3/4 阶和的 2/3/4 次方根 (半精度可存), 用时再乘方还原
        "dm_n": _red(g(dm), s, "cnt"), "dm_r2": np.sqrt(_red(g(dm ** 2), s, "sum")), "dm_r3": np.cbrt(_red(g(dm ** 3), s, "sum")),
        "dm_r4": _red(g(dm ** 4), s, "sum") ** 0.25, "dm_max": _red(g(dm), s, "max"), "dm_min": _red(g(dm), s, "min"),
        "da_r2": np.sqrt(_red(g(da ** 2), s, "sum")),
        "totbid": last(totbid), "totask": last(totask), "wbid": last(wbid), "wask": last(wask),
        "n_snap": (e - s + 1).astype(np.int16)})

    # ---- 第 4 版 ①②⑤ 半小时段表: 连续竞价分钟 0~236 按 30 分钟切 8 段 (09:30 / 10:00 / 10:30 / 11:00 / 13:00 / 13:30 / 14:00 / 14:30~14:57) ----
    seg = _seg_table(syms, sid, k, pz, mid, vz, az, nz, up, down, brk_up, brk_dn, r3, r3l, dm, dml, dvl)

    # ---- 第 4 版 ④ 价位成交分布 (连续竞价分钟 0~236, 成交记在快照最新价上) ----
    cm = m & (k <= 236) & np.isfinite(pz)
    px = pd.DataFrame({"sid": sid[cm], "px": np.round(pz[cm], 3), "vol": vz[cm], "amt": az[cm], "n": nz[cm], "n_snap": 1,
                       "vol_b": (vz * up)[cm], "vol_s": (vz * down)[cm], "k": k[cm]})
    px = px.groupby(["sid", "px"], sort=True).agg(vol=("vol", "sum"), amt=("amt", "sum"), n=("n", "sum"), n_snap=("n_snap", "sum"),
                                                   vol_b=("vol_b", "sum"), vol_s=("vol_s", "sum"), k_first=("k", "min"), k_last=("k", "max")).reset_index()
    px.insert(0, "symbol", syms[px.pop("sid").to_numpy()])
    px = px.astype({"px": np.float32, "n_snap": np.int32, "k_first": np.int16, "k_last": np.int16})

    # ---- 第 4 版 ③ 成交量频谱集中度 (连续竞价; 4 种序列 × 4 种统计 × K 档) ----
    fft = _fft_table(syms, sid[cm], tms[cm], vz[cm], az[cm])

    # ---- 日内关键时点 (as-of) + 日收盘状态 ----
    key2 = sid.astype(np.int64) * 100_000_000 + tms
    ss, ee = _seg(sid)
    n_rows = (ee - ss + 1).astype(np.int32)
    # 日末状态取 15:00:30 前最后一张: 之后是盘后固定价格交易快照 (科创板 2020-05~2023-06 每天都有, 创业板个别日), 累计量从 0 重新计、深市最新价为 0
    lastw = np.maximum.reduceat(np.where(tms <= T_END, np.arange(len(tms)), -1), ss)
    ee = np.where(lastw >= ss, lastw, ee)
    day = {"symbol": syms[sid[ss]], "preclose": col("preclose", 1e4)[ee], "open": col("open", 1e4)[ee], "high": hi_d[ee], "low": lo_d[ee],
           "close": price[ee], "cumvol": cumvol[ee], "cumamt": cumamt[ee], "cumn": cumn[ee], "n_rows": n_rows}
    cont = np.flatnonzero((tms >= T_OPEN) & (price > 0))
    first = np.full(len(ss), -1)
    if len(cont):
        u, fi = np.unique(sid[cont], return_index=True)
        first[u] = cont[fi]
    day["px_first"] = np.where(first >= 0, price[np.maximum(first, 0)], np.nan)
    day["t_first"] = np.where(first >= 0, tms[np.maximum(first, 0)], -1).astype(np.int32)
    for nm, T in KEYT.items():
        q = np.searchsorted(key2, sid[ss].astype(np.int64) * 100_000_000 + T, side="right") - 1
        v = (q >= 0) & (sid[np.maximum(q, 0)] == sid[ss])
        day[f"px_{nm}"] = np.where(v, price[np.maximum(q, 0)], np.nan)
        day[f"mid_{nm}"] = np.where(v, mid[np.maximum(q, 0)], np.nan)
    day["snap_v"] = np.full(len(ss), SNAP_V, np.int8)
    return mins, auc, pd.DataFrame(day), seg, px, fft, fix


# 分钟摘要存储精度: 比例 / 收益类半精度 (约 3 位有效数字, 截面排序足够), 量价类单精度; 实测 2024-05-20 由 114 MB 压到约 50 MB
F16 = ("spr", "oir1", "oir5", "oir10", "mpb", "es", "dm_r2", "dm_r3", "dm_r4", "dm_max", "dm_min")
I16 = ("mpb_n", "dm_n", "n_snap")


def _f32(df: pd.DataFrame, keep64: tuple = ("cumvol", "cumamt")) -> pd.DataFrame:
    ty = {c: np.float32 for c in df.columns if df[c].dtype == np.float64 and c not in keep64}
    ty.update({c: np.float16 for c in F16 if c in df.columns})
    ty.update({c: np.int16 for c in I16 if c in df.columns})
    return df.astype(ty)


def write(df: pd.DataFrame, path: Path) -> None:
    """zstd 9 + 浮点列字节流拆分编码 (同等精度下比默认小约 15%), 先写临时文件再原子替换。"""
    import pyarrow.parquet as pq

    t = pa.Table.from_pandas(df, preserve_index=False)
    fl = [f.name for f in t.schema if pa.types.is_floating(f.type)]
    tmp = path.with_name(f".{path.name}.tmp")
    pq.write_table(t, tmp, compression="zstd", compression_level=9, use_dictionary=["symbol"], use_byte_stream_split=fl or False)
    tmp.replace(path)


def build(date: str, arc: Path | None = None) -> dict[str, pd.DataFrame]:
    try:
        return _build(date, arc)
    except pa.ArrowInvalid as e:
        if "Expected" not in str(e) or "columns" not in str(e):
            raise
        return _build(date, arc, norm=True)   # 沪深文件列数不一, 截前 66 列重读


def _build(date: str, arc: Path | None = None, norm: bool = False) -> dict[str, pd.DataFrame]:
    """返回 {snap_min: 分钟摘要, snap_auc: 竞价快照, snap_day: 日内关键时点, snap_seg: 半小时段表, snap_px: 价位成交分布, snap_fft: 成交量频谱集中度};
    date = YYYYMMDD; arc = 本地 7z 副本 (缺省直接读 NAS)。"""
    mins, aucs, days, segs, pxs, ffts, fix = [], [], [], [], [], [], {}
    for t in _stream(date, arc=arc, norm=norm):
        a, b, c, sg, d, f, fx = _batch(t)
        for k_, n_ in fx.items():
            fix[k_] = fix.get(k_, 0) + n_
        mins.append(_f32(a, keep64=()))
        aucs.append(_f32(b))
        days.append(c)
        segs.append(_f32(sg, keep64=SEG64))  # 价格水平和 / 量价水平交叉和留双精度 (拼价格水平相关时 nΣxy − ΣxΣy 抵消严重), 其余单精度
        pxs.append(_f32(d, keep64=("vol", "amt")))
        ffts.append(f)
    if not mins:
        raise RuntimeError(f"快照为空 {date}")
    return {"snap_min": pd.concat(mins, ignore_index=True), "snap_auc": pd.concat(aucs, ignore_index=True),
            "snap_day": _f32(pd.concat(days, ignore_index=True), keep64=("cumvol", "cumamt", "t_first")),
            "snap_seg": pd.concat(segs, ignore_index=True), "snap_px": pd.concat(pxs, ignore_index=True),
            "snap_fft": pd.concat(ffts, ignore_index=True), "_fix": fix}
