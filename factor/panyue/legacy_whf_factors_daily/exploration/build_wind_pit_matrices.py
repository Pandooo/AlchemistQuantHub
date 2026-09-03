"""
构建 Wind 业绩预告/快报/正式财报 PIT matrix

来源:
  - .data/raw/wind/cn_eq_stock_profitnotice/  (AShareProfitNotice)
  - .data/raw/wind/cn_eq_stock_profitexpress/  (AShareProfitExpress)
  - .data/raw/wind/cn_eq_stock_fininfo/is/MRQ/ (AShareIncome, statement_type=408001000)

PIT 规则:
  - 预告/快报: 天然 PIT (每条记录对应一次公告)
  - 正式报表: 仅取 statement_type=408001000 (原始合并报表, 首次公告版本)
    408004000=调整后 会引入后验信息, 不用于 PIT matrix

输出 matrix:
  MultiIndex(ann_date, biz_date), columns=stock codes, values=financial values

单位统一为 元。预告表原始单位为万元, 构建时 ×10000 转换。
"""

import glob
import os
import sys

import numpy as np
import pandas as pd

PROJECT_ROOT = '/Users/panyue/Projects/AlchemistQuantHub'
DATA_ROOT = os.path.join(PROJECT_ROOT, '.data')
RAW_ROOT = os.path.join(DATA_ROOT, 'raw', 'wind')
MATRIX_ROOT = os.path.join(DATA_ROOT, 'matrix')


def load_all_parquets(subdir, columns=None):
    pattern = os.path.join(RAW_ROOT, subdir, '*.parquet')
    files = sorted(glob.glob(pattern))
    if not files:
        raise FileNotFoundError(f"No parquet files in {os.path.join(RAW_ROOT, subdir)}")
    frames = []
    for f in files:
        if f.endswith('.bak'):
            continue
        df = pd.read_parquet(f, columns=columns)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def build_pit_matrix(df, ann_col, biz_col, symbol_col, value_col):
    """
    Build a PIT matrix with MultiIndex(ann_date, biz_date).

    For each (ann_date, biz_date, symbol), if multiple records exist,
    keep the last one (sorted by ann_date within group).
    """
    work = df[[ann_col, biz_col, symbol_col, value_col]].copy()
    work = work.dropna(subset=[ann_col, biz_col, symbol_col, value_col])

    work[ann_col] = pd.to_datetime(work[ann_col], format='%Y%m%d', errors='coerce')
    work[biz_col] = pd.to_datetime(work[biz_col], format='%Y%m%d', errors='coerce')
    work = work.dropna(subset=[ann_col, biz_col])

    work = work.sort_values([ann_col, biz_col, symbol_col])
    work = work.drop_duplicates(subset=[ann_col, biz_col, symbol_col], keep='last')

    pivot = work.pivot_table(
        index=[ann_col, biz_col],
        columns=symbol_col,
        values=value_col,
        aggfunc='last',
    )
    pivot.index.names = ['ann_date', 'biz_date']
    pivot.columns.name = None
    pivot = pivot.sort_index()
    return pivot.astype('float32')


def write_matrix(df, name, md_content):
    pq_path = os.path.join(MATRIX_ROOT, f'{name}.parquet')
    md_path = os.path.join(MATRIX_ROOT, f'{name}.md')
    df.to_parquet(pq_path, engine='pyarrow', compression='zstd')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    print(f"  wrote {name}: shape={df.shape}, "
          f"non-null={df.notna().sum().sum()}, "
          f"avg/row={df.notna().sum(axis=1).mean():.1f}")


def build_notice_matrices():
    """预告: netprofitmin, net_parent_firm"""
    print("Loading profitnotice raw...")
    cols = ['wind_code', 's_profitnotice_firstanndate', 's_profitnotice_period',
            's_profitnotice_netprofitmin', 's_profitnotice_netprofitmax',
            's_profitnotice_net_parent_firm']
    df = load_all_parquets('cn_eq_stock_profitnotice', columns=cols)
    print(f"  {len(df)} rows loaded")

    # --- netprofitmin: NVL(min, max) × 10000 ---
    df['np_min_coalesced'] = df['s_profitnotice_netprofitmin'].fillna(
        df['s_profitnotice_netprofitmax']
    )
    df['np_min_yuan'] = df['np_min_coalesced'] * 10000  # 万元 → 元

    # Filter: ann_date - biz_date >= -90 days (same as WHF)
    ann = pd.to_datetime(df['s_profitnotice_firstanndate'], format='%Y%m%d', errors='coerce')
    biz = pd.to_datetime(df['s_profitnotice_period'], format='%Y%m%d', errors='coerce')
    mask = (ann - biz) >= pd.Timedelta(days=-90)
    df_filtered = df[mask & ann.notna() & biz.notna()].copy()
    print(f"  after -90d filter: {len(df_filtered)} rows")

    # Build netprofitmin matrix
    m1 = build_pit_matrix(
        df_filtered,
        's_profitnotice_firstanndate', 's_profitnotice_period',
        'wind_code', 'np_min_yuan',
    )
    write_matrix(m1, 'wind_cn_eq_stock_profitnotice_pit_netprofitmin', f"""\
# wind_cn_eq_stock_profitnotice_pit_netprofitmin

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitNotice
- matrix 类型: factor (衍生式, 多字段合并)
- 数据变形描述: NVL(s_profitnotice_netprofitmin, s_profitnotice_netprofitmax) × 10000 (万元→元); PIT ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; 过滤 ann-biz >= -90d
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: 从 Wind raw 重建, 替代旧 event_netprofitmin)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period, s_profitnotice_netprofitmin, s_profitnotice_netprofitmax
- 提取片段: NVL(netprofitmin, netprofitmax) × 10000; ann-biz >= -90d

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告净利下限 (PIT)
- 时间范围: {m1.index.get_level_values(1).min().strftime('%Y-%m-%d')} - {m1.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 复权方式: 不复权
- 频率: event/report_period
- 单位: **元** (原始万元已 ×10000)
- 已知局限: 预告数据稀疏 (平均每行 ~{m1.notna().sum(axis=1).mean():.0f} 只股票有值); WHF 的 NoticeNPMin 还混合了快报+正式财报, 本 matrix 仅预告单源

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_eq_stock_forecast_object10_eprofitfloor|gild forecast eprofitfloor]]: Gild 业绩预告预计净利下限
- [[raw/ricequant/cn_cs_forecast/README|RQ cn_cs_forecast]]: RQ 业绩预告

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_pit_net_parent_firm|pit_net_parent_firm]]: 预告归母净利 (调整后口径)
""")

    # --- net_parent_firm × 10000 ---
    df_filtered['npf_yuan'] = df_filtered['s_profitnotice_net_parent_firm'] * 10000

    m2 = build_pit_matrix(
        df_filtered,
        's_profitnotice_firstanndate', 's_profitnotice_period',
        'wind_code', 'npf_yuan',
    )
    write_matrix(m2, 'wind_cn_eq_stock_profitnotice_pit_net_parent_firm', f"""\
# wind_cn_eq_stock_profitnotice_pit_net_parent_firm

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitNotice
- matrix 类型: factor (衍生式)
- 数据变形描述: s_profitnotice_net_parent_firm × 10000 (万元→元); PIT ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; 过滤 ann-biz >= -90d
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period, s_profitnotice_net_parent_firm
- 提取片段: net_parent_firm × 10000; ann-biz >= -90d

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告归母净利润 (PIT)
- 时间范围: {m2.index.get_level_values(1).min().strftime('%Y-%m-%d')} - {m2.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元** (原始万元已 ×10000)
- 已知局限: 同 netprofitmin

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待补充)
### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|pit_netprofitmin]]: 预告净利下限
""")


def build_express_matrices():
    """快报: net_profit, oper_rev"""
    print("Loading profitexpress raw...")
    cols = ['wind_code', 'actual_ann_dt', 'ann_dt', 'report_period',
            'net_profit_excl_min_int_inc', 'oper_rev', 'oper_profit']
    df = load_all_parquets('cn_eq_stock_profitexpress', columns=cols)
    print(f"  {len(df)} rows loaded")

    # Use actual_ann_dt, fallback to ann_dt
    df['eff_ann_dt'] = df['actual_ann_dt'].fillna(df['ann_dt'])

    for field, short_name, desc in [
        ('net_profit_excl_min_int_inc', 'net_profit', '归母净利润'),
        ('oper_rev', 'oper_rev', '营业收入'),
        ('oper_profit', 'oper_profit', '营业利润'),
    ]:
        m = build_pit_matrix(df, 'eff_ann_dt', 'report_period', 'wind_code', field)
        name = f'wind_cn_eq_stock_profitexpress_pit_{short_name}'
        write_matrix(m, name, f"""\
# {name}

> 上游: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitExpress
- matrix 类型: factor (衍生式)
- 数据变形描述: PIT ann=actual_ann_dt (fallback ann_dt), biz=report_period, field={field}
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]
- raw 字段: wind_code, actual_ann_dt, ann_dt, report_period, {field}
- 提取片段: ann=NVL(actual_ann_dt, ann_dt); pivot {field}

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩快报{desc} (PIT)
- 时间范围: {m.index.get_level_values(1).min().strftime('%Y-%m-%d')} - {m.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元**
- 已知局限: 快报覆盖面 <30% 上市公司; 早期年份覆盖更少

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- Gild express: [[matrix/gild_cn_eq_stock_express_event_npparentcompanyowners|gild express NP]] / [[matrix/gild_cn_eq_stock_express_event_operatingrevenue|gild express OR]]
- RQ performance: [[raw/ricequant/cn_cs_performance/README|RQ cn_cs_performance]]
### 4.2 同源其他可替代
- (同表其他字段)
""")


def build_fininfo_pit_matrices():
    """正式财报 IS: PIT 口径 (statement_type=408001000)"""
    print("Loading fininfo IS MRQ raw (statement_type=408001000)...")
    pattern = os.path.join(RAW_ROOT, 'cn_eq_stock_fininfo', 'is', 'MRQ', '*.parquet')
    files = sorted(glob.glob(pattern))
    frames = []
    for f in files:
        df = pd.read_parquet(f, columns=[
            'wind_code', 'actual_ann_dt', 'ann_dt', 'report_period',
            'statement_type', 'net_profit_excl_min_int_inc', 'oper_rev',
        ])
        # PIT: 仅取原始合并报表 (首次公告版本)
        df = df[df['statement_type'] == '408001000']
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    print(f"  {len(df)} rows loaded (408001000 only)")

    # Use actual_ann_dt as PIT anchor
    # actual_ann_dt is string in this dataset
    df['eff_ann_dt'] = df['actual_ann_dt']

    for field, short_name, desc in [
        ('net_profit_excl_min_int_inc', 'net_profit', '归母净利润'),
        ('oper_rev', 'oper_rev', '营业收入'),
    ]:
        m = build_pit_matrix(df, 'eff_ann_dt', 'report_period', 'wind_code', field)
        name = f'wind_cn_eq_stock_fininfo_is_pit_{short_name}'
        write_matrix(m, name, f"""\
# {name}

> 上游: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS]]

## 1. 来源信息
- matrix 来源: wind.AShareIncome (MRQ)
- matrix 类型: factor (衍生式, statement_type 过滤)
- 数据变形描述: PIT: statement_type=408001000 (原始合并报表, 首次公告); ann=actual_ann_dt, biz=report_period, field={field}
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS MRQ]]
- raw 字段: wind_code, actual_ann_dt, report_period, statement_type, {field}
- 提取片段: WHERE statement_type='408001000'; pivot {field}

## 3. 使用限制 + 数据局限
- 适用范围: A 股正式财报{desc} (PIT, 仅原始口径)
- 时间范围: {m.index.get_level_values(1).min().strftime('%Y-%m-%d')} - {m.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元**
- statement_type: **408001000** (原始合并报表, PIT 安全)
  - 不含 408004000 (调整后, 非 PIT)
  - 不含 408005000 (更正前)
- 已知局限: Wind 可能合并修正报告到历史, 导致 408001000 也可能含后验修正; 严格 PIT 应使用 RQ PIT 全版本

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin ALL]]: RQ 正式财报 PIT 全版本 (优先源)
### 4.2 同源其他可替代
- 其他 statement_type 口径 (408004000 调整后, 408050000 调整前)
""")


def main():
    print("=" * 60)
    print("  Building Wind PIT matrices from raw data")
    print("=" * 60)
    print()

    build_notice_matrices()
    print()
    build_express_matrices()
    print()
    build_fininfo_pit_matrices()

    print()
    print("Done. New matrices in .data/matrix/wind_cn_eq_stock_*_pit_*")


if __name__ == '__main__':
    main()
