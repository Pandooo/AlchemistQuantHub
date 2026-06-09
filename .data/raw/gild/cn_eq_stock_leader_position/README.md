---
matrix_schema:
  ann_date_col: beginningdate
  biz_date_col: beginningdate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: personalcode
  indicator_col: positioncode
  start_date_col: beginningdate
  end_date_col: enddate
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_role_state
  missing_semantics: explicit_absent_after_interval_expand
  field_roles:
    ann_date: beginningdate
    biz_date: beginningdate
    symbol: secucode
    object1: secucode
    object2: personalcode
    indicator: positioncode
    start_date: beginningdate
    end_date: enddate
---

# cn_eq_stock_leader_position — A 股领导人任职历史 (任职段, snapshot)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司董事会/监事会/经营层/核心技术人员的历史任职变动记录, 一行 = 一段任职经历。

## 时间语义

- `ann_date`: `beginningdate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `beginningdate`。该字段同时表示状态区间起点；区间终点为 `enddate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_LeaderPosition (table_id=221) |
| 导出脚本 | gild_export.py (key=leader_position) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 科创板当前 0 行, 合并尚未完成) |
| 时间 | 1991 ~ 至今 |
| 频率 | 事件型 (随披露更新, 无固定频率) |

## 3. 数据组织形式

OOTV (股票 x 领导人 x 任职区间 x 属性) — 一行 = 一只股票一位领导人在一个职位上的一段任职经历。时间为 [beginningdate, enddate] 区间, 不是日级状态快照。

## 4. 主键与唯一性

业务主键: `(secucode, exchange, leadername, positioncode, beginningdate)` — 98.07% 唯一, 残余 ~1.93% 重复源于换届/短时间多次任免。

## 5. 注意事项

1. 在任行 enddate = 预计届满日 (非实际离任日), 实际离任需另一行 ifposition=2 确认
2. ifposition 共 4 档: 1=在任/2=离任/3=候选/4=候选未当选
3. 科创板 (688/689) 完全缺失 — 主表不含科创板, STIB 合并尚未注册
4. 历史 PIT 必须按 beginningdate <= T <= enddate 切片, 不能用 ifposition 静态字段
5. personalcode 为 float64 (含 0.55% NULL), 跨公司追踪同一人需 dropna

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 534,670 (all) + 50,920 (incr) |
| 列数 | 18 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. 官方 17 列 (含 ID / UpdateTime / JSID 元数据), 本地落盘 18 列 (16 来自 LC_LeaderPosition + 1 来自 SecuMain (SecuCode) + 1 来自 SecuMarket CASE + 3 来自 CT_SystemConst.MS).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90); 本地 NULL 率 0% | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH / 90→SZ, 本地 CASE 翻译 (主表不含科创板/北交所); 本地 NULL 率 0% | YES |
| `LeaderName` | `leadername` | str (varchar2(50)) | FALSE | 姓名 | 官方 value_rate=100%, 本地 NULL 率 0% | YES |
| `PersonalCode` | `personalcode` | float64 (number(10)) | TRUE | 人员编码 | 聚源内部人员编码 (跨公司可关联同一自然人); 官方 value_rate=98.96%, 本地 NULL 率 0.55%; **float64 因 NULL**, 消费方做 `.astype('Int64')` 或 `.dropna()` 后转 int | YES |
| `BirthYM` | `birthym` | datetime64[us] | TRUE | 出生年月 | 日期类型 (day=1 占位, 如 1962-03-01 表 1962-03); 官方 value_rate=97.73%, 本地 NULL 率 1.57% | YES |
| `BirthYMInfo` | `birthyminfo` | str (varchar2(20)) | TRUE | 出生年月(文本) | 文本形式 (如 "1962-03"); 官方 value_rate=97.68%, 本地 NULL 率 1.59% | YES |
| `Position` | `position` | str (varchar2(50)) | TRUE | 职位名称 | [注 2] 依据公告披露值录入 — 原始文本 (如 "独立董事" / "战略发展与消费者权益保护委员会委员"); 官方 value_rate=100%, 本地 NULL 率 0% | YES |
| `PositionCode` | `positioncode` | int64 (number(10)) | TRUE | 职位代码 | [注 3] LB=1182, 详见枚举表; 本地 NULL 率 0%, 推断 SQL JOIN 阶段所有未匹配行已被过滤 | YES |
| `CT_SystemConst.MS` (LB=1182) | `position_code_name` | str | TRUE | 职位代码名称 | LEFT JOIN 派生 (cst_pos.MS), 跟随 positioncode; 本地 NULL 率 0% | YES |
| `PositionType` | `positiontype` | float64 (number(10)) | TRUE | 职位类别 | [注 4] LB=1420; 本地 NULL 率 0.0017% (9 行 NULL), **dtype 实际为 float64 (因 9 行 NULL)**, 非 int64 | YES |
| `CT_SystemConst.MS` (LB=1420) | `position_type_name` | str | TRUE | 职位类别名称 | LEFT JOIN 派生 (cst_type.MS), 跟随 positiontype; 本地 NULL 率 0.0017% | YES |
| `CandidacyDate` | `candidacydate` | datetime64[us] | TRUE | 候选日期 | 官方 value_rate=100% (但 2 行为 1900-01-01 哨兵); 本地 NULL 率 0% | YES |
| `BeginningDate` | `beginningdate` | datetime64[us] | TRUE | 任职起始日 | 官方 value_rate=98.83%, 本地 NULL 率 1.13% (6,036 行); 2 行 = 1900-01-01 哨兵 | YES |
| `EndDate` | `enddate` | datetime64[us] | TRUE | 任职截止日 | 官方 value_rate=92.0%, 本地 NULL 率 7.36% (39,360 行: 其中 35,469 行 ifposition=1 在任未填, 3,891 行 ifposition=3 候选未填); **在任行此处为预计届满日, 非实际离任日** | YES |
| `ChangeReason` | `changereason` | str (varchar2(500)) | TRUE | 变动原因说明 | 自由文本 (如 "换届" / "辞职" / "工作变动"); 官方 value_rate=62.19%, 本地 NULL 率 35.09% — **NULL 完全集中在 ifposition∈(1,3) 即在任/候选行 (无变动事件)**, 离任行 (ifposition=2) NULL 率 0% | YES |
| `ChangeType` | `changetype` | float64 (number(10)) | TRUE | 变动原因类别 | [注 5] LB=1338; 官方 value_rate=62.20%, 本地 NULL 率 35.09% (与 changereason 一致, 在任/候选行无变动); **dtype float64** | YES |
| `CT_SystemConst.MS` (LB=1338) | `change_type_name` | str | TRUE | 变动原因类别名称 | LEFT JOIN 派生 (cst_chg.MS), 跟随 changetype; 本地 NULL 率 35.09% | YES |
| `IfPosition` | `ifposition` | int64 (number(10)) | TRUE | 在任与否 | [注 6] 1=在任 / 2=离任 / 3=候选 / 4=候选未当选; **本地 README 旧版仅写 1/2 不全, 数据中实际 4 类全覆盖** (1:183,707 / 2:344,927 / 3:3,891 / 4:2,145); 本地 NULL 率 0% | YES |
| `ID` | — | number(19) | FALSE | ID | 业务无用, 不导出 | NO |
| `CompanyCode` | — | number(10) | FALSE | 公司代码 | [注 1] JOIN SecuMain, 转 SecuCode 后丢弃 | NO |
| `UpdateTime` | — | date | FALSE | 更新时间 | DDL 无 XGRQ, gild_export.py 用 UpdateTime 作为 `since_col` 做增量过滤; 不导出 (元数据) | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_LeaderPosition` 列: **17** (含 ID / UpdateTime / JSID 元数据)
- 本地落盘列: **18** (13 来自 LC_LeaderPosition + 1 SecuMain.SecuCode + 1 SecuMarket CASE + 3 CT_SystemConst.MS)
- 缺列 (官方有, 本地未导出): **4** (`ID, CompanyCode, UpdateTime, JSID`)
- 派生列 (本地有, 官方无, 来自 JOIN): **5** (`secucode, exchange, position_code_name, position_type_name, change_type_name`)


## 10. 备注 (官方 [注 1] ~ [注 6])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码, 关联 `SecuMain.CompanyCode` 取上市公司交易代码 / 简称; 本地 JOIN 后丢弃, 仅留 SecuCode + 派生 exchange. **STIB 表 `LC_STIBLeaderPosition` 无此字段**, 需经 RID JOIN `LC_STIBLeaderIntroduce.ID` 反查 (见 §11) |
| 注 2 | `Position` | 职位名称 — 依据公告披露值录入的自由文本, 不做枚举约束; 与 PositionCode 关系: 文本更细 (如 "战略发展与消费者权益保护委员会委员" → PositionCode=699 其他委员会成员) |
| 注 3 | `PositionCode` | 职位代码, 关联 `CT_SystemConst.DM` (LB=1182) 取 MS 中文; 完整枚举 (122 项): 1-董事长 / 2-副董事长 / 3-董事 / 4-独立董事 / 5-董事会秘书 / 6-监事会主席 / 7-监事副主席 / 8-监事 / 9-独立监事 / 10-总经理\总裁 / 11-常务副总\常务副总裁 / 12-副总经理\副总裁 / 13-总经理助理\总裁助理 / 14-职业经理 / 15-财务总监\总会计师\CFO / 16-名誉董事长 / 17-常务董事 / 18-财务副总监\副总会计师 / 19-总会计师 / 20-副总会计师 / 21-高级会计师 / 22-常务副董事长 / 23-总裁 / 24-副总裁 / 25-工会主席 / 26-总裁助理 / 27-技术总监\CTO / 28-工会副主席 / 29-市场总监\CMO / 30-人力资源总监\CHO / 31-董事会顾问 / 33-监事会顾问 / 34-常务副总裁 / 35-总工程师 / 36-领导人家属 / 37-领导人公司 / 38-证券事务代表 / 39-董秘授权代表 / 40-核心技术人员 / 41-副总工程师 / 42-执行董事长 / 43-财务总监助理 / 44-非执行董事 / 45-CEO / 46-代理董事长 / 47-审计负责人\CAE / 48-执行董事 / 49-职工董事 / 50-独立非执行董事 / 51-职工监事 / 52-外部监事 / 53-股东监事 / 54-员工监事 / 55-公司秘书\联席公司秘书\授权代表 / 56-信贷风险总监 / 57-总稽核师 / 58-总审计师 / 59-CIO / 60-风控总监\CRO / 61-总法律顾问 / 62-COO / 63-CFO / 64-CTO / 65-CHO / 66-CKO / 67-CMO / 68-首席经济学家 / 69-首席审计官 / 70-业务总监 / 71-执行总裁 / 72-执行副总裁 / 73-执行总经理\执行总裁 / 74-执行副总经理\执行副总裁 / 75-总飞行师 / 76-总经济师 / 77-副总经济师 / 78-办公室主任 / 79-办公室副主任 / 80-常务副行长 / 81-党委副书记 / 82-纪委书记 / 83-内部审计负责人 / 84-合规负责人 / 85-信息披露负责人 / 86-风控负责人 / 87-投资总监 / 88-董事总经理 / 89-法定代表人 / 90-合伙人 / 91-基金经理 / 92-督察长 / 93-代理督察长 / 101-行长 / 120-副行长 / 125-行长助理 / 210-党委书记 / 213-党委委员 / 300-联席董事长 / 301-代理监事会主席 / 302-代理总经理\代理总裁 / 303-代理总会计师\代理CFO / 304-代理董事会秘书 / 305-代理证券事务代表 / 306-联席总经理\联席总裁 / 500-基金托管部总经理 / 501-基金托管部副总经理 / 509-基金托管部相关领导 / 510-投资决策委员会主席 / 511-投资决策委员会副主席 / 512-投资决策委员会委员 / 600-执行委员会成员 / 601-审计委员会成员 / 602-薪酬与考核委员会成员 / 603-战略委员会成员 / 604-提名委员会成员 / 605-风险管理委员会成员 / 606-关联交易控制委员会成员 / 607-管理委员会成员 / 699-其他委员会成员 / 997-其他高级管理人员 / 998-高级管理人员 / 999-其他 |
| 注 4 | `PositionType` | 职位类别, 关联 `CT_SystemConst.DM` (LB=1420) 取 MS 中文; 完整枚举 (9 项): 10-董事会 / 20-监事会 / 30-经营层 / 40-集团 / 50-董事会专门委员会 / 60-监事会专门委员会 / 70-核心技术人员 / 90-其他. 本地实际分布: 10:183,805 / 30:149,904 / 50:106,087 / 20:80,117 / 70:8,669 / 90:5,696 / 60:383 / NULL:9 |
| 注 5 | `ChangeType` | 变动原因类别, 关联 `CT_SystemConst.DM` (LB=1338) 取 MS 中文; 完整枚举 (15 项): 10-委任 / 11-调任 / 21-辞职 / 23-辞退 / 25-退休 / 27-离职 / 30-逝世 / 40-换届 / 43-控股权变动 / 45-完善治理结构 / 50-违规或涉案 / 53-健康原因 / 60-结束代理 / 63-股东大会否决 / 90-其他原因 / 99-未披露 |
| 注 6 | `IfPosition` | 在任与否; 1=在任 / 2=离任 / 3=候选 / 4=候选未当选 (4 档全覆盖) |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是领导人任职区间。转 matrix 时应按 [beginningdate,enddate] 还原任职状态；离任必须显式反映，不能仅保留任职开始事件后 ffill。
