"""
云GPU部署打包工具 — 分析策略依赖并创建部署包。

用法:
    # 分析策略依赖
    .venv/bin/python3 skills/compute-featurize/scripts/pack.py analyze minute_factor_overnight

    # 打包策略代码+数据
    .venv/bin/python3 skills/compute-featurize/scripts/pack.py pack minute_factor_overnight

    # 打包并包含预计算缓存
    .venv/bin/python3 skills/compute-featurize/scripts/pack.py pack minute_factor_overnight --include-cache

    # 仅打包指定步骤所需数据
    .venv/bin/python3 skills/compute-featurize/scripts/pack.py pack minute_factor_overnight --step model
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


# ── 策略发现 ──────────────────────────────────────────────────────────

def find_strategy_dir(name: str) -> Path | None:
    """在 research/ 下搜索策略目录。"""
    for p in ROOT.glob(f"research/*/*/{name}"):
        if p.is_dir():
            return p
    for p in ROOT.glob(f"research/*/{name}"):
        if p.is_dir():
            return p
    return None


# ── 依赖分析 ──────────────────────────────────────────────────────────

@dataclass
class StrategyDeps:
    """策略依赖分析结果。"""
    name: str
    strategy_dir: str
    entry_script: str | None = None
    steps: list[str] = field(default_factory=list)
    code_modules: list[str] = field(default_factory=list)
    data_deps: list[dict] = field(default_factory=list)  # [{path, size_mb, required}]
    cache_dir: str | None = None
    cache_size_mb: float = 0
    result_patterns: list[str] = field(default_factory=list)
    gpu_packages: list[str] = field(default_factory=list)
    total_data_mb: float = 0


def _dir_size_mb(path: Path) -> float:
    """计算目录大小 (MB)。"""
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


def _scan_cache_refs(py_file: Path) -> list[str]:
    """扫描 Python 文件中对 .cache/ 路径的引用。"""
    text = py_file.read_text(encoding="utf-8")
    refs = []
    # 匹配 ".cache/xxx" 或 CACHE_ROOT / "xxx" 等模式
    for m in re.finditer(r'["\']\.cache/([^"\']+)["\']', text):
        refs.append(m.group(1))
    for m in re.finditer(r'(?:CACHE_ROOT|CACHE_DIR|cache_root)\s*/\s*["\']([^"\']+)["\']', text):
        refs.append(m.group(1))
    # 匹配 gild/wind/ifind 等路径常量引用
    for m in re.finditer(r'(?:GILD_CACHE|WIND_CACHE|IFIND_CACHE|MKT_CACHE)\s*/\s*["\']([^"\']+)["\']', text):
        refs.append(m.group(1))
    # 匹配硬编码的 MINUTE_DATA_DIR 等
    for m in re.finditer(r'_ROOT\s*/\s*"\.cache"\s*/\s*"([^"]+)"(?:\s*/\s*"([^"]+)")?', text):
        parts = [m.group(1)]
        if m.group(2):
            parts.append(m.group(2))
        refs.append("/".join(parts))
    return refs


def _detect_entry_and_steps(strategy_dir: Path) -> tuple[str | None, list[str]]:
    """检测入口脚本和支持的执行步骤。

    Returns:
        entry: 运行命令 (使用 -m 模式, 如 "-m research.factor.xxx.exploration.run_full")
        steps: 支持的分步执行选项
    """
    exploration = strategy_dir / "exploration"
    candidates = [
        exploration / "strategy.py",
        exploration / "run_full.py",
        exploration / "main.py",
        strategy_dir / "strategy.py",
        strategy_dir / "run_full.py",
        strategy_dir / "main.py",
    ]
    entry_file = None
    entry = None
    for c in candidates:
        if c.exists():
            entry_file = c
            # 使用 -m 模式运行 (避免 relative import 问题)
            rel = c.relative_to(ROOT)
            module_path = str(rel).replace("/", ".").removesuffix(".py")
            entry = f"-m {module_path}"
            break

    steps = []
    if entry_file:
        text = entry_file.read_text(encoding="utf-8")
        # 查找 argparse --step 定义
        if "--step" in text:
            for m in re.finditer(r'choices\s*=\s*\[([^\]]+)\]', text):
                choices_str = m.group(1)
                steps = [s.strip().strip("'\"") for s in choices_str.split(",")]
                break
            if not steps:
                # 尝试匹配 "factors", "model", "backtest" 等关键字
                for keyword in ["factors", "model", "backtest", "train", "predict"]:
                    if f'"{keyword}"' in text or f"'{keyword}'" in text:
                        steps.append(keyword)
    return entry, steps


def _detect_gpu_packages(strategy_dir: Path) -> list[str]:
    """检测策略使用的 GPU 相关包。"""
    # import 名 → pip 包名 映射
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
    for py_file in strategy_dir.rglob("*.py"):
        imports = _scan_imports(py_file)
        for imp_name, pkg_spec in GPU_PKG_MAP.items():
            if imp_name in imports:
                pkgs.add(pkg_spec)
    return sorted(pkgs)


def _detect_result_patterns(strategy_dir: Path) -> list[str]:
    """检测策略产出文件模式。"""
    cache = strategy_dir / "exploration" / "_cache"
    if not cache.exists():
        cache = strategy_dir / "_cache"
    patterns = []
    if cache.exists():
        for f in cache.iterdir():
            if f.is_file() and f.suffix in (".parquet", ".csv", ".json", ".pkl"):
                if any(kw in f.name for kw in ("pred", "signal", "model", "optuna", "train_log")):
                    patterns.append(f"_cache/{f.name}")
    return patterns


def analyze(name: str) -> StrategyDeps:
    """分析策略的代码和数据依赖。"""
    sdir = find_strategy_dir(name)
    if not sdir:
        print(f"[ERROR] 找不到策略: {name}")
        sys.exit(1)

    entry, steps = _detect_entry_and_steps(sdir)

    # 收集所有 Python 文件的 imports
    all_imports = set()
    all_cache_refs = []
    for py_file in sdir.rglob("*.py"):
        all_imports |= _scan_imports(py_file)
        all_cache_refs.extend(_scan_cache_refs(py_file))

    # 识别项目内代码模块（排除 research，策略代码单独处理）
    local_modules = {"qlib", "common", "data_pipeline", "gateway"}
    code_modules = sorted(all_imports & local_modules)

    # 检查是否依赖同 research/ 下的其他策略
    for imp in all_imports:
        if imp == "research":
            # research 下的 cross-strategy import 由策略目录本身覆盖
            pass

    # 分析数据依赖
    cache_root = ROOT / ".cache"
    data_deps = []
    seen_paths = set()

    for ref in all_cache_refs:
        # 取到 source/dataset 级别
        parts = ref.split("/")
        if len(parts) >= 2:
            dep_path = f"{parts[0]}/{parts[1]}"
        else:
            dep_path = parts[0]

        if dep_path in seen_paths:
            continue
        seen_paths.add(dep_path)

        full_path = cache_root / dep_path
        # 跳过不存在或实际在策略 _cache 中的文件
        if not full_path.exists():
            continue
        size = _file_size_mb(full_path)
        data_deps.append({
            "path": f".cache/{dep_path}",
            "size_mb": round(size, 1),
            "required": True,
        })

    # 检查策略预计算缓存
    cache_dir = None
    cache_size = 0.0
    for candidate in [sdir / "exploration" / "_cache", sdir / "_cache"]:
        if candidate.exists():
            cache_dir = str(candidate.relative_to(ROOT))
            cache_size = _dir_size_mb(candidate)
            break

    total_data = sum(d["size_mb"] for d in data_deps)

    deps = StrategyDeps(
        name=name,
        strategy_dir=str(sdir.relative_to(ROOT)),
        entry_script=entry,
        steps=steps,
        code_modules=code_modules,
        data_deps=sorted(data_deps, key=lambda d: -d["size_mb"]),
        cache_dir=cache_dir,
        cache_size_mb=round(cache_size, 1),
        result_patterns=_detect_result_patterns(sdir),
        gpu_packages=_detect_gpu_packages(sdir),
        total_data_mb=round(total_data, 1),
    )
    return deps


# ── 打包 ──────────────────────────────────────────────────────────────

def _collect_code_files(deps: StrategyDeps) -> list[Path]:
    """收集需要打包的代码文件。"""
    files = []
    strategy_dir = ROOT / deps.strategy_dir

    # 1. 策略目录（排除 _cache、大数据目录和产出物）
    EXCLUDE_DIRS = {"_cache", "__pycache__", "data", "output", "checkpoints",
                    "checkpoints_cpu_test", ".ipynb_checkpoints"}
    for f in strategy_dir.rglob("*"):
        if f.is_file() and not (set(f.parts) & EXCLUDE_DIRS):
            files.append(f)

    # 2. 依赖的代码模块（仅 qlib, common 等，不含 research）
    for mod in deps.code_modules:
        mod_dir = ROOT / mod
        if not mod_dir.is_dir():
            continue
        for f in mod_dir.rglob("*.py"):
            if "__pycache__" not in f.parts:
                files.append(f)
        # 也包含非 .py 的关键文件 (如 FORMULAS/, README.md)
        for f in mod_dir.rglob("*"):
            if f.is_file() and f.suffix in (".md", ".yaml", ".json", ".toml") and "__pycache__" not in f.parts:
                files.append(f)

    # 3. 配置文件
    for cfg in [
        ROOT / "config" / "settings.example.yaml",
        ROOT / "pyproject.toml",
    ]:
        if cfg.exists():
            files.append(cfg)

    return sorted(set(files))


def _create_remote_settings(deploy_dir: Path):
    """创建远端用的 settings.yaml。"""
    content = """\
# 云端 settings.yaml — 自动生成，路径适配 Featurize 环境
storage:
  cache_root: "/home/featurize/work/alchemist/.cache"
"""
    (deploy_dir / "code" / "config").mkdir(parents=True, exist_ok=True)
    (deploy_dir / "code" / "config" / "settings.yaml").write_text(content)


def _load_dataset_uuid() -> str:
    """从 config/featurize.yaml 读取当前 dataset_uuid。"""
    cfg_path = ROOT / "config" / "featurize.yaml"
    if not cfg_path.exists():
        return ""
    try:
        import yaml
        with open(cfg_path) as f:
            data = yaml.safe_load(f) or {}
        return data.get("dataset_uuid", "")
    except Exception:
        return ""


def _create_setup_script(deps: StrategyDeps, deploy_dir: Path):
    """生成远端环境初始化脚本。"""
    # 分离 torch (从 CUDA 源安装) 和其他 GPU 包 (从清华镜像安装)
    torch_pkg = ""
    other_gpu_pkgs = []
    for p in deps.gpu_packages:
        if p.startswith("torch>=") or p == "torch":
            torch_pkg = p
        else:
            other_gpu_pkgs.append(f'"{p}"')
    extra_gpu_pkgs = " ".join(other_gpu_pkgs) if other_gpu_pkgs else ""
    base_pkgs = '"pandas>=2.2" "numpy>=2.0" "pyarrow>=17.0" "pyyaml>=6.0" "loguru>=0.7" "matplotlib>=3.9"'
    dataset_uuid = _load_dataset_uuid()

    # 生成依赖验证检查: 取所有 GPU 包的 import 名拼成一行 Python 检查
    gpu_import_checks = []
    for p in deps.gpu_packages:
        # "torch>=2.6" → "torch", "scikit-learn>=1.5" → "sklearn", "torchdiffeq" → "torchdiffeq"
        import_name = p.split(">=")[0].split("==")[0].replace("-", "_")
        if import_name == "scikit_learn":
            import_name = "sklearn"
        gpu_import_checks.append(import_name)
    dep_check_code = "; ".join(f"import {m}" for m in gpu_import_checks) if gpu_import_checks else "import torch"

    script = f"""\
#!/bin/bash
# 远端环境初始化脚本 — 自动生成
# 策略: {deps.name}
set -e

WORK_DIR="/home/featurize/work/alchemist"
CODE_DIR="$WORK_DIR/code"
CACHE_DIR="$WORK_DIR/.cache"
RESULTS_DIR="$WORK_DIR/results"
DATASET_UUID="{dataset_uuid}"

echo "=== [1/6] 创建目录结构 ==="
mkdir -p "$CODE_DIR" "$RESULTS_DIR"

echo "=== [2/6] 恢复数据集快照 ==="
NFS_DIR="/tmp/cache_nfs"

# 幂等: .cache 已指向有效的 NFS 数据则跳过
if [ -L "$CACHE_DIR" ] && [ -d "$CACHE_DIR/gild" ]; then
    echo "  .cache 已就绪 (symlink → $(readlink "$CACHE_DIR")), 跳过"
elif [ -d "$CACHE_DIR" ] && [ -d "$CACHE_DIR/gild" ]; then
    echo "  .cache 已就绪 (目录, $(du -sh "$CACHE_DIR" 2>/dev/null | cut -f1)), 跳过"
elif [ -n "$DATASET_UUID" ] && command -v featurize &> /dev/null; then
    echo "  数据集 UUID: $DATASET_UUID"
    echo "  挂载数据集 (NFS, 零磁盘占用)..."
    mkdir -p "$NFS_DIR"

    # NFS mount (只读, 零磁盘占用, 最快路径)
    if featurize dataset mount "$DATASET_UUID" "$NFS_DIR" 2>&1; then
        echo "  NFS mount 成功: $NFS_DIR"

        # 自动检测根结构:
        #   - CLI 上传目录 (.cache/) → NFS 根下直接有 gild/ ifind/ 等
        #   - tar.gz 打包 (arcname=".cache") → NFS/.cache/gild/ 等
        if [ -d "$NFS_DIR/.cache/gild" ]; then
            NFS_CACHE="$NFS_DIR/.cache"
            echo "  检测到 tar.gz 打包结构: .cache/ 子目录"
        elif [ -d "$NFS_DIR/gild" ]; then
            NFS_CACHE="$NFS_DIR"
            echo "  检测到目录上传结构: 根目录即 .cache 内容"
        else
            # 尝试列出内容辅助诊断
            echo "  [WARN] 无法识别数据集目录结构, 尝试列出内容:"
            ls -la "$NFS_DIR/" 2>/dev/null | head -10
            NFS_CACHE="$NFS_DIR"
        fi

        # 清理旧 .cache (可能是断链 symlink 或空目录)
        rm -rf "$CACHE_DIR" 2>/dev/null || true
        # 直接 symlink 到 NFS mount point (无需 sudo)
        ln -sfn "$NFS_CACHE" "$CACHE_DIR"
        echo "  symlink: .cache -> $NFS_CACHE"

        # 验证
        if [ -d "$CACHE_DIR/gild" ]; then
            echo "  数据集恢复成功 (NFS mount + symlink)"
        else
            echo "  [WARN] .cache 下未找到 gild/ 目录，数据集可能不完整"
            echo "  实际内容: $(ls "$CACHE_DIR/" 2>/dev/null | head -5)"
        fi
    else
        echo "  [WARN] NFS mount 失败!"
        echo "  常见原因: 数据集尚未预解压完成 (mountable_status != 1)"
        echo "  请在本地检查: .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py --check"
        echo ""
        echo "  回退到 extract (需要磁盘空间, 速度较慢)..."
        mkdir -p "$CACHE_DIR"
        featurize dataset extract "$DATASET_UUID" "$CACHE_DIR" 2>&1 || {{
            echo "  extract 也失败, 尝试 download..."
            featurize dataset download "$DATASET_UUID" /tmp/dataset_cache 2>&1 || true
            if ls /tmp/dataset_cache/*.tar.gz 1>/dev/null 2>&1; then
                tar xzf /tmp/dataset_cache/*.tar.gz -C "$CACHE_DIR"
                rm -rf /tmp/dataset_cache
            fi
        }}
        echo "  数据集恢复完成 (extract 路径)"
    fi
else
    echo "  [ERROR] 无法恢复数据集!"
    if [ -z "$DATASET_UUID" ]; then
        echo "  原因: 未配置 DATASET_UUID"
        echo "  修复: 本地运行 .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py"
    elif ! command -v featurize &> /dev/null; then
        echo "  原因: featurize CLI 未安装"
        echo "  修复: pip install featurize && featurize config set token <your_token>"
    fi
    echo "  手动恢复: featurize dataset mount $DATASET_UUID $NFS_DIR"
    echo "            ln -sfn $NFS_DIR/.cache $CACHE_DIR"
fi

# code/.cache -> .cache (策略代码用 _ROOT / ".cache" 定位数据)
ln -sfn "$CACHE_DIR" "$CODE_DIR/.cache"

echo "=== [3/6] 解压代码包 ==="
if [ -f "$WORK_DIR/code.tar.gz" ]; then
    tar xzf "$WORK_DIR/code.tar.gz" -C "$CODE_DIR"
    echo "代码解压完成"
else
    echo "[WARN] code.tar.gz 不存在，跳过解压"
fi

echo "=== [4/6] 安装 uv ==="
if ! command -v uv &> /dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "=== [5/6] 创建 Python 虚拟环境 ==="
cd "$CODE_DIR"
if [ ! -d ".venv" ]; then
    uv venv --python 3.13 .venv 2>/dev/null || uv venv .venv
else
    echo "  .venv 已存在，跳过创建"
fi

echo "=== [6/6] 安装依赖 ==="
MIRROR="--index-url https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"

# 幂等: 检查所有 GPU 依赖是否已安装
if .venv/bin/python -c "{dep_check_code}" 2>/dev/null; then
    echo "  依赖已安装，跳过"
else
    # 基础包
    uv pip install --python .venv/bin/python $MIRROR {base_pkgs}
"""

    # PyTorch 从 CUDA 源安装
    if torch_pkg:
        script += f"""\

    # PyTorch CUDA 版 (从 PyTorch 官方源)
    echo "安装 PyTorch CUDA 版..."
    uv pip install --python .venv/bin/python torch --index-url https://download.pytorch.org/whl/cu124
"""

    # 其他 GPU 包从清华镜像安装
    if extra_gpu_pkgs:
        script += f"""\

    # 其他 GPU/ML 包
    uv pip install --python .venv/bin/python $MIRROR {extra_gpu_pkgs}
"""

    script += f"""\
fi

# 验证
echo ""
echo "=== 环境初始化完成 ==="
echo "Python: $(.venv/bin/python --version)"
.venv/bin/python -c "
import torch
print(f'PyTorch {{torch.__version__}}, CUDA: {{torch.cuda.is_available()}}')
if torch.cuda.is_available():
    print(f'GPU: {{torch.cuda.get_device_name(0)}}')
" 2>/dev/null || echo "PyTorch: 未安装"
echo ""
echo "运行策略: cd $CODE_DIR && bash run.sh"
"""
    (deploy_dir / "setup.sh").write_text(script)
    os.chmod(deploy_dir / "setup.sh", 0o755)


def _create_run_script(deps: StrategyDeps, deploy_dir: Path):
    """生成远端执行脚本。"""
    # 结果收集: output/ + checkpoints/ + _cache/ 下的产出物
    result_dirs = []
    if deps.strategy_dir:
        result_dirs.append(f"{deps.strategy_dir}/output")
        result_dirs.append(f"{deps.strategy_dir}/checkpoints")
    if deps.cache_dir:
        result_dirs.append(deps.cache_dir)

    script = f"""\
#!/bin/bash
# 远端执行脚本 — 自动生成
# 策略: {deps.name}
set -e

WORK_DIR="/home/featurize/work/alchemist"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/{deps.name}"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"

mkdir -p "$RESULTS_DIR"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1
export ALCH_MAX_WORKERS=4
export MYMCP__STORAGE__CACHE_ROOT="$WORK_DIR/.cache"

STEP="${{1:-all}}"
echo "=== 开始执行: {deps.name} (step=$STEP) ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

"""
    if deps.steps:
        script += f"""\
if [ "$STEP" = "all" ]; then
    .venv/bin/python {deps.entry_script} 2>&1 | tee -a "$LOG_FILE"
else
    .venv/bin/python {deps.entry_script} --step "$STEP" 2>&1 | tee -a "$LOG_FILE"
fi
"""
    else:
        script += f"""\
.venv/bin/python {deps.entry_script} 2>&1 | tee -a "$LOG_FILE"
"""

    script += f"""
echo "" | tee -a "$LOG_FILE"
echo "=== 执行完成: $(date) ===" | tee -a "$LOG_FILE"

# 复制结果到统一目录
"""
    for rd in result_dirs:
        script += f"""\
if [ -d "$CODE_DIR/{rd}" ]; then
    echo "收集: {rd} ..."
    cp -v "$CODE_DIR/{rd}"/*.parquet "$RESULTS_DIR/" 2>/dev/null || true
    cp -v "$CODE_DIR/{rd}"/*.csv "$RESULTS_DIR/" 2>/dev/null || true
    cp -v "$CODE_DIR/{rd}"/*.json "$RESULTS_DIR/" 2>/dev/null || true
    cp -v "$CODE_DIR/{rd}"/*.pt "$RESULTS_DIR/" 2>/dev/null || true
    cp -v "$CODE_DIR/{rd}"/*.png "$RESULTS_DIR/" 2>/dev/null || true
fi
"""

    script += f"""
echo ""
echo "结果已保存到: $RESULTS_DIR"
ls -lh "$RESULTS_DIR/"
"""
    (deploy_dir / "run.sh").write_text(script)
    os.chmod(deploy_dir / "run.sh", 0o755)


def _create_readme(deps: StrategyDeps, deploy_dir: Path):
    """生成上传指引 README。"""
    readme = f"""\
# 云GPU部署包 — {deps.name}

打包时间: {datetime.now().strftime("%Y-%m-%d %H:%M")}

## 文件说明

| 文件 | 大小 | 说明 |
|------|------|------|
| code.tar.gz | <10MB | 代码包（策略+qlib+common） |
| setup.sh | - | 远端环境初始化 |
| run.sh | - | 远端执行入口 |
| data/ | {deps.total_data_mb:.0f}MB | 策略所需数据 |
| manifest.json | - | 打包清单 |

## 上传步骤

### 方式一：Featurize 数据集（推荐，大数据）

1. 在 Featurize 网页创建数据集: https://featurize.cn/dataset/list
2. 将 `data/` 目录内容上传为数据集
3. 租用实例时挂载此数据集
4. 实例中执行:
   ```bash
   # 复制数据到工作目录
   cp -r /数据集挂载路径/* /home/featurize/work/alchemist/.cache/
   ```

### 方式二：scp 直传（小数据 <5GB）

```bash
# 上传代码包
scp -P {{PORT}} code.tar.gz setup.sh run.sh root@{{HOST}}:/home/featurize/work/alchemist/

# 上传数据
scp -r -P {{PORT}} data/cache/* root@{{HOST}}:/home/featurize/work/alchemist/.cache/
```

### 方式三：rsync（增量同步，推荐大文件）

```bash
# 增量同步数据
rsync -avz --progress -e "ssh -p {{PORT}}" data/cache/ root@{{HOST}}:/home/featurize/work/alchemist/.cache/
```

## 远端执行

```bash
ssh -p {{PORT}} root@{{HOST}}

# 首次：初始化环境
cd /home/featurize/work/alchemist && bash setup.sh

# 执行策略
bash run.sh            # 全流程
bash run.sh factors    # 仅计算因子
bash run.sh model      # 仅训练模型
bash run.sh backtest   # 仅回测
```

## 数据依赖清单

"""
    for dep in deps.data_deps:
        readme += f"- `{dep['path']}` — {dep['size_mb']:.0f} MB\n"

    if deps.cache_dir:
        readme += f"\n## 预计算缓存（可选）\n\n"
        readme += f"- `{deps.cache_dir}` — {deps.cache_size_mb:.0f} MB\n"
        readme += f"- 携带此缓存可跳过因子计算步骤，直接从 model 步骤开始\n"

    (deploy_dir / "README.md").write_text(readme)


def pack(name: str, step: str | None = None, include_cache: bool = False):
    """打包策略代码和数据。"""
    deps = analyze(name)

    # 部署包位置：策略目录下的 cloud_deploy/ 子目录（不再用 .source/）
    # 理由: 策略研究产物应内聚到 research/ 本地，避免散落到 .source/
    strategy_dir = find_strategy_dir(name)
    if strategy_dir is None:
        raise FileNotFoundError(f"策略目录未找到: {name}")
    deploy_dir = strategy_dir / "cloud_deploy"
    if deploy_dir.exists():
        shutil.rmtree(deploy_dir)
    deploy_dir.mkdir(parents=True)

    print(f"\n=== 打包策略: {name} ===\n")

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

    # 2. 组织数据（创建目录结构，数据用符号链接）
    print("[2/5] 组织数据目录...")
    data_dir = deploy_dir / "data" / "cache"
    data_dir.mkdir(parents=True)

    def _is_covered_by_parent_symlink(path: Path) -> bool:
        """检查 path 的某个祖先是否已经是 symlink"""
        for parent in path.parents:
            if parent.is_symlink():
                return True
        return False

    linked_data = []
    for dep in deps.data_deps:
        src = ROOT / dep["path"]
        if not src.exists():
            print(f"  [WARN] 数据不存在: {dep['path']}")
            continue
        # 保持原始目录结构
        rel = dep["path"].replace(".cache/", "")
        dst = data_dir / rel
        # 如果 dst 已被某个父级 symlink 覆盖，则跳过（父目录链接后子目录自动可达）
        if _is_covered_by_parent_symlink(dst):
            print(f"  跳过 (已被父级链接覆盖): {dep['path']}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        # 使用符号链接避免复制大文件
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        dst.symlink_to(src)
        linked_data.append(dep)
        print(f"  链接: {dep['path']} ({dep['size_mb']:.0f} MB)")

    # 3. 可选：包含预计算缓存
    if include_cache and deps.cache_dir:
        print(f"[2.5/5] 链接预计算缓存...")
        cache_src = ROOT / deps.cache_dir
        cache_dst = deploy_dir / "data" / "strategy_cache"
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

    # 5. 生成元数据和文档
    print("[4/5] 生成清单和文档...")
    manifest = {
        "strategy": name,
        "packed_at": datetime.now().isoformat(),
        "deps": asdict(deps),
        "code_files": len(code_files),
        "code_size_mb": round(code_size, 1),
        "data_linked": [d["path"] for d in linked_data],
        "include_cache": include_cache,
        "step_filter": step,
    }
    (deploy_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False)
    )
    _create_readme(deps, deploy_dir)

    # 输出摘要
    print(f"[5/5] 打包完成!\n")
    print(f"  部署包位置: {deploy_dir.relative_to(ROOT)}")
    print(f"  代码包: code.tar.gz ({code_size:.1f} MB)")
    print(f"  数据依赖: {len(linked_data)} 个目录, 总计 {deps.total_data_mb:.0f} MB")
    if include_cache:
        print(f"  预计算缓存: {deps.cache_size_mb:.0f} MB")
    print(f"\n  详细上传步骤见: {deploy_dir / 'README.md'}")

    return deploy_dir


# ── 分析报告输出 ──────────────────────────────────────────────────────

def print_analysis(deps: StrategyDeps):
    """打印分析报告。"""
    print(f"\n{'='*60}")
    print(f"策略依赖分析: {deps.name}")
    print(f"{'='*60}\n")

    print(f"策略目录: {deps.strategy_dir}")
    print(f"入口脚本: {deps.entry_script or '未检测到'}")
    print(f"执行步骤: {', '.join(deps.steps) if deps.steps else '无分步执行'}")

    print(f"\n--- 代码依赖 ---")
    for mod in deps.code_modules:
        mod_dir = ROOT / mod
        size = _dir_size_mb(mod_dir) if mod_dir.exists() else 0
        print(f"  {mod}/ ({size:.1f} MB)")

    print(f"\n--- GPU 包 ---")
    for pkg in deps.gpu_packages:
        print(f"  {pkg}")

    print(f"\n--- 数据依赖 ---")
    for dep in deps.data_deps:
        marker = "✓" if (ROOT / dep["path"]).exists() else "✗"
        print(f"  {marker} {dep['path']} ({dep['size_mb']:.0f} MB)")
    print(f"  总计: {deps.total_data_mb:.0f} MB")

    if deps.cache_dir:
        print(f"\n--- 预计算缓存 ---")
        print(f"  {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")
        print(f"  携带缓存可跳过因子计算，直接从 model 步骤开始")

    print(f"\n--- 结果文件模式 ---")
    for p in deps.result_patterns:
        print(f"  {p}")

    print()


# ── CLI ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="云GPU部署打包工具")
    sub = parser.add_subparsers(dest="command", required=True)

    # analyze
    p_analyze = sub.add_parser("analyze", help="分析策略依赖")
    p_analyze.add_argument("strategy", help="策略名称")

    # pack
    p_pack = sub.add_parser("pack", help="打包策略")
    p_pack.add_argument("strategy", help="策略名称")
    p_pack.add_argument("--step", choices=["factors", "model", "backtest", "train", "predict"],
                        help="仅打包指定步骤所需数据")
    p_pack.add_argument("--include-cache", action="store_true",
                        help="包含预计算缓存（跳过因子计算）")

    args = parser.parse_args()

    if args.command == "analyze":
        deps = analyze(args.strategy)
        print_analysis(deps)
    elif args.command == "pack":
        pack(args.strategy, step=args.step, include_cache=args.include_cache)


if __name__ == "__main__":
    main()