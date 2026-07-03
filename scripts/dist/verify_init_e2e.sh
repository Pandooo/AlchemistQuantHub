#!/usr/bin/env bash
# verify_init_e2e — `python -m AQH init` 端到端验证 (dist 树 + fixture 云盘)
#
# 用法: scripts/dist/verify_init_e2e.sh [--pool PATH] [--offline(默认)]
#   --offline  数据池指向空目录 (data 步走警告路径, 不拉数据; 默认)
#   --pool     指向真实数据池, 追加 data pull --core + smoke 验证
#
# 流程: ① build_dist 出 dist 树 + git init → ② 生成 fixture 云盘 (init_config +
# project_config + sha256 sidecar) → ③ 生成 answers.yaml → ④ 系统 python3 起步跑
# init (验证 venv 步 execv 重入) → ⑤ 断言 (.venv / settings / 骨架 / init_state 全步 done)
# 任何断言失败即非零退出并保留现场目录排障。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/../.." && pwd)"

MODE="offline"
POOL_PATH=""
while [ $# -gt 0 ]; do
  case "$1" in
    --pool)
      MODE="pool"; POOL_PATH="${2:?--pool 需要路径参数}"; shift 2 ;;
    --offline)
      MODE="offline"; shift ;;
    *)
      echo "未知参数: $1 (用法: verify_init_e2e.sh [--pool PATH] [--offline])"; exit 2 ;;
  esac
done

WORK="$(mktemp -d "${TMPDIR:-/tmp}/aqh_init_e2e.XXXXXX")"
echo "[e2e] 模式: $MODE"
echo "[e2e] 工作目录: $WORK (失败时保留现场)"

fail() {
  echo ""
  echo "❌ e2e 失败: $*"
  echo "[e2e] 现场保留: $WORK"
  exit 1
}

# ---------------------------------------------------------------- ① dist 树
DIST="$WORK/dist"
echo "[e2e] ① build_dist → $DIST"
"$ROOT/.venv/bin/python" "$ROOT/scripts/dist/build_dist.py" --out "$DIST" || fail "build_dist 失败"
(
  cd "$DIST" && git init -q &&
  git -c user.email=e2e@aqh -c user.name=e2e add -A >/dev/null &&
  git -c user.email=e2e@aqh -c user.name=e2e commit -qm "e2e baseline"
) || fail "dist 树 git init 失败"

# ---------------------------------------------------------------- ② fixture 云盘
CLOUD="$WORK/cloud"
mkdir -p "$CLOUD/aqh/bootstrap" "$CLOUD/aqh/config"
if [ "$MODE" = "offline" ]; then
  POOL_PATH="$WORK/pool"
  mkdir -p "$POOL_PATH"
fi
echo "[e2e] ② fixture 云盘 → $CLOUD (数据池: $POOL_PATH)"

cat > "$CLOUD/aqh/bootstrap/init_config.yaml" <<EOF
schema_version: 1
min_cli_version: "2.1.0"
team: alchemist-e2e
defaults:
  profile: workstation
data_pool:
  remote: $POOL_PATH
  core_matrix: []
mounts:
  - {src: "{data_pool.remote}/raw", dst: .data/raw, mode: symlink, optional: true}
profiles:
  workstation:
    state_db_url: ""
    settings_overlay: {}
team_repos:
  plugins_repo: "git@github.com:Pandooo/aqh-plugins.git"
project_config:
  path: config/project_config.yaml
machines: {}
EOF
cat > "$CLOUD/aqh/config/project_config.yaml" <<EOF
schema_version: 1
settings_overlay: {}
secrets_overlay: {}
EOF

sha_file() { shasum -a 256 "$1" | awk '{print $1}'; }
sha_file "$CLOUD/aqh/bootstrap/init_config.yaml" > "$CLOUD/aqh/bootstrap/init_config.yaml.sha256"
sha_file "$CLOUD/aqh/config/project_config.yaml" > "$CLOUD/aqh/config/project_config.yaml.sha256"

# ---------------------------------------------------------------- ③ answers
cat > "$WORK/answers.yaml" <<EOF
user: e2euser
cloud_root: $CLOUD
EOF

# ---------------------------------------------------------------- ④ init (系统 python3 起步 → execv 重入 venv)
# 包体在 bin/cli/AQH — fresh clone 无 venv 时经 bin/aqh wrapper 起步 (系统 python -m AQH 找不到包)
echo "[e2e] ④ bin/aqh init (uv sync 首次较慢, 属正常) ..."
(
  cd "$DIST" &&
  /usr/bin/env python3 bin/aqh init --answers "$WORK/answers.yaml" -y --no-plugins
) || fail "init 退出码非 0"

# ---------------------------------------------------------------- ⑤ 断言
echo "[e2e] ⑤ 断言"
[ -x "$DIST/.venv/bin/python" ] || fail ".venv/bin/python 未创建"
echo "  ✓ .venv 存在"
grep -q "user: e2euser" "$DIST/config/settings.yaml" || fail "settings.yaml 缺 user: e2euser"
grep -q "$POOL_PATH" "$DIST/config/settings.yaml" || fail "settings.yaml 缺 remote: $POOL_PATH"
echo "  ✓ settings.yaml 含 user 与 remote"
for d in "factor/e2euser" "strategy/e2euser" "ops/e2euser" \
         "agent/skills/mine" "agent/plugins/public" "agent/plugins/private"; do
  [ -d "$DIST/$d" ] || fail "骨架目录缺失: $d"
done
[ -f "$DIST/CLAUDE.local.md" ] || fail "CLAUDE.local.md 缺失"
[ -f "$DIST/ops/e2euser/__init__.py" ] || fail "ops/e2euser/__init__.py 缺失"
echo "  ✓ 工作区骨架齐"
"$DIST/.venv/bin/python" - "$DIST/.aqh/init_state.json" <<'PY' || fail "init_state.json 步骤未全 done"
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
steps = data.get("steps", {})
need = ["preflight", "venv", "cloud", "mounts", "settings",
        "workspace", "machines", "data", "verify", "done"]
missing = [n for n in need if (steps.get(n) or {}).get("status") != "done"]
assert not missing, f"未 done 步骤: {missing} (已有: {sorted(steps)})"
print("  ✓ init_state.json 全步 done")
PY

# ---------------------------------------------------------------- ⑥ --pool 模式追加
if [ "$MODE" = "pool" ]; then
  echo "[e2e] ⑥ --pool 追加: data pull --core + smoke"
  ( cd "$DIST" && "$DIST/.venv/bin/python" -m AQH data pull --core ) || fail "data pull --core 失败"
  ( cd "$DIST" && "$DIST/.venv/bin/python" -m AQH smoke ) || fail "smoke 失败"
fi

echo ""
echo "✅ verify_init_e2e 通过 ($MODE)"
rm -rf "$WORK"
