"""由因子规格表生成 factor.py 的 H2L 段与 DER 段 (尾盘三因子段原样保留)。

用法: .venv/bin/python3 factor/panyue/tonglian_factors/exploration/gen_factor_py.py
规格表 exploration/_factor_specs.csv 列:
  code        factor_code (H2L 用通联原名; DER 加前缀 DER_)
  cn          中文名
  kind        H2L / DER
  matrix      依赖 matrix 名
  stat        mean / std / cv / raw; 多输入变换 cslogres / cslogres_reform / diffmean (SPEC §13.12, 需 refs)
  window      滚动窗口 (raw = 1)
  refs        多输入变换的参与 matrix (逗号分隔; cslogres = 求和后作自变量, diffmean = 被减项)
  min_periods 有效天下限
  abs_corr    对通联真值 |秩相关| (2020+ 采样月)
  status      ok / partial / todo
  direction   high / low (按本地全样本 IC 符号, [假设])
  category    BaseFactor.category
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
MARK = "# ═══════════════ 通联 H2L"


def camel(code: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"_+", code.lower()) if p)


def gen(specs: pd.DataFrame) -> str:
    refs = specs["refs"].fillna("").astype(str) if "refs" in specs.columns else pd.Series("", index=specs.index)
    mx = sorted(set(specs["matrix"]) | {x for r in refs for x in r.split(",") if x})
    lines = [
        MARK + " / DER 全库 (SPEC §13; 由 exploration/gen_factor_py.py 依 _factor_specs.csv 生成, 勿手改) ═══════════════",
        "",
        "ROLL_MIN_FRAC = 0.5   # 有效天 ≥ 窗口一半才出值 (20 日窗口 = 10 天, 同 FAA 脚本 min_periods=10)",
        "",
    ]
    for m in mx:
        lines.append(f'MX_{m.split("_1d_")[1].upper()} = "{m}"')
    lines += [
        "",
        "",
        "def _w(data: dict, field: str) -> pd.DataFrame:",
        '    return data[field].astype("float64").replace([np.inf, -np.inf], np.nan)',
        "",
        "",
        "def _roll(data: dict, field: str, how: str, min_periods: int = 10) -> pd.Series:",
        '    """窗口内按股票求均值 (mean) / 样本标准差 (std, ddof=1) / 变异系数 (cv = std ÷ |mean|); raw = 当日值。有效天不足 min_periods 置空。"""',
        "    w = _w(data, field)",
        '    if how == "raw":',
        "        return w.iloc[-1]",
        '    if how == "cv":',
        "        out = w.std(axis=0, ddof=1) / w.mean(axis=0).abs()",
        "    else:",
        '        out = w.mean(axis=0) if how == "mean" else w.std(axis=0, ddof=1)',
        "    return out.where(w.notna().sum(axis=0) >= min_periods)",
        "",
        "",
        "def _cslogres(data: dict, field: str, refs: tuple, min_periods: int = 10) -> pd.Series:",
        '    """先滚动、再截面对数回归取残差 (SPEC §13.12): 主列与参与列之和 (缺值按 0 计) 各自窗口均值,',
        '    再在当日全部有值的股票上 OLS log(主) = a + b·log(和), 返回残差。股票数 < 100 时全空。"""',
        "    y = _w(data, field)",
        "    tot = sum(_w(data, f).fillna(0) for f in refs)",
        "    ym = y.mean(axis=0).where(y.notna().sum(axis=0) >= min_periods)",
        "    xm = tot.mean(axis=0)",
        "    a, b = np.log(ym.where(ym > 0)), np.log(xm.where(xm > 0))",
        "    m = a.notna() & b.notna()",
        "    if m.sum() < 100:",
        "        return pd.Series(np.nan, index=ym.index)",
        "    k, c = np.polyfit(b[m], a[m], 1)",
        "    return (a - (k * b + c)).where(m)",
        "",
        "",
        "TR_PURE_REFORM_W = (-0.243, -0.213, 1.0, 0.957, -1.209)   # [拟合值] 五段纯净换手权重 (SPEC §13.12)",
        "",
        "",
        "def _cslogres_reform(data: dict, field: str, refs: tuple, min_periods: int = 10) -> pd.Series:",
        '    """结构化纯净换手: refs (TR_0H..TR_4H) 各自 _cslogres 后按 TR_PURE_REFORM_W 加权求和。"""',
        "    return sum(wt * _cslogres(data, f, refs, min_periods) for wt, f in zip(TR_PURE_REFORM_W, refs))",
        "",
        "",
        "def _diffmean(data: dict, field: str, refs: tuple, min_periods: int = 20) -> pd.Series:",
        '    """(主 − 参与列) 的窗口均值, 有效天须 ≥ min_periods。"""',
        "    d = _w(data, field) - _w(data, refs[0])",
        "    return d.mean(axis=0).where(d.notna().sum(axis=0) >= min_periods)",
        "",
    ]
    mvar = lambda m: f'MX_{m.split("_1d_")[1].upper()}'
    for r, rf in zip(specs.itertuples(), refs):
        var = mvar(r.matrix)
        rvars = [mvar(x) for x in rf.split(",") if x]
        how = {"mean": f"{r.window} 日均值", "std": f"{r.window} 日样本标准差", "cv": f"{r.window} 日变异系数", "raw": "当日值",
               "cslogres": f"{r.window} 日均值后对参与列之和做截面对数回归的残差",
               "cslogres_reform": f"五段 {r.window} 日纯净换手的固定加权和 [拟合值]",
               "diffmean": f"(减去 {', '.join(v.removeprefix('MX_') for v in rvars)}) 的 {r.window} 日均值"}[r.stat]
        dirn = "正向 (越高越好)" if r.direction == "high" else "反向 (越低越好)"
        corr = "未核" if pd.isna(r.abs_corr) else f"{r.abs_corr:.3f}"
        desc = (f"通联 {r.kind} 复现 ({r.status}): {r.matrix.split('_1d_')[1].upper()} 的{how}; "
                f"对通联真值 |截面秩相关| {corr}; 方向: {dirn} [按本地 IC 符号]")
        lines += [
            "",
            f"class {camel(r.code)}(BaseFactor):",
            f'    """{r.cn} — {desc}"""',
            "",
            f'    factor_code = "{r.code}"',
            f'    factor_name = "{r.cn}"',
            '    author = "panyue"',
            '    version = "0.4.0"',
            f'    category = "{r.category}"',
            '    market = "CN_STOCK"',
            '    frequency = "D"',
            f'    description = "{desc}"',
            '    origin = "research_replication"',
            "",
            f"    dependencies = ({', '.join(f'Dependency({v}, window={int(r.window)})' for v in dict.fromkeys([var, *rvars]))},)",
            "",
            "    def calc(self, data: dict) -> pd.Series:",
            (f'        return _roll(data, {var}, "{r.stat}", {int(r.min_periods)})' if not rvars else
             f"        return _{r.stat}(data, {var}, ({', '.join(rvars)},), {int(r.min_periods)})"),
            "",
        ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    f = HERE / "factor.py"
    src = f.read_text(encoding="utf-8")
    head = src.split(MARK)[0].rstrip() + "\n\n\n"
    specs = pd.read_csv(HERE / "_factor_specs.csv")
    assert specs["code"].is_unique, specs["code"][specs["code"].duplicated()].tolist()
    f.write_text(head + gen(specs), encoding="utf-8")
    print("写出", f, len(specs), "个类 (另有尾盘 3 个)")
