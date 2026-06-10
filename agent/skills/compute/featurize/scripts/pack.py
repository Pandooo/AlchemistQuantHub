"""
云GPU部署打包工具 — 分析因子/策略依赖并创建部署包。

支持 factor/ 和 strategy/ 两种研究目录结构。
自动检测目标类型、扫描 matrix 数据依赖、生成远端执行脚本。

用法:
    # 分析依赖
    .venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze abcm_alpha_beta_comining

    # 打包
    .venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack abcm_alpha_beta_comining

    # 含预计算缓存
    .venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack abcm_alpha_beta_comining --include-cache
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import sys
import tarfile
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
MATRIX_DIR = ROOT / ".data" / "matrix"
TEMP_MATRIX_DIR = ROOT / ".data" / "temp_matrix"
DATA_LAYER_DIRS = {
    "matrix": MATRIX_DIR,
    "temp_matrix": TEMP_MATRIX_DIR,
}

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.compute.config import get_platform_config  # noqa: E402


# ── 目标发现 ──────────────────────────────────────────────────────────


@dataclass
class TargetInfo:
    name: str
    target_type: str  # "factor" | "strategy"
    target_dir: Path
    user: str


def find_target_dir(name: str) -> TargetInfo | None:
    """在 factor/ 和 strategy/ 下搜索目标目录。"""
    for prefix in ("factor", "strategy"):
        # {prefix}/research/{user}/{name}
        for p in (ROOT / prefix / "research").glob(f"*/{name}"):
            if p.is_dir():
                return TargetInfo(name=name, target_type=prefix,
                                 target_dir=p, user=p.parent.name)
        # {prefix}/research/{user}/{style}/{name}
        for p in (ROOT / prefix / "research").glob(f"*/*/{name}"):
            if p.is_dir():
                return TargetInfo(name=name, target_type=prefix,
                                 target_dir=p, user=p.parent.parent.name)
    return None


# ── 依赖分析 ──────────────────────────────────────────────────────────


@dataclass
class TargetDeps:
    """因子/策略依赖分析结果。"""
    name: str
    target_type: str  # "factor" | "strategy"
    target_dir: str  # relative to ROOT
    user: str
    entry_cmd: str | None = None
    runner_script: str | None = None
    matrix_deps: list[dict] = field(default_factory=list)
    gpu_packages: list[str] = field(default_factory=list)
    total_data_mb: float = 0
    cache_dir: str | None = None
    cache_size_mb: float = 0
    round_dir: str | None = None
    spec_path: str | None = None


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
    return total / (1024 * 1024)


def _file_size_mb(path: Path) -> float:
    if not path.exists():
        return 0
    if path.is_dir():
        return _dir_size_mb(path)
    return path.stat().st_size / (1024 * 1024)


def _scan_imports(py_file: Path) -> set[str]:
    """扫描 Python 文件的 import，返回顶级模块名集合。"""
    try:
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
    except Exception:
        return set()
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.add(node.module.split(".")[0])
    return modules


def _scan_matrix_deps(target_dir: Path) -> list[str]:
    """扫描目标 .py 文件中的 matrix 数据依赖。

    从以下模式提取 matrix 名:
    - Dependency("matrix_name", ...) — BaseFactor 声明
    - get_matrix("matrix_name") — MatrixAdapter 调用
    - 字符串字面量匹配已有 matrix 文件
    """
    names: set[str] = set()
    for py_file in target_dir.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        try:
            text = py_file.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except Exception:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_dep = (isinstance(func, ast.Name) and func.id == "Dependency") or \
                     (isinstance(func, ast.Attribute) and func.attr == "Dependency")
            is_get = isinstance(func, ast.Attribute) and func.attr == "get_matrix"
            if (is_dep or is_get) and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    names.add(arg.value)

        for m in re.finditer(r'get_matrix\s*\(\s*["\']([^"\']+)["\']', text):
            names.add(m.group(1))

    result = []
    for n in sorted(names):
        if any((layer_dir / f"{n}.parquet").exists() for layer_dir in DATA_LAYER_DIRS.values()):
            result.append(n)
    return result


def _resolve_data_dep(name: str) -> dict | None:
    for layer, layer_dir in DATA_LAYER_DIRS.items():
        parquet = layer_dir / f"{name}.parquet"
        if not parquet.exists():
            continue
        md_path = parquet.with_suffix(".md")
        return {
            "name": name,
            "layer": layer,
            "path": str(parquet.relative_to(ROOT)),
            "metadata_path": str(md_path.relative_to(ROOT)),
            "size_mb": round(_file_size_mb(parquet), 1),
            "exists": True,
            "metadata_exists": md_path.exists(),
        }
    return None


def _detect_gpu_packages(target_dir: Path) -> list[str]:
    """检测目标使用的 GPU 相关包。"""
    GPU_PKG_MAP = {
        "torch": "torch>=2.6",
        "lightgbm": "lightgbm>=4.6.0",
        "optuna": "optuna>=4.8.0",
        "sklearn": "scikit-learn>=1.5",
        "scikit_learn": "scikit-learn>=1.5",
        "scipy": "scipy>=1.14",
        "deap": "deap>=1.4",
        "torchdiffeq": "torchdiffeq",
        "torchsde": "torchsde",
        "transformers": "transformers>=4.40",
        "xgboost": "xgboost>=2.0",
    }
    pkgs = set()
    for py_file in target_dir.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        imports = _scan_imports(py_file)
        for imp_name, pkg_spec in GPU_PKG_MAP.items():
            if imp_name in imports:
                pkgs.add(pkg_spec)
    return sorted(pkgs)


def _detect_next_round(target_dir: Path, target_type: str) -> str:
    """检测应使用的 round 目录。

    如果最新 round 已有 construct done 但没有 backtest 产物 (factors/strategies/),
    则复用该 round; 否则创建新 round。
    """
    rounds_dir = target_dir / "rounds"
    if not rounds_dir.exists():
        return str((rounds_dir / "r1").relative_to(ROOT))
    existing = [d.name for d in rounds_dir.iterdir()
                if d.is_dir() and d.name.startswith("r") and not d.is_symlink()]
    nums = [int(r[1:]) for r in existing if r[1:].isdigit()]
    if not nums:
        return str((rounds_dir / "r1").relative_to(ROOT))
    latest_n = max(nums)
    latest_dir = rounds_dir / f"r{latest_n}"
    has_products = (latest_dir / "factors").exists() or (latest_dir / "strategies").exists()
    if has_products:
        next_n = latest_n + 1
        return str((rounds_dir / f"r{next_n}").relative_to(ROOT))
    return str(latest_dir.relative_to(ROOT))


def _detect_entry(info: TargetInfo) -> tuple[str | None, str | None]:
    """检测入口命令和 runner 脚本路径。

    Returns:
        (entry_cmd, runner_script_relpath)
    """
    exploration = info.target_dir / "exploration"
    target_rel = info.target_dir.relative_to(ROOT)

    if info.target_type == "factor":
        # 优先: 自定义入口 (train.py / run_full.py)
        for custom in ("train.py", "run_full.py", "main.py"):
            custom_path = exploration / custom
            if custom_path.exists():
                module_path = str(custom_path.relative_to(ROOT)).replace("/", ".").removesuffix(".py")
                return f"-m {module_path}", None

        # 默认: 先用 run_factor.py 计算 score, 再用 run_backtest.py 生成标准回测产物.
        factor_py = exploration / "factor.py"
        if not factor_py.exists():
            factor_py = info.target_dir / "factor.py"
        if factor_py.exists():
            runner = "agent/skills/factor/backtest/scripts/run_factor.py"
            backtest_runner = "agent/skills/factor/backtest/scripts/run_backtest.py"
            spec_md = info.target_dir / "SPEC.md"
            cmd_parts = [
                runner,
                f"--factor-py {factor_py.relative_to(ROOT)}",
                f"--round-dir {{ROUND_DIR}}",
            ]
            if spec_md.exists():
                cmd_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            backtest_parts = [
                "&&",
                "run_python",
                backtest_runner,
                f"--round-dir {{ROUND_DIR}}",
                f"--factor-py {factor_py.relative_to(ROOT)}",
            ]
            if spec_md.exists():
                backtest_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            return " ".join(cmd_parts + backtest_parts), runner

    elif info.target_type == "strategy":
        runner = "agent/skills/strategy/backtest/scripts/run_backtest.py"
        cmd = f"{runner} {target_rel}"
        return cmd, runner

    return None, None


def analyze(name: str) -> TargetDeps:
    """分析因子/策略的代码和数据依赖。"""
    info = find_target_dir(name)
    if not info:
        print(f"[ERROR] 找不到目标: {name}")
        print(f"  搜索路径: factor/*/{{name}}, strategy/*/{{name}}")
        sys.exit(1)

    entry_cmd, runner_script = _detect_entry(info)
    matrix_names = _scan_matrix_deps(info.target_dir)

    matrix_deps = []
    total_mb = 0.0
    for mn in matrix_names:
        dep = _resolve_data_dep(mn)
        if dep:
            matrix_deps.append(dep)
            total_mb += float(dep["size_mb"])

    # SPEC.md 中声明但代码未直接引用的 matrix (从 §5 表格提取)
    spec_path = info.target_dir / "SPEC.md"
    spec_rel = None
    if spec_path.exists():
        spec_rel = str(spec_path.relative_to(ROOT))
        existing_names = {d["name"] for d in matrix_deps}
        text = spec_path.read_text(encoding="utf-8")
        for m in re.finditer(r'`([a-z][a-z0-9_]+_[a-z0-9_]+)`', text):
            candidate = m.group(1)
            if candidate in existing_names:
                continue
            dep = _resolve_data_dep(candidate)
            if dep:
                matrix_deps.append(dep)
                total_mb += float(dep["size_mb"])

    # 预计算缓存
    cache_dir = None
    cache_size = 0.0
    for candidate in [info.target_dir / "exploration" / "_cache", info.target_dir / "_cache"]:
        if candidate.exists():
            cache_dir = str(candidate.relative_to(ROOT))
            cache_size = _dir_size_mb(candidate)
            break

    round_dir = _detect_next_round(info.target_dir, info.target_type)

    return TargetDeps(
        name=name,
        target_type=info.target_type,
        target_dir=str(info.target_dir.relative_to(ROOT)),
        user=info.user,
        entry_cmd=entry_cmd,
        runner_script=runner_script,
        matrix_deps=sorted(matrix_deps, key=lambda d: -d["size_mb"]),
        gpu_packages=_detect_gpu_packages(info.target_dir),
        total_data_mb=round(total_mb, 1),
        cache_dir=cache_dir,
        cache_size_mb=round(cache_size, 1),
        round_dir=round_dir,
        spec_path=spec_rel,
    )


# ── 打包 ──────────────────────────────────────────────────────────────


def _collect_code_files(deps: TargetDeps) -> list[Path]:
    """收集需要打包的代码文件。"""
    files = []
    target_dir = ROOT / deps.target_dir
    EXCLUDE_DIRS = {"_cache", "__pycache__", "output", "checkpoints",
                    "cloud_deploy", ".ipynb_checkpoints", "rounds"}
    EXCLUDE_SUFFIXES = {".parquet", ".pkl", ".pt", ".pth"}

    # 1. 目标目录 (排除产出物和大文件)
    for f in target_dir.rglob("*"):
        if f.is_file() and not (set(f.parts) & EXCLUDE_DIRS):
            if f.suffix not in EXCLUDE_SUFFIXES:
                files.append(f)

    # 2. quant_core (核心库)
    qc_dir = ROOT / "quant_core"
    if qc_dir.is_dir():
        for f in qc_dir.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                if f.suffix in (".py", ".md", ".yaml", ".json", ".toml"):
                    files.append(f)

    # 3. runner 脚本
    if deps.runner_script:
        runner = ROOT / deps.runner_script
        if runner.exists():
            files.append(runner)
            # 包含同目录下的其他脚本和 __init__.py 链
            for f in runner.parent.rglob("*.py"):
                if "__pycache__" not in f.parts:
                    files.append(f)
            # 确保 agent/skills/.../scripts 的 __init__.py 链存在
            for parent in runner.relative_to(ROOT).parents:
                init = ROOT / parent / "__init__.py"
                if init.exists():
                    files.append(init)

    # 4. 配置文件
    for cfg in [
        ROOT / "config" / "settings.example.yaml",
        ROOT / "pyproject.toml",
    ]:
        if cfg.exists():
            files.append(cfg)

    return sorted(set(files))


def _load_dataset_uuid() -> str:
    try:
        data = get_platform_config("featurize")
        return data.get("dataset_uuid", "")
    except Exception:
        return ""


def _create_remote_settings(deploy_dir: Path):
    """创建远端用的 settings.yaml (路径适配 Featurize 环境)。"""
    content = """\
# 云端 settings.yaml — 自动生成
paths:
  data_root: "/home/featurize/work/aqh/.data"
  platform_root: "/home/featurize/work/aqh/.platform"
  factor:
    code: "/home/featurize/work/aqh/.data/factor/code"
    result: "/home/featurize/work/aqh/.data/factor/result"
  strategy:
    code: "/home/featurize/work/aqh/.data/strategy/code"
    result: "/home/featurize/work/aqh/.data/strategy/result"
  cache: "/home/featurize/work/aqh/.data/cache"
"""
    (deploy_dir / "code" / "config").mkdir(parents=True, exist_ok=True)
    (deploy_dir / "code" / "config" / "settings.yaml").write_text(content)


def _create_setup_script(deps: TargetDeps, deploy_dir: Path):
    """生成远端环境初始化脚本。"""
    torch_pkg = ""
    other_gpu_pkgs = []
    for p in deps.gpu_packages:
        if p.startswith("torch"):
            torch_pkg = p
        else:
            other_gpu_pkgs.append(f'"{p}"')
    extra_gpu_pkgs = " ".join(other_gpu_pkgs) if other_gpu_pkgs else ""
    base_pkgs = '"pandas>=2.2" "numpy>=2.0" "pyarrow>=17.0" "pyyaml>=6.0" "loguru>=0.7" "matplotlib>=3.9"'
    dataset_uuid = _load_dataset_uuid()

    gpu_import_checks = []
    for p in deps.gpu_packages:
        import_name = p.split(">=")[0].split("==")[0].replace("-", "_")
        if import_name == "scikit_learn":
            import_name = "sklearn"
        gpu_import_checks.append(import_name)
    import_checks = ["pandas", "numpy", "pyarrow", "yaml", "loguru", "matplotlib"]
    for import_name in gpu_import_checks:
        if import_name not in import_checks:
            import_checks.append(import_name)
    dep_check_code = "; ".join(f"import {m}" for m in import_checks)

    script = f"""\
#!/bin/bash
# 远端环境初始化脚本 — 自动生成
# 目标: {deps.name} ({deps.target_type})
set -e

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
DATA_DIR="$WORK_DIR/.data"
RESULTS_DIR="$WORK_DIR/results"
ENV_DIR="$WORK_DIR/envs"
PERSISTENT_ENV="$ENV_DIR/aqh-system-site"
PERSISTENT_PY="$PERSISTENT_ENV/bin/python"
SYSTEM_PY="/environment/miniconda3/bin/python"
DATASET_UUID="{dataset_uuid}"

echo "=== [1/6] 创建目录结构 ==="
mkdir -p "$CODE_DIR" "$RESULTS_DIR" "$DATA_DIR/matrix" "$DATA_DIR/temp_matrix" "$ENV_DIR" "$WORK_DIR/archive"

echo "=== [2/6] 恢复数据集快照 ==="
NFS_DIR="/tmp/data_nfs"

if [ -L "$DATA_DIR/matrix" ] && [ -d "$DATA_DIR/matrix" ] && ls "$DATA_DIR/matrix/"*.parquet 1>/dev/null 2>&1; then
    echo "  .data/matrix 已就绪 (symlink → $(readlink "$DATA_DIR/matrix")), 跳过"
elif [ -d "$DATA_DIR/matrix" ] && ls "$DATA_DIR/matrix/"*.parquet 1>/dev/null 2>&1; then
    echo "  .data/matrix 已就绪 (目录), 跳过"
elif [ -n "$DATASET_UUID" ] && command -v featurize &> /dev/null; then
    echo "  数据集 UUID: $DATASET_UUID"
    echo "  挂载数据集 (NFS, 零磁盘占用)..."
    mkdir -p "$NFS_DIR"

    if featurize dataset mount "$DATASET_UUID" "$NFS_DIR" 2>&1; then
        echo "  NFS mount 成功: $NFS_DIR"

        # 自动检测根结构
        if [ -d "$NFS_DIR/.data/matrix" ]; then
            NFS_DATA="$NFS_DIR/.data"
            echo "  检测到打包结构: .data/ 子目录"
        elif [ -d "$NFS_DIR/matrix" ]; then
            NFS_DATA="$NFS_DIR"
            echo "  检测到目录上传结构: 根目录即 .data 内容"
        else
            echo "  [WARN] 无法识别数据集目录结构:"
            ls -la "$NFS_DIR/" 2>/dev/null | head -10
            NFS_DATA="$NFS_DIR"
        fi

        # symlink matrix 目录
        rm -rf "$DATA_DIR/matrix" 2>/dev/null || true
        ln -sfn "$NFS_DATA/matrix" "$DATA_DIR/matrix"
        echo "  symlink: .data/matrix -> $NFS_DATA/matrix"
        if [ -d "$NFS_DATA/temp_matrix" ]; then
            rm -rf "$DATA_DIR/temp_matrix" 2>/dev/null || true
            ln -sfn "$NFS_DATA/temp_matrix" "$DATA_DIR/temp_matrix"
            echo "  symlink: .data/temp_matrix -> $NFS_DATA/temp_matrix"
        fi

        if ls "$DATA_DIR/matrix/"*.parquet 1>/dev/null 2>&1 || ls "$DATA_DIR/temp_matrix/"*.parquet 1>/dev/null 2>&1; then
            echo "  数据集恢复成功"
        else
            echo "  [WARN] matrix/ 下未找到 .parquet 文件"
        fi
    else
        echo "  [WARN] NFS mount 失败! 尝试 extract..."
        featurize dataset extract "$DATASET_UUID" "$DATA_DIR" 2>&1 || {{
            echo "  extract 也失败, 尝试 download..."
            featurize dataset download "$DATASET_UUID" /tmp/dataset_data 2>&1 || true
            if ls /tmp/dataset_data/*.tar.gz 1>/dev/null 2>&1; then
                tar xzf /tmp/dataset_data/*.tar.gz -C "$DATA_DIR"
                rm -rf /tmp/dataset_data
            fi
        }}
    fi
else
    echo "  [WARN] 无法恢复数据集!"
    if [ -z "$DATASET_UUID" ]; then
        echo "  原因: 未配置 DATASET_UUID"
    fi
fi

# code/.data -> .data (代码用相对路径定位数据)
ln -sfn "$DATA_DIR" "$CODE_DIR/.data"

echo "=== [3/6] 解压代码包 ==="
if [ -f "$WORK_DIR/code.tar.gz" ]; then
    tar xzf "$WORK_DIR/code.tar.gz" -C "$CODE_DIR"
    echo "代码解压完成"
else
    echo "[WARN] code.tar.gz 不存在，跳过解压"
fi

echo "=== [4/6] 复核系统 Python/PyTorch ==="
MIRROR="--index-url https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"
RUN_PY=""

if [ -x "$SYSTEM_PY" ] && "$SYSTEM_PY" -c "{dep_check_code}" 2>/dev/null; then
    RUN_PY="$SYSTEM_PY"
    echo "  系统 Python 依赖已就绪: $RUN_PY"
else
    echo "  系统 Python 缺少部分依赖，使用持久 venv: $PERSISTENT_ENV"
fi

echo "=== [5/6] 准备持久 Python 环境 ==="
if [ -z "$RUN_PY" ]; then
    if [ ! -x "$PERSISTENT_PY" ]; then
        if [ -x "$SYSTEM_PY" ]; then
            "$SYSTEM_PY" -m venv --system-site-packages "$PERSISTENT_ENV"
        else
            python3 -m venv "$PERSISTENT_ENV"
        fi
    else
        echo "  持久 venv 已存在，复用"
    fi

    "$PERSISTENT_PY" -m pip install $MIRROR {base_pkgs}
"""
    if torch_pkg:
        script += """\

    if ! "$PERSISTENT_PY" -c "import torch; raise SystemExit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
        echo "  [WARN] 系统 PyTorch/CUDA 不可用，才安装 PyTorch CUDA 版..."
        "$PERSISTENT_PY" -m pip install torch --index-url https://download.pytorch.org/whl/cu124
    fi
"""
    if extra_gpu_pkgs:
        script += f"""\

    "$PERSISTENT_PY" -m pip install $MIRROR {extra_gpu_pkgs}
"""
    script += f"""\
    RUN_PY="$PERSISTENT_PY"
fi

echo "=== [6/6] 校验运行环境 ==="
if ! "$RUN_PY" -c "{dep_check_code}" 2>/dev/null; then
    echo "[ERROR] Python 环境依赖校验失败: $RUN_PY"
    "$RUN_PY" -c "{dep_check_code}"
    exit 1
fi

echo "$RUN_PY" > "$WORK_DIR/PY_BIN"
echo ""
echo "=== 环境初始化完成 ==="
echo "Python: $RUN_PY ($("$RUN_PY" --version))"
"$RUN_PY" -c "
try:
    import torch
    print('PyTorch', torch.__version__, 'CUDA:', torch.cuda.is_available())
    if torch.cuda.is_available():
        print('GPU:', torch.cuda.get_device_name(0))
except Exception as exc:
    print('PyTorch: 未安装或不可用', exc)
" 2>/dev/null || echo "PyTorch: 未安装"
echo ""
echo "执行: cd $WORK_DIR && PY_BIN=$RUN_PY bash run.sh"
"""
    (deploy_dir / "setup.sh").write_text(script)
    os.chmod(deploy_dir / "setup.sh", 0o755)


def _create_run_script(deps: TargetDeps, deploy_dir: Path):
    """生成远端执行脚本。"""
    # 替换 round_dir 占位符
    entry_cmd = deps.entry_cmd or "-c \"raise SystemExit('ERROR: no entry command')\""
    if "{ROUND_DIR}" in entry_cmd:
        entry_cmd = entry_cmd.replace("{ROUND_DIR}", deps.round_dir or "rounds/r1")

    result_dirs = []
    if deps.target_type == "factor" and deps.round_dir:
        result_dirs.append(deps.round_dir)
    elif deps.target_type == "strategy" and deps.round_dir:
        result_dirs.append(f"{deps.round_dir}/strategies")
    if deps.cache_dir:
        result_dirs.append(deps.cache_dir)

    script = f"""\
#!/bin/bash
# 远端执行脚本 — 自动生成
# 目标: {deps.name} ({deps.target_type})
set -e
set -o pipefail

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/{deps.name}"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"

mkdir -p "$RESULTS_DIR"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1

if [ -z "${{PY_BIN:-}}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then
    PY_BIN="$(cat "$WORK_DIR/PY_BIN")"
fi
if [ -z "${{PY_BIN:-}}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "/environment/miniconda3/bin/python" ]; then
        PY_BIN="/environment/miniconda3/bin/python"
    elif [ -x "$CODE_DIR/.venv/bin/python3" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python3"
    elif [ -x "$CODE_DIR/.venv/bin/python" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python"
    else
        PY_BIN="python3"
    fi
fi

echo "=== 开始执行: {deps.name} ({deps.target_type}) ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "Python: $PY_BIN" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

run_python() {{
    "$PY_BIN" "$@"
}}

{{ run_python {entry_cmd}; }} 2>&1 | tee -a "$LOG_FILE"

echo "" | tee -a "$LOG_FILE"
echo "=== 执行完成: $(date) ===" | tee -a "$LOG_FILE"

# 收集结果
"""
    for rd in result_dirs:
        script += f"""\
if [ -d "$CODE_DIR/{rd}" ]; then
    echo "收集: {rd} ..."
    cp -a "$CODE_DIR/{rd}/." "$RESULTS_DIR/"
fi
"""
    script += f"""
echo ""
echo "结果已保存到: $RESULTS_DIR"
ls -lh "$RESULTS_DIR/"
"""
    (deploy_dir / "run.sh").write_text(script)
    os.chmod(deploy_dir / "run.sh", 0o755)


def pack(name: str, include_cache: bool = False):
    """打包因子/策略代码和数据。"""
    deps = analyze(name)

    info = find_target_dir(name)
    if info is None:
        raise FileNotFoundError(f"目标目录未找到: {name}")
    deploy_dir = info.target_dir / "cloud_deploy"
    if deploy_dir.exists():
        shutil.rmtree(deploy_dir)
    deploy_dir.mkdir(parents=True)

    print(f"\n=== 打包 {deps.target_type}: {name} ===\n")

    # 1. 打包代码
    print("[1/5] 收集代码文件...")
    code_files = _collect_code_files(deps)
    code_tar = deploy_dir / "code.tar.gz"
    with tarfile.open(code_tar, "w:gz") as tar:
        for f in code_files:
            arcname = str(f.relative_to(ROOT))
            tar.add(str(f), arcname=arcname)
    code_size = code_tar.stat().st_size / (1024 * 1024)
    print(f"  代码包: {code_size:.1f} MB ({len(code_files)} 文件)")

    # 2. 组织数据 (matrix/temp_matrix 文件符号链接)
    print("[2/5] 组织数据目录...")
    data_root = deploy_dir / "data"
    for layer in DATA_LAYER_DIRS:
        (data_root / layer).mkdir(parents=True, exist_ok=True)

    linked_data = []
    for dep in deps.matrix_deps:
        if not dep["exists"]:
            print(f"  [WARN] 数据依赖不存在: {dep['name']}")
            continue
        layer = dep.get("layer", "matrix")
        data_dir = data_root / layer
        src = ROOT / dep["path"]
        dst = data_dir / f"{dep['name']}.parquet"
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        dst.symlink_to(src)
        linked_data.append(dep)
        # 同时链接 .md 元数据
        md_src = src.with_suffix(".md")
        if md_src.exists():
            md_dst = data_dir / f"{dep['name']}.md"
            if md_dst.exists() or md_dst.is_symlink():
                md_dst.unlink()
            md_dst.symlink_to(md_src)
        print(f"  链接: {layer}/{dep['name']} ({dep['size_mb']:.0f} MB)")

    # 3. 可选: 预计算缓存
    if include_cache and deps.cache_dir:
        print("[2.5/5] 链接预计算缓存...")
        cache_src = ROOT / deps.cache_dir
        cache_dst = deploy_dir / "data" / "target_cache"
        cache_dst.parent.mkdir(parents=True, exist_ok=True)
        if cache_dst.exists() or cache_dst.is_symlink():
            if cache_dst.is_symlink():
                cache_dst.unlink()
            else:
                shutil.rmtree(cache_dst)
        cache_dst.symlink_to(cache_src)
        print(f"  缓存: {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")

    # 4. 生成远端脚本
    print("[3/5] 生成远端脚本...")
    _create_remote_settings(deploy_dir)
    _create_setup_script(deps, deploy_dir)
    _create_run_script(deps, deploy_dir)

    # 5. 生成清单
    print("[4/5] 生成清单...")
    data_layers: dict[str, int] = {}
    for dep in linked_data:
        layer = dep.get("layer", "matrix")
        data_layers[layer] = data_layers.get(layer, 0) + 1
    manifest = {
        "target": name,
        "target_type": deps.target_type,
        "packed_at": datetime.now().isoformat(),
        "deps": asdict(deps),
        "code_files": len(code_files),
        "code_size_mb": round(code_size, 1),
        "data_linked": [d["path"] for d in linked_data],
        "data_layers": data_layers,
        "include_cache": include_cache,
    }
    (deploy_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False)
    )

    print(f"[5/5] 打包完成!\n")
    print(f"  部署包位置: {deploy_dir.relative_to(ROOT)}")
    print(f"  代码包: code.tar.gz ({code_size:.1f} MB)")
    layer_text = ", ".join(f"{layer}={count}" for layer, count in sorted(data_layers.items())) or "无"
    print(f"  数据依赖: {len(linked_data)} 个 ({layer_text}), 总计 {deps.total_data_mb:.0f} MB")
    if include_cache:
        print(f"  预计算缓存: {deps.cache_size_mb:.0f} MB")
    print(f"\n  下一步: sync.py deploy --target {name}")

    return deploy_dir


# ── 分析报告 ──────────────────────────────────────────────────────────


def print_analysis(deps: TargetDeps):
    """打印分析报告。"""
    print(f"\n{'='*60}")
    print(f"依赖分析: {deps.name} ({deps.target_type})")
    print(f"{'='*60}\n")

    print(f"目标目录: {deps.target_dir}")
    print(f"用户: {deps.user}")
    print(f"入口命令: {deps.entry_cmd or '未检测到'}")
    if deps.runner_script:
        print(f"Runner 脚本: {deps.runner_script}")
    if deps.round_dir:
        print(f"输出轮次: {deps.round_dir}")

    print(f"\n--- GPU 包 ---")
    if deps.gpu_packages:
        for pkg in deps.gpu_packages:
            print(f"  {pkg}")
    else:
        print("  无 (⚠️ Phase 0 检查: 可能不需要 GPU)")

    print(f"\n--- Matrix 数据依赖 ---")
    for dep in deps.matrix_deps:
        marker = "✓" if dep["exists"] else "✗"
        layer = dep.get("layer", "matrix")
        print(f"  {marker} {layer}/{dep['name']} ({dep['size_mb']:.0f} MB)")
    print(f"  总计: {deps.total_data_mb:.0f} MB")

    if deps.cache_dir:
        print(f"\n--- 预计算缓存 ---")
        print(f"  {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")

    if deps.spec_path:
        print(f"\n--- SPEC ---")
        print(f"  {deps.spec_path}")

    print()


# ── CLI ───────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="云GPU部署打包工具 (因子/策略通用)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="分析目标依赖")
    p_analyze.add_argument("target", help="因子/策略名称 (目录名)")

    p_pack = sub.add_parser("pack", help="打包目标")
    p_pack.add_argument("target", help="因子/策略名称 (目录名)")
    p_pack.add_argument("--include-cache", action="store_true",
                        help="包含预计算缓存")

    args = parser.parse_args()

    if args.command == "analyze":
        deps = analyze(args.target)
        print_analysis(deps)
    elif args.command == "pack":
        pack(args.target, include_cache=args.include_cache)


if __name__ == "__main__":
    main()
