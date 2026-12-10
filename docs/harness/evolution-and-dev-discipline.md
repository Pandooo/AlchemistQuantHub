# 研究试验记录、路标与目录纪律、开发与文档规范

> 日常工程执行、目录路标、试验留痕、测试与文档格式细则。

---

## 一、目录纪律与路标协议（任何文件操作的前置）

任何 Read / Write / Edit 或进入云上受管目录前，**无例外**：

1. **先读同级路标 / 说明**：优先读同级 `AGENTS.md`（若无则读同级 `README.md`），了解目录用途、允许写入范围、禁改清单与必用 skill。
2. **向上追溯**：同级无路标/说明时，沿目录树向上读最近一级 `AGENTS.md` / `README.md`。
3. **局部优先**：同级路标或局部 `README.md` 的约束优先于根规范的通用规则。
4. **跨会话必重读**：同会话已读不重复读，新会话必须重读。
5. **云上路标**：进入云上 `/lakebase/<user>/{workspace/<project>,private,submit}` 等目录前，先核对云上 `AGENTS.md` 与 `/lakebase/public/docs/AGENT_GUIDE.md`。

---

## 二、研究试验记录（`EVOLUTION.jsonl`）

每个 factor / strategy 研究的**每次试验**（`r[N]` 与 `r[N][X]`，含消融 / 对照 / 诊断）都记录进该研究目录的 `EVOLUTION.jsonl`（只追加），**只经 `python -m quant_core.evolution` 写入**（规范见 `quant_core/evolution/README.md`）：

- **新研究**写 SPEC 时 `init` 初心（研究问题 / 目标 / 目标指标 / 标杆 / 不变约束 / 核心指标定义）
- **开试验前** `add` 登记出发节点、动机与改动，并读一遍命令打印的「初心 → 现目标 → 路径」
- **跑完** `update` 补指标、相对出发节点的差与 t 值、判定（采纳/判负/无差别/待定/提供信息）、一句话结论、SPEC 条目号、云上产物路径
- 用户拍板加 `--decided-by user`；改目标用 `goal` 留痕；定版用 `mainline`
- 规划下一步前先看 `tree` / `check`；防偏离提示为软提示，命中时须在给用户的方案里说明
- manifest 的 `review_gates` 不再追加结论；跨项目汇总在状态库（`rebuild --type research_evolution`），看板在 `artifacts/board/research_evolution/v1.0.0/`

---

## 三、代码与测试脚本目录纪律

### 代码纪律
- 慎重创建新文件与新方法，先确认无可复用实现
- 删除不用的代码，重构后立即清理，不留注释残留
- 有活跃 plan 时严格按 plan 施工

### 测试脚本目录纪律
- **本地与云上统一使用根目录 `tests/`**（本地项目根 `tests/`；云上 `/lakebase/<user>/workspace/<project>/tests/`）
- **测试不入 git**：`.gitignore` 的 `tests/` 匹配任意层级；测试脚本为临时验证产物，不要用 `git add -f`
- **禁止在模块子目录新增测试脚本或测试目录**：不在 `quant_core/**/tests/`、`factor/**/tests/`、`strategy/**/tests/` 下放 `test_*.py`
- 运行测试统一从根目录执行：`.venv/bin/pytest tests/`

---

## 四、Skill / Plugin 工程纪律

- 插件目录统一扁平位于 `agent/plugins/<name>/`（已取消 common/public/private 三层）
- 每个 skill 必须有 `SKILL.md`（用途、入口指令、参数、输出、上下游）
- **跨 skill 共享逻辑**：跨域复用下沉至 `quant_core/<sub>/`；单业务域共享放该 domain 根目录 Python 子包
- **plugin 只编排不实现**：实现在 skill 内，plugin 只负责路由与组合
- **跨 plugin 边界清晰**：`auto-factor` / `auto-strategy` 管研究流程、`auto-data` 管数据查询与标准化规则、`auto-aliyun` 管云上执行与提交；规则与落地之间用 wiki-link 互链

---

## 五、中文编码规范

- **Python JSON 序列化**：必须 `json.dumps(data, ensure_ascii=False).encode('utf-8')`，防中文被转义导致多层传递乱码
- **HTTP 请求头**：含中文 JSON 时显式 `Content-Type: application/json; charset=utf-8`
- **Bash heredoc 中文**：避免在 Bash heredoc 直接拼中文（尤其经堡垒机 PTY 发送），改用 Python 脚本或上传脚本文件
- **含中文 API / 图表请求**：用 Python `urllib.request`，不用 `curl` 裸拼

---

## 六、数据文档 Obsidian 与检索工具选择

`.data/` 作为 Obsidian vault（`data-obsidian` MCP 可用），仅暴露 `.md` 文档：

- **wiki-link 规范**：`.data/` 下任何 `.md` 文档引用同 vault 内其他文档一律用 `[[path/to/file|显示文本]]`；新文档至少含 1 个上游与 1 个下游链接，不做孤岛；raw README 顶部保留导航行，matrix `.md` 标注 `> 上游: [[...]]`。
- **工具选择（`grep` 优先，MCP 补位）**：字段查找（`grep -r "关键词" .data/raw/*/FIELD_INDEX.md`）、matrix 元数据、经验检索一律优先 `grep` + `Read`；仅在需要图谱遍历、tag 聚合或模糊探索时使用 `data-obsidian` MCP。
