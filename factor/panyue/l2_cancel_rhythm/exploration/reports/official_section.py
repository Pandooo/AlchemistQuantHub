"""SPEC §6.4 正式因子章节 (四因子两章版) 生成: 读 factor_report_data.json + official_selected_all.json → logs/runs/official_factors_section.md, 并替换 SPEC 中现有 §6.4."""
import json, pathlib, re
D = json.load(open("logs/runs/factor_report_data.json")); F = D["factors"]; role = D["roles"]; ALL = json.load(open("logs/runs/official_selected_all.json"))
L = ["### 6.4 正式因子 (2026-09-21 第四版: G20 · 多头组 TOP1 硬约束)", "",
     "筛选规则 (用户 2026-09-21 最终版, 用 20 组回测结果): **硬约束 = 多头组累计收益在 20 组中 TOP1** (全市场与中证1000 两域都要); 然后按 **单调性 > 年化超额 > IC > 回撤** 排 (放松顺序反之: 先放回撤, 再 IC, 再年化, 单调性最后); 每章 2 个, **第二名与第一名相关 <0.6**。215 个候选里硬约束通过 6 个 (无 VWAP 4 · VWAP 2)。多头超额同时给「对市值加权基准」与「对同池等权」两口径。",
     f"同章相关: 第二章两者 {D.get('corr_ch2', float('nan')):.2f}, 第三章两者 {D.get('corr_ch3', float('nan')):.2f}。", "",
     "| 章 · 角色 | 因子 | 定义 | 域 | IC | IC 胜率 | 单调性 (20 组) | 多头超额·对市值加权 | 多头超额·对同池等权 | 多空年化 | 多头最大回撤 | 覆盖率 | 选出层级 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for f in F:
    for i, dom in enumerate(("全市场", "中证1000")):
        m = f["metrics"][dom]; s = f["domains"][dom]["stats"]
        L.append(f"| {role.get(f['code'], '') if i == 0 else ''} | {'`' + f['code'] + '`' if i == 0 else ''} | {f['meta']['factor_name'] if i == 0 else ''} | {dom} | {abs(m['ic']):.3f} | {s['ic_win']:.0%} | {abs(m['mono']):.2f} | {m['ann_rel']:.1%} | {(m.get('ann_ew') or 0):.1%} | {m['ls']:.1%} | {m['mdd_abs']:.1%} | {m['cov']:.0%} | {f['level'] if i == 0 else ''} |")
tl = ALL.get("tilt", {}); L += ["", "硬约束把远离 VWAP 的占比因子全部挡在外面 (它们的多头端 = 远档占比最低组, 在 20 组里不是收益最高的一组), 通过的两个 VWAP 因子都是「委托价贴近 VWAP (0.3–0.5%) 的小单撤单占比」(IC 为正), 且两者相关 ≥0.6, 故第三章只有一个正式因子。第二章第一名是水平量口径 (单笔委托额), 因子值与流通市值秩相关 " + f"{tl.get('L2C3_SV_AVGAMT_S1_10', {}).get('mv_rho', float('nan')):.2f}" + ", 多头组市值分位 " + f"{tl.get('L2C3_SV_AVGAMT_S1_10', {}).get('long_mv_pct', float('nan')):.2f}" + " (小盘倾斜, 见 E9 水平量=beta 的结论), 按用户规则入选, 此处标注。", "代码: `exploration/factor.py` (精简版, 4 个类; 依赖 matrix 见各类 dependencies)。", "",
      "**正式择时信号** (§4.14 第十二轮裁定): 沪深300 成分 · 早午开盘各 30 分 · 存活 ≤10 秒 · |委托价−VWAP| ≥4% · 大单 ≥100 万 撤单笔数 (买卖合计) 5 日均 ÷ 成分股成交额 5 日均 → 相对过去 120 日分位 → 5 档 → 每档 T+1 收盘做多持 5 根非重叠; 逐年 ρ 2022–2025 = 0.5 / 0.9 / 0.6 / 1.0。", ""]
sec = "\n".join(L); open("logs/runs/official_factors_section.md", "w").write(sec)
sp = pathlib.Path("factor/panyue/l2_cancel_rhythm/SPEC.md"); t = sp.read_text()
i = t.index("### 6.4 正式因子"); j = t.index("\n## 7 ", i)
t = t[:i] + sec + "\n" + t[j:]; sp.write_text(t); print("SPEC §6.4 已替换为四因子版\n" + sec[:900])
