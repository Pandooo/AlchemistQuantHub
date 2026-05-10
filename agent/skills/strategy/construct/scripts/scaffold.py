"""
agent/skills/strategy/construct/scripts/scaffold.py

代码脚手架: 从 SPEC.md 生成策略代码骨架。
用法: python agent/skills/strategy/construct/scripts/scaffold.py strategy/research/{user}/{name}/SPEC.md
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def extract_strategy_name(spec_path: Path) -> str:
    """从 SPEC 路径推断策略名称。"""
    return spec_path.parent.name


def extract_strategy_type(spec_content: str) -> str:
    """从 SPEC 内容推断策略类型。"""
    content_lower = spec_content.lower()
    if "趋势" in content_lower or "trend" in content_lower:
        return "trend"
    if "截面" in content_lower or "cross" in content_lower or "因子" in content_lower:
        return "factor"
    if "均值回归" in content_lower or "mean reversion" in content_lower:
        return "mean_reversion"
    if "nn" in content_lower or "gru" in content_lower or "神经网络" in content_lower:
        return "ml"
    return "factor"


_STDLIB_BLACKLIST = frozenset({
    "abc", "array", "ast", "calendar", "code", "collections", "copy",
    "csv", "datetime", "decimal", "email", "enum", "functools",
    "gc", "glob", "hashlib", "heapq", "html", "http", "inspect",
    "io", "itertools", "json", "logging", "math", "numbers",
    "operator", "os", "pathlib", "pickle", "platform", "profile",
    "queue", "random", "re", "secrets", "select", "signal",
    "socket", "sqlite3", "statistics", "string", "struct",
    "subprocess", "sys", "test", "threading", "time", "token",
    "tokenize", "trace", "traceback", "types", "typing",
    "unicodedata", "unittest", "uuid", "warnings", "weakref",
    "xml", "zipfile",
})


def check_stdlib_conflict(filename: str) -> None:
    """检查文件名是否与 Python 标准库模块冲突。冲突则报错退出。"""
    stem = Path(filename).stem
    if stem in _STDLIB_BLACKLIST:
        print(f"错误: 文件名 '{filename}' 与 Python 标准库 '{stem}' 冲突")
        print(f"  请选择其他文件名 (如 '{stem}s.py' 或 'compute_{stem}.py')")
        sys.exit(1)


def generate_skeleton(strategy_name: str, strategy_type: str, spec_path: Path) -> str:
    """生成策略代码骨架。"""
    # 从 spec_path 推导相对于 research/ 的路径
    try:
        rel_path = spec_path.parent.relative_to(ROOT / "research")
    except ValueError:
        rel_path = strategy_name
    skeleton = f'''"""
research/{rel_path}/exploration/signals.py

{strategy_name} 信号计算。
自动生成骨架, 请填充核心逻辑。

SPEC: {spec_path}
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.factor.ops.guard.decorators import no_lookahead, trace_io
from quant_core.factor.ops.contracts.signal import SignalFrame


@trace_io
def load_data(data_dir: str | Path) -> pd.DataFrame:
    """
    加载原始数据。

    TODO: 根据 SPEC 数据合约填充具体加载逻辑。
    """
    raise NotImplementedError("请根据 SPEC 实现数据加载")


@no_lookahead(truncation_ratios=[0.5, 0.7, 0.9])
def compute_signal(
    price_df: pd.DataFrame,
    feature_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """
    计算交易信号。

    已加 @no_lookahead 装饰器, 会自动执行多档截断测试。

    Args:
        price_df: 价格数据 (date × assets)
        feature_df: 特征数据 (date × features)
        params: 策略参数 (来自 SPEC 参数词汇表)

    Returns:
        信号矩阵 (date × assets)

    TODO: 根据 SPEC 信号定义填充核心逻辑。
    """
    raise NotImplementedError("请根据 SPEC 信号定义实现信号计算")


def build_signal_frame(signal_df: pd.DataFrame, frequency: str = "1d") -> SignalFrame:
    """将原始信号 DataFrame 封装为 SignalFrame。"""
    frame = SignalFrame(
        data=signal_df,
        frequency=frequency,
        signal_type="score",
    )
    errors = frame.validate()
    if errors:
        raise ValueError(f"SignalFrame 验证失败: {{errors}}")
    return frame


if __name__ == "__main__":
    # Checkpoint 1: 数据加载
    print("Step 1: 数据加载...")
    # data = load_data(...)
    # print(f"  shape: {{data.shape}}, date range: {{data.index[0]}}~{{data.index[-1]}}")

    # Checkpoint 2: 特征计算
    print("Step 2: 特征计算...")
    # features = compute_features(data, params)

    # Checkpoint 3: 信号生成
    print("Step 3: 信号生成...")
    # signal_df = compute_signal(price_df, feature_df, params)
    # signal = build_signal_frame(signal_df)

    # Checkpoint 4: 回测执行 (RQAlphaPlusRunner 主路径)
    print("Step 4: 回测执行...")
    # from quant_core.factor.ops.engine.unified import RQAlphaPlusRunner, WeightFrame, AssetUniverse, SimpleBpsCost
    # universe = AssetUniverse.from_codes(list(weights_df.columns))
    # wf = WeightFrame(target_weights=weights_df, rebalance_dates=rebal_dates, asset_universe=universe)
    # engine = RQAlphaPlusRunner(cost_model=SimpleBpsCost(bps=5))
    # nav = engine.run(wf, prices=price_df)
    # nav.nav_table().to_csv("nav.csv"); nav.trade_log().to_csv("trades.csv"); nav.pnl_table().to_csv("pnl.csv")
'''
    return skeleton


def main():
    parser = argparse.ArgumentParser(description="从 SPEC 生成策略代码骨架")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("--force", action="store_true", help="覆盖已有文件")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path

    if not spec_path.exists():
        print(f"错误: SPEC 不存在: {spec_path}")
        sys.exit(1)

    strategy_name = extract_strategy_name(spec_path)
    spec_content = spec_path.read_text(encoding="utf-8")
    strategy_type = extract_strategy_type(spec_content)

    print(f"策略: {strategy_name}")
    print(f"类型: {strategy_type}")

    # 生成骨架
    exploration_dir = spec_path.parent / "exploration"
    exploration_dir.mkdir(exist_ok=True)

    signal_path = exploration_dir / "signals.py"
    check_stdlib_conflict(signal_path.name)
    if signal_path.exists() and not args.force:
        print(f"跳过: {signal_path} 已存在 (使用 --force 覆盖)")
    else:
        skeleton = generate_skeleton(strategy_name, strategy_type, spec_path)
        signal_path.write_text(skeleton, encoding="utf-8")
        print(f"生成: {signal_path}")

    # 生成验证脚本骨架
    verify_path = exploration_dir / "verify_no_lookahead.py"
    if not verify_path.exists() or args.force:
        verify_code = f'''"""
验证脚本: 检查 {strategy_name} 信号无前视偏差。
"""
from signals import compute_signal

# 运行信号计算时, @no_lookahead 装饰器会自动执行截断测试
# 如果发现前视偏差, 会输出 LOOKAHEAD WARNING
#
# 手动验证:
#   设置 LOOKAHEAD_CHECK=1 环境变量
#   运行 python signals.py
'''
        verify_path.write_text(verify_code, encoding="utf-8")
        print(f"生成: {verify_path}")


if __name__ == "__main__":
    main()
