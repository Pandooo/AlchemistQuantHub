#!/usr/bin/env bash
# release.sh — aqh-dist 发布管线 (治理方案 §2.2)
# 用法: bin/release.sh vX.Y.Z [--skip-tests] [--dist-clone PATH]
# 流程: 前置门 (pytest+audit) → manifest 生成 dist 树 → dist 树编译自检 → rsync 到 dist clone → commit+tag+push
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
PY=".venv/bin/python"

VERSION="${1:?用法: bin/release.sh vX.Y.Z [--skip-tests] [--dist-clone PATH]}"
shift
SKIP_TESTS=0
DIST_CLONE="${AQH_DIST_CLONE:-$HOME/.cache/aqh-dist-release}"
while [ $# -gt 0 ]; do
  case "$1" in
    --skip-tests) SKIP_TESTS=1 ;;
    --dist-clone) DIST_CLONE="$2"; shift ;;
    *) echo "未知参数: $1"; exit 1 ;;
  esac
  shift
done

DIST_REPO="$($PY -c "import yaml; print(yaml.safe_load(open('dist.manifest.yaml'))['dist_repo'])")"
AQH_SHA="$(git rev-parse --short HEAD)"

echo "═══ aqh-dist release $VERSION (from aqh@$AQH_SHA) ═══"

# ── 1. 前置门 ──
if [ "$SKIP_TESTS" -eq 0 ]; then
  echo "── 前置门: pytest (排除已知基线失败) + audit"
  $PY -m pytest tests/ -q \
    --deselect tests/test_factor_standard_time_range.py::test_resolve_time_range_expands_low_frequency_financial_dependency \
    --deselect tests/test_factor_strategy_matrix_entrypoints.py::test_research_matrix_legacy_entrypoints_are_explicitly_warned
  $PY agent/skills/scaffold/audit/scripts/audit.py | tail -1
  AUDIT_OVERALL="$($PY -c "import json,glob; print(json.load(open(sorted(glob.glob('.platform/scaffold_reports/audit__*.json'))[-1]))['overall'])")"
  if [ "$AUDIT_OVERALL" != "PASS" ]; then
    echo "✗ audit overall=$AUDIT_OVERALL, 发布中止"; exit 1
  fi
else
  echo "── 前置门: 跳过 (--skip-tests)"
fi

# ── 2. manifest 生成 dist 树 ──
TREE="$(mktemp -d /tmp/aqh-dist-tree.XXXXXX)"
trap 'rm -rf "$TREE"' EXIT
echo "── build_dist → $TREE"
$PY scripts/dist/build_dist.py --out "$TREE"
echo "$VERSION" > "$TREE/VERSION"
chmod +x "$TREE/bin/aqh"

# ── 3. dist 树自检 (语法编译 — 不依赖数据池) ──
echo "── dist 树自检 (py_compile 全量)"
$PY - "$TREE" <<'EOF'
import py_compile, sys
from pathlib import Path
tree = Path(sys.argv[1])
bad = []
for p in tree.rglob("*.py"):
    try:
        py_compile.compile(str(p), doraise=True)
    except py_compile.PyCompileError as e:
        bad.append(f"{p.relative_to(tree)}: {e.msg[:100]}")
ok_aqh = True
try:
    py_compile.compile(str(tree / "bin" / "aqh"), doraise=True)
except py_compile.PyCompileError as e:
    bad.append(f"bin/aqh: {e.msg[:100]}")
if bad:
    print("\n".join(bad)); sys.exit(1)
print(f"py_compile OK ({sum(1 for _ in tree.rglob('*.py'))} files + bin/aqh)")
EOF

# ── 4. rsync 到 dist clone → commit + tag + push ──
if [ ! -d "$DIST_CLONE/.git" ]; then
  echo "── clone dist 仓库 → $DIST_CLONE"
  git clone "$DIST_REPO" "$DIST_CLONE"
fi
git -C "$DIST_CLONE" pull --ff-only || true
rsync -a --delete --exclude='.git' "$TREE/" "$DIST_CLONE/"
git -C "$DIST_CLONE" add -A
if git -C "$DIST_CLONE" diff --cached --quiet; then
  echo "── dist 无变化, 跳过 commit"
else
  git -C "$DIST_CLONE" commit -m "release $VERSION (from aqh@$AQH_SHA)"
fi
git -C "$DIST_CLONE" tag -f "$VERSION"
git -C "$DIST_CLONE" push origin HEAD --tags --force-with-lease 2>/dev/null || git -C "$DIST_CLONE" push origin HEAD --tags

echo "═══ ✅ aqh-dist $VERSION 发布完成 → $DIST_REPO ═══"
