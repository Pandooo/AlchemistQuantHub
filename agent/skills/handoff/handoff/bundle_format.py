"""bundle_format — handoff 包目录布局 / BUNDLE_MANIFEST / 校验和。

包结构 (DESIGN.md §4):
    BUNDLE_MANIFEST.json
    research/...                  research 目录镜像
    contracts/matrix_contracts.yaml
    data/matrix/<name>.parquet + .md
    data/result/...               (--include-result 时) result 域 research 产物镜像
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Iterator

import pandas as pd

BUNDLE_VERSION = 1
MANIFEST_NAME = "BUNDLE_MANIFEST.json"
RESEARCH_DIRNAME = "research"
CONTRACTS_DIRNAME = "contracts"
CONTRACTS_FILENAME = "matrix_contracts.yaml"
DATA_DIRNAME = "data"
RESULT_DIRNAME = "result"
OPS_DIRNAME = "ops"  # 个人算子模块镜像 (repo 相对路径, 与 ops/ 目录同构)

# research 镜像排除规则 (rounds 单独按 include_rounds 处理)
EXCLUDE_DIRS = {"_cache", "__pycache__", "checkpoints", ".ipynb_checkpoints"}
EXCLUDE_SUFFIXES = {".parquet", ".pkl", ".pt", ".pth"}

# cloud_deploy/ 是**共享目录, 不是纯构建产物目录**: 云打包工具产物与研究员手写、
# 已入 git 的部署资产同住一层 (所有权表见
# agent/skills/compute/featurize/SKILL.md §5.3.1)。交付包只排除下列工具产物 ——
# `code/` 与 `data/` 是远端环境适配与指向 `.data/matrix/` 的符号链接目录 (matrix
# 依赖走 contract/bundle 独立通道, 不从这里搭便车), 其余四项是可由 pack 重建的
# 打包中间物。手写资产 (`us_execution.py` 等真模块 / `validate_*.py` / `run_*.sh` /
# `sitecustomize.py` / `settings.<platform>.yaml` / `*.md` runbook) **必须随包分发**:
# 例如 us_abcm_research 的 `us_execution.py` 被其 SPEC §7.3 `run_identity` 的 SHA
# 组成显式引用, 接收方缺它即无法复算 run identity。
#
# 本清单须与 agent/skills/compute/{featurize,autodl}/scripts/pack.py 的
# GENERATED_ENTRIES 保持一致 (回归门 tests/test_handoff_pack_cloud_deploy_assets.py)。
CLOUD_DEPLOY_DIRNAME = "cloud_deploy"
CLOUD_DEPLOY_GENERATED = frozenset(
    {"code", "code.tar.gz", "data", "manifest.json", "run.sh", "setup.sh"}
)

MANIFEST_REQUIRED_KEYS = (
    "bundle_version", "target_type", "research_relpath", "author",
    "packed_at", "core_version", "pack_options", "matrix_deps", "files",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def core_version(root: Path) -> dict:
    """pyproject version + git rev (兼容性 warn 用, 不做硬阻断)。"""
    version = None
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            import tomllib

            version = (tomllib.loads(pyproject.read_text(encoding="utf-8"))
                       .get("project", {}).get("version"))
        except Exception:
            version = None
    git_rev = None
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            git_rev = out.stdout.strip()
    except Exception:
        git_rev = None
    return {"pyproject": version, "git_rev": git_rev}


def is_cloud_deploy_generated(parts: tuple[str, ...]) -> bool:
    """判定 research 相对路径是否落在 cloud_deploy/ 的工具生成条目内。

    **必须锚定 `cloud_deploy/<entry>` 的直接子条目**, 不能按文件名全局匹配:
    research 根的 `manifest.json` 是 pipeline_method 事实源, `rounds/**/run.sh`
    之类同名文件也属手写内容, 按名字排会误伤。
    """
    for i, part in enumerate(parts[:-1]):
        if part == CLOUD_DEPLOY_DIRNAME and parts[i + 1] in CLOUD_DEPLOY_GENERATED:
            return True
    return False


def iter_research_files(target_dir: Path, *, include_rounds: bool = False) -> Iterator[Path]:
    """research 目录镜像文件遍历。

    - rounds/: 默认只收 *.md 报告; include_rounds=True 时全收 (含 results 重产物)
    - cloud_deploy/: 只排除 CLOUD_DEPLOY_GENERATED 六项工具产物, 手写部署资产照收
    - 其余目录: 排除 EXCLUDE_DIRS 与 EXCLUDE_SUFFIXES
    - symlink 一律跳过 (latest 等指针在接收侧无意义且可能逃逸); rglob 亦不下钻
      符号链接目录 (Python ≥3.13 `recurse_symlinks=False` 语义)
    """
    for p in sorted(target_dir.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        parts = p.relative_to(target_dir).parts
        if any(part in EXCLUDE_DIRS for part in parts):
            continue
        if is_cloud_deploy_generated(parts):
            continue
        if parts and parts[0] == "rounds":
            if not include_rounds and p.suffix != ".md":
                continue
        elif p.suffix in EXCLUDE_SUFFIXES:
            continue
        yield p


def result_research_dir(root: Path, module: str, author: str, name: str) -> Path:
    """result 域探索期产物目录 (镜像 quant_core.runtime.paths.research_result_dir 布局)。

    handoff 需要 root 参数化 (发送/接收/测试三侧根不同), 故按默认布局拼接;
    与 paths.research_result_dir 的语义保持一致: research 为保留字 author 命名空间。
    """
    return root / ".data" / module / "result" / "research" / author / name


def parquet_date_range(path: Path) -> list[str] | None:
    """实测 parquet 覆盖区间 (index level 0 = ann_date / 日期)。失败返回 None。"""
    try:
        df = pd.read_parquet(path, columns=[])
        idx = df.index
        values = idx.get_level_values(0) if isinstance(idx, pd.MultiIndex) else idx
        values = pd.to_datetime(values, errors="coerce").dropna()
        if len(values) == 0:
            return None
        return [str(values.min().date()), str(values.max().date())]
    except Exception:
        return None


def dump_manifest(manifest: dict, path: Path) -> None:
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in MANIFEST_REQUIRED_KEYS if k not in manifest]
    if missing:
        raise ValueError(f"BUNDLE_MANIFEST 缺字段: {missing}")
    if int(manifest["bundle_version"]) > BUNDLE_VERSION:
        raise ValueError(
            f"bundle_version={manifest['bundle_version']} 高于本端支持的 {BUNDLE_VERSION}, 请先更新 AQH"
        )
    return manifest


def verify_checksums(bundle_root: Path, manifest: dict) -> list[str]:
    """L0 包完整性: 返回不一致/缺失文件清单 (空 = 通过)。"""
    problems: list[str] = []
    for item in manifest.get("files", []):
        rel = item["path"]
        f = bundle_root / rel
        if not f.exists():
            problems.append(f"缺失: {rel}")
            continue
        if sha256_file(f) != item["sha256"]:
            problems.append(f"校验和不一致: {rel}")
    return problems
