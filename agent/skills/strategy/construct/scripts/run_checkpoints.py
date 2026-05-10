"""
agent/skills/strategy/construct/scripts/run_checkpoints.py

批量运行所有 checkpoint 并汇总 pass/fail。
用法: python agent/skills/strategy/construct/scripts/run_checkpoints.py strategy/research/{user}/{name}/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description="运行 Checkpoint 并汇总")
    parser.add_argument("path", help="策略目录路径")
    parser.add_argument("--spec", default=None, help="SPEC.md 路径 (默认自动检测)")
    args = parser.parse_args()

    strategy_dir = Path(args.path)
    if not strategy_dir.is_absolute():
        strategy_dir = ROOT / strategy_dir

    spec_path = Path(args.spec) if args.spec else strategy_dir / "SPEC.md"
    if not spec_path.exists():
        print(f"错误: SPEC 不存在: {spec_path}")
        sys.exit(1)

    strategy_name = strategy_dir.name
    print(f"=== Checkpoint 运行: {strategy_name} ===\n")

    results = []

    # Checkpoint 1: 数据加载
    print("Step 1: 数据加载检查...")
    # 检查是否有数据文件
    data_files = list(strategy_dir.rglob("*.parquet")) + list(strategy_dir.rglob("*.csv"))
    cp1 = {
        "step": "数据加载",
        "passed": len(data_files) > 0,
        "message": f"找到 {len(data_files)} 个数据文件" if data_files else "未找到数据文件",
    }
    results.append(cp1)
    print(f"  {'PASS' if cp1['passed'] else 'FAIL'}: {cp1['message']}")

    # Checkpoint 2: 代码结构检查
    print("\nStep 2: 代码结构检查...")
    exploration_dir = strategy_dir / "exploration"
    has_signal = any(
        f.name.startswith("signal") for f in exploration_dir.glob("*.py")
    ) if exploration_dir.exists() else False
    cp2 = {
        "step": "代码结构",
        "passed": has_signal,
        "message": "信号计算模块存在" if has_signal else "缺少 exploration/signals.py (或 signal.py)",
    }
    results.append(cp2)
    print(f"  {'PASS' if cp2['passed'] else 'FAIL'}: {cp2['message']}")

    # Checkpoint 3: 装饰器检查
    print("\nStep 3: 装饰器检查...")
    has_decorator = False
    if exploration_dir.exists():
        for py_file in exploration_dir.glob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            if "@no_lookahead" in content:
                has_decorator = True
                break
    cp3 = {
        "step": "装饰器",
        "passed": has_decorator,
        "message": "找到 @no_lookahead 装饰器" if has_decorator else "未找到 @no_lookahead 装饰器",
    }
    results.append(cp3)
    print(f"  {'PASS' if cp3['passed'] else 'FAIL'}: {cp3['message']}")

    # Checkpoint 4: SPEC 完整性
    print("\nStep 4: SPEC 完整性...")
    spec_content = spec_path.read_text(encoding="utf-8")
    required_sections = ["经济逻辑", "参数词汇表", "信号定义", "回测区间", "数据合约", "前视偏差"]
    found_sections = [s for s in required_sections if s in spec_content]
    cp4 = {
        "step": "SPEC 完整性",
        "passed": len(found_sections) >= 4,
        "message": f"找到 {len(found_sections)}/{len(required_sections)} 个必填章节",
    }
    results.append(cp4)
    print(f"  {'PASS' if cp4['passed'] else 'FAIL'}: {cp4['message']}")

    # 汇总
    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    print(f"\n=== 汇总: {passed}/{total} 通过 ===")

    # 保存结果
    log_path = strategy_dir / "checkpoint_log.json"
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存: {log_path}")


if __name__ == "__main__":
    main()
