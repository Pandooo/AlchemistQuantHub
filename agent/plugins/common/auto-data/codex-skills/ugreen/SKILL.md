---
name: ugreen
description: "绿联 NAS (UGREEN DXP2800, 内网私有云) 数据池接入与运维 skill。NAS 上的 market 共享是常驻内网数据池 (12TB), 存 level2 原始归档与其衍生因子 parquet; 经 SMB 挂载 + symlink 以 raw 源形态接入 .data。含内网可达性诊断 (识破代理隧道假阳性)、幂等复链、launchd 自动自愈。触发词：/auto-data:ugreen、绿联、NAS、内网数据池、level2 数据池。插件：auto-data。"
---

# auto-data:ugreen

这是Codex插件注册用的轻量wrapper。AQH的skill事实源在项目canonical路径，不在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/ugreen/SKILL.md`

## 使用规则

1. 先按AGENTS.md目录纪律读取相关README。
2. 打开 `agent/skills/data/ugreen/SKILL.md` 并遵循完整流程。
3. canonical skill引用的 `scripts/` 一律相对canonical目录解析。
4. 修改业务逻辑只改canonical skill；wrapper由同步工具再生成。
