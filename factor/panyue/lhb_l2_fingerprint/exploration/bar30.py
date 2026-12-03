"""半小时行情的试验缓存 (SPEC §4.20 一)。

★ 数据妥协 (用户 2026-11-17 明确允许): 正式的半小时行情 matrix (`ricequant_cn_cs_quote_30m_{high,open,low,close,amount,avgprice}_slot{0..7}`, 48 张)
  必须全量扫 22 年的 1 分钟行情, 当时机器被 AlchemistLevel2 的数据审计占用。这里只算试验要用的 2022–2024 三个年度文件,
  **直接调用该 matrix 类自己的聚合函数** (配方完全相同), 结果放试验缓存, 不进 matrix 池。机器空闲后应正式建表, 本脚本随之退役, 消费改走 MatrixAdapter。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/bar30.py 2022 2023 2024
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/bar30/bar30_<年>.parquet  (date, secu_code, slot 0–7, high, open, low, close, amount, avgprice)
时段: slot b = 固定交易时钟的第 b 个半小时, 右闭 —— (09:30,10:00] … (14:30,15:00]; 最后一段含收盘集合竞价 (第一层的最后一块只到 14:57)。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from matrix.ricequant.cn_eq_stock_quote_1m_agg import _quote30m_from_year_file  # noqa: E402

RAW = Path(".data/raw/ricequant/cn_cs_quote_1m")
OUT = Path("logs/runs/lhb_l2_trial/bar30")


def build(year: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"bar30_{year}.parquet"
    if f.exists():
        print(f"{year}: 已有, 跳过", flush=True)
        return
    t0 = time.time()
    df = _quote30m_from_year_file(RAW / f"{year}.parquet")
    df.to_parquet(f.with_suffix(".tmp"), index=False)
    f.with_suffix(".tmp").replace(f)
    print(f"{year}: {len(df)} 行, {df['date'].nunique()} 天, {df['secu_code'].nunique()} 只, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    for y in sys.argv[1:]:
        build(y)
