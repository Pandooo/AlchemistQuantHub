---
name: feature
description: "源无关、独立自包含、可跨项目/跨人分发的标准特征集与深度学习离线张量包（Feature）原子构建与读取 Skill。内置 7 个纯原子脚本（scripts/，零外部项目依赖、零跨 skill 依赖、包内全相对导入），支持 Parquet 特征面板（宽表/MultiIndex）与 DL 离线 .npy 张量包（含 build_tensor_pack_from_frames 与 mmap 零拷贝读取），脚本沉淀在 data/feature/，数据原子写入用户指定目标目录（阿里云环境落 /lakebase/<user>/private/features/），并提供 FeatureReader 支持消费时动态叠加 pool_mask。触发词：/auto-data:feature、特征集构建、建 feature、离线特征包、张量包。插件：auto-data"
---

# auto-data:feature

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/feature/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/feature/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
