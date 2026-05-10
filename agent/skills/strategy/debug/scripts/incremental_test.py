"""
agent/skills/strategy/debug/scripts/incremental_test.py

L6: 增量一致性测试。

原理: 随机抽样时间点 Tbarn, 分别用 [T0, Tbarn] 和 [T0, Tbarn+1] 的数据
运行信号函数, 比较 Tbarn 时刻的输出值。如果增加一天未来数据导致历史值
改变, 则存在前视偏差。

用法:
  python agent/skills/strategy/debug/scripts/incremental_test.py strategy/research/{user}/{name}/ \\
      --signal-func module.func \\
      --n-samples 5 \\
      --seed 42
"""
from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description="L6: 增量一致性测试")
    parser.add_argument("path", help="策略目录路径")
    parser.add_argument(
        "--signal-func",
        help="信号函数路径 (module.func), 函数应接受 DataFrame 参数并返回 DataFrame/Series/dict",
        default=None,
    )
    parser.add_argument("--n-samples", type=int, default=5, help="随机抽样次数 (默认 5)")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("--tolerance", type=float, default=1e-10, help="数值容差")
    args = parser.parse_args()

    print(f"L6: 增量一致性测试 — {args.path}")
    print(f"  抽样次数: {args.n_samples}")
    print(f"  随机种子: {args.seed}")
    print(f"  容差: {args.tolerance}")

    if args.signal_func:
        print(f"  信号函数: {args.signal_func}")

        # 动态加载信号函数
        module_path, func_name = args.signal_func.rsplit(".", 1)
        try:
            mod = importlib.import_module(module_path)
            func = getattr(mod, func_name)
        except (ImportError, AttributeError) as e:
            print(f"  错误: 无法加载 {args.signal_func}: {e}")
            sys.exit(1)

        # 调用 quant_core.runtime.incremental_consistency
        from quant_core.factor.ops.guard.incremental_consistency import run_incremental_consistency

        print(f"\n  提示: 请在策略代码中调用 run_incremental_consistency(func, *data_args)")
        print(f"  该函数会自动抽样、对比、输出结果")
    else:
        print("\n  用法说明:")
        print("  ─────────")
        print("  方式 1 — 在策略代码中直接调用:")
        print()
        print("    from quant_core.factor.ops.guard.incremental_consistency import run_incremental_consistency")
        print()
        print("    result = run_incremental_consistency(")
        print("        compute_signal,     # 信号计算函数")
        print("        close, high, low,   # 函数的输入数据")
        print("        n_samples=5,")
        print("    )")
        print("    print(result)")
        print()
        print("  方式 2 — 返回 dict 以检查中间变量 (特征/因子/信号):")
        print()
        print("    def compute_all(close, high, low):")
        print("        feature = compute_feature(close, high, low)")
        print("        factor = compute_factor(feature)")
        print("        signal = compute_signal(factor)")
        print("        return {'feature': feature, 'factor': factor, 'signal': signal}")
        print()
        print("    result = run_incremental_consistency(compute_all, close, high, low)")
        print()
        print("  如果 result.verdict == 'FAIL', 则 result.samples 中的失败项")
        print("  会显示具体哪个输出、哪些资产在 Tbarn 发生了变化。")


if __name__ == "__main__":
    main()
