---
name: gogoal
description: 检索朝阳永续 Go-Goal 盈利预测数据库2.0标准版基础+的离线数据字典。用于按业务问题寻找卖方研报、盈利预测、一致预期、行业/指数成分、研究员、机构及衍生指标的表和字段，核对单位、枚举、时间口径及有证据的表间关联，辅助生成查询方案。不适用于聚源或朝阳永续未被附件覆盖的其他产品；按需检索索引，不全量读取字典。触发词：/auto-data:gogoal
---

# 朝阳永续数据字典检索

把本 Skill 所在目录记为 `$SKILL_DIR`，使用该目录的绝对路径运行脚本。只要求 Python 3.9+ 和标准库，不安装依赖，不访问网站或数据库。

## 按需检索流程

1. 从业务问题提取实体范围（个股/指数/行业/机构/研究员）、指标、预测还是实际、日期与年度、普通还是滚动口径。
2. 首次使用运行 `stats`，确认附件覆盖和文档版本限制。不要通读 Excel、索引或整个 references 目录。
3. 用 `search` 返回前5个候选（附带 `unique_key` 和高相关字段预览）；若已知指标名或字段名，直接用 `fields` 跨表定位字段。精确表名、字段名与中文别名均可搜索；长问题拆为2—3个短查询。排名和业务路由只用于找表，不作为关系证据。
4. 用 `describe --fields` 或 `describe --match <关键词>` 定点读取候选表字段，按需加 `--with-notes` 内联短说明减少往返；核对表说明、原文唯一索引、单位/币种、时间字段、非标准服务、重复来源和异常。
5. 若 `--with-notes` 显示 `truncated: true` 或需要完整长说明，按返回的 `notes[].source` 用 `source` 定点读取枚举或计算口径，按行和字符游标翻页。未引用的长说明不加载。
6. 涉及多表时先运行 `joins`，优先文档支持路径；无路径才使用 `--include-candidates`，并标明待验证。逐条核对关联两端字段、粒度、有效期、基数和重复放大风险。
7. 返回推荐表、必要字段及口径、关联条件与证据、未确认项。生成 SQL 前先确认实际表/字段拼写和数据库方言；候选关系只能给待验证模板，不能声称可直接执行。

## 命令

```bash
python3 "$SKILL_DIR/scripts/dictionary.py" stats
python3 "$SKILL_DIR/scripts/dictionary.py" search '研报预测归母净利润' --limit 5
python3 "$SKILL_DIR/scripts/dictionary.py" search '申万行业一致预期EPS' --category '基础库-一致预期'
python3 "$SKILL_DIR/scripts/dictionary.py" fields 'con_np' --limit 5
python3 "$SKILL_DIR/scripts/dictionary.py" describe rpt_forecast_stk --fields report_id,stock_code,organ_id,report_year,report_quarter,forecast_np --with-notes --limit 8
python3 "$SKILL_DIR/scripts/dictionary.py" describe con_forecast_stk --match '净利润' --limit 8
python3 "$SKILL_DIR/scripts/dictionary.py" joins rpt_report_author --to rpt_report_capital --limit 1
python3 "$SKILL_DIR/scripts/dictionary.py" joins rpt_forecast_stk --to rpt_author_information --include-candidates --limit 1
python3 "$SKILL_DIR/scripts/dictionary.py" issues --table rpt_forecast_stk --limit 5
python3 "$SKILL_DIR/scripts/dictionary.py" joins con_forecast_stk --to bas_stk_information --include-candidates --limit 1
python3 "$SKILL_DIR/scripts/dictionary.py" source --file '2、基础库-盈利预测_字典表.xlsx' --sheet '卖方预测数据表' --row 80 --limit 6
```

- `search/describe/joins` 用 `--limit` 和 `--offset` 翻页；按 `next_offset` 继续。
- `describe --variant 1` 读取重复收录的第二个来源，不能假设不同来源结构完全一致。
- `source` 用 `--row` 翻行；长单元格用 `--column A --max-chars 1000 --char-offset 0`，按 `next_char_offset` 继续。引用保留精确文件名、工作表、单元格或行号。
- 默认输出预算14000字符。超预算会返回可重试错误，不会输出截断 JSON；先减小 `--limit` 或指定字段/列，必要时将全局 `--budget` 放在子命令前调大（最多30000）。
- 命令输出错误时不要猜表名、伪造关联或把空结果当成供应商无此数据。区分“当前附件未覆盖”和“已覆盖但未命中”。

## 关联与时间安全约束

- `documented` 仅表示字典有明确对应关系；不等于实库已验证，也不保证文档声明的唯一索引存在且有效。
- `candidate` 表示人工核对字段含义后的关联建议；默认不展示。不得自动提升为已确认关系。
- 关联证据可能含原文字段或表名笔误；保留 `caveats` 和来源，明确核对事项。
- 不连接各表的流水号 `id`；只在文档指明目标键时使用对应字段。不要用作者姓名、机构简称替代标识映射。
- 研报与研究员可能一对多；同一报告可能覆盖多个预测年度/报表期。先确定输出粒度，再聚合，避免重复放大。
- 股票代码与公司代码不同；证券、上市实体、公司和研究员不能混用。股票基础表的复合唯一索引不证明单独股票代码唯一。
- 指数成分和行业成员须考虑加入/退出时间、行业标准与层级，不使用当前成分直接回填历史。
- 撰写日期、公告日期、一致预期日期、预测年度、报告期、入库/更新时间各有含义；不因日期字段同名就等值关联。回测要求显式设定可获得时点与修订政策，不能保证旧字典具备完整点时数据。
- 核对 A/H 股币种与金额单位；卖方预测净利润字段原文区分港币万元和人民币万元。
- 不为跨数据源自动生成代码映射；本 Skill 仅覆盖朝阳永续。

## 覆盖与维护

索引由附件内六份 Excel 构建，包含非标准服务说明不等于实际购买权限。原始文件时间约2019—2021，未统一标明字典版本，不能称为当前实库字典。查看 `stats` 获取文件哈希、覆盖量及解析问题。

保留原件副本于 `assets/sources/`，索引于 `assets/dictionary.sqlite`；正常查询只读取索引命中的记录。`references/search_terms.json` 维护术语与业务路由，`references/relations.json` 维护带原文定位的关联，禁止在这些文件保存账号、密码或会话信息。

更新时将新版字典放入独立来源目录，构建新索引，不覆盖现有文件；比较覆盖量、结构差异和关联证据，运行测试，通过后再替换部署版本。

```bash
python3 "$SKILL_DIR/scripts/build_index.py" --sources '/绝对路径/新版字典目录' --output '/已存在目录/dictionary.new.sqlite'
python3 "$SKILL_DIR/scripts/test_dictionary.py"
```

测试包含20个业务检索问题、全工作表字段覆盖、来源/枚举/单位、关联证据、候选门控、多跳路径、分页、输出预算与只读访问。测试只验证离线流程，不伪装成实库基数验证。
