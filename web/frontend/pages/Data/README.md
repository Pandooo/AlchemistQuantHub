# Page: Data

M3 数据视图包含：

- `/data/view`: raw → matrix → result/cache 拓扑。
- `/data/panel`: 数据源、matrix 和 cache 状态表。
- `/data/reports`: MAC Article/Report 只读回放；列表读取轻量索引，详情读取
  canonical corpus cache，不直接消费 raw；Article 显示 v1
  `Component(APP_ID=8)→Text`、v2 `Component(APP_ID=3)→Article`、v3
  `V_BODY_ID→Text` 存储协议标签，时间排序使用根 Article 的
  `V_PUBLISH_TIME`；同时展示 `Article/Report.V_TOPIC_ID` 与
  `Topic_Item(APP_ID=3/6)` 合并后的 Topic 标签。根标题为空时显示确定性生成的
  `Topic.title_第[version]期`，并显式标注标题来源。列表和详情展示可复制的根
  `V_ID`；待复原 Article 若已有 canonical `body_html`，详情 API 会先安全转为
  纯文本临时回放，并保留“待复原/待语料重建”提示。详情同时从 canonical
  `content_html/body_html` 中提取安全的 `http/https` 图片引用，并从
  `blocks.parquet + image.parquet` 解析直接 Image 组件，并从
  `static_asset_inventory.parquet` 追加该 Report 已引用的 CustomChart
  派生封面；内网原图由独立
  `mac_static_export.py` 按 MinIO bucket/object key 镜像到
  `.data/static/software/`，其他已批准的内部 URL 落独立命名空间。只有
  `mac_static_asset_index.parquet` 中 MIME/SHA256/字节数校验通过的 alias，
  API 才返回受限的本地静态资产 URL 替代不可达 URL。
  Report 详情额外展示 `V_STRUCTURE_ROOT_ID` 和确定性的根解析分支；图片区显示
  “可回放/已引用/待搬运”计数，尚未进入静态白名单的 internal 图片不生成
  浏览器直连 URL。列表可按 `report_root_resolution` 筛出 Structure 根断链、
  根字段为空、Text fallback 等 PPT 集合。
  页面同时区分“是否有训练文字”的
  `content_recovery_status` 和“关系树是否走通”的 `source_graph_status`。
  画廊支持点击预览；不返回或注入原始 HTML，`script/style/event handler/
  javascript:` 均不会进入 DOM；静态资产 URL 只能由后端从 importer 生成的
  allowlist alias 构造。
- `/data/training-features`: A股报告训练标签与特征集只读审计；摘要读取
  `feature_build_summary.parquet`，列表读取 `feature_replay_index.parquet`，
  详情按 `document_id` 读取 FeaturePack、EvidenceItem、CausalEdge/Chain、
  ConflictCard、Conclusion 与 audit。
- `/data/professional-phrases`: 全量专业短语资产只读审阅；摘要展示
  Flash→Kimi候选链、有效初始批进度和accepted/borderline统计，列表按裁决、
  短语类型、支持强度和关键词分页筛选，详情展示含义、适用/禁用语境、PIT时间
  范围及逐篇canonical原文证据。Rejected保留淘汰理由与证据，但不生成可供报告
  写作使用的说明字段。

三个回放/审阅页都不执行 Oracle 拉取、prepare、Qoder 标注或 flatten，也不把历史
HTML 或模型原始响应作为可执行 DOM 注入。

参见 `web/README.md` 的 Web 旁路由与数据消费约束。
