"""把波浪研究需要的行情从 AQH matrix 导出为 CSV (在 Mac 本机 .venv 下运行).

用法 (项目根目录):
    .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/export_aqh_prices.py

输出: strategy/panyue/timing/elliott_wave_weibo/exploration/data/aqh_px/<matrix前缀>__<代码>.csv
      列 = date, open, high, low, close (+ adj_factor 如有)
只读 matrix (经 MatrixAdapter), 不写任何 matrix / cache.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from quant_core.matrix.matrix_query import MatrixAdapter  # noqa: E402

OUT = Path(__file__).resolve().parent / 'data' / 'aqh_px'
OUT.mkdir(parents=True, exist_ok=True)

# (组名, {字段: matrix 名}, 想要的代码片段)
GROUPS = [
    ('wind_idx', {
        'open': 'wind_cn_eq_index_mktinfo_1d_s_dq_open', 'high': 'wind_cn_eq_index_mktinfo_1d_s_dq_high',
        'low': 'wind_cn_eq_index_mktinfo_1d_s_dq_low', 'close': 'wind_cn_eq_index_1d_s_dq_close'},
     ['000001.SH', '000688.SH', '399006.SZ', '000300.SH', '399001.SZ', '000905.SH', '000016.SH']),
    ('fmp_bench', {
        'open': 'fmp_global_benchmark_eod_1d_open', 'high': 'fmp_global_benchmark_eod_1d_high',
        'low': 'fmp_global_benchmark_eod_1d_low', 'close': 'fmp_global_benchmark_eod_1d_close'},
     ['^GSPC', '^IXIC', '^NDX', '^DJI', '^HSI', '^N225', '^KS11', '^SOX', 'SOXX', '^HSTECH']),
    ('gild_us', {
        'open': 'gild_us_eq_stock_1d_open', 'high': 'gild_us_eq_stock_1d_high',
        'low': 'gild_us_eq_stock_1d_low', 'close': 'gild_us_eq_stock_1d_close',
        'adj_factor': 'gild_us_eq_stock_1d_adj_factor'},
     ['NVDA', 'AAPL', 'TSLA', 'MSFT', 'GOOGL', 'AMZN', 'META', 'INTC', 'AMD', 'MU', 'SNDK', 'NBIS', 'PLTR',
      'MSTR', 'CRCL', 'ARM', 'MRVL', 'ZM', 'BE', 'DELL', 'IBM', 'LITE', 'TEM', 'MRNA', 'GLW', 'MP', 'ISRG',
      'AVGO', 'TSM', 'ORCL', 'COIN', 'SMCI', 'CRWV', 'ASML', 'NVO', 'GILD', 'LLY', 'BIDU', 'PDD']),
    ('rq_fut', {'close': 'ricequant_cn_fut_index_continuous_1d_close'},
     ['AU', 'AG', 'SC', 'CU']),
]


def pick_cols(cols: list[str], wanted: list[str]) -> dict[str, str]:
    """代码 → matrix 列名; 先精确, 再按 '代码.' 前缀 / 词边界匹配."""
    out = {}
    for w in wanted:
        if w in cols:
            out[w] = w
            continue
        rx = re.compile(r'(^|[^A-Za-z0-9])' + re.escape(w) + r'([^A-Za-z0-9]|$)', re.I)
        hit = [c for c in cols if rx.search(str(c))]
        if hit:
            out[w] = sorted(hit, key=len)[0]
    return out


def main():
    ma = MatrixAdapter()
    report = []
    for grp, fields, wanted in GROUPS:
        try:
            cols = [str(c) for c in ma.list_columns(fields['close'])]
        except Exception as e:  # noqa: BLE001
            report.append(f'[{grp}] list_columns 失败: {e}')
            continue
        m = pick_cols(cols, wanted)
        miss = [w for w in wanted if w not in m]
        report.append(f'[{grp}] 匹配 {len(m)}/{len(wanted)}; 缺: {miss}; 列样例: {cols[:8]}')
        if not m:
            continue
        frames = {}
        for f, name in fields.items():
            try:
                df = ma.get_matrix(name, columns=list(set(m.values())), warn_stale=False)
            except Exception as e:  # noqa: BLE001
                report.append(f'  {name} 读取失败: {e}')
                continue
            if isinstance(df.index, pd.MultiIndex):  # (ann_date, biz_date) → 取 biz_date
                df = df.groupby(level=-1).last()
            frames[f] = df
        for code, col in m.items():
            parts = {f: d[col] for f, d in frames.items() if col in d.columns}
            if 'close' not in parts:
                continue
            out = pd.DataFrame(parts).dropna(subset=['close'])
            out.index.name = 'date'
            fn = OUT / f'{grp}__{re.sub(r"[^A-Za-z0-9.]+", "_", code)}.csv'
            out.to_csv(fn)
            report.append(f'  {code} ← {col}: {len(out)} 行 {out.index.min()} ~ {out.index.max()}')
    (OUT / '_export_report.txt').write_text('\n'.join(report), encoding='utf-8')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
