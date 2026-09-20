"""SPEC §6.4 正式因子章节 (四因子两章版) 生成: 读 factor_report_data.json + official_selected_all.json → logs/runs/official_factors_section.md, 并替换 SPEC 中现有 §6.4."""
import json, pathlib, re
D = json.load(open("logs/runs/factor_report_data.json")); F = D["factors"]; role = D["roles"]; ALL = json.load(open("logs/runs/official_selected_all.json"))
L = ["### 6.4 正式因子 (2026-09-21 收尾裁定, 四因子两章版)", "",
     "筛选规则 (用户): 全市场 + 中证1000 两域同时 年化超额 >15% / 单调性 >0.95 / IC >0.10 / 多头回撤小; **每章选 2 个** (第二章只从不含 VWAP 距离条件的 161 个口径因子里选, 第三章从带 VWAP 条件的 1264 个网格因子里选), 同章两者截面秩相关 **≤0.5**; 选不够按 **IC > 回撤 > 单调性 > 年化** 放松 (先放年化, 再单调性, 再回撤, IC 最后)。方向全负: 该口径撤单占比高 → 后续跑输, 多头端 = 最低分组。",
     f"同章相关: 第二章两者 {D.get('corr_ch2', float('nan')):.2f}, 第三章两者 {D.get('corr_ch3', float('nan')):.2f}。", "",
     "| 章 · 角色 | 因子 | 定义 | 域 | IC | IC 胜率 | 单调性 | 多头年化超额 | 多空年化 | 多头最大回撤 | 覆盖率 | 选出层级 |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
for f in F:
    for i, dom in enumerate(("全市场", "中证1000")):
        m = f["metrics"][dom]; s = f["domains"][dom]["stats"]
        L.append(f"| {role.get(f['code'], '') if i == 0 else ''} | {'`' + f['code'] + '`' if i == 0 else ''} | {f['meta']['factor_name'] if i == 0 else ''} | {dom} | {abs(m['ic']):.3f} | {s['ic_win']:.0%} | {abs(m['mono']):.2f} | {m['ann_rel']:.1%} | {m['ls']:.1%} | {m['mdd_abs']:.1%} | {m['cov']:.0%} | {f['level'] if i == 0 else ''} |")
L += ["", "代码: `exploration/factor.py` (精简版, 4 个类; 依赖 matrix 见各类 dependencies)。第三章 VWAP 因子 B 若为大单侧因子, 其 alpha 在空头端 (多头超额低、覆盖率 ~25%), 是第四章择时信号的截面镜像。", "",
      "**正式择时信号** (§4.14 第十二轮裁定): 沪深300 成分 · 早午开盘各 30 分 · 存活 ≤10 秒 · |委托价−VWAP| ≥4% · 大单 ≥100 万 撤单笔数 (买卖合计) 5 日均 ÷ 成分股成交额 5 日均 → 相对过去 120 日分位 → 5 档 → 每档 T+1 收盘做多持 5 根非重叠; 逐年 ρ 2022–2025 = 0.5 / 0.9 / 0.6 / 1.0。", ""]
sec = "\n".join(L); open("logs/runs/official_factors_section.md", "w").write(sec)
sp = pathlib.Path("factor/panyue/l2_cancel_rhythm/SPEC.md"); t = sp.read_text()
i = t.index("### 6.4 正式因子"); j = t.index("\n## 7 ", i)
t = t[:i] + sec + "\n" + t[j:]; sp.write_text(t); print("SPEC §6.4 已替换为四因子版\n" + sec[:900])
