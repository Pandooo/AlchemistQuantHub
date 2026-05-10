"""
agent/skills/strategy/align/scripts/check_impl_details.py

输出 6 维度实现细节检查清单，标注 SPEC 各维度覆盖情况。
用法: python agent/skills/strategy/align/scripts/check_impl_details.py strategy/research/{user}/{name}/SPEC.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

# 6 大检查维度及其子项
DIMENSIONS = {
    "数据预处理": {
        "keywords": ["缺失值", "异常值", "nan", "fillna", "ffill", "bfill", "复权", "除权", "清洗", "过滤"],
        "sub_items": [
            "缺失值处理方式（前填/后填/删除/插值）",
            "异常值剔除标准（3σ/MAD/固定阈值）",
            "价格复权方式（前复权/后复权/不复权）",
            "数据清洗规则（停牌处理/涨跌停处理）",
        ],
    },
    "参数优化": {
        "keywords": ["优化", "网格", "搜索", "样本内", "样本外", "in-sample", "out-of-sample", "walk-forward", "过拟合"],
        "sub_items": [
            "样本内/外划分方式",
            "参数优化方法（网格搜索/贝叶斯/手动）",
            "滚动窗口优化设置",
            "过拟合防护措施",
        ],
    },
    "标的筛选": {
        "keywords": ["品种", "流动性", "筛选", "过滤", "universe", "上市", "退市", "成交量", "持仓量", "更新周期", "更新频率", "月末", "季度"],
        "sub_items": [
            "流动性过滤标准（日均成交量/成交额）",
            "品种池构成（哪些品种、多少个）",
            "上市时间门槛（新品种多久后纳入）",
            "退市/暂停交易处理",
            "品种池更新周期（月末/季度/事件驱动）及生效时点",
        ],
    },
    "调仓与执行": {
        "keywords": ["调仓", "频率", "执行", "滑点", "slippage", "开盘", "收盘", "TWAP", "VWAP", "冲击", "再平衡"],
        "sub_items": [
            "调仓频率（日度/周度/月度/事件驱动）",
            "执行价格假设（开盘价/收盘价/TWAP）",
            "滑点假设（固定/百分比/模型）",
            "市场冲击估算",
            "资金再平衡周期（若与调仓周期不同）",
        ],
    },
    "资金管理": {
        "keywords": ["杠杆", "仓位", "资金", "风险", "波动率目标", "预算", "分配", "权重", "等权", "更新周期", "月末", "再平衡"],
        "sub_items": [
            "杠杆上限",
            "风险预算分配方式",
            "波动率目标（目标值/计算窗口/上限）",
            "单品种仓位约束",
            "波动率/风控参数更新周期（每日滚动/月末/季度）",
        ],
    },
    "评价方式": {
        "keywords": ["年化", "252", "365", "手续费", "费用", "基准", "benchmark", "统计", "回测区间"],
        "sub_items": [
            "年化基数（252/365/其他）",
            "手续费假设（单边/双边/费率）",
            "基准选择",
            "统计区间与排除期",
        ],
    },
}


def scan_spec_coverage(spec_path: str | Path) -> dict:
    """
    扫描 SPEC.md，评估 6 个维度的覆盖情况。

    返回每个维度的覆盖评估和命中的关键词。
    """
    spec_text = Path(spec_path).read_text(encoding="utf-8").lower()

    results = {}
    for dim_name, dim_info in DIMENSIONS.items():
        hits = [kw for kw in dim_info["keywords"] if kw.lower() in spec_text]
        coverage = len(hits) / len(dim_info["keywords"]) if dim_info["keywords"] else 0

        if coverage >= 0.5:
            status = "可能已覆盖"
        elif coverage > 0:
            status = "部分覆盖"
        else:
            status = "可能遗漏"

        results[dim_name] = {
            "status": status,
            "keyword_coverage": f"{len(hits)}/{len(dim_info['keywords'])}",
            "matched_keywords": hits,
            "sub_items": dim_info["sub_items"],
        }

    return results


def main():
    parser = argparse.ArgumentParser(description="SPEC 实现细节覆盖检查")
    parser.add_argument("spec_path", help="SPEC.md 文件路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args()

    results = scan_spec_coverage(args.spec_path)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(f"SPEC 实现细节覆盖检查: {args.spec_path}\n")
        print(f"{'维度':<12} {'状态':<10} {'关键词命中':<12} {'需检查子项'}")
        print("-" * 70)
        for dim_name, info in results.items():
            print(f"{dim_name:<12} {info['status']:<10} {info['keyword_coverage']:<12} {len(info['sub_items'])} 项")
            for sub in info["sub_items"]:
                print(f"  {'':12} └ {sub}")
        print()
        covered = sum(1 for v in results.values() if "已覆盖" in v["status"])
        print(f"覆盖评估: {covered}/6 维度可能已覆盖")


if __name__ == "__main__":
    main()
