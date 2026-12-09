#!/usr/bin/env bash
# AlchemistQuantHub (AQH) — 统一启动入口
# 用法: bin/start.sh {init|sync|artifacts|claude|codex}
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

CMD="${1:-help}"

case "$CMD" in
  init)
    # 收敛到 aqh init 状态机 (AQH/init/, 幂等可续跑); 透传其余参数
    shift
    exec "$SCRIPT_DIR/aqh" init "$@"
    ;;

  sync)
    # 仅重跑 agent 注册 (不重建 venv)
    .venv/bin/python3 bin/sync_agent_context.py
    ;;

  artifacts)
    echo "📦 启动 Artifacts 路由微服务 (http://127.0.0.1:8800)"
    exec node artifacts/server.mjs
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
    .venv/bin/python3 bin/sync_agent_context.py
    codex
    ;;

  help|*)
    cat <<EOF
用法: bin/start.sh {init|sync|artifacts|claude|codex}

  init      — 环境初始化 (收敛到 bin/aqh init 10 步状态机, 参数透传)
  sync      — 仅重跑 agent 注册 (不重建 venv)
  artifacts — 启动 Artifacts 路由微服务 (默认 :8800)
  claude    — 启动 Claude Code 终端
  codex     — 启动 Codex 终端
EOF
    ;;
esac
