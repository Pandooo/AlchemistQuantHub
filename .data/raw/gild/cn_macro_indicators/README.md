---
matrix_schema:
  symbol_col: indicatorcode
  form: OV
  field_roles:
    symbol: indicatorcode
---

# cn_macro_indicators — 宏观指标元数据 + 分类树

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源新版宏观库 (产品 13) 的指标字典: 指标元数据 (`meta.parquet`) + 树形分类目录 (`tree.parquet`)。是 `cn_macro_data/` 时序数据的「指标发现入口」。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB (产品 13 新版宏观库) |
| 主表 | `C_ED_IndicatorMain` (table_id=1042) + `C_ED_IndicatorTree` |
| 导出脚本 | gild_export.py (key=macro_indicator_meta + macro_indicator_tree) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 范围 | 33.7 万个宏观指标元数据 + 73 万节点分类树 |
| 频率分布 | 年 173K / 月 134K / 日 14K / 季 9K / 不定期 3K / 半年 2.8K |
| 版本 | 2011 版 (3401) + 2020 版 (3402) 双版本并存 |

## 3. 数据组织形式

- `meta.parquet` — **OV** (一行一指标的属性快照)
- `tree.parquet` — **Tree** (通过 parentnode → nodecode 自引用组成森林, 6 个 L1 根)

## 4. 主键与唯一性

- meta: `indicatorcode` — 337,743 行完全唯一
- tree: `(nodecode, versioncode)` — 同一 nodecode 可能跨版本出现

## 5. 注意事项

1. `frequency_name` 100% NaN (导出 BUG: SQL JOIN 用 LB=1002, 应为 LB=11), 暂用 `disclosurefrequency` 数值码
2. `unit_name`/`unit_report_name` 267 行 NaN (31xxx 段码表未覆盖)
3. 新版宏观库 (`C_ED_*`) 与老 EDB (`MAC_*`) 编码空间隔离, 不互通
4. `datatable` 决定时序到哪张源表取 (1=宏观基础/2=海关/3=行业/4=区域/9=债券)
5. tree 双版本并存, 同一指标可能在两套树中不同位置

## 6. 数据量速览

| 文件 | 行数 | 列数 |
|---|---|---|
| meta.parquet | 337,743 | 19 |
| tree.parquet | 730,613 | 10 |

## 字段定义

### meta.parquet — 宏观指标主表 (来自 `C_ED_IndicatorMain`)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 1 | C_ED_IndicatorMain.ID | (未导出) | number(19) | 否 | ID | 行主键, 业务不用 | ✗ |
| 2 | C_ED_IndicatorMain.IndicatorCode | indicatorcode | number(10) | 否 | 指标代码 | [注1] 宏观指标聚源自编内码; 全表唯一主键 | ✓ |
| 3 | C_ED_IndicatorMain.IndicatorName | indicatorname | varchar2(300) | 是 | 指标名称 | — | ✓ |
| 4 | C_ED_IndicatorMain.InfoSourceCode | infosourcecode | number(10) | 是 | 信息来源代码 | — | ✓ |
| 5 | C_ED_IndicatorMain.InfoSource | infosource | varchar2(50) | 是 | 信息来源 | top: 国家统计局 (100k) / 海关总署 (85k) / 聚源数据 (41k) / 中国城市建设统计年鉴 (21k) / 中国统计年鉴 (20k) | ✓ |
| 6 | C_ED_IndicatorMain.PowerNumber | powernumber | number(5) | 是 | 量纲系数 | [注2] `UnitCodeReport` 与 `UnitCode` 间的对数函数转换关系; 例: 源数据按百万 (10^6) 公布, 聚源按元展示, 则此值=6 | ✓ |
| 7 | C_ED_IndicatorMain.IndiDimension | indidimension | varchar2(500) | 是 | 指标维度 | [注3] 指标所有维度的代码序列 (管道分隔, 形如 `10001\|20001\|15391\|17462`) | ✓ |
| 8 | C_ED_IndicatorMain.IndiCategory | indicategory | number(10) | 是 | 指标类别 | [注4] 关联 `C_ED_IDXSystemConst` (LB=1001) 解码; 100101=国民经济核算, 100110=价格指数, 100116=工业 等; 完整枚举见下方备注汇总 | ✓ |
| 9 | (派生 C_ED_IDXSystemConst.MS via LB=1001) | indi_category_name | string | 是 | 指标类别名称 | 由 indicategory 解码; top: 工业 62k / 金融证券保险 36k / 出口总值 31k / 进口总值 27k / 城市概况 25k | ✓ |
| 10 | C_ED_IndicatorMain.IndiState | indistate | number(3) | 是 | 指标状态 | [注5] 1-有效, 5-终止; 当前导出 WHERE `IndiState=1`, 本地 100% 为 1 | ✓ |
| 11 | C_ED_IndicatorMain.BeginDate | begindate | date | 是 | 起始日期 | 指标历史起始日 (源表披露) | ✓ |
| 12 | C_ED_IndicatorMain.EndDate | enddate | date | 是 | 截止日期 (最新日期) | 指标当前最新数据日 | ✓ |
| 13 | C_ED_IndicatorMain.UnitCode | unitcode | number(10) | 是 | 单位代码 | [注6] 关联 `C_ED_IDXSystemConst` (LB=17), 聚源宏观数据**展示单位**; 注: 31xxx 段单位 (31172~31205 等) 当前码表无映射, 命中率 ~99.9% | ✓ |
| 14 | (派生 C_ED_IDXSystemConst.MS via LB=17) | unit_name | string | 是 | 单位名称 | 由 unitcode 解码; 267 行 NaN (码表未覆盖 31xxx 段) | ✓ |
| 15 | C_ED_IndicatorMain.UnitCodeReport | unitcodereport | number(10) | 是 | 单位代码(披露) | [注7] 关联 `C_ED_IDXSystemConst` (LB=17), 指标数据源**直接披露单位** (可能与展示单位 powernumber 倍数不同) | ✓ |
| 16 | (派生 C_ED_IDXSystemConst.MS via LB=17) | unit_report_name | string | 是 | 披露单位名称 | 由 unitcodereport 解码; 267 行 NaN | ✓ |
| 17 | C_ED_IndicatorMain.DisclosureFrequency | disclosurefrequency | number(10) | 是 | 数据披露频率 | [注8] 关联 `C_ED_IDXSystemConst` (**LB=11**); 1-日, 7-周, 10-旬, 14-双周, 30-月, 90-季, 180-半年, 365-年, 999-不定期 | ✓ |
| 18 | (派生 C_ED_IDXSystemConst.MS via LB=11) | frequency_name | string | 是 | 频率名称 | ⚠ 当前 100% NaN (`gild_export.py` SQL JOIN 用了 LB=1002, 应为 LB=11; 见已知限制) | ✓ |
| 19 | C_ED_IndicatorMain.DataTable | datatable | number(10) | 是 | 数据目标表 | [注9] 指标时序数据所在的源表; 1-宏观基础(`C_ED_MacroIndicatorData`), 2-海关贸易(`C_ED_CustomsData`), 3-行业财务(`C_ED_IndFinData`), 4-区域经济(`C_ED_RegEconData`), 9-债券市场(`C_ED_BondData`) | ✓ |
| 20 | C_ED_IndicatorMain.IndiRemark | indiremark | varchar2(2000) | 是 | 备注 | [注10] 记录指标计算公式 / 数据定义; 部分重复指标标注「与 xx 重复」并停更, 查询时可据此过滤; 本地 23% 命中 | ✓ |
| 21 | C_ED_IndicatorMain.UpdateTime | (未导出) | date | 否 | 更新时间 | 行级最新更新; 字典层不使用 | ✗ |
| 22 | C_ED_IndicatorMain.JSID | (未导出) | number(19) | 否 | JSID | 聚源行级版本号; 字典层全量覆盖, 不保留 | ✗ |
| 23 | C_ED_IndicatorMain.InsertTime | (未导出) | date | 是 | 发布时间 | 行入库时间; 字典层不使用 | ✗ |

### tree.parquet — 宏观指标树 (来自 `C_ED_IndicatorTree`)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 1 | C_ED_IndicatorTree.ID | (未导出) | number(19) | 否 | ID | 行主键, 业务不用 | ✗ |
| 2 | C_ED_IndicatorTree.NodeCode | nodecode | number(10) | 否 | 节点代码 | [注11] 树节点代码; 当 `notecategory=2` (叶节点) 时, 此即 `meta.indicatorcode` | ✓ |
| 3 | C_ED_IndicatorTree.NodeName | nodename | varchar2(300) | 是 | 节点名称 | — | ✓ |
| 4 | C_ED_IndicatorTree.NodeAbbr | nodeabbr | varchar2(300) | 是 | 节点简称 | 多数与 nodename 一致 | ✓ |
| 5 | C_ED_IndicatorTree.ChiSpelling | chispelling | varchar2(150) | 是 | 拼音简称 | 全大写, 用于检索; 473 行 NaN | ✓ |
| 6 | C_ED_IndicatorTree.ParentNode | parentnode | number(10) | 是 | 父节点代码 | [注12] 与本表 nodecode 自引用关联取上一级; L1 根节点共 6 行 parentnode 为空 | ✓ |
| 7 | C_ED_IndicatorTree.BrotherNo | brotherno | number(10) | 是 | 同一层级序号 | [注13] 同级兄弟节点顺序 | ✓ |
| 8 | C_ED_IndicatorTree.LevelNumber | levelnumber | number(3) | 是 | 层级深度 | 1=根 (6 行), 实际深度 1~8; 分布: L2=87 / L3=980 / L4=36k / L5=343k / L6=168k / L7=126k / L8=56k | ✓ |
| 9 | C_ED_IndicatorTree.NoteCategory | notecategory | number(3) | 是 | 节点类型 | [注14] 0-根节点 (6 行), 1-中间节点 (22,483 行), 2-叶节点=指标 (708,124 行) | ✓ |
| 10 | C_ED_IndicatorTree.NodeState | nodestate | number(3) | 是 | 节点状态 | [注15] 1-有效, 5-终止; 当前导出 WHERE `NodeState=1`, 本地 100% 为 1 | ✓ |
| 11 | C_ED_IndicatorTree.VersionCode | versioncode | number(10) | 是 | 版本类别 | [注16] 3401-宏观树形表-2011版 (393,159 行), 3402-宏观树形表-2020版 (337,454 行); 二者并存, 需按版本选择 | ✓ |
| 12 | C_ED_IndicatorTree.UpdateTime | (未导出) | date | 否 | 更新时间 | 字典层不保留 | ✗ |
| 13 | C_ED_IndicatorTree.JSID | (未导出) | number(19) | 否 | JSID | 字典层全量覆盖, 不保留 | ✗ |

### L1 根分类清单 (`tree.parquet WHERE levelnumber=1`)

| nodecode | nodename | versioncode | 说明 |
|---|---|---|---|
| 1000000000 | 重点宏观指标 | 3401 (2011 版) | 中 / 美 / 日 / 德 / 英 / 法 / 港 / 台等国家核心指标 — 跨国基准对照 |
| 1110000000 | 宏观综合数据 | 3401 (2011 版) | GDP / CPI / 固投 / 财政 / 金融 / 工业等综合宏观 (主体) |
| 1200000000 | 海关贸易数据 | 3401 (2011 版) | 进出口总值 / 重点商品 / 国别贸易 |
| 1300000000 | 行业财务数据 | 3401 (2011 版) | 分行业工业 / 财务数据 (按行业分类聚合) |
| 1400000000 | 区域经济数据 | 3401 (2011 版) | 省级 / 地市级各类经济指标 |
| 1500000000 | 新宏观数据-按模块分 | 3402 (2020 版) | 利率汇率 / 证券市场 / 景气指数 / 等 — 2020 版重组的新口径目录 |

## 备注汇总

### C_ED_IndicatorMain (meta 主表)

- **[注1] IndicatorCode**: 宏观指标聚源自编内码. 当 `tree.NoteCategory=2` (叶节点) 时, `tree.NodeCode` 与本字段等值, 即树叶=指标.
- **[注2] PowerNumber**: 单位换算量纲系数. 是 `UnitCodeReport` (源披露单位) 与 `UnitCode` (聚源展示单位) 之间的对数转换关系. 例: 源数据按百万元公布 (10^6), 聚源展示按元, 则 `PowerNumber=6`. 取数后还原源单位需 `value * 10^PowerNumber`.
- **[注3] IndiDimension**: 指标所有维度的代码序列 (管道分隔). 例 `10001|20001|15391|17462` 表示该指标在 4 个维度上的归属代码, 每段维度的语义解析需关联额外维度表.
- **[注4] IndiCategory**: 与 `C_ED_IDXSystemConst.DM` 关联 (LB=1001) 取类别中文. 完整枚举 (官方原文摘录):
  - 22=时间期限, 100101=国民经济核算, 100102=人口, 100103=综合, 100104=就业人员和职工工资, 100105=固定资产投资, 100106=对内贸易, 100107=对外经济贸易, 100108=能源, 100109=财政, 100110=价格指数, 100111=经济景气指数, 100112=人民生活, 100113=城市概况, 100114=区划、自然资源和环境, 100115=农业, 100116=工业, 100117=建筑业, 100118=房地产开发投资, 100119=运输与邮电, 100120=批发与零售, 100121=住宿和餐饮业, 100122=旅游业, 100123=金融、证券和保险, 100124=教育, 100125=科技, 100126=文化和体育, 100127=卫生和其他社会服务.
  - 100201=进出口总值, 100202=出口总值, 100203=进口总值, 100204=出口数量, 100205=进口数量, 100206=进出口差额, 100207=出口指数, 100208=进口指数.
  - 100301~100339=行业财务 (按 2002 行业分类), 100340~100388=行业财务 (按 2011 行业分类, 含「2011」后缀).
  - 100401~100427=区域 × 综合维度 (区域-国民经济核算 ... 区域-卫生和其他社会服务).
- **[注5] IndiState**: 1=有效, 5=终止. 本地全量导出仅取 `IndiState=1`.
- **[注6] UnitCode**: 与 `C_ED_IDXSystemConst.DM` 关联 (LB=17), 聚源宏观数据**展示单位**. 31xxx 段单位 (31172~31205 等约 20 个码) 当前码表未覆盖, 致 267 行 `unit_name` 为 NaN.
- **[注7] UnitCodeReport**: 与 `C_ED_IDXSystemConst.DM` 关联 (LB=17), 指标数据源**直接披露的单位**. 与 `UnitCode` 之间靠 `PowerNumber` 换算 (注2).
- **[注8] DisclosureFrequency**: 与 `C_ED_IDXSystemConst.DM` 关联 (**LB=11**) 取频率中文. 完整枚举: 1=日, 7=周, 10=旬, 14=双周, 30=月, 90=季, 180=半年, 365=年, 999=不定期. **⚠ 注: `gild_export.py` 当前用 LB=1002 JOIN, 该 LB 不存在, 致本地 `frequency_name` 100% NaN — 见已知限制.**
- **[注9] DataTable**: 指标对应时序数据所在的源表 (用于跨到 `cn_macro_data/` 取数):
  - 1=宏观基础指标数据表 `C_ED_MacroIndicatorData` (226,570 行 / 67%)
  - 2=宏观海关贸易数据表 `C_ED_CustomsData` (85,409 行 / 25%)
  - 3=宏观行业财务数据表 `C_ED_IndFinData` (2,996 行 / 1%)
  - 4=宏观区域经济数据表 `C_ED_RegEconData` (13,496 行 / 4%)
  - 9=宏观债券市场数据 `C_ED_BondData` (9,272 行 / 3%)
- **[注10] IndiRemark**: 记录指标的计算公式 / 数据定义; 部分重复指标会在此字段标注「与 xx 重复」并逐步停更, 查询时可据此过滤. 本地填充率约 23% (77,496 行).

### C_ED_IndicatorTree (tree 表)

- **[注11] NodeCode**: 树节点代码. 当 `NoteCategory=2` (叶节点) 时, NodeCode 即指标代码, 与 `meta.indicatorcode` 关联得到指标基础信息.
- **[注12] ParentNode**: 与本表 `NodeCode` 自引用关联取上一级节点信息. L1 根节点 6 行 ParentNode 为 NULL.
- **[注13] BrotherNo**: 同级兄弟节点序号 (用于稳定树渲染排序). 58,156 行 NaN (多在 L8 叶子级末端).
- **[注14] NoteCategory**: 节点类型. 0=根节点 (本地 6 行), 1=中间节点 (22,483 行), 2=叶节点 (708,124 行, 即指标).
- **[注15] NodeState**: 1=有效, 5=终止. 本地全量导出仅取 `NodeState=1`.
- **[注16] VersionCode**: 树形目录版本. 3401=宏观树形表-2011 版 (五大主分类的传统目录, 含 1000000000~1400000000), 3402=宏观树形表-2020 版 (按新口径重组, 仅 1500000000 一根). 二者并存于同一表, 业务上根据需要单选或合用.
