"""SPEC §6.4 正式因子章节 (四因子两章版) 生成: 读 factor_report_data.json + official_selected_all.json → logs/runs/official_factors_section.md, 并替换 SPEC 中现有 §6.4."""
import json, pathlib, re
D = json.load(open("logs/runs/factor_report_data.json")); F = D["factors"]; role = D["roles"]; ALL = json.load(open("logs/runs/official_selected_all.json"))
L = ["### 6.4 正式因子 (2026-09-21 收尾裁定, 20 组 · 两章各 2 个)", "",
     "筛选规则 (用户): 全市场 + 中证1000 两域同时 年化超额 >15% / 单调性 >0.95 / IC >0.10 / 多头回撤小; **每章选 2 个** (第二章只从不含 VWAP 距离条件的 161 个口径因子里选, 第三章从带 VWAP 条件的 1264 个网格因子里选), 同章两者截面秩相关 **≤0.5**; 统计改为 **20 组** (单调性 = 20 组终值 Spearman); 放松顺序 **单调性 > IC > 回撤 > 年化** (先放年化, 再回撤, 再 IC, 单调性最后)。多头超额同时给「对市值加权基准」与「对同池等权 (市值中性)」两口径。方向全负: 该口径撤单占比高 → 后续跑输, 多头端 = 最低分组。",
     f"同章相关: 第二章两者 {D.get('corr_ch2', float('nan')):.2f}, 第三章两者 {D.get('corr_ch3', float('nan')):.2f}。", "",
     "| 章 · 角色 | 因子 | 定义 | 域 | IC | IC 胜率 | 单调性 (20 组) | 多头超额·对市值加权 | 多头超额·对同池等权 | 多空年化 | 多头最大回撤 | 覆盖率 | 选出层级 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for f in F:
    for i, dom in enumerate(("全市场", "中证1000")):
        m = f["metrics"][dom]; s = f["domains"][dom]["stats"]
        L.append(f"| {role.get(f['code'], '') if i == 0 else ''} | {'`' + f['code'] + '`' if i == 0 else ''} | {f['meta']['factor_name'] if i == 0 else ''} | {dom} | {abs(m['ic']):.3f} | {s['ic_win']:.0%} | {abs(m['mono']):.2f} | {m['ann_rel']:.1%} | {(m.get('ann_ew') or 0):.1%} | {m['ls']:.1%} | {m['mdd_abs']:.1%} | {m['cov']:.0%} | {f['level'] if i == 0 else ''} |")
mech = ALL.get("ch2_mechanical", []); L += ["", f"第二章机械阶梯 (不分口径) 的赢家是 {' 与 '.join('`' + c + '`' for c, _ in mech)} (相关 {ALL.get('corr_ch2_mechanical', float('nan')):.2f}), 其中水平量因子 (单笔委托额) 的因子值与流通市值秩相关 0.17–0.56、多头组市值分位 0.25–0.40, 是小微盘 beta, 按 E9 结论不作正式因子, 列为对照。第三章在 ρ≤0.5 与 20 组单调性 ≥0.8 两条约束下只有一个达标: VWAP 网格的变体之间相关 0.8 以上, 唯一低相关的大单侧因子 20 组单调性 0.79/0.67 不达标。", "代码: `exploration/factor.py` (精简版, 4 个类; 依赖 matrix 见各类 dependencies)。", "",
      "**正式择时信号** (§4.14 第十二轮裁定): 沪深300 成分 · 早午开盘各 30 分 · 存活 ≤10 秒 · |委托价−VWAP| ≥4% · 大单 ≥100 万 撤单笔数 (买卖合计) 5 日均 ÷ 成分股成交额 5 日均 → 相对过去 120 日分位 → 5 档 → 每档 T+1 收盘做多持 5 根非重叠; 逐年 ρ 2022–2025 = 0.5 / 0.9 / 0.6 / 1.0。", ""]
sec = "\n".join(L); open("logs/runs/official_factors_section.md", "w").write(sec)
sp = pathlib.Path("factor/panyue/l2_cancel_rhythm/SPEC.md"); t = sp.read_text()
i = t.index("### 6.4 正式因子"); j = t.index("\n## 7 ", i)
t = t[:i] + sec + "\n" + t[j:]; sp.write_text(t); print("SPEC §6.4 已替换为四因子版\n" + sec[:900])
