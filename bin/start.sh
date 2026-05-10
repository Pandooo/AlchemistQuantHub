#!/usr/bin/env bash
# AlchemistQuantHub (AQH) — 统一启动入口
# 用法: bin/start.sh {init|web|claude|codex}
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

CMD="${1:-help}"

case "$CMD" in
  init)
    echo "🚀 AQH 环境初始化"
    # Step 1: Python venv
    if [ ! -d ".venv" ]; then
      echo "  → 创建 .venv (uv sync)"
      uv sync
    else
      echo "  → .venv 已存在"
    fi
    # Step 2: settings.yaml
    if [ ! -f "config/settings.yaml" ] && [ -f "config/settings.example.yaml" ]; then
      cp config/settings.example.yaml config/settings.yaml
      echo "  → 已创建 config/settings.yaml (从 example, 请按需修改)"
    fi
    # Step 3: 注册 agent 上下文到 .claude / .claude-plugin
    echo ""
    .venv/bin/python3 bin/sync_agent_context.py
    echo ""
    echo "✅ 初始化完成"
    ;;

  sync)
    # 仅重跑 agent 注册 (不重建 venv)
    .venv/bin/python3 bin/sync_agent_context.py
    ;;

  web)
    echo "🌐 启动 Web 平台 (M3+ 启用)"
    echo "  当前 M0 阶段, web 后端尚未实现, 请等待 M3"
    # 未来:
    # .venv/bin/python3 -m uvicorn web.backend.main:app --reload --port 8000
    ;;

  claude)
    echo "🤖 启动 Claude 终端"
    if [ ! -f ".claude/settings.json" ]; then
      echo "  ⚠️  .claude/settings.json 不存在 (可选, 跳过)"
    fi
    claude
    ;;

  codex)
    echo "🤖 启动 Codex 终端"
    # 同步本地 marketplace (M1 后启用)
    # .venv/bin/python3 bin/sync_agent_context.py
    codex
    ;;

  help|*)
    cat <<EOF
用法: bin/start.sh {init|sync|web|claude|codex}

  init    — 环境初始化 (uv sync + 配置生成 + agent 注册到 .claude/.claude-plugin)
  sync    — 仅重跑 agent 注册 (不重建 venv)
  web     — 启动 Web 平台 (M3+)
  claude  — 启动 Claude Code 终端
  codex   — 启动 Codex 终端
EOF
    ;;
esac
