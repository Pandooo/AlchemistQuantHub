"""r6 对齐报告 → rounds/r6/ALIGN_REPORT.md (SPEC §13; 入库门槛要求的对齐报告, 2026-11-28)。

本项目的对齐 = 逐日对通联真值做截面秩相关 (逐值复现), 不是对研报锚点: 结论全部取自已有核对表, 本脚本只汇总不重算。
- 收录清单与一致度: exploration/_factor_specs.csv (build_specs.py 生成; 逐笔 / 快照 / 竞价类取 195 个真值日全量核对中位数)
- 未收录: rounds/r6/align/unreplicated.csv (一致度 < 0.80)
- 逐笔类全量核对明细: rounds/r6/align/der_l2c_vs_truth.csv
    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/align_report.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
R6 = HERE.parent / "rounds/r6"
ALIGN = R6 / "align"


def main() -> None:
    sp = pd.read_csv(HERE / "_factor_specs.csv")
    un = pd.read_csv(ALIGN / "unreplicated.csv")
    full = pd.read_csv(ALIGN / "der_l2c_vs_truth.csv")
    fam = sp.kind.map({"H2L": "H2L (20 日 / 10 日滚动)"}).fillna("DER 日值")
    src = sp.matrix.str.contains("tlder").map({True: "逐笔 / 快照 / 竞价 (level2 本地两层聚合)", False: "分钟线 (米筐 1 分钟线)"})
    sp = sp.assign(fam=fam, src=src)
    n_ok, n_part = int((sp.status == "ok").sum()), int((sp.status == "partial").sum())
    L = ["# ALIGN_REPORT — r6 通联全库复现 (对通联真值逐值对齐)", "",
         "> 生成: `exploration/align_report.py` (只汇总已有核对表, 不重算) · SPEC §13 · 2026-11-28", "",
         "## 1 对齐方式", "",
         "- 锚点 = 通联 (DataYes) 原表采样包: H2L 122 / DER 247 / 集合竞价 24 列的 15 个采样月真值; 没有公式文档, 每列公式都对真值反推 (SPEC §13)。",
         "- 一致度 = 本地值与真值逐日截面秩相关的中位数 (逐笔 / 快照 / 竞价类 195 个真值日全量核对; 分钟线类 2024-05 整月管线核对; H2L 取 DER 20 日变换与分钟线直接日值较优)。",
         "- 收录规则 (SPEC §13.2 / §13.8): ≥ 0.95 = 复现; 0.80 ~ 0.95 = 近似 (收录, 记残差); < 0.80 不收录。同来源同变换的重复列只留一个, 其余记别名。", "",
         "## 2 结论", "",
         f"- 收录 {len(sp)} 个: 复现 {n_ok} / 近似 {n_part}; 一致度中位 {sp.abs_corr.median():.4f}, 最低 {sp.abs_corr.min():.4f}。",
         f"- 未收录 {len(un)} 个 (一致度 < 0.80, 清单 `align/unreplicated.csv`)。",
         "- 近似类的残差来源已在 SPEC §13.10 ~ §13.13 逐列记录 (口径未破全 / 代理量 / 依赖数据差异), 入库按「通过但有已解释残差」处理。",
         "- 尾盘小单三个 (L2_TAIL_*) 复现 FAA 脚本, 无通联真值, 不在本报告的对齐范围, 本批不入库。", ""]
    L += ["## 3 分组汇总", "", "| 来源 | 类型 | 复现 | 近似 | 一致度中位 |", "|---|---|---:|---:|---:|"]
    for (s, f), g in sp.groupby(["src", "fam"]):
        L.append(f"| {s} | {f} | {(g.status == 'ok').sum()} | {(g.status == 'partial').sum()} | {g.abs_corr.median():.4f} |")
    L += ["", "## 4 数据层已知差异 (不影响收录判定, 入库后照常更新)", "",
          "- 上交所 2021-07-23 前无逐笔委托: 委托类列此前只有深市; 市价委托类只有深市 (上证50 / 科创50 域无值)。",
          "- 原始归档 41 天缺时段 (清单 `align/l2c_gap_days.csv`), 保留原值未置空 (SPEC §13.13, 用户 2026-11-28 批准入库时沿用默认)。",
          "- 快照累计成交额 49 天归档缺陷已在第一层修复重建, 修后全量核对 104 列无档位变化 (中位最大变动 0.0008)。",
          "- 涨跌停 / 阶段二收于最高 5 个 0/1 标记: 逐值复现, 但截面大量并列, 分组回测不可按排序解读。", "",
          "## 5 逐因子一致度", "",
          "| 因子 | 名称 | 来源 matrix | 变换 | 一致度 | 档位 | 别名 |", "|---|---|---|---|---:|---|---|"]
    for r in sp.sort_values(["src", "kind", "code"]).itertuples():
        tr = r.stat if r.kind == "H2L" else "日值"
        if r.kind == "H2L" and pd.notna(r.window):
            tr = f"{r.stat} {int(r.window)} 日"
        L.append(f"| {r.code} | {r.cn} | {r.matrix} | {tr} | {r.abs_corr:.4f} | {'复现' if r.status == 'ok' else '近似'} | {'' if pd.isna(r.aliases) else r.aliases} |")
    L += ["", "## 6 逐笔 / 快照 / 竞价类全量核对明细 (195 个真值日)", "",
          "| 列 | 中位 | 最低 | 天数 | 覆盖率 |", "|---|---:|---:|---:|---:|"]
    for r in full.sort_values("col").itertuples():
        L.append(f"| {r.col} | {r.median:.4f} | {r.min:.4f} | {r.days} | {r.cover:.3f} |")
    (R6 / "ALIGN_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("写出", R6 / "ALIGN_REPORT.md", len(sp), "个收录")


if __name__ == "__main__":
    main()
