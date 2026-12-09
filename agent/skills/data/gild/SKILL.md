---
name: gild
description: 按需检索恒生聚源 Gildata 的离线数据字典，用于从股票、港股、基金、债券、指数、财务、研报及宏观等数据表中寻找字段，核对单位、枚举、时间口径、业务唯一性和有原文证据的表间关联。支持 CT_SystemConst 分类条件、证券/公司编码区分和 _SE 从表线索；不全量读取字典，不适用于朝阳永续或当前导出未覆盖的聚源产品。触发词：/auto-data:gild
---

# 聚源数据字典按需检索

将本 skill 的绝对目录记作 `$SKILL`。使用 Python 3 标准库读取本地只读索引，无需联网、登录或安装依赖。不要读取完整工作簿、SQLite 或完整关联集合到上下文。

## 工作流

1. 首次运行 `stats`，核对导出日期、SQL 方言、实际覆盖范围及问题分类；不能把账号导出视为聚源全产品或当前实库权限证明。
2. 将业务问题缩短为实体、指标、时间/市场口径，运行 `search` 看前三至五张候选表（附带 `unique_key` 及高相关字段预览）；若已知指标名或列名，直接用 `fields` 跨表检索字段。优先使用明确业务词；未命中时拆分关键词或查询英文标识，不猜表名。
3. 对候选运行 `describe --fields` 或 `describe --match <关键词>`（宽表无需逐页翻看），按需加 `--with-notes` 内联短备注；核对原始英文名、单位、字段类型、`deprecated` 废弃标记、业务唯一性和时间字段。表名前缀分类只是检索辅助，不是原始库/模块目录。
4. 若备注被截断（`truncated: true`）或需核对完整原文，从 `source` 定位并用 `source` 命令分页阅读单位、分类编码、合并/调整标志、市场/证券类别、有效期及历史数据口径。
5. 运行 `joins` 查直接关联或 `--to` 查至多三跳路径。默认仅返回文档支持关系；需要探索时显式加 `--include-candidates`，保持候选标记，不把待核对关系写成确定事实。
6. 运行 `issues --table` 检查目标缺失、未解析备注、从表类别缺失或同名物理/虚拟字段冲突。图中没有路径不等于业务上不存在关联；先查看字段原文，不自动按同名字段补边。
7. 输出候选表、字段与单位、筛选条件、连接键/附加条件、时间口径、原文位置和待验证项。生成 SQL 前核对原始大小写和实库模式，优先明确列名，不生成 `SELECT *`。

## 命令

```bash
python3 "$SKILL/scripts/dictionary.py" stats
python3 "$SKILL/scripts/dictionary.py" search "日行情 收盘价格" --limit 3
python3 "$SKILL/scripts/dictionary.py" search "基金净值" --category MF --limit 5
python3 "$SKILL/scripts/dictionary.py" fields "归母净利润" --limit 5
python3 "$SKILL/scripts/dictionary.py" describe QT_DailyQuote --fields InnerCode,TradingDay,ClosePrice --with-notes
python3 "$SKILL/scripts/dictionary.py" describe LC_IncomeStatementAll --match "净利润" --limit 8
python3 "$SKILL/scripts/dictionary.py" joins QT_DailyQuote --to LC_StockArchives --max-hops 2 --limit 2
python3 "$SKILL/scripts/dictionary.py" describe SecuMain --fields SecuMarket
python3 "$SKILL/scripts/dictionary.py" joins SecuMain --to CT_SystemConst --max-hops 1 --limit 5
python3 "$SKILL/scripts/dictionary.py" describe LC_IPODeclaration --fields SponsorCode
python3 "$SKILL/scripts/dictionary.py" describe LC_IPODeclaration_SE
python3 "$SKILL/scripts/dictionary.py" joins LC_IPODeclaration --to LC_InstiArchive --include-candidates --max-hops 2 --limit 2
python3 "$SKILL/scripts/dictionary.py" issues --table LC_IPODeclaration
```

按 `describe` 返回的精确来源读取，不猜行号：

```bash
python3 "$SKILL/scripts/dictionary.py" source --file DataDictionary.xlsx --sheet QT_DailyQuote --row 9 --column G --limit 1
```

使用 `--limit`（1—30）、`--offset` 和返回的 `next_offset` 分页。`source` 另支持 `--char-offset`、`--max-chars` 与 `next_char_offset`，拼接长备注时不得跳过片段。默认输出预算 14,000 字符；超过预算返回完整错误 JSON 而不是截断数据。缩小结果、指定字段或按需将全局 `--budget` 提高至最多 30,000。路径返回 `search_limited` 时应缩小跳数/范围，不能将受限搜索当作无关联的证据。

## 关联和时间安全规则

- **证券与公司**：`InnerCode` 通常表示证券内部编码，`CompanyCode` 表示公司/发行人。只沿原文明示关系连接；公司代码对应证券主表时可能产生多市场、多证券扩行，限定市场和证券类别并检查重复。
- **通用 ID**：不同业务表的 `ID` 不是通用连接键。仅对原文明示的特殊关系使用，例如 `_SE.ID = 主表.ID`。不要把 `ID` 当自增增量游标。
- **系统常量**：`CT_SystemConst` 及其他常量表必须同时约束 `DM` 和对应 `LB`；保留原文的 `DM IN` 等限制。常量表仅作解码终点，禁止用它连接两个业务表。类别条件缺失时停止生成该关联 SQL。
- **从表**：第二段“类别”表头之后的字段属于逻辑从表描述，不可直接当主表物理列。用主表 `ID` 连接 `主表名_SE.ID`，约束该逻辑字段的 `TypeCode`，取 `Code` 后再按真实类别连接。`_SE` 卡片的三列结构依官方约定推导，并非独立导出的实库结构。
- **当前从表缺口**：2026-12-08 Excel 导出的 102 张表存在从表描述，但“类别”只输出 `int/varchar` 等类型，不能据此确定目标表或 `LB`。帮助页的保荐机构、持有人性质关联仅列为候选示例，可能与当前版本不同；使用前补查网页版实际类别或实库。物理与虚拟字段同名时保留冲突，不擅自替换。
- **证据等级**：`documented` 表示字典支持，所有关系仍为 `database_verified:false`。`candidate` 表示有线索但条件、类型或版本待核对。唯一性与关系基数未经过实库验证；即使路径可达也需核对组合后的业务粒度。
- **时间**：区分 `InfoPublDate`（信息源披露）、`EndDate`（报告/截止期）、`InsertTime`（产品首次发布）、`UpdateTime/XGRQ`（最近修改）。回测不能只按报告期过滤，也不能认为当前行的修改时间证明过去版本可得。涉及历史版本时优先检索 PIT 类表并核对其可用时点定义。
- **增量/删除**：按实际表的 `JSID` 管理增量，业务表和删除表分别维护游标。删除表还需限定 `TABLENAME`；删除历史保留期依该表原文核对，不能假定永久保存。此 skill 仅给查询方案，不执行写入或同步操作。
- **类型/金额**：保留金额币种、元/万元、股/份及比例/百分比口径；字段类型不同的候选关系先核对值域，不自动强制转换。

## 数据与维护

- `assets/sources/DataDictionary.xlsx`：用户提供的 2026-12-08 SQL Server 导出副本，1,246 张表。
- `assets/sources/juyuan-help.json`：官方帮助页的公共表、公共字段和从表约定，排除了登录章节。
- `assets/dictionary.sqlite`：表卡片、原文行、加权中文词索引、关系证据和问题清单。
- `references/search_terms.json`：业务别名和已核对的检索路由；路由仅用于排名，不证明权限或关联。
- `scripts/build_index.py`、`scripts/relation_rules.py`：解析、构建和严格关联抽取。未可靠解析的原文保留为问题，不编造连接键。

无需在线服务即可使用；不得在 skill、索引或脚本中保存账号、密码、Cookie、Token 或登录态，也不得将字典上传第三方。更新时保留新旧原始文件区别，先构建新索引、运行测试，再经核对替换：

```bash
python3 "$SKILL/scripts/build_index.py" --sources "$SKILL/assets/sources" --source-date YYYY-MM-DD --output "$SKILL/assets/dictionary-new.sqlite"
JY_DICTIONARY_DB="$SKILL/assets/dictionary-new.sqlite" python3 "$SKILL/scripts/test_dictionary.py"
```

构建器不覆盖现有输出。先验证新索引，替换后再使用默认路径重新运行测试。离线字典不会自动跟随生产结构更新；官方建议必须离线使用时更新周期不超过一周。过期索引可以提供候选线索，但不能替代当前表结构核验。
