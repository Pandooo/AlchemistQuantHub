#!/usr/bin/env bash
# AlchemistQuantHub — OSS 双向同步
# 用法: bin/oss_sync.sh {push|pull|bisync|status}
# 同步 .data/ <-> oss:alchemist-quant-hub/data/
# 排除: dq_reports/, matrix/
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

LOCAL_PATH="$PROJECT_ROOT/.data"
REMOTE_PATH="oss:alchemist-quant-hub/data"

EXCLUDE_ARGS=(
  --exclude "dq_reports/**"
  --exclude "matrix/**"
  --exclude ".DS_Store"
  --exclude "**/.DS_Store"
)

COMMON_ARGS=(
  --transfers 8
  --checkers 16
  --fast-list
  --progress
)

CMD="${1:-status}"

case "$CMD" in
  push)
    echo "⬆ 推送本地 .data → OSS (排除 dq_reports, matrix)"
    rclone sync "$LOCAL_PATH" "$REMOTE_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      "${COMMON_ARGS[@]}" \
      "$@"
    echo "✓ push 完成"
    ;;

  pull)
    echo "⬇ 拉取 OSS → 本地 .data (排除 dq_reports, matrix)"
    rclone sync "$REMOTE_PATH" "$LOCAL_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      "${COMMON_ARGS[@]}" \
      "$@"
    echo "✓ pull 完成"
    ;;

  bisync)
    echo "⇄ 双向同步 .data <-> OSS (排除 dq_reports, matrix)"
    if [ "${2:-}" = "--resync" ]; then
      echo "  (首次 resync 建立基线)"
      rclone bisync "$LOCAL_PATH" "$REMOTE_PATH" \
        "${EXCLUDE_ARGS[@]}" \
        --resync \
        "${COMMON_ARGS[@]}"
    else
      rclone bisync "$LOCAL_PATH" "$REMOTE_PATH" \
        "${EXCLUDE_ARGS[@]}" \
        "${COMMON_ARGS[@]}"
    fi
    echo "✓ bisync 完成"
    ;;

  status)
    echo "📊 差异对比 (本地 vs OSS, 排除 dq_reports, matrix)"
    echo ""
    echo "--- 本地有 OSS 无 ---"
    rclone check "$LOCAL_PATH" "$REMOTE_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      --one-way \
      --fast-list 2>&1 | tail -5
    echo ""
    echo "--- OSS 有本地无 ---"
    rclone check "$REMOTE_PATH" "$LOCAL_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      --one-way \
      --fast-list 2>&1 | tail -5
    ;;

  dry-push)
    echo "⬆ [DRY RUN] push 预览"
    rclone sync "$LOCAL_PATH" "$REMOTE_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      "${COMMON_ARGS[@]}" \
      --dry-run
    ;;

  dry-pull)
    echo "⬇ [DRY RUN] pull 预览"
    rclone sync "$REMOTE_PATH" "$LOCAL_PATH" \
      "${EXCLUDE_ARGS[@]}" \
      "${COMMON_ARGS[@]}" \
      --dry-run
    ;;

  *)
    echo "用法: bin/oss_sync.sh {push|pull|bisync|status|dry-push|dry-pull}"
    echo ""
    echo "  push      本地 → OSS (单向覆盖远端)"
    echo "  pull      OSS → 本地 (单向覆盖本地)"
    echo "  bisync    双向同步 (首次需 --resync)"
    echo "  status    对比差异"
    echo "  dry-push  push 预览 (不执行)"
    echo "  dry-pull  pull 预览 (不执行)"
    echo ""
    echo "排除目录: dq_reports, matrix"
    echo "远端: $REMOTE_PATH"
    exit 1
    ;;
esac
