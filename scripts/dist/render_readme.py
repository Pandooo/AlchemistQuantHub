#!/usr/bin/env python3
"""render_readme — 生成 dist 版 README.md (研究员 onboarding 指南)。

约定: argv[1] = 输出文件绝对路径。内容自包含, 不依赖主仓库 README。
"""
from __future__ import annotations

import sys
from pathlib import Path

README = """\
# aqh-dist — AQH 研究员工作区

> 本仓库是 **发布管线生成物** (只读): 主仓库按 `dist.manifest.yaml` 裁剪生成, 请勿直接提 PR。
> 框架诉求走 aqh-plugins 仓库 RFC issue; 方法分享走 `aqh plugin publish`; 产物上收走 `aqh submit`。

## 30 分钟 onboarding

```bash
git clone <dist-repo> aqh-ws-<你的名字> && cd aqh-ws-<你的名字>
bin/aqh init                  # 交互: 研究员标识 + 数据池路径 → settings + 自动安装 public plugins
uv sync                       # Python 3.13 + 锁定依赖 (rqalpha/pandas/cvxpy...)
bin/aqh doctor                # 自检: python/venv/quant_core/数据池连通/git
bin/aqh data pull --core      # 拉核心 matrix 到本地镜像 (.data/matrix/)
bin/aqh smoke                 # 冒烟: 读 matrix → demo 因子 → 截面 IC, 全链路验证
claude                        # 进入 agent 工作流 (CLAUDE.md 已内置研究纪律)
```

## 日常

| 动作 | 命令 |
|---|---|
| 晨间同步数据 | `bin/aqh data pull --core` (或 `--matrix <name>` / `--standard`) |
| 研究 | 在 `factor/<你>/` `strategy/<你>/` 下走 agent 流程 (spec → construct → backtest → align) |
| 装研究范式插件 | init 已自动装 recommended 集; 增装 `bin/aqh plugin list` / `install <name>` (自动维护 Claude 发现面) |
| 分享方法 | `bin/aqh plugin publish agent/plugins/private/<my-plugin>` → 自动 PR |
| 上收产物 | `bin/aqh submit factor <path>` (P2 准入门启用前联系管理员) |
| 升级框架 | `bin/aqh upgrade` → `bin/aqh doctor` |

## 边界 (硬约束)

- **托管区勿私改**: `quant_core/` `common/` `agent/skills/` `bin/aqh` 由 `aqh upgrade` 覆盖;
  私改后的产物会被准入门 hash 校验拦截。诉求走 RFC。
- **无 raw 接入**: 数据缺失提数据需求单, 不自拉数据; "数据问题不得绕道改参数" 原样生效。
- **自由区**: `factor|strategy/<你>/`、`agent/skills/mine/`、`agent/plugins/private/` (个人插件, 与主仓库 private 同义)、`CLAUDE.local.md` — 完全自治。
- **public plugins** (`agent/plugins/public/`): 注册表分发副本, 由 `aqh plugin install` 维护 — 想魔改先 fork 到 `private/`。
"""


def main() -> int:
    out = Path(sys.argv[1])
    out.write_text(README, encoding="utf-8")
    print(f"[render_readme] → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
