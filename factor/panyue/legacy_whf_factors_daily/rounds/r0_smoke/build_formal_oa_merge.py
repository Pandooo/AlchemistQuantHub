"""
构建 WHF get_data() 风格 Original/Adjusted 合并正式财报 PIT matrix

WHF financial_statement.py get_data() 逻辑:
  1. 取 Original (408001000+408005000) 的 PIT Q0
  2. 取 Adjusted (408004000+408050000) 的 PIT Q0
  3. 默认用 Adjusted, 满足以下任一条件时 fallback 到 Original:
     - Flag1: Q0 report_period 不同 (Original 有更新期)
     - Flag2: Adjusted 值为 NaN
     - Flag3: Original ann_date > Adjusted ann_date (Original 更新鲜)
     (Flag4 仅 Notice/Express, formal 不适用)

Matrix 层实现原理:
  PIT slice 天然处理 Flag1 和 Flag3:
  - Flag1: 不同 biz_date 的条目共存, Q0 选最大 biz_date, 来自更及时的源
  - Flag3: 不同 ann_date 的同 biz_date 条目, PIT slice 取最晚 ann_date
  同 (ann_date, biz_date, stock) 时: Adjusted 优先 (priority 更高),
  除非 Adjusted 为 NaN → 用 Original (Flag2)

输入: raw parquet (.data/raw/wind/cn_eq_stock_fininfo/is/MRQ/)
输出:
  - wind_cn_eq_stock_fininfo_is_original_pit_net_profit   (408001000+408005000)
  - wind_cn_eq_stock_fininfo_is_adjusted_pit_net_profit   (408004000+408050000)
  - wind_cn_eq_stock_fininfo_is_oa_pit_net_profit         (get_data merged)
  - wind_cn_eq_stock_fininfo_is_original_pit_oper_rev
  - wind_cn_eq_stock_fininfo_is_adjusted_pit_oper_rev
  - wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev
"""

import os
import glob
import time

import numpy as np
import pandas as pd

RAW_DIR = '/Users/panyue/Projects/AlchemistQuantHub/.data/raw/wind/cn_eq_stock_fininfo/is/MRQ'
MATRIX_DIR = '/Users/panyue/Projects/AlchemistQuantHub/.data/matrix'

ORIGINAL_TYPES = ['408001000', '408005000']
ADJUSTED_TYPES = ['408004000', '408050000']

FIELDS = {
    'net_profit': 'net_profit_excl_min_int_inc',
    'oper_rev': 'oper_rev',
}


def load_raw_all_years(field_col):
    """Load all years of raw IS data, filtered to OA statement_types."""
    files = sorted(glob.glob(os.path.join(RAW_DIR, '*.parquet')))
    all_types = ORIGINAL_TYPES + ADJUSTED_TYPES
    cols = ['wind_code', 'actual_ann_dt', 'report_period', 'statement_type', field_col]
    dfs = []
    for f in files:
        df = pd.read_parquet(f, columns=cols)
        df = df[df['statement_type'].isin(all_types)]
        df = df.dropna(subset=['actual_ann_dt', 'report_period'])
        dfs.append(df)
    raw = pd.concat(dfs, ignore_index=True)
    raw['ann_date'] = pd.to_datetime(raw['actual_ann_dt'], format='%Y%m%d', errors='coerce')
    raw['biz_date'] = pd.to_datetime(raw['report_period'], format='%Y%m%d', errors='coerce')
    raw = raw.dropna(subset=['ann_date', 'biz_date'])
    raw['value'] = pd.to_numeric(raw[field_col], errors='coerce')
    raw['stock'] = raw['wind_code']
    raw['st'] = raw['statement_type']
    return raw[['ann_date', 'biz_date', 'stock', 'value', 'st']]


def build_group_long(raw, type_list):
    """
    Build long-form entries for a statement_type group.
    Within group: higher statement_type wins (WHF sort ascending + keep='last').
    Drop NaN values after dedup.
    """
    grp = raw[raw['st'].isin(type_list)].copy()
    grp = grp.sort_values(['stock', 'biz_date', 'ann_date', 'st'])
    grp = grp.drop_duplicates(subset=['ann_date', 'biz_date', 'stock'], keep='last')
    grp = grp.dropna(subset=['value'])
    return grp[['ann_date', 'biz_date', 'stock', 'value']]


def build_oa_merged(orig_long, adj_long):
    """
    Implement WHF get_data() OA merge at matrix long-form level.

    For same (ann_date, biz_date, stock):
      - Adjusted wins unless its value is NaN → Flag2 handled by dropna in build_group_long
      - Both have values → Adjusted priority (assign higher priority)
    For different ann_dates on same (biz_date, stock):
      - Both entries kept. PIT slice naturally picks later ann_date (Flag3).
      - Different biz_dates between sources at any T → Q0 picks max biz_date (Flag1).
    """
    orig_long = orig_long.copy()
    adj_long = adj_long.copy()
    orig_long['priority'] = 0
    adj_long['priority'] = 1

    combined = pd.concat([orig_long, adj_long], ignore_index=True)
    combined = combined.sort_values(['stock', 'biz_date', 'ann_date', 'priority'])
    combined = combined.drop_duplicates(
        subset=['ann_date', 'biz_date', 'stock'], keep='last'
    )
    return combined[['ann_date', 'biz_date', 'stock', 'value']]


def long_to_matrix(long_df):
    """Pivot long-form to PIT MultiIndex matrix."""
    pivot = long_df.pivot_table(
        index=['ann_date', 'biz_date'],
        columns='stock',
        values='value',
        aggfunc='last',
    )
    pivot.columns.name = None
    pivot = pivot.sort_index().astype('float32')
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


def build_for_field(field_key, field_col):
    print(f"\n{'='*60}")
    print(f"  Building OA merged matrices for: {field_key} ({field_col})")
    print(f"{'='*60}")

    t0 = time.time()
    raw = load_raw_all_years(field_col)
    print(f"  raw loaded: {len(raw):,} rows in {time.time()-t0:.1f}s")
    print(f"  by statement_type: {raw['st'].value_counts().sort_index().to_dict()}")

    orig_long = build_group_long(raw, ORIGINAL_TYPES)
    adj_long = build_group_long(raw, ADJUSTED_TYPES)
    print(f"  Original entries: {len(orig_long):,}")
    print(f"  Adjusted entries: {len(adj_long):,}")

    merged_long = build_oa_merged(orig_long, adj_long)
    print(f"  OA merged entries: {len(merged_long):,}")

    orig_mat = long_to_matrix(orig_long)
    adj_mat = long_to_matrix(adj_long)
    merged_mat = long_to_matrix(merged_long)

    print(f"\n  Original matrix: {orig_mat.shape}")
    print(f"  Adjusted matrix: {adj_mat.shape}")
    print(f"  OA merged matrix: {merged_mat.shape}")

    biz_min = merged_mat.index.get_level_values(1).min().strftime('%Y-%m-%d')
    biz_max = merged_mat.index.get_level_values(1).max().strftime('%Y-%m-%d')

    write_matrix(orig_mat, f'wind_cn_eq_stock_fininfo_is_original_pit_{field_key}', f"""\
# wind_cn_eq_stock_fininfo_is_original_pit_{field_key}

> 上游: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS]]

## 1. 来源信息
- matrix 来源: wind.AShareIncomeStatement (MRQ)
- matrix 类型: **raw_direct** (statement_type 过滤)
- source_type: raw_direct
- 数据变形描述: statement_type in (408001000, 408005000) → Original 合并; \
同 (ann_date, biz_date, stock) 内 408005000 优先
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS MRQ]]
- raw 字段: wind_code, actual_ann_dt, report_period, statement_type, {field_col}
- 提取片段: WHERE statement_type IN ('408001000','408005000')

## 3. 使用限制 + 数据局限
- 适用范围: WHF get_data() 中的 Original 侧 (name, 非 name+'Adjusted')
- 时间范围: {biz_min} - {biz_max}
- 单位: **元**
- statement_type: 408001000 (原始合并) + 408005000 (更正前)

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/wind_cn_eq_stock_fininfo_is_pit_{field_key}|408001000-only]] (现有, 不含 408005000)
### 4.2 OA 合并版
- [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_{field_key}|OA merged]]
""")

    write_matrix(adj_mat, f'wind_cn_eq_stock_fininfo_is_adjusted_pit_{field_key}', f"""\
# wind_cn_eq_stock_fininfo_is_adjusted_pit_{field_key}

> 上游: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS]]

## 1. 来源信息
- matrix 来源: wind.AShareIncomeStatement (MRQ)
- matrix 类型: **raw_direct** (statement_type 过滤)
- source_type: raw_direct
- 数据变形描述: statement_type in (408004000, 408050000) → Adjusted 合并; \
同 (ann_date, biz_date, stock) 内 408050000 优先
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS MRQ]]
- raw 字段: wind_code, actual_ann_dt, report_period, statement_type, {field_col}
- 提取片段: WHERE statement_type IN ('408004000','408050000')

## 3. 使用限制 + 数据局限
- 适用范围: WHF get_data() 中的 Adjusted 侧 (name+'Adjusted')
- 时间范围: {biz_min} - {biz_max}
- 单位: **元**
- statement_type: 408004000 (调整合并) + 408050000 (调整前)
- 已知局限: Adjusted 报表可能含后验修正, 非严格 PIT

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/wind_cn_eq_stock_fininfo_is_original_pit_{field_key}|Original]]
### 4.2 OA 合并版
- [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_{field_key}|OA merged]]
""")

    write_matrix(merged_mat, f'wind_cn_eq_stock_fininfo_is_oa_pit_{field_key}', f"""\
# wind_cn_eq_stock_fininfo_is_oa_pit_{field_key}

> 上游: [[matrix/wind_cn_eq_stock_fininfo_is_original_pit_{field_key}|Original]] · \
[[matrix/wind_cn_eq_stock_fininfo_is_adjusted_pit_{field_key}|Adjusted]]

## 1. 来源信息
- matrix 来源: Original + Adjusted PIT 合并
- matrix 类型: **factor** (OA 合并)
- source_type: factor
- 数据变形描述: WHF financial_statement.py get_data() 的 matrix 层复现 — \
Original (408001000+408005000) + Adjusted (408004000+408050000) 按 4 规则合并: \
同 (ann_date, biz_date, stock) 时 Adjusted 优先 (NaN 除外); \
不同 ann_date 时 PIT slice 天然取最晚公告; \
不同 biz_date 时 Q0 选最大 biz_date
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 合并逻辑 (对齐 WHF get_data()):
  - Original: statement_type in (408001000, 408005000), 内部 408005000 > 408001000
  - Adjusted: statement_type in (408004000, 408050000), 内部 408050000 > 408004000
  - OA 合并: concat(Original pri=0, Adjusted pri=1) → sort → dedup(ann,biz,stock, keep=last)
  - Flag1 (report_period mismatch): PIT Q0 取 max biz_date, 天然由更及时的源胜出
  - Flag2 (Adjusted NaN): NaN 行已在 build_group 时 dropna, Original 自动补位
  - Flag3 (Original ann_date 更晚): PIT slice 取 latest ann_date, 自动选 Original
  - Flag4 (statement_type 比较): 仅 Notice/Express, formal 不适用

## 3. 使用限制 + 数据局限
- 适用范围: WHF 所有使用 get_data() 的正式财报因子 (EP/ROA/SALE/NP 等)
- 时间范围: {biz_min} - {biz_max}
- 单位: **元**
- 已知局限: Adjusted 含后验修正, 非严格 PIT; 与 RQ PIT 全版本存在差异

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_{field_key.replace('net_profit','net_profit_parent_company').replace('oper_rev','operating_revenue')}|RQ formal]]: RQ PIT 全版本 (优先源)
### 4.2 下游合并
- [[matrix/wind_cn_eq_stock_finnoticeexpress_oa_pit_{field_key}|finnoticeexpress OA]] (notice+express+formal_OA)
- [[matrix/wind_cn_eq_stock_finexpress_oa_pit_{field_key}|finexpress OA]] (express+formal_OA)
""")

    return orig_mat, adj_mat, merged_mat


def main():
    print("=" * 60)
    print("  Building WHF get_data() OA-merged formal PIT matrices")
    print("  From raw: wind/cn_eq_stock_fininfo/is/MRQ/")
    print("=" * 60)

    results = {}
    for field_key, field_col in FIELDS.items():
        results[field_key] = build_for_field(field_key, field_col)

    print("\n" + "=" * 60)
    print("  Done. New matrices (6 total):")
    for fk in FIELDS:
        print(f"    wind_cn_eq_stock_fininfo_is_original_pit_{fk}")
        print(f"    wind_cn_eq_stock_fininfo_is_adjusted_pit_{fk}")
        print(f"    wind_cn_eq_stock_fininfo_is_oa_pit_{fk}")
    print("=" * 60)


if __name__ == '__main__':
    main()
