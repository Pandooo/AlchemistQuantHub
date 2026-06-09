---
matrix_schema:
  ann_date_col: s_con_indate
  biz_date_col: s_con_indate
  symbol_col: s_con_windcode
  form: OOTV
  object1_col: wind_code
  object2_col: s_con_windcode
  start_date_col: s_con_indate
  end_date_col: s_con_outdate
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_membership_state
  missing_semantics: explicit_absent_after_interval_expand
  field_roles:
    ann_date: s_con_indate
    biz_date: s_con_indate
    symbol: s_con_windcode
    object1: wind_code
    object2: s_con_windcode
    start_date: s_con_indate
    end_date: s_con_outdate
---

# cn_eq_index_wind_members — Wind 自编指数成分历史

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix catalog]]

## 时间语义

- `ann_date`: `s_con_indate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `s_con_indate`。该字段同时表示状态区间起点；区间终点为 `s_con_outdate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 数据来源

Wind 金融终端 Oracle 落地库，源表 `AIndexMembersWIND`。

接入方式: `agent/skills/data/wind/scripts/wind_export.py --only index_all` 远端导出，邮件搬运后用 `wind_import.py` 导入。

## 目录结构

```
cn_eq_index_wind_members/
├── README.md
└── all.parquet
```

## 覆盖

- 分区: snapshot
- 行数: 2,980,491
- 指数数: 2,355 个 `wind_code`
- 主键: `(wind_code, s_con_windcode, s_con_indate)`

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| `wind_code` | str | Wind 自编指数代码, 源字段 `F_INFO_WINDCODE` |
| `s_con_windcode` | str | 成分股 Wind 代码 |
| `s_con_indate` | str | 纳入日期, YYYYMMDD |
| `s_con_outdate` | str | 剔除日期, YYYYMMDD |
| `cur_sign` | int | 最新标志, 1=当前成分 |

## 已知限制

- 这是 Wind 自编指数成分表；普通指数成分见 [[raw/wind/cn_eq_index_members/README|cn_eq_index_members]]。
- 成分事件表转 membership matrix 时必须保留 `s_con_outdate` 语义，不能只按 `cur_sign` 推断历史。
