# MAC库数据表结构、样例数据以及关系描述

> MAC数据库是深南研究平台的数据库，用于存储研究数据。
> 深南平台提供了数据可视化、在线报告编辑等核心金融投研功能。
> 当前涉及的内容主要是深南中的两类报告以及涉及到的图表，Word类报告命名为`Article`，PPT类报告内部命名为`Report`，图表为`Chart`。
> 除了核心组件外，还有很多用于信息结构化子数据类型，例如`Text`、`Structure`等。
> 请参考以下数据描述和具体数据表，构建数据拉取工具以及数据拼接逻辑，将因结构化而散落的各类数据拼接成两类数据：Word和PPT，然后用于后续特征清洗和数据标注的工作。

## 关系

核心组件主要是`Article`、`Report`和`Chart`，每个组件之间通过不同的链接件串并联，形成了一个树状的数据结构。
`Control`为`Chart`提供选择功能，并将选择值以变量形式注入`source_code`和`visualize_code`的计算过程并影响结果
`CustomChart`是`Chart`的镜像，图表完成后支持用于通过镜像复制的形式引用到报告中，后续原图的任何调整都不会影响报告中图表的重放。
`Text`是平台的文本组件，用于存储文本内容，是报告的主要子组件，但是平台中不是所有长文本都存在`Text`中，这里有部分设计上的瑕疵，但不影响整体结构的理解。
`Image`是平台的静态图片组件。Report 的页面组件既可能由 ItemStructure 直接
指向 Text/Chart/Image，也可能先指向 Component 后继续展开；Text HTML 中的
`img src` 还可按 `Image.V_PATH` 对齐同一原图。Report 的
`V_STRUCTURE_ROOT_ID` 命中 `T_MAC_APP_ITEM_STRUCTURE.V_ID`，Structure 节点
按自身 `V_ITEM_ID/V_APP_ID` 路由：`APP_ID=2/3/7/8` 分别表示
Chart（或 CustomChart）、Article、Component、Text，`APP_ID=9/14/22`
表示 Image。各实体表的数字
主键会重号，禁止忽略 `V_APP_ID` 后按 `V_ITEM_ID` 在多表中猜类型；
`APP_ID=2` 因没有 `V_IS_CUSTOM`，必须在 Chart/CustomChart 两表中唯一命中。
`Report`是一个基于深层嵌套形式而实现的类PPT工具，前端通过`Structure`嵌套和层级类型，将`Report`一层层渲染出PPT页面（page）和页面中的自定义空间（comp），然后再通过comp内的关联组件类型来确定具体渲染图表还是文本。
`Topic`是平台中对报告的分类机制，通过将分类设计为实例，允许管理员基于实际业务场景自建分类并归纳报告。`Article`和`Report`都有涉及，并且`Topic.title`可能会接管报告的标题，因此如果报告缺失标题且有关联`Topic`，则需要使用`Topic.title` + `Article.v_version`来确定标题，例如“异动市场点评_第[176]期”

```mermaid
flowchart LR
    Topic["Topic<br/>V_ID (PK)<br/>V_TITLE<br/>V_PRIMARY_APP_ID"]
    TopicItem["Topic_Item<br/>V_TOPIC_ID<br/>V_ITEM_ID<br/>V_APP_ID<br/>V_PRIORITY"]
    Article["Article<br/>V_ID (PK)<br/>V_TOPIC_ID<br/>V_BODY_ID<br/>V_VERSION"]
    ArticleBody["Article_Body<br/>V_ARTICLE_ID<br/>V_COMPONENT_ID<br/>V_ORDER"]
    Report["Report<br/>V_ID (PK)<br/>V_TOPIC_ID<br/>V_STRUCTURE_ROOT_ID<br/>V_VERSION"]
    Structure["ItemStructure<br/>V_ID (PK)<br/>V_PARENT_ID<br/>V_ITEM_ID<br/>V_APP_ID<br/>V_INDEX"]
    Component["Component<br/>V_ID (PK)<br/>V_ITEM_ID<br/>V_APP_ID"]
    Text["Text<br/>V_ID (PK)<br/>V_CONTENT"]
    Image["Image<br/>V_ID (PK)<br/>V_PATH<br/>V_TITLE"]
    AssetInventory["回放静态资源清单<br/>Article/Report img + 已引用 CustomChart/Image"]
    StaticAsset["本地静态资产<br/>.data/static/software/... 或 http/..."]
    CustomChart["Chart_Custom<br/>V_ID (PK)<br/>V_PARENT_ID<br/>V_FILTER_ID"]
    Chart["Chart<br/>V_ID (PK)<br/>V_FILTER_ID"]
    Filter["Filter<br/>V_ID (PK)"]
    FilterControl["Filter_Control<br/>V_FILTER_ID<br/>V_CONTROL_ID<br/>V_ORDER"]
    Control["Control<br/>V_ID (PK)"]

    Topic -->|"V_ID = V_TOPIC_ID"| TopicItem
    TopicItem -->|"V_APP_ID = 3；V_ITEM_ID = V_ID"| Article
    TopicItem -->|"V_APP_ID = 6；V_ITEM_ID = V_ID"| Report
    Article -->|"V_TOPIC_ID = V_ID；直接分类/标题接管"| Topic
    Report -->|"V_TOPIC_ID = V_ID；直接分类/标题接管"| Topic

    Article -->|"V_ID = V_ARTICLE_ID"| ArticleBody
    ArticleBody -->|"V_COMPONENT_ID = V_ID"| Component
    Article -->|"V_BODY_ID = V_ID（v3）"| Text
    Component -->|"V_APP_ID = 8；V_ITEM_ID = V_ID（v1）"| Text
    Component -->|"V_APP_ID = 3；V_ITEM_ID = V_ID（v2递归）"| Article

    Report -->|"V_STRUCTURE_ROOT_ID = V_ID"| Structure
    Structure -->|"V_PARENT_ID = V_ID（递归）"| Structure
    Structure -->|"V_APP_ID = 2；V_ITEM_ID 唯一命中"| Chart
    Structure -->|"V_APP_ID = 2；V_ITEM_ID 唯一命中"| CustomChart
    Structure -->|"V_APP_ID = 3；V_ITEM_ID = V_ID"| Article
    Structure -->|"V_APP_ID = 7；V_ITEM_ID = V_ID"| Component
    Structure -->|"V_APP_ID = 8；V_ITEM_ID = V_ID"| Text
    Structure -->|"V_APP_ID = 9；V_ITEM_ID = V_ID"| Image
    Structure -->|"V_APP_ID = 14/22；历史/新版图片协议"| Image
    Component -->|"V_APP_ID = 7；V_ITEM_ID = V_ID（可递归）"| Component
    Component -->|"V_APP_ID = 2；V_IS_CUSTOM = 0"| Chart
    Component -->|"V_APP_ID = 2；V_IS_CUSTOM = 1"| CustomChart
    Component -->|"V_APP_ID = 3"| Article
    Component -->|"V_APP_ID = 8"| Text
    Component -->|"V_APP_ID = 9"| Image
    Text -. "HTML data-card ID" .-> Chart
    Text -. "HTML data-card ID" .-> CustomChart
    Text -. "HTML img src = V_PATH" .-> Image
    Text -. "全部 HTML img src" .-> AssetInventory
    CustomChart -. "cover_chart_{int(V_ID)}_0.png" .-> AssetInventory
    Image -. "V_PATH" .-> AssetInventory
    AssetInventory -. "locator去重 → 内网下载 → hash校验" .-> StaticAsset
    CustomChart -->|"V_PARENT_ID = V_ID（镜像来源）"| Chart

    Chart -->|"V_FILTER_ID = V_ID"| Filter
    CustomChart -->|"V_FILTER_ID = V_ID"| Filter
    Filter -->|"V_ID = V_FILTER_ID"| FilterControl
    FilterControl -->|"V_CONTROL_ID = V_ID"| Control
```

Topic 有两条互补的勾稽路径：

1. `Article/Report.V_TOPIC_ID → Topic.V_ID` 是报告根保存的直接分类关系；
2. `Topic → Topic_Item → Article/Report` 是分类实例保存的反向成员关系，其中
   `Topic_Item.V_APP_ID=3` 表示 Article，`V_APP_ID=6` 表示 Report。

两条路径需要合并去重但分别保留血缘。如果报告根的 `V_TITLE` 为空，且能按
“根 `V_TOPIC_ID` 原始顺序优先、再按 `Topic_Item.V_PRIORITY` 与 Topic ID”
稳定解析到非空 `Topic.V_TITLE`，回放标题使用
`{Topic.V_TITLE}_第[{Article/Report.V_VERSION}]期`。原始空标题、采用的 Topic、
标题生成规则和无法解析的 Topic 引用都必须保留在审计字段中。

## 数据表结构和样例数据

用于训练的数据应该是正式发布的报告，因此需要基于根节点的状态进行筛选，并基于筛选出来的根节点列表反向搜索涉及到的子组件、相关图表等数据。
一般发布的报告主要由三个字段来确定：`is_visible`=1 是否可见；`v_valid_id`>=7 是否被发布（0为删除，1为在编辑，2-6为不同审核状态）；`v_level_id`<=4 发布级别是否公开（1为完全公开，2为投研可见，3为部门可见，4为个人可见）。

### Chart
图表，包含了基础图表、镜像图表和选择项信息

```oracle
-- MAC.T_MAC_APP_CHART definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_CHART;

CREATE TABLE MAC.T_MAC_APP_CHART (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_VERSION VARCHAR2(5) NULL,
	V_ORIENTED VARCHAR2(5) NOT NULL,
	V_SEC_VERSION VARCHAR2(5) NOT NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_LEVEL_ID VARCHAR2(15) NULL,
	V_VISIBLE VARCHAR2(1) NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_SOURCE VARCHAR2(255) NULL,
	V_TYPE VARCHAR2(20) NULL,
	V_DESCRIPTION_ID VARCHAR2(15) NULL,
	V_FILTER_ID VARCHAR2(15) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_PUBLISH_TIME VARCHAR2(15) NULL,
	V_COVER_ID VARCHAR2(15) NULL,
	V_RESOURCE_CODE CLOB NULL,
	V_VISUALIZATION CLOB NULL,
	V_UPLOADER VARCHAR2(50) NULL,
	V_SUB_RESOURCE_CODE CLOB NULL,
	V_SUB_VISUALIZATION CLOB NULL,
	V_SUB_TYPE VARCHAR2(20) NULL,
	V_SUB_TITLE_FIELD VARCHAR2(50) NULL,
	V_SUB_KEY VARCHAR2(50) NULL,
	V_PROPS CLOB NULL,
	V_FILTERS CLOB NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_USAGE VARCHAR2(255) NULL,
	V_GROUP_ID VARCHAR2(15) NULL,
	V_TEMPLATE_ID VARCHAR2(15) NULL,
	V_IS_TEMPLATE VARCHAR2(2) NULL,
	V_VOLATILE VARCHAR2(5) NULL,
	V_IS_PY_CHART VARCHAR2(2) NULL,
	V_RESOURCE_CODE_ID VARCHAR2(15) NULL,
	V_RESOURCE_CODE_VERSION_ID VARCHAR2(15) NULL,
	V_VISUALIZATION_ID VARCHAR2(15) NULL,
	V_VISUALIZATION_VERSION_ID VARCHAR2(15) NULL,
	V_SUB_RESOURCE_CODE_ID VARCHAR2(15) NULL,
	V_SUB_RESOURCE_CODE_VERSION_ID VARCHAR2(15) NULL,
	V_SUB_VISUALIZATION_ID VARCHAR2(15) NULL,
	V_SUB_VISUALIZATION_VERSION_ID VARCHAR2(15) NULL,
	V_CURSOR_NAMES VARCHAR2(255) NULL,
	CONSTRAINT SYS_C0011403 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011405 CHECK ("V_ORIENTED" IS NOT NULL),
	CONSTRAINT SYS_C0011406 CHECK ("V_SEC_VERSION" IS NOT NULL),
	CONSTRAINT SYS_C0011407 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011407 ON MAC.T_MAC_APP_CHART (V_ID);
```
```text
V_ID           |V_PARENT_ID    |V_VERSION|V_ORIENTED|V_SEC_VERSION|V_VALID_ID     |V_LEVEL_ID     |V_VISIBLE|V_TITLE                         |V_SOURCE           |V_TYPE          |V_DESCRIPTION_ID|V_FILTER_ID    |V_CREATE_TIME |V_PUBLISH_TIME|V_COVER_ID     |V_RESOURCE_CODE                                                                                                                                                                                                                                                |V_VISUALIZATION                                                                                                                                                                                                                                                |V_UPLOADER |V_SUB_RESOURCE_CODE                                                                                                                                                                                                                                            |V_SUB_VISUALIZATION                                                                                                                                                                                                                                            |V_SUB_TYPE      |V_SUB_TITLE_FIELD|V_SUB_KEY |V_PROPS|V_FILTERS|V_GID                           |V_UPDATE_TIME |V_USAGE|V_GROUP_ID     |V_TEMPLATE_ID|V_IS_TEMPLATE|V_VOLATILE|V_IS_PY_CHART|V_RESOURCE_CODE_ID|V_RESOURCE_CODE_VERSION_ID|V_VISUALIZATION_ID|V_VISUALIZATION_VERSION_ID|V_SUB_RESOURCE_CODE_ID|V_SUB_RESOURCE_CODE_VERSION_ID|V_SUB_VISUALIZATION_ID|V_SUB_VISUALIZATION_VERSION_ID|V_CURSOR_NAMES |
---------------+---------------+---------+----------+-------------+---------------+---------------+---------+--------------------------------+-------------------+----------------+----------------+---------------+--------------+--------------+---------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+-----------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+----------------+-----------------+----------+-------+---------+--------------------------------+--------------+-------+---------------+-------------+-------------+----------+-------------+------------------+--------------------------+------------------+--------------------------+----------------------+------------------------------+----------------------+------------------------------+---------------+
000000000001183|               |00001    |V         |00001        |000000000000001|000000000000001|0        |行业财务分析(可叠加多个财务指标和宏观指标)1         |南方基金,Wind          |chart,stockChart|000000000000927 |               |20210125140735|20210125140735|000000000011041|import re¶temp0 = pd.read_sql("""¶SELECT A.TRADE_CODE, B.SEC_NAME, A.INDICATOR_NAME, REPLACE(SUBSTR(INDICATOR_DESCR, 1, INSTR(INDICATOR_DESCR,'(')-1), '行业', '') AS INDICATOR, A.DT AS x, A.INDICATOR_VALUE AS y¶FROM cn_eq_index_finindic_psy A ¶LEFT JOIN cn_|const series = [];¶const yAxis = [];¶¶for (let [key, value] of Object.entries(data[1])) {¶    if (value.length === 0) {¶        continue;¶    }¶    value.map((type, idx) => {¶        let seriesData = data[0].table.filter(i => i.INDICATOR_NAME === type);¶ |panshuiyang|                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |                |                 |          |       |         |1a872726e56811ebb0860050569d2cfa|20210125140735|       |000000000000002|             |             |          |             |                  |                          |                  |                          |                      |                              |                      |                              |               |
000000000001567|               |00001    |V         |00032        |000000000000008|000000000000002|1        |个股长期收益拆分：股价涨幅与盈利增速              |南方基金,Wind          |chart,chart     |000000000035038 |000000000000791|20210318094320|20210318101731|000000000011043|import numpy as np¶beginDT = pd.read_sql("SELECT MAX(DT) AS DT FROM MKT.CN_EQ_INDEX_MKTINFO WHERE TRADE_CODE = '000001.SH' AND DT < '{0}'".format(filters[0][0]), cursor['mkt'])['dt'][0]¶endDT = pd.read_sql("SELECT MAX(DT) AS DT FROM MKT.CN_EQ_INDEX_MKTINF|var series = [];¶¶data[0].table.map(function(v, i){¶    series.push({x: v['np_chg']*100, y: v['close_chg']*100, nm: v['sec_name'], isindex: v['industry_sw_i'], color: v['color']});¶});¶¶setOptions({¶    chart: {¶        type:'scatter',¶    },¶    xAxis: {|xugonglei  |                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |                |                 |          |       |         |1a872728e56811ebb2030050569d2cfa|20220125141118|       |000000000000003|             |             |          |             |                  |                          |                  |                          |                      |                              |                      |                              |               |
```

#### Filter
```oracle
-- MAC.T_MAC_APP_FILTER definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_FILTER;

CREATE TABLE MAC.T_MAC_APP_FILTER (
	V_ID VARCHAR2(15) NOT NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_SUBMIT_METHOD VARCHAR2(10) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0011395 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011396 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011396 ON MAC.T_MAC_APP_FILTER (V_ID);
```
```text
V_ID           |V_TITLE|V_SUBMIT_METHOD|V_GID                           |V_UPDATE_TIME |
---------------+-------+---------------+--------------------------------+--------------+
000000000000847|       |submit         |1a4465ede56811eb94a40050569d2cfa|20210715202804|
000000000000848|       |submit         |1a4465eee56811eb88af0050569d2cfa|20210715202804|
000000000000849|       |submit         |1a4465efe56811eb8e880050569d2cfa|20220610141854|
000000000000850|       |submit         |1a4465f0e56811ebb7a60050569d2cfa|20210715202804|
000000000000851|       |submit         |1a4465f2e56811eb994c0050569d2cfa|20210715202804|
000000000000852|       |submit         |1a4465f3e56811eb939f0050569d2cfa|20230927202817|
000000000000854|       |submit         |1a4465f9e56811ebbe9e0050569d2cfa|20211221143156|
```

#### Filter_Control
```oracle
-- MAC.T_MAC_APP_FILTER_CONTROL definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_FILTER_CONTROL;

CREATE TABLE MAC.T_MAC_APP_FILTER_CONTROL (
	V_FILTER_ID VARCHAR2(15) NOT NULL,
	V_CONTROL_ID VARCHAR2(15) NOT NULL,
	V_ORDER VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0011399 CHECK ("V_FILTER_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011400 PRIMARY KEY (V_FILTER_ID,V_CONTROL_ID)
);
CREATE UNIQUE INDEX SYS_C0011400 ON MAC.T_MAC_APP_FILTER_CONTROL (V_FILTER_ID,V_CONTROL_ID);
```
```text
V_FILTER_ID    |V_CONTROL_ID   |V_ORDER|
---------------+---------------+-------+
000000000010293|000000000013151|0      |
000000000000525|000000000014805|0      |
000000000000314|000000000014758|0      |
000000000000103|000000000014747|0      |
000000000001091|000000000013565|0      |
000000000001091|000000000013566|1      |
000000000001091|000000000013567|2      |
```

#### Control
```oracle
-- MAC.T_MAC_APP_CONTROL definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_CONTROL;

CREATE TABLE MAC.T_MAC_APP_CONTROL (
	V_ID VARCHAR2(15) NOT NULL,
	V_RESOURCE_CODE CLOB NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_FORM_TYPE VARCHAR2(20) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_ADDABLE VARCHAR2(5) NULL,
	V_ITEM_ID VARCHAR2(15) NULL,
	V_APP_ID VARCHAR2(15) NULL,
	V_INDEX VARCHAR2(5) NULL,
	V_RESOURCE_CODE_ID VARCHAR2(15) NULL,
	V_RESOURCE_CODE_VERSION_ID VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0011391 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011392 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011392 ON MAC.T_MAC_APP_CONTROL (V_ID);
```
```text
V_ID           |V_RESOURCE_CODE                                                                                                                                                                                                                                                |V_TITLE|V_FORM_TYPE|V_GID                           |V_UPDATE_TIME |V_ADDABLE|V_ITEM_ID      |V_APP_ID       |V_INDEX|V_RESOURCE_CODE_ID|V_RESOURCE_CODE_VERSION_ID|
---------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+-------+-----------+--------------------------------+--------------+---------+---------------+---------------+-------+------------------+--------------------------+
000000000001437|codes= pd.read_sql(¶    u"""¶    select¶        s_info_windcode || '(' || s_info_name || ')' as text,¶        s_info_windcode || '(' || s_info_name || ')' as value¶    from ¶        wind.AIndexDescription¶    where¶        SUBSTR(s_info_windcode,8,9) in (|指数代码   |MultiSelect|e7559768be5711ed8ff90050569d5664|              |         |               |               |       |                  |                          |
000000000001438|from datetime import datetime, timedelta¶max_date = pd.read_sql(¶    "SELECT DT FROM cn_eq_index_mktinfo WHERE TRADE_CODE = '000001.SH' AND ROWNUM <= 250 ORDER BY DT DESC", ¶    cursor['market']¶)['dt']¶¶result = {¶    "default":[max_date[0]]¶}           |截止交易日  |DatePicker |e7559769be5711edaf940050569d5664|              |         |               |               |       |                  |                          |
```

#### CustomChart
```oracle
-- MAC.T_MAC_APP_CHART_CUSTOM definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_CHART_CUSTOM;

CREATE TABLE MAC.T_MAC_APP_CHART_CUSTOM (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_VERSION VARCHAR2(5) NOT NULL,
	V_ORIENTED VARCHAR2(5) NOT NULL,
	V_SEC_VERSION VARCHAR2(5) NOT NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_LEVEL_ID VARCHAR2(15) NULL,
	V_VISIBLE VARCHAR2(1) NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_SOURCE VARCHAR2(255) NULL,
	V_TYPE VARCHAR2(20) NULL,
	V_DESCRIPTION_ID VARCHAR2(15) NULL,
	V_FILTER_ID VARCHAR2(15) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_PUBLISH_TIME VARCHAR2(15) NULL,
	V_COVER_ID VARCHAR2(15) NULL,
	V_RESOURCE_CODE CLOB NULL,
	V_VISUALIZATION CLOB NULL,
	V_UPLOADER VARCHAR2(50) NULL,
	V_SUB_RESOURCE_CODE CLOB NULL,
	V_SUB_VISUALIZATION CLOB NULL,
	V_SUB_TYPE VARCHAR2(20) NULL,
	V_SUB_TITLE_FIELD VARCHAR2(50) NULL,
	V_SUB_KEY VARCHAR2(50) NULL,
	V_PROPS CLOB NULL,
	V_FILTERS CLOB NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_USAGE VARCHAR2(255) NULL,
	V_GROUP_ID VARCHAR2(15) NULL,
	V_VOLATILE VARCHAR2(5) NULL,
	V_IS_PY_CHART VARCHAR2(2) NULL,
	V_AUTO_UPDATE VARCHAR2(4) NULL,
	V_RESOURCE_CODE_ID VARCHAR2(15) NULL,
	V_RESOURCE_CODE_VERSION_ID VARCHAR2(15) NULL,
	V_VISUALIZATION_ID VARCHAR2(15) NULL,
	V_VISUALIZATION_VERSION_ID VARCHAR2(15) NULL,
	V_SUB_RESOURCE_CODE_ID VARCHAR2(15) NULL,
	V_SUB_RESOURCE_CODE_VERSION_ID VARCHAR2(15) NULL,
	V_SUB_VISUALIZATION_ID VARCHAR2(15) NULL,
	V_SUB_VISUALIZATION_VERSION_ID VARCHAR2(15) NULL,
	V_CURSOR_NAMES VARCHAR2(255) NULL,
	CONSTRAINT SYS_C0011408 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011409 CHECK ("V_VERSION" IS NOT NULL),
	CONSTRAINT SYS_C0011410 CHECK ("V_ORIENTED" IS NOT NULL),
	CONSTRAINT SYS_C0011411 CHECK ("V_SEC_VERSION" IS NOT NULL),
	CONSTRAINT SYS_C0011412 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011412 ON MAC.T_MAC_APP_CHART_CUSTOM (V_ID);
```
```text
V_ID           |V_PARENT_ID    |V_VERSION|V_ORIENTED|V_SEC_VERSION|V_VALID_ID     |V_LEVEL_ID     |V_VISIBLE|V_TITLE                      |V_SOURCE          |V_TYPE          |V_DESCRIPTION_ID|V_FILTER_ID    |V_CREATE_TIME |V_PUBLISH_TIME|V_COVER_ID     |V_RESOURCE_CODE                                                                                                                                                                                                                                                |V_VISUALIZATION                                                                                                                                                                                                                                                |V_UPLOADER  |V_SUB_RESOURCE_CODE|V_SUB_VISUALIZATION|V_SUB_TYPE|V_SUB_TITLE_FIELD|V_SUB_KEY|V_PROPS                                                                                                                                                                                                                                                        |V_FILTERS                                                                                                                                                                                                                                                      |V_GID                           |V_UPDATE_TIME |V_USAGE|V_GROUP_ID|V_VOLATILE|V_IS_PY_CHART|V_AUTO_UPDATE|V_RESOURCE_CODE_ID|V_RESOURCE_CODE_VERSION_ID|V_VISUALIZATION_ID|V_VISUALIZATION_VERSION_ID|V_SUB_RESOURCE_CODE_ID|V_SUB_RESOURCE_CODE_VERSION_ID|V_SUB_VISUALIZATION_ID|V_SUB_VISUALIZATION_VERSION_ID|V_CURSOR_NAMES|
---------------+---------------+---------+----------+-------------+---------------+---------------+---------+-----------------------------+------------------+----------------+----------------+---------------+--------------+--------------+---------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+------------+-------------------+-------------------+----------+-----------------+---------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+--------------------------------+--------------+-------+----------+----------+-------------+-------------+------------------+--------------------------+------------------+--------------------------+----------------------+------------------------------+----------------------+------------------------------+--------------+
000200000000006|000000000000009|00001    |C         |00001        |000000000000001|000000000000001|1        |A股市场情绪                       |南方基金,Wind         |chart,stockChart|000000000000378 |000000000000005|20210730095208|20210730095208|000000000010490|if filters[1][0] == 'TOTALA':¶    result['secname'] = '万得全A'¶    result[0] = pd.read_sql("SELECT DT AS x, N_CLOSE AS y FROM CN_EQ_INDEX_MKTINFO WHERE DT >= '20100101' AND TRADE_CODE = '881001.WI' AND DT <= '" + filters[0][0] + "' ORDER BY DT", cursor['mkt|let bands = [];¶const turnPct = data.turnpct.table;¶const begin = turnPct.filter((item, idx) => (¶    item.flag !== 0 && (turnPct[Math.max(idx-1, 0)].flag!== item.flag || idx === 0)¶)).map(item => ({¶    color: item.flag > 0 ? '#c8e8cf' : '#f9bcb0',¶    f|panyue      |                   |                   |          |                 |         |{}                                                                                                                                                                                                                                                             |[["20210729"], ["TOTALA"]]                                                                                                                                                                                                                                     |1a71b1fde56811ebaca20050569d2cfa|20210730100947|       |          |          |             |             |                  |                          |                  |                          |                      |                              |                      |                              |              |
000200000000007|000000000000009|00001    |C         |00000        |000000000000008|000000000000001|1        |A股市场情绪                       |南方基金,Wind         |chart,stockChart|000000000000378 |000000000000005|20210730095505|20210730095505|000000000010490|if filters[1][0] == 'TOTALA':¶    result['secname'] = '万得全A'¶    result[0] = pd.read_sql("SELECT DT AS x, N_CLOSE AS y FROM CN_EQ_INDEX_MKTINFO WHERE DT >= '20100101' AND TRADE_CODE = '881001.WI' AND DT <= '" + filters[0][0] + "' ORDER BY DT", cursor['mkt|let bands = [];¶const turnPct = data.turnpct.table;¶const begin = turnPct.filter((item, idx) => (¶    item.flag !== 0 && (turnPct[Math.max(idx-1, 0)].flag!== item.flag || idx === 0)¶)).map(item => ({¶    color: item.flag > 0 ? '#c8e8cf' : '#f9bcb0',¶    f|panyue      |                   |                   |          |                 |         |                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |1a71b1fde56811ebaca20050569d2cfa|20210730095505|       |          |          |             |             |                  |                          |                  |                          |                      |                              |                      |                              |              |
000200000000002|000000000000580|00001    |C         |00000        |000000000000008|000000000000001|         |资金面跟踪：利差走势                   |南方基金,Wind         |chart,stockChart|000000000000629 |000000000000438|20210718172648|20210718172648|000000000010742|import numpy as np¶import datetime¶trade_code1 = filters[0][0]¶trade_code2 = filters[1][0]¶¶beijianshu = pd.read_sql("SELECT DT, N_CLOSE FROM mkt.edbdata WHERE TRADE_CODE='{0}' AND DT <= '{1}' ORDER BY DT".format(trade_code1,filters[2][0]),cursor['edb']).|var series1 = [], series2 = [], series3 = [], series4 = [];¶¶data[0].table.map(function(v, i){¶    series1.push({x: v['dt'], y: v['jianshu'],QUANTILE: v.quantile_001, QUANTILE2020: v.quantile_001_2020, QUANTILE3Y: v.quantile_001_3y});¶    series2.push({x:|chenzilin   |                   |                   |          |                 |         |                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |1a7b3b73e56811eba4450050569d2cfa|20210718172648|       |          |          |             |             |                  |                          |                  |                          |                      |                              |                      |                              |              |
000200000000003|000000000000009|00001    |C         |00000        |000000000000008|000000000000001|1        |A股市场情绪                       |南方基金,Wind         |chart,stockChart|000000000000378 |000000000000005|20210730094943|20210730094943|000000000010490|if filters[1][0] == 'TOTALA':¶    result['secname'] = '万得全A'¶    result[0] = pd.read_sql("SELECT DT AS x, N_CLOSE AS y FROM CN_EQ_INDEX_MKTINFO WHERE DT >= '20100101' AND TRADE_CODE = '881001.WI' AND DT <= '" + filters[0][0] + "' ORDER BY DT", cursor['mkt|let bands = [];¶const turnPct = data.turnpct.table;¶const begin = turnPct.filter((item, idx) => (¶    item.flag !== 0 && (turnPct[Math.max(idx-1, 0)].flag!== item.flag || idx === 0)¶)).map(item => ({¶    color: item.flag > 0 ? '#c8e8cf' : '#f9bcb0',¶    f|lingtianbai |                   |                   |          |                 |         |                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |1a71b1fde56811ebaca20050569d2cfa|20210730094944|       |          |          |             |             |                  |                          |                  |                          |                      |                              |                      |                              |              |
000200000000001|000000000000580|00001    |C         |00000        |000000000000008|000000000000001|         |资金面跟踪：利差走势                   |南方基金,Wind         |chart,stockChart|000000000000629 |000000000000438|20210718172606|20210718172606|000000000010742|import numpy as np¶import datetime¶trade_code1 = filters[0][0]¶trade_code2 = filters[1][0]¶¶beijianshu = pd.read_sql("SELECT DT, N_CLOSE FROM mkt.edbdata WHERE TRADE_CODE='{0}' AND DT <= '{1}' ORDER BY DT".format(trade_code1,filters[2][0]),cursor['edb']).|var series1 = [], series2 = [], series3 = [], series4 = [];¶¶data[0].table.map(function(v, i){¶    series1.push({x: v['dt'], y: v['jianshu'],QUANTILE: v.quantile_001, QUANTILE2020: v.quantile_001_2020, QUANTILE3Y: v.quantile_001_3y});¶    series2.push({x:|chenzilin   |                   |                   |          |                 |         |                                                                                                                                                                                                                                                               |                                                                                                                                                                                                                                                               |1a7b3b73e56811eba4450050569d2cfa|20210718172607|       |          |          |             |             |                  |                          |                  |                          |                      |                              |                      |                              |              |
```

### Text
文本组件，用于存储文本内容，V_CONTENT是文本的核心内容，V_CONTENT通过加密形式存储，需要decode，decode过程如下。CustomChart和Text的关联关系是通过字符串作用的，前端会直接减V_CONTENT的HTML tag中存储的data-card数据渲染出独立的Chart组件，因此Chart和Text之间的关系需要通过正则来解析。
```python
import base64

def decode_base64(content):
    return bytes.decode(base64.b64decode(bytes(content if content else '', 'utf-8')))

def encode_base64(content):
    return bytes.decode(base64.b64encode(bytes(content if content else '', 'utf-8')))
```
```oracle
-- MAC.T_MAC_APP_TEXT definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_TEXT;

CREATE TABLE MAC.T_MAC_APP_TEXT (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_SOURCE VARCHAR2(100) NULL,
	V_UPLOADER VARCHAR2(15) NULL,
	V_CONTENT CLOB NULL,
	V_POINT VARCHAR2(255) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0011387 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011388 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011388 ON MAC.T_MAC_APP_TEXT (V_ID);
```
```text
V_ID           |V_PARENT_ID    |V_VALID_ID     |V_SOURCE      |V_UPLOADER  |V_CONTENT                                                                                                                                                                                                                                                      |V_POINT |V_GID                           |V_UPDATE_TIME |
---------------+---------------+---------------+--------------+------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+--------+--------------------------------+--------------+
000000000011393|               |000000000000001|              |xugonglei   |PHA+5a6Y5aqS6KGo5oCB5o+Q5oyv5L+h5b+D77yM5L2G5LuN6ZyA6K2m5oOV55+t5pyfPHNwYW4gc3R5bGU9ImNvbG9yOiByZ2IoNjUsIDY1LCA2NSk7IGZvbnQtZmFtaWx5OiBzYW5zLXNlcmlmOyBmb250LXNpemU6IDE0cHg7IGZvbnQtc3R5bGU6IG5vcm1hbDsgZm9udC12YXJpYW50LWxpZ2F0dXJlczogbm9ybWFsOyBmb250LXZhcml|        |998cc01cf21811ebbafa0242ac110002|20210801124319|
000000000011394|000000000010281|000000000000001|              |xugonglei   |PHA+PHN0cm9uZz4xPC9zdHJvbmc+PHN0cm9uZz7jgIHlvZPml6XluILlnLrlm57pob48L3N0cm9uZz48L3A+PHA+5LuK5pel5biC5Zy66L+O5p2l5by65Yqy5Y+N5by577yM5LiK6K+B5oyH5pWw44CB5rex6K+B5oiQ5oyH44CB5Yib5Lia5p2/5oyH5rao5bmF5YiG5Yir6L6+5YiwMS40OSXjgIEzLjA0JeOAgTUuMzIlLOS4pOW4guWQiOi|        |9991294af21811ebbafa0242ac110002|20210801124319|
000001000000072|               |000000000000001|南方基金          |            |[CLOB]                                                                                                                                                                                                                                                         |        |29e00059f36811ebba020050569d2cfa|20201016091128|
000001000000074|               |000000000000001|南方基金          |            |PHA+MTExMTExMTExPC9wPg==                                                                                                                                                                                                                                       |        |29e0005af36811eb9fcf0050569d2cfa|20201016102234|
```

### Article
文章组件，用于存储文章内容

```oracle
-- MAC.T_MAC_APP_ARTICLE definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_ARTICLE;

CREATE TABLE MAC.T_MAC_APP_ARTICLE (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_VERSION VARCHAR2(5) NULL,
	V_ORIENTED VARCHAR2(5) NOT NULL,
	V_SEC_VERSION VARCHAR2(5) NOT NULL,
	V_LEVEL_ID VARCHAR2(15) NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_VISIBLE VARCHAR2(1) NULL,
	V_TITLE VARCHAR2(512) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_PUBLISH_TIME VARCHAR2(15) NULL,
	V_COVER_ID VARCHAR2(15) NULL,
	V_UPLOADER VARCHAR2(50) NULL,
	V_ABSTRACT_ID VARCHAR2(15) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_TEMPLATE_ID VARCHAR2(15) NULL,
	V_FILTER_ID VARCHAR2(15) NULL,
	V_FILTERS CLOB NULL,
	V_GROUP_ID VARCHAR2(15) NULL,
	V_BODY_ID VARCHAR2(15) NULL,
	V_OLD_TEMPLATE_ID VARCHAR2(15) NULL,
	V_IS_TEMPLATE VARCHAR2(2) NULL,
	V_BODY_HTML CLOB NULL,
	V_TITLE_TYPE VARCHAR2(20) NULL,
	V_POSITION_ID VARCHAR2(15) NULL,
	V_SIGNATURE VARCHAR2(512) NULL,
	V_CUSTOM_IDS VARCHAR2(2048) NULL,
	V_PAGE_TYPE VARCHAR2(1) NULL,
	V_TOPIC_ID VARCHAR2(1024) NULL,
	V_CURSOR_NAMES VARCHAR2(255) NULL,
	CONSTRAINT SYS_C0011422 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011424 CHECK ("V_ORIENTED" IS NOT NULL),
	CONSTRAINT SYS_C0011425 CHECK ("V_SEC_VERSION" IS NOT NULL),
	CONSTRAINT SYS_C0011426 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011426 ON MAC.T_MAC_APP_ARTICLE (V_ID);
CREATE INDEX T_MAC_APP_ARTICLE_CREATE_IDX ON MAC.T_MAC_APP_ARTICLE (V_CREATE_TIME);
CREATE INDEX T_MAC_APP_ARTICLE_PUBLISH_IDX ON MAC.T_MAC_APP_ARTICLE (V_PUBLISH_TIME);
```
```text
V_ID           |V_PARENT_ID    |V_VERSION|V_ORIENTED|V_SEC_VERSION|V_LEVEL_ID     |V_VALID_ID     |V_VISIBLE|V_TITLE                   |V_CREATE_TIME |V_PUBLISH_TIME|V_COVER_ID|V_UPLOADER  |V_ABSTRACT_ID  |V_GID                           |V_UPDATE_TIME |V_TEMPLATE_ID  |V_FILTER_ID|V_FILTERS|V_GROUP_ID     |V_BODY_ID|V_OLD_TEMPLATE_ID|V_IS_TEMPLATE|V_BODY_HTML|V_TITLE_TYPE|V_POSITION_ID|V_SIGNATURE|V_CUSTOM_IDS|V_PAGE_TYPE|V_TOPIC_ID     |V_CURSOR_NAMES|
---------------+---------------+---------+----------+-------------+---------------+---------------+---------+--------------------------+--------------+--------------+----------+------------+---------------+--------------------------------+--------------+---------------+-----------+---------+---------------+---------+-----------------+-------------+-----------+------------+-------------+-----------+------------+-----------+---------------+--------------+
000000000010213|               |         |V         |00002        |000000000000003|000000000000007|1        |周度工作报告                    |              |20210725102443|          |hewenxin    |000000000011180|7ea252b8ecef11eba8990242ac110002|20210725103805|000000000000202|           |         |000000000000005|         |000000000000202  |             |           |            |             |           |            |           |               |              |
000000000010218|000000000010217|         |V         |00001        |000000000000001|000000000000001|1        |                          |              |20210725125356|          |zhaoziting  |000000000011196|d584be30ed0411eb970a0242ac110002|20210725125748|               |           |         |000000000000002|         |                 |             |           |            |             |           |            |           |               |              |
000000000010217|               |         |V         |00002        |000000000000003|000000000000007|1        |周度工作报告                    |              |20210725125356|          |zhaoziting  |000000000011192|54e9d422ed0411eb83a00242ac110002|20210725125750|000000000000202|           |         |000000000000005|         |000000000000202  |             |           |            |             |           |            |           |               |              |
000000000010222|000000000010221|         |V         |00001        |000000000000001|000000000000001|1        |                          |              |20210725143406|          |panyue      |000000000011208|2b792b7eed1311eba8990242ac110002|20210725144025|               |           |         |000000000000002|         |                 |             |           |            |             |           |            |           |               |              |
000000000010221|               |         |V         |00002        |000000000000003|000000000000007|1        |周度工作报告                    |              |20210725143406|          |panyue      |000000000011204|aeb0485ced1211eb83a00242ac110002|20210725144023|000000000000202|           |         |000000000000005|         |000000000000202  |             |           |            |             |           |            |           |               |              |
000000000010210|000000000010209|         |V         |00007        |000000000000001|000000000000001|1        |                          |              |20210724000732|          |chenzilin   |000000000011168|e0cc15caebd011eb82ee0242ac110002|20210725154407|               |           |         |000000000000002|         |                 |             |           |            |             |           |            |           |               |              |
```

##### Body
```oracle
-- MAC.T_MAC_APP_ARTICLE_BODY definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_ARTICLE_BODY;

CREATE TABLE MAC.T_MAC_APP_ARTICLE_BODY (
	V_ARTICLE_ID VARCHAR2(15) NOT NULL,
	V_COMPONENT_ID VARCHAR2(15) NOT NULL,
	V_ORDER VARCHAR2(5) NULL,
	V_INDEX VARCHAR2(5) NULL,
	CONSTRAINT SYS_C0011436 PRIMARY KEY (V_ARTICLE_ID,V_COMPONENT_ID)
);
CREATE UNIQUE INDEX SYS_C0011436 ON MAC.T_MAC_APP_ARTICLE_BODY (V_ARTICLE_ID,V_COMPONENT_ID);
```
```text
V_ARTICLE_ID   |V_COMPONENT_ID |V_ORDER|V_INDEX|
---------------+---------------+-------+-------+
000000000010223|000000000010873|0      |       |
000000000010225|000000000010875|0      |       |
000000000010224|000000000010874|0      |       |
000000000010224|000000000010876|1      |       |
000000000010224|000000000010877|2      |       |
000000000010280|000000000011009|0      |0      |
000000000010279|000000000011010|0      |0      |
000000000010279|000000000011011|1      |1      |
000000000010279|000000000011012|2      |2      |
000000000010281|000000000011014|0      |0      |
000000000010293|000000000011035|0      |0      |
```

### Report
PPT报告组件，以及其结构件和关节件
```oracle
-- MAC.T_MAC_APP_REPORT definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_REPORT;

CREATE TABLE MAC.T_MAC_APP_REPORT (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_VERSION VARCHAR2(5) NULL,
	V_ORIENTED VARCHAR2(5) NOT NULL,
	V_SEC_VERSION VARCHAR2(5) NOT NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_LEVEL_ID VARCHAR2(15) NULL,
	V_VISIBLE VARCHAR2(1) NULL,
	V_STRUCTURE_ROOT_ID VARCHAR2(15) NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_SUB_TITLE VARCHAR2(1024) NULL,
	V_TASK_ID VARCHAR2(15) NULL,
	V_FREQ VARCHAR2(2) NULL,
	V_UPLOADER VARCHAR2(50) NULL,
	V_PUBLISH_TIME VARCHAR2(15) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_SIGNATURE VARCHAR2(255) NULL,
	V_GROUP_ID VARCHAR2(15) NULL,
	V_TEMPLATE_ID VARCHAR2(15) NULL,
	V_IS_TEMPLATE VARCHAR2(2) NULL,
	V_TOPIC_ID VARCHAR2(1024) NULL,
	V_LOCK VARCHAR2(1) NULL,
	V_CURSOR_NAMES VARCHAR2(255) NULL,
	CONSTRAINT SYS_C0011496 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011498 CHECK ("V_ORIENTED" IS NOT NULL),
	CONSTRAINT SYS_C0011499 CHECK ("V_SEC_VERSION" IS NOT NULL),
	CONSTRAINT SYS_C0011500 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011500 ON MAC.T_MAC_APP_REPORT (V_ID);
```
```text
V_ID           |V_PARENT_ID|V_VERSION|V_ORIENTED|V_SEC_VERSION|V_VALID_ID     |V_LEVEL_ID     |V_VISIBLE|V_STRUCTURE_ROOT_ID|V_TITLE             |V_SUB_TITLE   |V_TASK_ID|V_FREQ|V_UPLOADER  |V_PUBLISH_TIME|V_CREATE_TIME |V_GID                           |V_UPDATE_TIME |V_SIGNATURE|V_GROUP_ID     |V_TEMPLATE_ID|V_IS_TEMPLATE|V_TOPIC_ID|V_LOCK|V_CURSOR_NAMES|
---------------+-----------+---------+----------+-------------+---------------+---------------+---------+-------------------+--------------------+--------------+---------+------+------------+--------------+--------------+--------------------------------+--------------+-----------+---------------+-------------+-------------+----------+------+--------------+
000000000000082|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000217    |流动性结束               |              |         |      |tangxiaodong|              |20201111095935|4258808bf37711eba29e0050569d2cfa|20201111095935|           |000000000000002|             |             |          |      |              |
000000000000083|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000218    |流动性XXX              |test          |         |      |linxianbin  |20201130155442|20201130155442|4258808cf37711ebb7eb0050569d2cfa|20201130155457|           |000000000000002|             |             |          |      |              |
000000000000084|           |2.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000218    |流动性XXX              |              |         |      |tangxiaodong|              |20201111102058|4258808df37711eb83e20050569d2cfa|20201111102058|           |000000000000002|             |             |          |      |              |
000000000000085|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000224    |流动性                 |              |         |      |tangxiaodong|              |20201111112623|4258808ef37711eb9f120050569d2cfa|20201111112623|           |000000000000002|             |             |          |      |              |
000000000000086|           |2.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000224    |流动性                 |              |         |      |tangxiaodong|              |20201116170610|4258808ff37711ebbb660050569d2cfa|20201116170610|           |000000000000002|             |             |          |      |              |
000000000000088|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000227    |测试新建报告20201113001   |              |         |      |linxianbin  |              |20201113183314|42588091f37711eb88820050569d2cfa|20201113183314|           |000000000000002|             |             |          |      |              |
000000000000089|           |2.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000227    |测试新建报告20201113001   |              |         |      |linxianbin  |              |20201116120633|42588092f37711eba4060050569d2cfa|20201116120633|           |000000000000002|             |             |          |      |              |
000000000000090|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000229    |测试新建报告202011130002  |              |         |      |linxianbin  |              |20201113184330|42588093f37711eb956b0050569d2cfa|20201113184330|           |000000000000002|             |             |          |      |              |
000000000000091|           |2.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000229    |测试新建报告202011130002  |              |         |      |linxianbin  |              |20201113185158|42588094f37711eb8ffe0050569d2cfa|20201113185158|           |000000000000002|             |             |          |      |              |
000000000000092|           |1.0      |V         |00000        |000000000000000|000000000000001|0        |000000000000246    |权益资产                |              |         |      |tangxiaodong|              |20201114065117|42588095f37711eb9d4f0050569d2cfa|20201114065117|           |000000000000002|             |             |          |      |              |
000000000000093|           |1.0      |V         |00000        |000000000000000|000000000000001|1        |000000000000247    |最后一次测试              |              |         |      |tangxiaodong|              |20201116021140|42588096f37711eb91a70050569d2cfa|20201116021140|           |000000000000002|             |             |          |      |              |
000000000000094|           |1.0      |V         |00000        |000000000000000|000000000000001|1        |000000000000248    |全球配置下的A股展望          |              |         |      |tangxiaodong|              |20201116065504|42588097f37711ebb51f0050569d2cfa|20201116065504|           |000000000000002|             |             |          |      |              |
```

#### ItemStructure（raw 逻辑名：Structure）
```oracle
-- MAC.T_MAC_APP_ITEM_STRUCTURE definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_ITEM_STRUCTURE;

CREATE TABLE MAC.T_MAC_APP_ITEM_STRUCTURE (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID VARCHAR2(15) NULL,
	V_TYPE VARCHAR2(255) NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_INDEX VARCHAR2(5) NULL,
	V_GID VARCHAR2(32) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_ITEM_ID VARCHAR2(15) NULL,
	V_APP_ID VARCHAR2(15) NULL,
	V_CREATOR VARCHAR2(255) NULL,
	V_LAYOUT_SYSTEM VARCHAR2(255) NULL,
	V_PROPS CLOB NULL,
	V_ORIGIN_ID VARCHAR2(2) NULL,
	V_IS_INFORM VARCHAR2(2) NULL,
	V_COVER_ID VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0031013 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0031014 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0031014 ON MAC.T_MAC_APP_ITEM_STRUCTURE (V_ID);
```
```text
V_ID           |V_PARENT_ID    |V_TYPE|V_TITLE              |V_INDEX|V_GID                           |V_CREATE_TIME |V_UPDATE_TIME |V_VALID_ID     |V_ITEM_ID      |V_APP_ID       |V_CREATOR   |V_LAYOUT_SYSTEM|V_PROPS|V_ORIGIN_ID|V_IS_INFORM|V_COVER_ID     |
---------------+---------------+------+---------------------+-------+--------------------------------+--------------+--------------+---------------+---------------+---------------+------------+---------------+-------+-----------+-----------+---------------+
000000000036032|               |cover |测试卡顿                 |5      |31f57db560a211ed88230050569d2cfa|20221017105423|20221110104846|000000000000001|               |               |zuoyafei    |               |       |           |0          |               |
000000000002427|000000000036034|comp  |                     |0      |947718144dc711edaf360242ac110002|20221110104846|20221110104846|000000000000001|000000000089905|000000000000008|zuoyafei    |coordination   |       |           |0          |               |
```

> 以下样例来自已废弃的 `T_MAC_APP_STRUCTURE`，仅保留为版本迁移背景，不得用于
> 新增导出或 canonical 关系解析。

```text
V_ID           |V_PARENT_ID    |V_TYPE|V_LEVEL|V_TITLE|V_COMPONENT_ID |V_COMPONENT_DIRECTION|V_COMPONENT_SIZE|V_COMPONENT_RATIO|V_TEXT_ID|V_TEXT_SIZE|V_INDEX|V_HIGHLIGHT_ID|V_GID                           |V_UPDATE_TIME |V_IS_TEMPLATE|V_CONDITION|V_STYLE|
---------------+---------------+------+-------+-------+---------------+---------------------+----------------+-----------------+---------+-----------+-------+--------------+--------------------------------+--------------+-------------+-----------+-------+
000000000043900|000000000043733|page  |       |       |000000000092552|                     |                |                 |         |           |19     |              |69162a9090aa11edaec50242ac110002|20230309142335|             |           |       |
000000000043903|000000000043733|page  |       |       |000000000092568|                     |                |                 |         |           |20     |              |c4bc919890b111edb6ce0242ac110002|20230309142335|             |           |       |
000000000043894|000000000043733|page  |       |       |000000000092525|                     |                |                 |         |           |17     |              |7d37d42c90a711ed8e150242ac110002|20230309142334|             |           |       |
000000000043896|000000000043733|page  |       |       |000000000092533|                     |                |                 |         |           |18     |              |6a9b36e690a811ed886b0242ac110002|20230309142334|             |           |       |
000000000043897|000000000043733|page  |       |       |000000000092537|                     |                |                 |         |           |16     |              |1fba8a2290a911edaf990242ac110002|20230309142330|             |           |       |
000000000043872|000000000043733|page  |       |       |000000000092497|                     |                |                 |         |           |14     |              |fd10184e909311edb9d10242ac110002|20230309142329|             |           |       |
000000000043874|000000000043733|page  |       |       |000000000092505|                     |                |                 |         |           |15     |              |19cb1804909811ed9f720242ac110002|20230309142329|             |           |       |
000000000043868|000000000043733|page  |       |       |000000000092479|                     |                |                 |         |           |13     |              |a56daa4c908511edaa830242ac110002|20230309142328|             |           |       |
000000000043742|000000000043733|page  |       |       |000000000092258|                     |                |                 |         |           |12     |              |46f699108ff411eda0e80242ac110002|20230309142324|             |           |       |
000000000043751|000000000043733|page  |       |       |000000000092291|                     |                |                 |         |           |11     |              |4f18f7a08ff911edbce20242ac110002|20230309142322|             |           |       |
000000000043748|000000000043733|page  |       |       |000000000092277|                     |                |                 |         |           |10     |              |9e728ede8ff811eda3560242ac110002|20230309142321|             |           |       |
000000000043744|000000000043733|page  |       |       |000000000092262|                     |                |                 |         |           |9      |              |96c33c828ff411edbc1e0242ac110002|20230309142319|             |           |       |
000000000043884|000000000043733|page  |       |       |000000000092513|                     |                |                 |         |           |8      |              |e713e65290a611ed886b0242ac110002|20230309142319|             |           |       |
000000000043901|000000000043733|page  |       |       |000000000092556|                     |                |                 |         |           |7      |              |b90f0cc890ab11ed82590242ac110002|20230309142317|             |           |       |
000000000043873|000000000043733|page  |       |       |000000000092501|                     |                |                 |         |           |6      |              |489e9216909611edb1cb0242ac110002|20230309142316|             |           |       |
000000000043746|000000000043733|page  |       |       |000000000092270|                     |                |                 |         |           |5      |              |3a7c01588ff811eda5df0242ac110002|20230309142315|             |           |       |
000000000043745|000000000043733|page  |       |       |000000000092266|                     |                |                 |         |           |4      |              |57f969928ff711edbce20242ac110002|20230309142314|             |           |       |
000000000043734|000000000043733|page  |       |       |000000000092244|                     |                |                 |         |           |3      |              |dfc2dcb68fe111edb53f0242ac110002|20230309142313|             |           |       |
000000000043904|000000000043733|page  |       |       |000000000092572|                     |                |                 |         |           |2      |              |ae54b95290b211eda47f0242ac110002|20230309142313|             |           |       |
000000000043733|               |cover |       |       |               |                     |                |                 |         |           |0      |              |dcaee8948fe111ed9a070242ac110002|20230309142312|             |           |       |
```

#### Component
```oracle
-- MAC.T_MAC_APP_COMPONENT definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_COMPONENT;

CREATE TABLE MAC.T_MAC_APP_COMPONENT (
	V_ID VARCHAR2(15) NOT NULL,
	V_ITEM_ID VARCHAR2(15) NULL,
	V_APP_ID VARCHAR2(15) NULL,
	V_IS_CUSTOM VARCHAR2(15) NULL,
	V_GID VARCHAR2(32) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	CONSTRAINT SYS_C0011466 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011467 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011467 ON MAC.T_MAC_APP_COMPONENT (V_ID);
```
```text
V_ID           |V_ITEM_ID      |V_APP_ID       |V_IS_CUSTOM|V_GID                           |V_UPDATE_TIME |
---------------+---------------+---------------+-----------+--------------------------------+--------------+
000000000010012|000000000010006|000000000000008|0          |3edf7500d55211eb8eaf00505685a693|20210625091118|
000000000010013|000000000010007|000000000000008|0          |3ee6991ed55211eba1da00505685a693|20210625091118|
000000000010036|000000000010049|000000000000008|1          |08bb151cd5b811eb84690050569d92be|20210625215755|
000000000010032|000000000010007|000000000000003|1          |afd3c2b0d5b711eb87f10050569d92be|20210625215755|
000000000010033|000000000010050|000000000000008|1          |afd8f9c0d5b711ebab620050569d92be|20210625215755|
000000000010034|000000000010051|000000000000008|1          |afddbe5ed5b711eb97410050569d92be|20210625215755|
000000000010053|000000000010097|000000000000008|1          |dedcff8ad67f11ebb7060050569d92be|20210626211025|
000000000010045|000000000010020|000000000000003|1          |f7e8b85ed67911eb922c0050569d92be|20210626211026|
000000000010046|000000000010100|000000000000008|1          |f7f62162d67911ebb8800050569d92be|20210626211026|
000000000010047|000000000010101|000000000000008|1          |f8023314d67911ebb9f40050569d92be|20210626211026|
000000000010620|000000000010718|000000000000008|0          |0b196154e18511ebaafe00505685a693|20210710215936|
000000000010617|000000000010114|000000000000003|0          |7b42dceee18311eb9b9e00505685a693|20210710215936|
000000000010618|000000000010714|000000000000008|0          |7b51252ee18311eb93e600505685a693|20210710215936|
000000000010619|000000000010715|000000000000008|0          |7b5aaab0e18311eba37e00505685a693|20210710215936|
000000000010652|000000000010793|000000000000008|0          |55e5ce4ce24911eb9c510050569d92be|20210718163616|
000000000010648|000000000010127|000000000000003|0          |221e6a7ae24911eb990e0050569d92be|20210718163616|
000000000010649|000000000010787|000000000000008|0          |222cdee2e24911eb9fc70050569d92be|20210718163616|
000000000010650|000000000010788|000000000000008|0          |22353734e24911eb8ef40050569d92be|20210718163616|
000000000010659|000000000010800|000000000000008|0          |5ec60eb4e24a11ebbd140050569d92be|20210711212403|
000000000010663|000000000010809|000000000000008|0          |232ab5b0e24c11ebaddb0050569d92be|20210711213020|
000000000010653|000000000010129|000000000000003|0          |b82244e8e24911eba51d0050569d92be|20210711213020|
000000000010654|000000000010794|000000000000008|0          |b82cd974e24911eb83120050569d92be|20210711213020|
000000000010655|000000000010795|000000000000008|0          |b8350b9ce24911eb83840050569d92be|20210711213020|
000000000010668|000000000010817|000000000000008|0          |06482780e2ba11ebab710050569d92be|20210712103656|
000000000010664|000000000010133|000000000000003|0          |0a9e0762e2b911eb9d150050569d92be|20210712103656|
```
### Topic
下面是Topic的数据结构和完整的Topic数据，而Topic_Item是部分样例数据。

```oracle
-- MAC.T_MAC_APP_TOPIC definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_TOPIC;

CREATE TABLE MAC.T_MAC_APP_TOPIC (
	V_ID VARCHAR2(15) NOT NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_GROUP_ID VARCHAR2(15) NULL,
	V_VISIBLE VARCHAR2(1) NULL,
	V_TITLE VARCHAR2(200) NULL,
	V_DESCRIPTION_ID VARCHAR2(15) NULL,
	V_CREATE_TIME VARCHAR2(15) NULL,
	V_COVER_ID VARCHAR2(15) NULL,
	V_UPLOADER VARCHAR2(20) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_GID VARCHAR2(32) NULL,
	V_LEVEL_ID VARCHAR2(15) NULL,
	V_PRIMARY_APP_ID VARCHAR2(15) NULL,
	V_TEMPLATE_ID VARCHAR2(15) NULL,
	CONSTRAINT SYS_C00158731 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C00158732 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C00158732 ON MAC.T_MAC_APP_TOPIC (V_ID);
```
```text
V_ID           |V_VALID_ID     |V_GROUP_ID     |V_VISIBLE|V_TITLE     |V_DESCRIPTION_ID|V_CREATE_TIME |V_COVER_ID     |V_UPLOADER  |V_UPDATE_TIME |V_GID                           |V_LEVEL_ID     |V_PRIMARY_APP_ID|V_TEMPLATE_ID  |
---------------+---------------+---------------+---------+------------+----------------+--------------+---------------+------------+--------------+--------------------------------+---------------+----------------+---------------+
000000000000382|000000000000008|000000000000002|1        |南方基金市场周度点评  |000000000141516 |20230214224657|000000000098645|panyue      |20230214225036|6cca0d63ac7611ed94f30050569d5664|000000000000001|000000000000003 |000000000018021|
000000000000383|000000000000008|000000000000003|1        |成长行业周报      |000000000141519 |20230203094442|000000000098647|panyue      |20230214225401|4dc4d47eac7711ed8a3a0050569d5664|000000000000002|000000000000003 |               |
000000000000400|000000000000008|000000000000002|1        |股票策略周报      |000000000141549 |20230203094444|000000000098685|panyue      |20230215091609|53dfabbfacce11edb6da0050569d5664|000000000000002|000000000000003 |               |
000000000000403|000000000000008|000000000000003|1        |权益研究晨会报告    |000000000141555 |20230215103320|000000000116822|panyue      |20230310093813|1c3e9d63acd911ed8da70050569d5664|000000000000002|                |               |
000000000001202|000000000000008|000000000000002|1        |港股策略周报      |                |20251208101756|               |zhaoziting  |20251208101756|1bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |               |
000000000000462|000000000000008|000000000000003|1        |调研报告        |000000000142007 |20230217094647|000000000099162|panyue      |20230217094647|f010a74eae6411ed86f30050569d5664|000000000000002|000000000000003 |               |
000000000000781|000000000000008|000000000000002|1        |成长行业定期报告    |000000000182684 |20230418142019|000000000148069|zuoyafei    |20230424135659|07de5da0dda911ed988d0242ac110002|000000000000001|000000000000006 |               |
000000000000902|000000000000008|000000000000010|1        |风险管理部数据规范   |000000000202508 |20230620144506|000000000171099|chenchen    |20230620144506|fd8b1f120f3511ee80160050569d2cfa|000000000000003|000000000000003 |               |
000000000001020|000000000000008|000000000000000|1        |深南平台Handbook|000000000229396 |20231010091142|000000000197675|panyue      |20231010091142|f8783986670911ee8d170a580a810789|000000000000004|000000000000003 |               |
000000000001100|000000000000000|000000000000000|1        |测试使用        |000000000248273 |20231205103023|000000000211090|panyue      |20231206103503|3e29527a931611eeb66a0050569d4276|000000000000004|000000000000003 |               |
000000000001180|000000000000008|000000000000003|1        |周度市场指标报告    |000000000251099 |20231222140510|000000000213598|panyue      |20231222141251|103db130a09011ee8d070242ac110002|000000000000002|000000000000003 |               |
000000000001200|000000000000008|000000000000002|1        |大类资产异动点评    |000000000268843 |20240130141526|000000000221914|zuoyafei    |20240130141526|f5aa81cabf3611ee8dd90242ac110002|000000000000001|000000000000003 |               |
000000000001201|000000000000008|000000000000002|1        |权益基金定期点评    |                |20250909143657|               |panyue      |20250909143657|f8b5f1a2e9c74d2c8a3e0c712d9e5a7b|000000000000001|000000000000003 |               |
000000000000520|000000000000008|000000000000002|1        |南方基金市场月度点评  |000000000159378 |20230214224656|000000000111770|panyue      |20230303143251|2f77df20b98d11eda2660242ac110002|000000000000001|000000000000003 |               |
000000000000540|000000000000008|000000000000005|1        |深南平台更新记录    |000000000160427 |20230203094440|000000000113695|panyue      |20230306100405|f8ba0a84bbc211ed86570242ac110002|000000000000003|000000000000003 |000000000018034|
000000000000760|000000000000000|000000000000003|1        |股票策略月报      |000000000182673 |20230418110343|000000000146026|zuoyafei    |20230418110343|a03a9e38dd9511ed8a310242ac110002|000000000000002|000000000000006 |               |
000000000000783|000000000000008|000000000000002|1        |价值行业定期报告    |000000000182689 |20230418142020|000000000148072|zuoyafei    |20230424140658|2c99df44ddad11edaafc0242ac110002|000000000000001|000000000000006 |               |
000000000000785|000000000000008|000000000000002|1        |权益基金定期报告    |000000000182692 |20230418142018|000000000146111|zuoyafei    |20230418140512|fa813294ddae11ed95840242ac110002|000000000000001|000000000000006 |               |
000000000000840|000000000000008|000000000000002|1        |无           |000000000194510 |20230519085644|000000000158561|zuoyafei    |20230519090059|063b0314f5e011edb6b10050569d2cfa|000000000000001|                |               |
000000000001041|000000000000008|000000000000003|1        |金融变革        |000000000236753 |20231025142359|000000000207067|panyue      |20231120110214|3a4e358472fb11ee8b7c0242ac110002|000000000000002|000000000000003 |               |
000000000001045|000000000000008|000000000000003|1        |机构改革        |000000000236756 |20231025142358|000000000207068|panyue      |20231120110225|f4366cd072fd11eea37c0242ac110002|000000000000002|000000000000003 |               |
000000000001060|000000000000008|000000000000003|1        |两会观察        |000000000238146 |20231101085253|000000000207064|panyue      |20231120110137|fd24a75a785011ee8b150242ac110002|000000000000002|000000000000003 |               |
000000000000340|000000000000008|000000000000002|1        |宏观与利率周报     |000000000133998 |20230203094445|000000000098652|panyue      |20230214232742|52a673b5a36411edb5ea0050569d5664|000000000000002|000000000000003 |000000000018020|
000000000000385|000000000000008|000000000000003|1        |资产配置委员会会议纪要 |000000000141534 |20230203094446|000000000098660|panyue      |20230215083153|184611b7acc811ed8a760050569d5664|000000000000002|000000000000003 |000000000018019|
000000000000401|000000000000008|000000000000002|1        |市场异动点评      |000000000141550 |20230214224655|000000000099197|panyue      |20230217131318|cbaf26aeacce11edbc660050569d5664|000000000000001|000000000000003 |000000000018022|
000000000000460|000000000000000|000000000000003|1        |国内数据/事件点评   |000000000142005 |20230217094453|000000000114403|panyue      |20230306143400|ac4f4a69ae6411eda0a50050569d5664|000000000000002|                |               |
000000000000481|000000000000008|000000000000000|1        |调仓记录        |000000000158028 |20230301153241|000000000110998|panyue      |20230303095450|3f91d226b80311ed91400050569d5664|000000000000004|000000000000003 |               |
000000000000543|000000000000008|000000000000002|1        |国内数据/事件点评   |000000000160855 |20230306144717|000000000115474|panyue      |20230308133528|bbd72124bbea11edb3190242ac110002|000000000000001|000000000000003 |               |
000000000000700|000000000000000|000000000000003|1        |额的的多        |000000000171137 |20230327144326|000000000131122|tangxiaodong|20230327144326|acdd3696cc6a11edaafb0242ac110002|000000000000002|                |               |
000000000000784|000000000000008|000000000000003|1        |价值组月会专题报告   |000000000182690 |20230418135309|000000000147934|zuoyafei    |20230424094332|4c0b0470ddad11edb53b0242ac110002|000000000000002|000000000000006 |               |
000000000000786|000000000000008|000000000000002|1        |资产配置定期报告    |000000000182694 |20230418142022|000000000148070|zuoyafei    |20230424135732|7db3898cddaf11edb53b0242ac110002|000000000000001|000000000000006 |               |
000000000000900|000000000000008|000000000000010|1        |风险管理部流程规范   |000000000202505 |20230620144341|000000000171097|chenchen    |20230620144341|cb0b56920f3511eea3b60050569d2cfa|000000000000003|000000000000003 |               |
000000000000960|000000000000008|000000000000005|1        |政策数据库       |000000000213201 |20230807110518|000000000210910|panyue      |20231205161825|3d188e1f34cf11ee86b50050569d5664|000000000000003|000000000000003 |               |
000000000001042|000000000000008|000000000000003|1        |人物研究        |000000000236754 |20231025142357|000000000207069|panyue      |20231120110235|a171d4b472fb11ee80560242ac110002|000000000000002|000000000000003 |               |
000000000001043|000000000000008|000000000000003|1        |中美关系        |000000000236755 |20231025142356|000000000207070|panyue      |20231120110255|b144e9ee72fb11eeba5c0242ac110002|000000000000002|000000000000003 |               |
000000000001047|000000000000008|000000000000003|1        |台海关系        |000000000236758 |20231025142353|000000000207071|panyue      |20231120110314|11d97d5872ff11eeb0a20242ac110002|000000000000002|000000000000003 |               |
000000000001049|000000000000008|000000000000003|1        |会议点评        |000000000236770 |20231025150333|000000000207066|panyue      |20231120110201|3c13af1c730411eeba5c0242ac110002|000000000000002|000000000000003 |               |
000000000001120|000000000000000|000000000000000|1        |测试使用系列      |000000000249303 |20231206111618|000000000211101|fengdong    |20231206131133|d2cca54593e511eeba1b0050569d4276|000000000000004|000000000000003 |               |
000000000001160|000000000000000|000000000000000|1        |新建一个系列      |000000000249417 |20231207112054|000000000211266|fengdong    |20231207153144|a141f66a94af11ee9f8f0050569d4276|000000000000004|000000000000003 |               |
000000000000381|000000000000008|000000000000003|1        |价值风格周报      |000000000141515 |20230203094443|000000000099104|panyue      |20230216172260|43a9347cac7611edba670050569d5664|000000000000002|000000000000003 |               |
000000000000461|000000000000008|000000000000002|1        |海外数据/事件点评   |000000000142006 |20230217094609|000000000115469|panyue      |20230308113114|d95f10fbae6411ed98780050569d5664|000000000000001|000000000000003 |               |
000000000000620|000000000000008|000000000000003|1        |基金研究周报      |000000000167106 |20230203094441|000000000125169|panyue      |20230320151613|6315d132c14611edaa770242ac110002|000000000000002|000000000000003 |               |
000000000000680|000000000000008|000000000000000|1        |测试123       |000000000168297 |20230319194105|000000000124854|zuoyafei    |20230319194151|ee46f094c64a11edb33c0050569d2cfa|000000000000004|                |               |
000000000000782|000000000000008|000000000000002|1        |股票策略定期报告    |000000000182688 |20230418142021|000000000157351|zuoyafei    |20230517110223|cc725d3addac11edafcc0242ac110002|000000000000001|000000000000006 |               |
000000000000788|000000000000008|000000000000003|1        |投决会汇报材料     |000000000182700 |20230418142023|000000000146122|zuoyafei    |20230418142023|198fc342ddb111ed9df80242ac110002|000000000000002|000000000000006 |               |
000000000000860|000000000000000|000000000000003|1        |文档评论        |000000000200458 |20230607102656|000000000167460|fengdong    |20230607102656|c5b7476204da11ee82ec0242ac110002|000000000000002|000000000000003 |               |
000000000000880|000000000000008|000000000000002|1        |市场思考        |000000000202414 |20230620084525|000000000170850|zuoyafei    |20230620084525|be2f6d3e0f0311eebed70242ac110002|000000000000001|000000000000003 |               |
000000000000901|000000000000008|000000000000010|1        |风险管理部制度规范   |000000000202507 |20230620144427|000000000171098|chenchen    |20230620144427|e64a20e80f3511eeb8860050569d2cfa|000000000000003|000000000000003 |               |
000000000000903|000000000000008|000000000000010|1        |风险管理部学习材料   |000000000202509 |20230620144553|000000000171100|chenchen    |20230620144553|1a0f57d70f3611eeb95a0050569d2cfa|000000000000003|000000000000003 |               |
000000000001046|000000000000008|000000000000003|1        |地缘政治        |000000000236757 |20231025141635|000000000207072|panyue      |20231120110325|0cf6cd8272fe11eea9210242ac110002|000000000000002|000000000000003 |               |
000000000001140|000000000000000|000000000000000|1        |测试我的系列      |000000000249352 |20231206210431|000000000211132|fengdong    |20231206210533|fec971e7943711ee8e0e0050569d4276|000000000000004|000000000000003 |               |
000000000000380|000000000000008|000000000000003|1        |深南市场评论      |000000000141512 |20230214221937|000000000111771|panyue      |20230303143524|9c6f5403ac7211ed81530050569d5664|000000000000002|000000000000003 |               |
000000000000800|000000000000008|000000000000000|1        |ccc         |000000000183538 |20230419165452|000000000147142|xugonglei   |20230419165452|d8fb12b6de8f11ed8ac20242ac110002|000000000000004|                |               |
000000000000921|000000000000008|000000000000002|1        |国内数据/事件前瞻   |000000000209363 |20230721104543|000000000183713|panyue      |20230721104543|afa83a4f277011eea7410050569d5664|000000000000001|000000000000003 |               |
000000000000922|000000000000008|000000000000002|1        |海外数据/事件前瞻   |000000000209364 |20230721104615|000000000183714|panyue      |20230721104615|c2da3b4a277011eea2d20050569d5664|000000000000001|000000000000003 |               |
000000000001050|000000000000008|000000000000003|1        |政策动向        |000000000236774 |20231025150334|000000000207065|panyue      |20231120110149|9bc16648730411eea2420242ac110002|000000000000002|000000000000003 |               |
000000000001203|000000000000008|000000000000002|1        |港股ETF策略月报   |                |20251208101756|               |zhaoziting  |20251208101756|1bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |               |
000000000001204|000000000000000|000000000000002|1        |市场观点        |                |20260116100757|               |fengdong    |20260116100757|2bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001025|000000000000008|000000000000002|1        |国内宏观        |                |20260116100759|               |yangchen    |20260116100757|3bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001026|000000000000008|000000000000002|1        |海外宏观        |                |20260116100758|               |chenyu2     |20260116100757|4bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001027|000000000000008|000000000000002|1        |政策及地缘       |                |20260116100757|               |linyaheng   |20260116100757|5bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001028|000000000000008|000000000000002|1        |AH策略        |                |20260116100756|               |lingtianbai |20260116100757|6bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001029|000000000000008|000000000000002|1        |国内固收        |                |20260116100755|               |yangchen    |20260116100757|7bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001030|000000000000008|000000000000002|1        |美元资产        |                |20260116100754|               |chenyu2     |20260116100757|8bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001031|000000000000008|000000000000002|1        |其他资产        |                |20260116100753|               |chenyu2     |20260116100757|9bf36798d3dc11f0b4750050569d2cfa|000000000000001|000000000000003 |000000000029481|
000000000001261|000000000000008|000000000000002|1        |全球资产策略月报    |                |20260306101756|               |zhaoziting  |20260306101756|1bf36798d3dc11f0b4750050569d2cea|000000000000001|000000000000003 |               |
```

#### Topic_Item

```oracle
-- MAC.T_MAC_APP_TOPIC_ITEM definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_TOPIC_ITEM;

CREATE TABLE MAC.T_MAC_APP_TOPIC_ITEM (
	V_TOPIC_ID VARCHAR2(15) NOT NULL,
	V_ITEM_ID VARCHAR2(15) NOT NULL,
	V_APP_ID VARCHAR2(15) NOT NULL,
	V_PRIORITY VARCHAR2(10) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	CONSTRAINT SYS_C00158733 CHECK ("V_TOPIC_ID" IS NOT NULL),
	CONSTRAINT SYS_C00158734 CHECK ("V_ITEM_ID" IS NOT NULL),
	CONSTRAINT SYS_C00158735 CHECK ("V_APP_ID" IS NOT NULL)
);
```

> 数据勾稽说明（2026-07-27 full snapshot）：该表只有三列 `NOT NULL`
> 约束，没有 Oracle 物理唯一键。业务逻辑键固定为
> `(V_TOPIC_ID,V_ITEM_ID,V_APP_ID)`。本次源包 12,801 行中存在 4 个重复键组：
> 1 组完全重复，3 组是不同 `V_UPDATE_TIME` 的历史版本。raw 分区器按逻辑键
> 保留最新 `V_UPDATE_TIME`，稳定压实为 12,797 行，并在
> `partition_manifest_latest.json` 记录源行数、去重行数与冲突组数；不得把重复
> 关系解释为多个独立 Topic 成员。

```text
V_TOPIC_ID     |V_ITEM_ID      |V_APP_ID       |V_PRIORITY|V_UPDATE_TIME |
---------------+---------------+---------------+----------+--------------+
000000000000400|000000000010814|000000000000003|0         |20230225203741|
000000000000400|000000000016496|000000000000003|0         |20230225203741|
000000000000400|000000000010842|000000000000003|0         |20230225203741|
000000000000400|000000000010953|000000000000003|0         |20230225203741|
000000000000400|000000000011033|000000000000003|0         |20230225203741|
000000000000400|000000000011252|000000000000003|0         |20230225203741|
000000000000400|000000000012244|000000000000003|0         |20230225203741|
000000000000400|000000000011322|000000000000003|0         |20230225203741|
000000000000400|000000000012388|000000000000003|0         |20230225203741|
000000000000400|000000000012808|000000000000003|0         |20230225203741|
000000000000400|000000000013065|000000000000003|0         |20230225203741|
```

### Image

Image 的 Oracle 源事实是 `V_ID/V_PATH/...`。Image parquet 只能保存下面 DDL
定义的 Oracle 原字段，不增加 Base64、下载地址、hash 或状态字段，也不得覆盖
原始 `V_PATH`。`mac_export.py` 只负责 Oracle raw；图片使用独立
`mac_static_export.py` 搬运。

图片作为独立静态资产搬运：

```text
canonical Article/Report.content_html/body_html 的全部 img src
被 canonical 文档引用的 CustomChart
  → software/static/image/chart/cover/cover_chart_{int(V_ID)}_0.png
被 canonical 文档引用的 Image.V_PATH
  → canonical locator 去重
  → 内网下载（.png 优先探测 .svg）
  → SHA256 完整性与重复审计
  → MinIO导出包: static/software/<resolved_object_key>
  → 其他内网URL: static/http/<request_id>/asset.<ext>
  → 本地: .data/static/<同包相对路径>
  → alias: .data/static/mac_static_asset_index.parquet
```

- MinIO 网关绝对地址与 `static/...` 相对路径归一化为 bucket `software`
  下的同一 object key；其他内网绝对 URL 保留为独立 locator。
- 默认清单只搬当前 canonical 报告实际引用的图片；全量历史 Image 与
  CustomChart 仍保留在 raw/canonical 数据集中，但不进入日常静态搬运，避免把
  PDF/PPT/Office 附件和未使用历史封面误当成报告图片。
- 开发环境从 `http://10.71.10.43:9000/software/<object_key>` 读取，避免依赖
  `pmsweb.southernfund.com` 的内部域名解析；endpoint 和 bucket 均可配置。
- 当源路径以 `.png` 结尾时，先探测同 object key 的 `.svg`；存在则同步 SVG，
  否则回退 PNG。这与原平台的 `stat_object` 逻辑一致。
- SQLite 状态库记录每个 locator 的状态、重试次数和错误，可在同一 work-dir
  断点续跑。默认只保存二进制；`--include-base64` 可生成经过同 hash 校验的
  兼容载荷，但不污染 raw。
- 本地 importer 独立校验 `mac_static_export` 包内索引、二进制与可选 Base64，
  再逐项原子安装并合并 alias 白名单。Web 只返回白名单内且 hash/size 复核通过
  的文件。

```oracle
-- MAC.T_MAC_APP_IMAGE definition

-- DDL generated by DBeaver
-- WARNING: It may differ from actual native database DDL

-- Drop table

-- DROP TABLE MAC.T_MAC_APP_IMAGE;

CREATE TABLE MAC.T_MAC_APP_IMAGE (
	V_ID VARCHAR2(15) NOT NULL,
	V_PARENT_ID NUMBER NULL,
	V_VALID_ID VARCHAR2(15) NULL,
	V_TITLE VARCHAR2(255) NULL,
	V_PATH VARCHAR2(255) NULL,
	V_HASH VARCHAR2(255) NULL,
	V_REMARK CLOB NULL,
	V_UPLOADER VARCHAR2(50) NULL,
	V_SOURCE VARCHAR2(255) NULL,
	V_UPDATE_TIME VARCHAR2(15) NULL,
	V_GID VARCHAR2(32) NULL,
	V_TYPE VARCHAR2(50) NULL,
	CONSTRAINT SYS_C0011383 CHECK ("V_ID" IS NOT NULL),
	CONSTRAINT SYS_C0011384 PRIMARY KEY (V_ID)
);
CREATE UNIQUE INDEX SYS_C0011384 ON MAC.T_MAC_APP_IMAGE (V_ID);
```

```text
V_ID           |V_PARENT_ID|V_VALID_ID     |V_TITLE                             |V_PATH                                                                                                                                                         |V_HASH|V_REMARK|V_UPLOADER  |V_SOURCE|V_UPDATE_TIME |V_GID                           |V_TYPE|
---------------+-----------+---------------+------------------------------------+---------------------------------------------------------------------------------------------------------------------------------------------------------------+------+--------+------------+--------+--------------+--------------------------------+------+
000000000010075|           |000000000000008|cover_000000000010070_1626261700.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010070_1626261700.svg                           |      |        |            |        |20210714192141|a97df827e49511eba8c900505685a693|      |
000000000010076|           |000000000000008|cover_000000000010063_1626261702.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010063_1626261702.svg                           |      |        |            |        |20210714192142|aa601ae1e49511ebbdbf00505685a693|      |
000000000010078|           |000000000000008|cover_000000000010071_1626261703.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010071_1626261703.svg                           |      |        |            |        |20210714192143|aaeeed71e49511eb8c4c00505685a693|      |
000000000010084|           |000000000000008|cover_000000000010031_1626267119.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010031_1626267119.svg                           |      |        |            |        |20210714205200|479c6c39e4a211ebaa7600505685a693|      |
000000000010091|           |000000000000008|cover_000000000010031_1626269049.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010031_1626269049.svg                           |      |        |            |        |20210714212409|c5859e64e4a611eba35600505685a693|      |
000000000010097|           |000000000000008|cover_000000000010063_1626331456.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010063_1626331456.svg                           |      |        |            |        |20210715144417|1376decce53811eb953a00505685a693|      |
000000000010063|           |000000000000008|cover_000000000010070_1625812741.svg|http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/static/image/chart/cover/cover_000000000010070_1625812741.svg                           |      |        |            |        |20210709143901|910260cadee511ebb8d900505685a693|      |
000000000010068|           |000000000000008|cover_000000000010080_1625812663.svg|static/image/chart/cover/cover_000000000010080_1625812663.svg                           |      |        |            |        |20210709143744|847b056edfb311ebb43000505685a693|      |
```
