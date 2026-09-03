#!/bin/bash
# 远端环境初始化脚本 — 自动生成
# 目标: mamba_factorvae (factor)
set -e

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
DATA_DIR="$WORK_DIR/.data"
RESULTS_DIR="$WORK_DIR/results"
ENV_DIR="$WORK_DIR/envs"
PERSISTENT_ENV="$ENV_DIR/aqh-system-site"
PERSISTENT_PY="$PERSISTENT_ENV/bin/python"
SYSTEM_PY="/environment/miniconda3/bin/python"
DATASET_UUID=""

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
        featurize dataset extract "$DATASET_UUID" "$DATA_DIR" 2>&1 || {
            echo "  extract 也失败, 尝试 download..."
            featurize dataset download "$DATASET_UUID" /tmp/dataset_data 2>&1 || true
            if ls /tmp/dataset_data/*.tar.gz 1>/dev/null 2>&1; then
                tar xzf /tmp/dataset_data/*.tar.gz -C "$DATA_DIR"
                rm -rf /tmp/dataset_data
            fi
        }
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

if [ -x "$SYSTEM_PY" ] && "$SYSTEM_PY" -c "import pandas; import numpy; import pyarrow; import yaml; import loguru; import matplotlib; import torch" 2>/dev/null; then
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

    "$PERSISTENT_PY" -m pip install $MIRROR "pandas>=2.2" "numpy>=1.26,<2.0" "pyarrow>=17.0" "pyyaml>=6.0" "loguru>=0.7" "matplotlib>=3.9"

    if ! "$PERSISTENT_PY" -c "import torch; raise SystemExit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
        echo "  [WARN] 系统 PyTorch/CUDA 不可用，才安装 PyTorch CUDA 版..."
        "$PERSISTENT_PY" -m pip install torch --index-url https://download.pytorch.org/whl/cu124
    fi
    RUN_PY="$PERSISTENT_PY"
fi

echo "=== [6/7] 建立因子目录镜像 ==="
FACTOR_SRC="$CODE_DIR/factor/panyue/mamba_factorvae"
FACTOR_LINK="$WORK_DIR/mamba_factorvae"
if [ -d "$FACTOR_SRC" ] && [ ! -e "$FACTOR_LINK" ]; then
    ln -sfn "$FACTOR_SRC" "$FACTOR_LINK"
    echo "  symlink: mamba_factorvae → code/factor/panyue/mamba_factorvae"
fi
ls -la "$FACTOR_LINK/" 2>/dev/null | head -5

echo "=== [7/7] 校验运行环境 ==="
if ! "$RUN_PY" -c "import pandas; import numpy; import pyarrow; import yaml; import loguru; import matplotlib; import torch" 2>/dev/null; then
    echo "[ERROR] Python 环境依赖校验失败: $RUN_PY"
    "$RUN_PY" -c "import pandas; import numpy; import pyarrow; import yaml; import loguru; import matplotlib; import torch"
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
