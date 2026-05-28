# SPEC.1 来源章节模板 (research_replication 必填)

> **使用**: 研报复现因子, 把以下块复制到 SPEC.md `## 来源` 章节, 替换占位符.

```markdown
## 来源

- **报告标题**: {title}
- **中文名**: {中文简称}     ← 用于显示和检索的中文标签
- **文献ID**: {doc_id}     ← 从 prompt 参数透传
- **作者/机构**: {author}
- **地址**: {PDF/URL}
- **复现起止时间**: {YYYY-MM-DD} ~ {YYYY-MM-DD}
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | {dep_doc_id_or_—} | {dep_title_or_无} | {模型历史/参数/消融/回测口径/无直接参数影响} | {SPEC.3/4/7/8/9/—} | 已读/待补 |
- **关键章节摘录**:
  - 第X页 (§N): {摘录}
  - 第Y页 (表M): {摘录}
- **暂停推进**: 否          ← 是/否; 数据不足等导致无法继续时标"是"
- **暂停原因**: —           ← 暂停时必须写明具体原因
- **是否废弃**: 否          ← 可选字段; 研究已终止且不会恢复时标"是"
- **废弃原因**: —           ← 废弃时必须写明具体原因
```

## 暂停 vs 废弃

- **暂停 (paused)**: 临时阻塞, 条件解除后可恢复 — `SPEC.5 数据合约` 发现数据缺口无法短期解决 → 标暂停
- **废弃 (abandoned)**: 永久终止 — 多轮回测仍显著偏离论文且无修复路径 → 标废弃
- 同一因子不应同时标两者; abandoned 优先

## literature 解耦

因子的暂停/废弃状态**只**记录在本 SPEC.md 头部, **不**回写到文献池. 文献池仅追踪研报本身在研究队列中的位置 (triage/research/discard), 与具体因子的研究进度解耦.

若整篇研报判定为"无价值不再追", 单独调:

```python
from agent.skills.literature.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

把**研报本身**从 triage/research 池移到 discard 池 — 这是对研报的判断, 不是对因子的判断.
