"""延伸模式的更新入口 (SPEC.4.30): 把风格轮动与增强组合按已定下的规则推进到最新。

前置: 风格子项目的延伸产物已生成 (style_index_monitor/exploration/live_update.py)。冻结样本的 rounds/ 不动, 本脚本产物落 live/rounds/。
  1. 因子月末排序分位缓存 —— 行追加 (live_factor_cache.py)。
  2. 全市场范围内的因子月度秩相关 (增强选因子用; 与第三步 r12 的「全市场」口径相同)。
  3. 重跑风格轮动 (r10) 与按验收标准定版的增强 (r16; 缓冲档沿用冻结样本定下的 0.25)。
  4. 验收: 冻结窗口内与冻结版逐期对比 (相关 ≥ 0.999, 年化差 ≤ 0.2 个百分点); 延伸月份单列。

用法 (项目根目录):
  STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/live_update.py [--keep-cache] [--check-only]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import port_lib as PL  # noqa: E402

assert PL.L.LIVE, "本脚本只在延伸模式下运行: 先设 STYLE_LIVE=1"
import enh_lib as EL  # noqa: E402

FROZEN = HERE.parent / "rounds"
LOGD = PL.ROUNDS / "logs"
ARGS = set(sys.argv[1:])
N_FROZEN = 198


def run(script):
    LOGD.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "STYLE_LIVE": "1", "PYTHONPATH": str(PL.L.ROOT)}
    t0 = time.time()
    with open(LOGD / (script[:-3] + ".log"), "w", encoding="utf-8") as fh:
        rc = subprocess.run([sys.executable, str(HERE / script)], cwd=str(PL.L.ROOT), env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
    print(f"[live] {script}: 返回码 {rc}, {time.time() - t0:.0f} 秒", flush=True)
    if rc != 0:
        raise SystemExit(f"{script} 失败, 见 {LOGD / (script[:-3] + '.log')}")


def domain_ic_all():
    out = PL.ROUNDS / "r12" / "results"
    out.mkdir(parents=True, exist_ok=True)
    C = PL.Ctx(); FA = EL.Factors()
    assert FA.T == C.T and FA.n == C.n, f"因子缓存 ({FA.T} 月 × {FA.n} 只) 与面板 ({C.T} × {C.n}) 不一致, 先重建缓存"
    np.savez_compressed(out / "domain_ic.npz", all=FA.domain_ic(C.U, C.RET))
    print("[live] 全市场因子月度秩相关已算", flush=True)


def compare(live: pd.DataFrame, frozen: pd.DataFrame) -> dict:
    """两份净值表 (行 = 期末日, 列 = 组合): 冻结窗口内逐期对数收益的相关与年化差。"""
    j = frozen.index.intersection(live.index); res = {}
    for c in frozen.columns:
        if c not in live.columns:
            res[c] = {"缺失": True}; continue
        a, b = np.log(live.loc[j, c].astype(float)).diff().dropna(), np.log(frozen.loc[j, c].astype(float)).diff().dropna()
        k = a.index.intersection(b.index)
        res[c] = {"相关": float(a[k].corr(b[k])), "年化差(百分点)": float((a[k].mean() - b[k].mean()) * 1200), "期数": int(len(k))}
    return res


def verify():
    out = {}
    lr, fr = pd.read_csv(PL.ROUNDS / "r10" / "results" / "rotation_nav.csv", index_col=0, parse_dates=True), pd.read_csv(FROZEN / "r10" / "results" / "rotation_nav.csv", index_col=0, parse_dates=True)
    le, fe = pd.read_csv(PL.ROUNDS / "r16" / "results" / "relative_nav.csv", index_col=0, parse_dates=True), pd.read_csv(FROZEN / "r16" / "results" / "relative_nav.csv", index_col=0, parse_dates=True)
    out["regression_rotation"], out["regression_enhance"] = compare(lr, fr), compare(le, fe)
    allv = [v for d in (out["regression_rotation"], out["regression_enhance"]) for v in d.values() if "相关" in v]
    out["pass_regression"] = bool(all(v["相关"] >= 0.999 and abs(v["年化差(百分点)"]) <= 0.2 for v in allv))
    out["worst"] = {"最低相关": float(min(v["相关"] for v in allv)), "最大年化差(百分点)": float(max(abs(v["年化差(百分点)"]) for v in allv))}
    # 延伸月份 (单列, 不与冻结样本合并)
    cut = fr.index[-1]
    ext_r = lr.loc[lr.index >= cut]
    out["rotation_ext"] = {"期末日": [str(d.date()) for d in ext_r.index[1:]], "累计收益%": {c: round(float((ext_r[c].iloc[-1] / ext_r[c].iloc[0] - 1) * 100), 2) for c in ext_r.columns}}
    ext_e = le.loc[le.index >= fe.index[-1]]
    keep = [c for c in le.columns if c.endswith("缓冲0.25") or c.startswith("组合|")]
    out["enhance_ext"] = {"期末日": [str(d.date()) for d in ext_e.index[1:]], "相对基准池的累计%": {c: round(float((ext_e[c].iloc[-1] / ext_e[c].iloc[0] - 1) * 100), 2) for c in keep},
                          "逐期相对%": {c: [round(float(x) * 100, 2) for x in ext_e[c].pct_change().dropna()] for c in keep}}
    (PL.ROUNDS / "update_log.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("pass_regression", "worst", "rotation_ext", "enhance_ext")}, ensure_ascii=False, indent=1, default=float))
    bad = {c: v for d in (out["regression_rotation"], out["regression_enhance"]) for c, v in d.items() if "相关" in v and (v["相关"] < 0.999 or abs(v["年化差(百分点)"]) > 0.2)}
    if bad:
        print("未达回归门槛的组合:", json.dumps(bad, ensure_ascii=False, default=float))


if __name__ == "__main__":
    if "--check-only" not in ARGS:
        if "--keep-cache" not in ARGS or not (EL.CACHE / "rank_f16.npy").exists():
            run("live_factor_cache.py")
        domain_ic_all()
        run("r10_style_rotation.py")
        run("r16_buffer_combo.py")
    verify()
    print("DONE")
