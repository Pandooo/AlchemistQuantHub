"""
构建 WHF 风格三表合并 PIT matrix (source_type: factor)

WHF 的 NoticeNPMin / ExpressOR 并非单源, 而是 concat(预告+快报+正式) 后按
statement_type 优先级排序, 再做 PIT 日切。本脚本在 matrix 层复现这一逻辑:

  读入已有 PIT matrix → stack 到 long → 赋 priority → concat →
  同 (ann_date, biz_date, stock) 按 priority 去重 → unstack 回 matrix

正式财报使用 OA merged 版本 (Original+Adjusted get_data() 合并),
由 build_formal_oa_merge.py 构建。

WHF 优先级 (ascending, keep='last' = 最高优先级生效):
  notice(-1) < express(0) < formal_OA(2)
  → 同日同期: 正式 > 快报 > 预告
  → 不同日:   PIT MultiIndex 自然处理 (晚公告的 ann_date 行在 PIT 切片中胜出)

依赖 matrix:
  - wind_cn_eq_stock_profitnotice_pit_netprofitmin           (raw_direct)
  - wind_cn_eq_stock_profitexpress_pit_net_profit            (raw_direct)
  - wind_cn_eq_stock_profitexpress_pit_oper_rev              (raw_direct)
  - wind_cn_eq_stock_fininfo_is_oa_pit_net_profit            (factor, OA merged)
  - wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev              (factor, OA merged)

输出 matrix (factor):
  - wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit  (三合一: 预告NP + 快报NP + 正式NP_OA)
  - wind_cn_eq_stock_finexpress_oa_pit_oper_rev          (二合一: 快报OR + 正式OR_OA)
  - wind_cn_eq_stock_finexpress_oa_pit_net_profit        (二合一: 快报NP + 正式NP_OA)
"""

import os
import sys
import time

import numpy as np
import pandas as pd

MATRIX_DIR = '/Users/panyue/Projects/AlchemistQuantHub/.data/matrix'


def load_matrix(name):
    path = os.path.join(MATRIX_DIR, f'{name}.parquet')
    if not os.path.exists(path):
        raise FileNotFoundError(f"Matrix not found: {path}")
    df = pd.read_parquet(path)
    df.index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(df.index.get_level_values(0)),
         pd.to_datetime(df.index.get_level_values(1))],
        names=['ann_date', 'biz_date'],
    )
    df = df.apply(pd.to_numeric, errors='coerce').astype('float64')
    return df


def matrix_to_long(mat, priority):
    """Stack matrix to long format: (ann_date, biz_date, stock, value, priority)."""
    s = mat.stack(dropna=True)
    s.name = 'value'
    df = s.reset_index()
    df.columns = ['ann_date', 'biz_date', 'stock', 'value']
    df['priority'] = priority
    return df


def combine_matrices_whf(source_list):
    """
    Combine multiple PIT matrices following WHF priority logic.

    source_list: [(matrix_df, priority_int), ...]
        priority ascending: higher number = higher priority (wins ties)

    Returns: combined MultiIndex(ann_date, biz_date) matrix
    """
    t0 = time.time()
    parts = []
    for mat, pri in source_list:
        long = matrix_to_long(mat, pri)
        parts.append(long)
        print(f"    source priority={pri}: {len(long):,} non-null entries")

    combined = pd.concat(parts, ignore_index=True)
    print(f"  total entries: {len(combined):,}")

    # WHF: sort by [stock, biz_date, ann_date, priority], keep='last'
    # For same (stock, biz_date, ann_date): highest priority wins
    # For same (stock, biz_date) with different ann_dates: both kept (PIT resolves)
    combined = combined.sort_values(['stock', 'biz_date', 'ann_date', 'priority'])
    combined = combined.drop_duplicates(
        subset=['ann_date', 'biz_date', 'stock'], keep='last'
    )
    print(f"  after dedup: {len(combined):,} entries")

    # Pivot back to matrix
    pivot = combined.pivot_table(
        index=['ann_date', 'biz_date'],
        columns='stock',
        values='value',
        aggfunc='last',
    )
    pivot.columns.name = None
    pivot = pivot.sort_index().astype('float32')
    print(f"  matrix shape: {pivot.shape}, built in {time.time()-t0:.1f}s")
    return pivot


def write_matrix(df, name, md_content):
    pq_path = os.path.join(MATRIX_DIR, f'{name}.parquet')
    md_path = os.path.join(MATRIX_DIR, f'{name}.md')
    df.to_parquet(pq_path, engine='pyarrow', compression='zstd')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    print(f"  wrote {name}: shape={df.shape}, "
          f"non-null={df.notna().sum().sum():,}, "
          f"avg/row={df.notna().sum(axis=1).mean():.1f}")


def build_whf_notice_np_min_oa():
    """
    WHF NoticeNPMin (OA merged): 预告NP + 快报NP + 正式NP(OA)

    Priority (WHF get_notice_data + get_express_data mapping):
      notice  → -1
      express →  0
      formal_OA (get_data merged) → 2
    """
    print("\n=== Building wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit ===")
    notice = load_matrix('wind_cn_eq_stock_profitnotice_pit_netprofitmin')
    express = load_matrix('wind_cn_eq_stock_profitexpress_pit_net_profit')
    formal_oa = load_matrix('wind_cn_eq_stock_fininfo_is_oa_pit_net_profit')

    print(f"  notice:    {notice.shape}")
    print(f"  express:   {express.shape}")
    print(f"  formal_oa: {formal_oa.shape}")

    combined = combine_matrices_whf([
        (notice, -1),      # 预告: lowest priority
        (express, 0),      # 快报
        (formal_oa, 2),    # 正式 OA merged
    ])

    write_matrix(combined, 'wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit', f"""\
# wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit

> 上游: [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|notice NP]] · \
[[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] · \
[[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit|formal NP OA]]

## 1. 来源信息
- matrix 来源: notice + express + formal_OA 三源合并
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_notice_data() + get_data() OA 合并的 matrix 层完整复现 — \
concat(预告NP, 快报NP, 正式NP_OA), 按 statement_type 优先级去重 \
(同 ann_date+biz_date+stock: formal_OA>express>notice)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|notice NP]] (priority=-1)
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit|formal NP OA]] (priority=2)
- 合并逻辑: stack→concat→sort(stock,biz,ann,priority)→dedup(ann,biz,stock,keep=last)→unstack
- WHF 参考: dumper_FileSync_AShare.py get_notice_data() + financial_statement.py get_data()

## 3. 使用限制 + 数据局限
- 适用范围: WHF NoticeNPMin 因子的归母净利数据源 (OA 合并口径)
- 时间范围: {combined.index.get_level_values(1).min().strftime('%Y-%m-%d')} \
- {combined.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元**

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company|RQ formal NP]] + \
[[matrix/ricequant_cn_eq_stock_forecast_event_forecast_np_floor|RQ forecast NP]]: RQ 等价组合
### 4.2 同源非 OA
- [[matrix/wind_cn_eq_stock_finnoticeexpress_pit_net_profit|Original-only 版本]] (仅 408001000)
""")
    return combined


def build_whf_express_np_oa():
    """
    WHF ExpressNP (OA merged): 快报NP + 正式NP(OA)

    Priority (WHF get_express_data mapping):
      express → 0
      formal_OA (get_data merged) → 2
    """
    print("\n=== Building wind_cn_eq_stock_finexpress_oa_pit_net_profit ===")
    express = load_matrix('wind_cn_eq_stock_profitexpress_pit_net_profit')
    formal_oa = load_matrix('wind_cn_eq_stock_fininfo_is_oa_pit_net_profit')

    print(f"  express:   {express.shape}")
    print(f"  formal_oa: {formal_oa.shape}")

    combined = combine_matrices_whf([
        (express, 0),      # 快报
        (formal_oa, 2),    # 正式 OA merged
    ])

    write_matrix(combined, 'wind_cn_eq_stock_finexpress_oa_pit_net_profit', f"""\
# wind_cn_eq_stock_finexpress_oa_pit_net_profit

> 上游: [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] · \
[[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit|formal NP OA]]

## 1. 来源信息
- matrix 来源: express + formal_OA 二源合并
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_express_data() + get_data() OA 合并的 matrix 层复现
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit|formal NP OA]] (priority=2)

## 3. 使用限制 + 数据局限
- 适用范围: WHF ExpressNP OA 口径
- 时间范围: {combined.index.get_level_values(1).min().strftime('%Y-%m-%d')} \
- {combined.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元**

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit|finnoticeexpress OA]]: 含预告的三合一版本
### 4.2 非 OA
- [[matrix/wind_cn_eq_stock_finexpress_pit_net_profit|Original-only 版本]]
""")
    return combined


def build_whf_express_or_oa():
    """
    WHF ExpressOR (OA merged): 快报OR + 正式OR(OA)

    Priority (WHF get_express_data mapping):
      express → 0
      formal_OA (get_data merged) → 2
    """
    print("\n=== Building wind_cn_eq_stock_finexpress_oa_pit_oper_rev ===")
    express = load_matrix('wind_cn_eq_stock_profitexpress_pit_oper_rev')
    formal_oa = load_matrix('wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev')

    print(f"  express:   {express.shape}")
    print(f"  formal_oa: {formal_oa.shape}")

    combined = combine_matrices_whf([
        (express, 0),      # 快报
        (formal_oa, 2),    # 正式 OA merged
    ])

    write_matrix(combined, 'wind_cn_eq_stock_finexpress_oa_pit_oper_rev', f"""\
# wind_cn_eq_stock_finexpress_oa_pit_oper_rev

> 上游: [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_rev|express OR]] · \
[[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev|formal OR OA]]

## 1. 来源信息
- matrix 来源: express + formal_OA 二源合并
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_express_data('OPER_REV') + get_data() OA 合并的 matrix 层复现
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_rev|express OR]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev|formal OR OA]] (priority=2)

## 3. 使用限制 + 数据局限
- 适用范围: WHF ExpressOR OA 口径
- 时间范围: {combined.index.get_level_values(1).min().strftime('%Y-%m-%d')} \
- {combined.index.get_level_values(1).max().strftime('%Y-%m-%d')}
- 单位: **元**

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/ricequant_cn_eq_stock_fin_is_all_operating_revenue|RQ formal OR]] + \
[[matrix/ricequant_cn_eq_stock_performance_event_operating_revenue|RQ express OR]]
### 4.2 非 OA
- [[matrix/wind_cn_eq_stock_finexpress_pit_oper_rev|Original-only 版本]]
""")
    return combined


def main():
    print("=" * 60)
    print("  Building WHF-style combined PIT matrices (OA formal)")
    print("  Deps: notice/express raw_direct + formal_OA merged")
    print("=" * 60)

    build_whf_notice_np_min_oa()
    build_whf_express_np_oa()
    build_whf_express_or_oa()

    print("\n" + "=" * 60)
    print("  Done. New factor matrices (OA version):")
    print("    wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit")
    print("    wind_cn_eq_stock_finexpress_oa_pit_net_profit")
    print("    wind_cn_eq_stock_finexpress_oa_pit_oper_rev")
    print("=" * 60)


if __name__ == '__main__':
    main()
