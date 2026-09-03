"""Decode R8 strategy codes into Chinese names + hyperparameter breakdown.

Generative (not hardcoded): parses the code grammar
  R8_<SCORING>[_<WEIGHT>]_K<N>[_N<n>][_LB<m>][_EWM2][_CSN][_DEDUP][_BM][_W<n>]
into Chinese components, so every current/future strategy gets a name + a
machine-readable param dict. Feeds the web 中文展示 and the W-evolution chapter.

Output: rounds/r8/results/strategy_naming.json
  { code: {cn_name, wave, params:{scoring,k,weight,...}, optimize} }
  + waves: { W1-6..W9: {cn, desc, key_params} }
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8"
OUT = ROUND_DIR / "results" / "strategy_naming.json"

# ── scoring 打分法 中文 ──
SCORING_CN = {
    "IC": "IC均值", "ICIR": "ICIR", "COMP": "复合", "EWM": "EWM-IC", "EWMIR": "EWM-ICIR",
    "RETSH": "因子收益夏普", "BLEND30": "ICIR+收益夏普30/70", "BLEND50": "ICIR+收益夏普50/50",
    "BLEND70": "ICIR+收益夏普70/30", "ADAPT": "自适应K", "SLOPE": "IC斜率", "TSTAT": "IC斜率t值",
    "SCOMP": "水平+趋势融合", "MULTIZ": "多指标z集成", "ICMOM": "IC动量交叉", "MDDADJ": "回撤惩罚ICIR",
    "ZTHRESH": "ICIR-z阈值动态K", "DUALMOM": "双时窗动量", "HITRATE": "IC命中率", "ROBUST": "稳健ICIR",
    "ASYM": "非对称双时窗", "CROWD": "拥挤度惩罚", "REGIME": "市场体制门控",
}
# 修饰符 中文
MOD_CN = {
    "WGT": "IC加权共识", "SW": "得分加权持仓", "EWM2": "EWM快衰减(半衰2月)", "CSN": "横截面归一",
    "DEDUP": "正交去冗余", "BM": "月度缓冲带", "TIGHT": "紧阈值", "HI": "强惩罚", "U": "超紧阈值",
    "BETA": "beta择时", "N20": "持20股", "N40": "持40股", "LB6": "6月回看", "LB18": "18月回看",
}

WAVES = {
    "W1-6": {"cn": "W1-6 选择层探索", "key": "打分法/K/加权",
             "desc": "在 IC/ICIR/复合/收益夏普/趋势 等打分法 × K因子数 × IC加权(WGT)/得分加权(SW) 的组合空间里探索, 月度全量调仓。结论: 复合打分+得分加权+K10~30 最稳, 纯趋势法(斜率/t值/IC动量)崩溃。"},
    "W7": {"cn": "W7 锐度提升", "key": "动态K/双动量/命中率",
           "desc": "用更精简因子提升锐度: ICIR-z阈值动态K、双时窗动量、IC命中率门控、稳健去极值ICIR。结论: z阈值动态K有效, 双动量/激进去冗余因丢信号而降收益。"},
    "W8": {"cn": "W8 结构杠杆", "key": "非对称窗/拥挤度/体制门控",
           "desc": "文献驱动(国盛三标尺): 非对称双时窗(修动量滞后)、拥挤度惩罚(攻2019崩盘)、市场体制门控(强beta市切短窗)。结论: 体制门控验证2019方向(收窄到-2%), 非对称/拥挤多数证伪, beta择时有害。"},
    "W9": {"cn": "W9 精简+高频微调", "key": "K3/5/周度微调W/月缓冲BM",
           "desc": "方向1(K=3/5极致精简): 验证K10是甜点, 更集中反降收益。方向2(低频换仓+高频微调): 周度缓冲带微调(W)是强力收益增强器(+3.6~4.6pp), 月度缓冲带(BM)降换手, 组合最优。"},
}


def _wave_of(code: str) -> str:
    c = code[3:] if code.startswith("R8_") else code
    W7 = {"ZTHRESH_SW", "ZTHRESH_TIGHT_SW", "DUALMOM_SW_K15", "DUALMOM_SW_K10", "DUALMOM_SW_K7",
          "HITRATE_SW_K15", "HITRATE_SW_K10", "HITRATE_TIGHT_SW_K10", "ROBUST_SW_K15", "ROBUST_SW_K10",
          "COMP_SW_K7", "MULTIZ_SW_K10", "MULTIZ_SW_K7"}
    if c in W7:
        return "W7"
    if any(x in c for x in ["ASYM", "CROWD", "REGIME"]) or c in ("COMP_CSN_SW_K20", "COMP_DEDUP_SW_K20", "COMP_DEDUP_SW_K15"):
        return "W8"
    if (any(x in c for x in ["_W5", "_W10", "_W20", "_BM", "ZTHRESH_U"])
            or c in ("COMP_SW_K3", "COMP_SW_K5", "COMP_SW_K3_EWM2", "COMP_CSN_SW_K3_EWM2",
                     "COMP_CSN_SW_K5_EWM2", "ICIR_SW_K3", "ICIR_SW_K5")):
        return "W9"
    return "W1-6"


def decode(code: str) -> dict:
    body = code[3:] if code.startswith("R8_") else code
    toks = body.split("_")
    params: dict = {}
    cn_parts: list[str] = []

    # scoring (first token, may be 2-part like BLEND30)
    scoring = toks[0]
    if scoring in SCORING_CN:
        cn_parts.append(SCORING_CN[scoring])
        params["scoring"] = scoring

    weight = "等权"
    k = None
    for t in toks[1:]:
        if t == "WGT":
            weight = "IC加权"; params["weight"] = "WGT"
        elif t == "SW":
            weight = "得分加权"; params["weight"] = "SW"
        elif re.fullmatch(r"K\d+", t):
            k = int(t[1:]); params["k"] = k
        elif re.fullmatch(r"W\d+", t):
            params["weekly_pct"] = int(t[1:])
            cn_parts.append(f"周度微调{t[1:]}%")
        elif t in MOD_CN:
            cn_parts.append(MOD_CN[t])
            params[t.lower()] = True
        elif re.fullmatch(r"N\d+", t):
            params["n"] = int(t[1:]); cn_parts.append(f"持{t[1:]}股")

    if k is not None:
        cn_parts.insert(1 if len(cn_parts) > 1 else len(cn_parts), f"K{k}")
    params["weight_cn"] = weight
    if weight != "等权":
        cn_parts.append(weight)

    cn_name = "·".join(cn_parts) if cn_parts else body
    return {"cn_name": cn_name, "wave": _wave_of(code), "params": params}


def main():
    # decode all backtested strategy codes
    strat_dir = ROUND_DIR / "strategies"
    codes = sorted(d.name for d in strat_dir.iterdir()
                   if d.is_dir() and not d.name.startswith("_"))
    mapping = {c: decode(c) for c in codes}
    out = {"strategies": mapping, "waves": WAVES}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"Decoded {len(mapping)} strategies → {OUT}")
    # sample
    for c in ["R8_COMP_SW_K10_EWM2", "R8_COMP_CSN_SW_K5_EWM2_BM_W10", "R8_REGIME_SW_K15", "R8_ICIR_WGT_K30"]:
        if c in mapping:
            print(f"  {c} → {mapping[c]['cn_name']} [{mapping[c]['wave']}]")


if __name__ == "__main__":
    main()
