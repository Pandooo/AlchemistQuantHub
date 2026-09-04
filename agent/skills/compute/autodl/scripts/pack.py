"""
AutoDL 云GPU部署打包工具 — 分析因子/策略依赖并创建部署包。

支持 factor/ 和 strategy/ 两种研究目录结构。
自动检测目标类型、扫描 matrix 数据依赖、生成远端执行脚本。

用法:
    # 分析依赖
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py analyze abcm_alpha_beta_comining

    # 打包
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack abcm_alpha_beta_comining

    # 含预计算缓存
    .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack abcm_alpha_beta_comining --include-cache
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import sys
import tarfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
MATRIX_DIR = ROOT / ".data" / "matrix"
RAW_DIR = ROOT / ".data" / "raw"
DATA_LAYER_DIRS = {
    "matrix": MATRIX_DIR,
}
RAW_DATA_LAYER = "raw"

# pack 自己生成的产物 —— 重新打包时清空重建的**唯一白名单**。
# cloud_deploy/ 是共享目录: 除本清单外还承载研究员手写、已入 git 的部署资产
# (us_execution.py / validate_*.py / run_*.sh / sitecustomize.py / *.md 等),
# 那些文件由研究员拥有, pack 只读不写。历史上此处 rmtree 整个 cloud_deploy/,
# 会连带删除全部手写资产 (2026-09-03 us_abcm_research 实际触发, 靠 git 恢复)。
GENERATED_ENTRIES = (
    "code",           # _create_remote_settings 写的远端 config/settings.yaml
    "code.tar.gz",    # 代码包
    "data",           # matrix / cache 符号链接目录
    "manifest.json",  # 打包清单
    "run.sh",         # 远端执行入口
    "setup.sh",       # 远端环境初始化
)

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.factor import dep_scan  # noqa: E402  (依赖发现已下沉, 见 quant_core/factor/dep_scan.py)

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
        for p in (ROOT / prefix).glob(f"*/{name}"):
            if p.is_dir():
                return TargetInfo(name=name, target_type=prefix,
                                 target_dir=p, user=p.parent.name)
        # {prefix}/research/{user}/{style}/{name}
        for p in (ROOT / prefix).glob(f"*/*/{name}"):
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
    run_overrides: dict = field(default_factory=dict)
    data_warnings: list[str] = field(default_factory=list)
    matrix_deps: list[dict] = field(default_factory=list)
    gpu_packages: list[str] = field(default_factory=list)
    total_data_mb: float = 0
    cache_dir: str | None = None
    cache_size_mb: float = 0
    round_dir: str | None = None
    spec_path: str | None = None
    # ── SPEC 咨询集 (不打包; SPEC §5 是跨历史文档, 含退役与"不直接消费"的中间层) ──
    spec_advisory_deps: list[dict] = field(default_factory=list)
    spec_advisory_mb: float = 0
    spec_only_names: list[str] = field(default_factory=list)
    spec_unresolved_names: list[str] = field(default_factory=list)
    code_only_names: list[str] = field(default_factory=list)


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


def _target_factor_py(info: TargetInfo) -> Path | None:
    if info.target_type != "factor":
        return None
    for candidate in (
        info.target_dir / "exploration" / "factor.py",
        info.target_dir / "factor.py",
    ):
        if candidate.exists():
            return candidate
    return None


def _detect_post_step_names(info: TargetInfo) -> list[str]:
    factor_py = _target_factor_py(info)
    if not factor_py:
        return []
    try:
        from quant_core.factor.factor_class_registry import load_factor_classes
        classes = load_factor_classes(factor_py)
    except Exception:
        return []
    names: set[str] = set()
    for cls in classes:
        for step in getattr(cls, "post_processing", ()) or ():
            name = getattr(step, "name", "")
            if name:
                names.add(str(name))
    return sorted(names)


def _detect_gpu_packages(target_dir: Path) -> list[str]:
    """检测目标使用的 GPU 相关包。"""
    GPU_PKG_MAP = {  # noqa: N806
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


def _detect_entry(
    info: TargetInfo,
    *,
    score_skip_post: list[str] | None = None,
    backtest_universe: str | None = None,
    skip_existing_scores: bool = False,
    factor_filter_codes: list[str] | None = None,
) -> tuple[str | None, str | None]:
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
                "--round-dir {ROUND_DIR}",
                "--workers ${AQH_MAX_PARALLEL:-1}",
            ]
            if spec_md.exists():
                cmd_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            if factor_filter_codes:
                cmd_parts.append(f"--filter-list {','.join(factor_filter_codes)}")
            if score_skip_post:
                cmd_parts.append(f"--skip-post {','.join(score_skip_post)}")
            if skip_existing_scores:
                cmd_parts.append("--skip-existing")
            backtest_parts = [
                "&&",
                "run_python",
                backtest_runner,
                "--round-dir {ROUND_DIR}",
                f"--factor-py {factor_py.relative_to(ROOT)}",
            ]
            if spec_md.exists():
                backtest_parts.append(f"--spec-md {spec_md.relative_to(ROOT)}")
            if backtest_universe:
                backtest_parts.append(f"--backtest-universe {backtest_universe}")
            return " ".join(cmd_parts + backtest_parts), runner

    elif info.target_type == "strategy":
        runner = "agent/skills/strategy/backtest/scripts/run_backtest.py"
        cmd = f"{runner} {target_rel}"
        return cmd, runner

    return None, None


def _resolve_factor_filter_codes(
    factor_list: str | None = None,
    factor_list_file: str | None = None,
) -> list[str]:
    codes: list[str] = []
    for raw in (factor_list or "").split(","):
        item = raw.strip()
        if item:
            codes.append(item)
    if factor_list_file:
        path = Path(factor_list_file)
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise FileNotFoundError(f"factor list file 不存在: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            item = line.strip()
            if item and not item.startswith("#"):
                codes.append(item)
    seen: set[str] = set()
    deduped: list[str] = []
    for code in codes:
        key = code.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(code)
    return deduped


def analyze(
    name: str,
    *,
    score_raw_only: bool = False,
    backtest_universe: str | None = None,
    extra_data_paths: list[str] | None = None,
    skip_existing_scores: bool = False,
    factor_list: str | None = None,
    factor_list_file: str | None = None,
) -> TargetDeps:
    """分析因子/策略的代码和数据依赖。"""
    info = find_target_dir(name)
    if not info:
        print(f"[ERROR] 找不到目标: {name}")
        print("  搜索路径: factor/*/{name}, strategy/*/{name}")
        sys.exit(1)

    score_skip_post = _detect_post_step_names(info) if score_raw_only else []
    factor_filter_codes = _resolve_factor_filter_codes(factor_list, factor_list_file)
    entry_cmd, runner_script = _detect_entry(
        info,
        score_skip_post=score_skip_post,
        backtest_universe=backtest_universe,
        skip_existing_scores=skip_existing_scores,
        factor_filter_codes=factor_filter_codes,
    )
    # 依赖发现: 载荷由 factor_class.dependencies + AST 实际读取驱动;
    # SPEC 只作咨询 (跨历史文档, 含退役与"不直接消费"的中间层, 见 dep_scan docstring)。
    spec_path = info.target_dir / "SPEC.md"
    spec_rel = str(spec_path.relative_to(ROOT)) if spec_path.exists() else None
    scan = dep_scan.scan_research_deps_detailed(
        info.target_dir,
        extra_paths=extra_data_paths or (),
        root=ROOT,
    )
    matrix_deps = scan.payload
    total_mb = scan.payload_mb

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
        run_overrides={
            "score_raw_only": bool(score_raw_only),
            "score_skip_post": score_skip_post,
            "backtest_universe": backtest_universe,
            "skip_existing_scores": bool(skip_existing_scores),
            "factor_filter_count": len(factor_filter_codes),
            "factor_filter_codes": factor_filter_codes,
        },
        data_warnings=scan.warnings,
        matrix_deps=sorted(matrix_deps, key=lambda d: -d["size_mb"]),
        gpu_packages=_detect_gpu_packages(info.target_dir),
        total_data_mb=round(total_mb, 1),
        cache_dir=cache_dir,
        cache_size_mb=round(cache_size, 1),
        round_dir=round_dir,
        spec_path=spec_rel,
        spec_advisory_deps=scan.advisory,
        spec_advisory_mb=scan.advisory_mb,
        spec_only_names=scan.spec_only,
        spec_unresolved_names=scan.spec_unresolved,
        code_only_names=scan.code_only,
    )


# ── 打包 ──────────────────────────────────────────────────────────────


def _collect_code_files(deps: TargetDeps) -> list[Path]:
    """收集需要打包的代码文件。"""
    files = []
    target_dir = ROOT / deps.target_dir
    EXCLUDE_DIRS = {"_cache", "__pycache__", "output", "checkpoints",  # noqa: N806
                    "cloud_deploy", ".ipynb_checkpoints", "rounds"}
    EXCLUDE_SUFFIXES = {".parquet", ".pkl", ".pt", ".pth"}  # noqa: N806
    CODE_SUFFIXES = (".py", ".md", ".yaml", ".yml", ".json", ".toml")  # noqa: N806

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
                if f.suffix in CODE_SUFFIXES:
                    files.append(f)

    # 3. data pipeline 源码
    #
    # data.pipeline 下的 builder 可能被因子加载流程导入。
    # 云端代码包需要携带这些源码；实际数据仍然只通过 matrix_deps 同步 .data/*。
    data_dir = ROOT / "data"
    if data_dir.is_dir():
        for f in data_dir.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                if f.suffix in CODE_SUFFIXES:
                    files.append(f)

    # 4. runner 脚本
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

    # 5. 配置文件
    for cfg in [
        ROOT / "config" / "settings.example.yaml",
        ROOT / "pyproject.toml",
    ]:
        if cfg.exists():
            files.append(cfg)

    return sorted(set(files))


def _create_remote_settings(deploy_dir: Path):
    """创建远端用的 settings.yaml (路径适配 AutoDL 环境)。"""
    content = """\
# 云端 settings.yaml — 自动生成
paths:
  data_root: "/root/autodl-tmp/aqh/.data"
  platform_root: "/root/autodl-tmp/aqh/.platform"
  factor:
    code: "/root/autodl-tmp/aqh/.data/factor/code"
    result: "/root/autodl-tmp/aqh/.data/factor/result"
  strategy:
    code: "/root/autodl-tmp/aqh/.data/strategy/code"
    result: "/root/autodl-tmp/aqh/.data/strategy/result"
  cache: "/root/autodl-tmp/aqh/.data/cache"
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
    base_pkgs = '"pandas>=2.2" "numpy>=2.0" "pyarrow>=17.0" "scipy>=1.14" "pyyaml>=6.0" "loguru>=0.7" "matplotlib>=3.9"'

    gpu_import_checks = []
    for p in deps.gpu_packages:
        import_name = p.split(">=")[0].split("==")[0].replace("-", "_")
        if import_name == "scikit_learn":
            import_name = "sklearn"
        gpu_import_checks.append(import_name)
    import_checks = ["pandas", "numpy", "pyarrow", "scipy", "yaml", "loguru", "matplotlib"]
    for import_name in gpu_import_checks:
        if import_name not in import_checks:
            import_checks.append(import_name)
    dep_check_code = "; ".join(f"import {m}" for m in import_checks)

    script = f"""\
#!/bin/bash
# 远端环境初始化脚本 — 自动生成
# 目标: {deps.name} ({deps.target_type})
set -e

WORK_DIR="/root/autodl-tmp/aqh"
CODE_DIR="$WORK_DIR/code"
DATA_DIR="$WORK_DIR/.data"
RESULTS_DIR="$WORK_DIR/results"
ENV_DIR="$WORK_DIR/envs"
PERSISTENT_ENV="$ENV_DIR/aqh-system-site"
PERSISTENT_PY="$PERSISTENT_ENV/bin/python"
SYSTEM_PY=""
FS_BACKUP="/root/autodl-fs/aqh"
NAS_DIR="/root/autodl-nas"

echo "=== [1/6] 创建目录结构 ==="
mkdir -p "$CODE_DIR" "$RESULTS_DIR" "$DATA_DIR/matrix" "$ENV_DIR" "$WORK_DIR/archive" "$WORK_DIR/run_state"

echo "=== [2/6] 检查 AutoDL 存储目录 ==="
echo "  工作目录: $WORK_DIR"
df -h /root/autodl-tmp 2>/dev/null || df -h /
if [ -d "/root/autodl-fs" ]; then
    mkdir -p "$FS_BACKUP/results" "$FS_BACKUP/archive"
    echo "  文件存储已挂载: /root/autodl-fs (重要结果会备份到 $FS_BACKUP)"
else
    echo "  [WARN] 未检测到 /root/autodl-fs; 结果只在本地数据盘和本地 collect 中保留"
fi
if [ -d "$NAS_DIR" ]; then
    echo "  网盘目录可见: $NAS_DIR"
else
    echo "  [INFO] 未检测到 /root/autodl-nas; 如需公网网盘，请先在控制台初始化/挂载"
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

for candidate in /root/miniconda3/bin/python /root/miniconda3/envs/*/bin/python /usr/bin/python3 /usr/local/bin/python3; do
    if [ -x "$candidate" ]; then
        SYSTEM_PY="$candidate"
        break
    fi
done

if [ -x "$SYSTEM_PY" ] && "$SYSTEM_PY" -c "{dep_check_code}" 2>/dev/null; then
    RUN_PY="$SYSTEM_PY"
    echo "  系统 Python 依赖已就绪: $RUN_PY"
else
    echo "  系统 Python 缺少部分依赖，使用持久 venv: $PERSISTENT_ENV"
fi

echo "=== [5/6] 准备持久 Python 环境 ==="
if ! command -v tmux >/dev/null 2>&1 && ! command -v screen >/dev/null 2>&1; then
    echo "  安装 tmux/screen (用于守护进程)..."
    apt-get update && apt-get install -y tmux screen || echo "  [WARN] tmux/screen 安装失败，将退化为 nohup"
fi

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

WORK_DIR="/root/autodl-tmp/aqh"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/{deps.name}"
FS_BACKUP="/root/autodl-fs/aqh/results/{deps.name}"
RUN_STATE="$WORK_DIR/run_state/{deps.name}"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"

mkdir -p "$RESULTS_DIR" "$RUN_STATE"
echo "$(date -Is)" > "$RUN_STATE/started_at"
echo "$LOG_FILE" > "$RUN_STATE/latest_log"
rm -f "$RUN_STATE/done" "$RUN_STATE/exit_code" "$RUN_STATE/finished_at"

finish() {{
    rc=$?
    echo "$rc" > "$RUN_STATE/exit_code"
    echo "$(date -Is)" > "$RUN_STATE/finished_at"
    touch "$RUN_STATE/done"
    if [ -d "/root/autodl-fs" ]; then
        mkdir -p "$FS_BACKUP"
        cp -a "$RESULTS_DIR/." "$FS_BACKUP/" 2>/dev/null || true
    fi
    exit "$rc"
}}
trap finish EXIT

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1
export AQH_REMOTE_PLATFORM="autodl"
export AQH_REMOTE_WORK_DIR="$WORK_DIR"
export OMP_NUM_THREADS="${{OMP_NUM_THREADS:-1}}"
export MKL_NUM_THREADS="${{MKL_NUM_THREADS:-1}}"

if [ -z "${{PY_BIN:-}}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then
    PY_BIN="$(cat "$WORK_DIR/PY_BIN")"
fi
if [ -z "${{PY_BIN:-}}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "$CODE_DIR/.venv/bin/python3" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python3"
    elif [ -x "$CODE_DIR/.venv/bin/python" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python"
    else
        for candidate in /root/miniconda3/bin/python /root/miniconda3/envs/*/bin/python /usr/bin/python3 /usr/local/bin/python3; do
            if [ -x "$candidate" ]; then
                PY_BIN="$candidate"
                break
            fi
        done
        if [ -z "${{PY_BIN:-}}" ]; then
            PY_BIN="python3"
        fi
    fi
fi

echo "=== 开始执行: {deps.name} ({deps.target_type}) ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "Python: $PY_BIN" | tee -a "$LOG_FILE"
echo "AQH_MAX_PARALLEL: ${{AQH_MAX_PARALLEL:-auto}}" | tee -a "$LOG_FILE"
echo "AQH_DYNAMIC_WORKERS: ${{AQH_DYNAMIC_WORKERS:-0}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_TOTAL_GB: ${{AQH_MEMORY_TOTAL_GB:-auto}}" | tee -a "$LOG_FILE"
echo "AQH_FACTOR_MEMORY_GB: ${{AQH_FACTOR_MEMORY_GB:-5}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_RESERVE_GB: ${{AQH_MEMORY_RESERVE_GB:-2}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_SAFETY: ${{AQH_MEMORY_SAFETY:-1}}" | tee -a "$LOG_FILE"
echo "AQH_MEMORY_RESERVE_STEP_GB: ${{AQH_MEMORY_RESERVE_STEP_GB:-1}}" | tee -a "$LOG_FILE"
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
    script += """
echo ""
echo "结果已保存到: $RESULTS_DIR"
if [ -d "/root/autodl-fs" ]; then
    echo "文件存储备份: $FS_BACKUP"
fi
ls -lh "$RESULTS_DIR/"
"""
    (deploy_dir / "run.sh").write_text(script)
    os.chmod(deploy_dir / "run.sh", 0o755)


def reset_generated(deploy_dir: Path) -> list[str]:
    """只清除 GENERATED_ENTRIES 内的 pack 产物, 保留同目录的手写部署资产。

    对生成物仍是"干净重建"语义 (整条目递归删除, 不做增量合并);
    对清单之外的一切文件零触碰。返回保留下来的条目名 (排序), 供调用方提示。
    """
    for entry in GENERATED_ENTRIES:
        path = deploy_dir / entry
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    return sorted(p.name for p in deploy_dir.iterdir())


def pack(
    name: str,
    include_cache: bool = False,
    *,
    score_raw_only: bool = False,
    backtest_universe: str | None = None,
    extra_data_paths: list[str] | None = None,
    skip_existing_scores: bool = False,
    factor_list: str | None = None,
    factor_list_file: str | None = None,
):
    """打包因子/策略代码和数据。"""
    deps = analyze(
        name,
        score_raw_only=score_raw_only,
        backtest_universe=backtest_universe,
        extra_data_paths=extra_data_paths,
        skip_existing_scores=skip_existing_scores,
        factor_list=factor_list,
        factor_list_file=factor_list_file,
    )

    info = find_target_dir(name)
    if info is None:
        raise FileNotFoundError(f"目标目录未找到: {name}")
    deploy_dir = info.target_dir / "cloud_deploy"
    deploy_dir.mkdir(parents=True, exist_ok=True)
    preserved = reset_generated(deploy_dir)

    print(f"\n=== 打包 {deps.target_type}: {name} ===\n")
    if preserved:
        print(f"[0/5] 保留手写部署资产 {len(preserved)} 项 (pack 不改动): "
              f"{', '.join(preserved[:5])}{' ...' if len(preserved) > 5 else ''}")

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

    # 2. 组织数据 (matrix/raw 文件符号链接)
    print("[2/5] 组织数据目录...")
    data_root = deploy_dir / "data"
    for layer in sorted({dep.get("layer", "matrix") for dep in deps.matrix_deps} | set(DATA_LAYER_DIRS)):
        (data_root / layer).mkdir(parents=True, exist_ok=True)

    linked_data = []
    for dep in deps.matrix_deps:
        if not dep["exists"]:
            print(f"  [WARN] 数据依赖不存在: {dep['name']}")
            continue
        layer = dep.get("layer", "matrix")
        data_dir = data_root / layer
        src = ROOT / dep["path"]
        if layer == RAW_DATA_LAYER:
            dst = data_dir / (dep.get("relative_path") or dep["name"])
        else:
            dst = data_dir / f"{dep['name']}.parquet"
        dst.parent.mkdir(parents=True, exist_ok=True)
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

    print("[5/5] 打包完成!\n")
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
    if deps.run_overrides:
        active_overrides = {k: v for k, v in deps.run_overrides.items() if v}
        if active_overrides:
            print(f"运行覆盖: {active_overrides}")

    print("\n--- GPU 包 ---")
    if deps.gpu_packages:
        for pkg in deps.gpu_packages:
            print(f"  {pkg}")
    else:
        print("  无 (⚠️ Phase 0 检查: 可能不需要 GPU)")

    print("\n--- 载荷集 (会打包上传; factor_class.dependencies + AST 实际读取) ---")
    for dep in deps.matrix_deps:
        marker = "✓" if dep["exists"] else "✗"
        layer = dep.get("layer", "matrix")
        sources = ",".join(dep.get("sources", []))
        meta = "" if dep.get("metadata_exists", False) else " [WARN: 缺 .md]"
        print(f"  {marker} {layer}/{dep['name']} ({dep['size_mb']:.0f} MB, window={dep.get('window', 1)}, {sources}){meta}")
    print(f"  总计: {len(deps.matrix_deps)} 个 / {deps.total_data_mb:.0f} MB")

    print("\n--- SPEC 咨询集 (不打包) ---")
    if deps.spec_advisory_deps:
        print(f"  声明且存在: {len(deps.spec_advisory_deps)} 个 / {deps.spec_advisory_mb:.0f} MB")
        print(f"  其中代码未读取 (spec_only): {len(deps.spec_only_names)} 个")
        for nm in deps.spec_only_names:
            print(f"      · {nm}")
    else:
        print("  无")
    if deps.spec_unresolved_names:
        print(f"  声明但本地无文件 (多为已退役): {len(deps.spec_unresolved_names)} 个")

    print("\n--- 合约漂移 (代码读取但 SPEC 未声明 — 该拦的一向) ---")
    if deps.code_only_names:
        for nm in deps.code_only_names:
            print(f"  ⚠️ {nm}")
    else:
        print("  无")

    if deps.data_warnings:
        print("\n--- 数据依赖警告 ---")
        for warning in deps.data_warnings[:80]:
            print(f"  [WARN] {warning}")
        if len(deps.data_warnings) > 80:
            print(f"  ... 还有 {len(deps.data_warnings) - 80} 条")

    if deps.cache_dir:
        print("\n--- 预计算缓存 ---")
        print(f"  {deps.cache_dir} ({deps.cache_size_mb:.0f} MB)")

    if deps.spec_path:
        print("\n--- SPEC ---")
        print(f"  {deps.spec_path}")

    print()


# ── CLI ───────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="云GPU部署打包工具 (因子/策略通用)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="分析目标依赖")
    p_analyze.add_argument("target", help="因子/策略名称 (目录名)")
    p_analyze.add_argument("--score-raw-only", action="store_true",
                           help="factor score 只保留原始 calc 输出，跳过全部 post_processing")
    p_analyze.add_argument("--backtest-universe",
                           help="临时覆盖 run_backtest.py --backtest-universe")
    p_analyze.add_argument(
        "--extra-data-path",
        action="append",
        default=[],
        help="额外同步的数据文件路径，可指向 .data/raw、.data/matrix 下文件；可重复",
    )
    p_analyze.add_argument(
        "--skip-existing-scores",
        action="store_true",
        help="远端 run_factor.py 跳过已存在 score.parquet 的因子，用于云端中断后续跑",
    )
    p_analyze.add_argument(
        "--factor-list",
        help="逗号分隔的 factor_code 精确名单；仅打包/运行该分组",
    )
    p_analyze.add_argument(
        "--factor-list-file",
        help="factor_code 文本名单文件，每行一个；仅打包/运行该分组",
    )

    p_pack = sub.add_parser("pack", help="打包目标")
    p_pack.add_argument("target", help="因子/策略名称 (目录名)")
    p_pack.add_argument("--include-cache", action="store_true",
                        help="包含预计算缓存")
    p_pack.add_argument("--score-raw-only", action="store_true",
                        help="factor score 只保留原始 calc 输出，跳过全部 post_processing")
    p_pack.add_argument("--backtest-universe",
                        help="临时覆盖 run_backtest.py --backtest-universe")
    p_pack.add_argument(
        "--extra-data-path",
        action="append",
        default=[],
        help="额外同步的数据文件路径，可指向 .data/raw、.data/matrix 下文件；可重复",
    )
    p_pack.add_argument(
        "--skip-existing-scores",
        action="store_true",
        help="远端 run_factor.py 跳过已存在 score.parquet 的因子，用于云端中断后续跑",
    )
    p_pack.add_argument(
        "--factor-list",
        help="逗号分隔的 factor_code 精确名单；仅打包/运行该分组",
    )
    p_pack.add_argument(
        "--factor-list-file",
        help="factor_code 文本名单文件，每行一个；仅打包/运行该分组",
    )

    args = parser.parse_args()

    if args.command == "analyze":
        deps = analyze(
            args.target,
            score_raw_only=args.score_raw_only,
            backtest_universe=args.backtest_universe,
            extra_data_paths=args.extra_data_path,
            skip_existing_scores=args.skip_existing_scores,
            factor_list=args.factor_list,
            factor_list_file=args.factor_list_file,
        )
        print_analysis(deps)
    elif args.command == "pack":
        pack(
            args.target,
            include_cache=args.include_cache,
            score_raw_only=args.score_raw_only,
            backtest_universe=args.backtest_universe,
            extra_data_paths=args.extra_data_path,
            skip_existing_scores=args.skip_existing_scores,
            factor_list=args.factor_list,
            factor_list_file=args.factor_list_file,
        )


if __name__ == "__main__":
    main()
