"""科技域成员缺口修复后的 MAIN 延伸推断 (SPEC.4.42 追加 · 科技域成员缺口修复)。

tmt_pxs 的成员 2026-07-09 整日为空 (流通市值 matrix 空日), 另有 46 只 ST 股票自 2026-11-19 起在成员里 (建包时 ST matrix 只到 11-18)。
不重训、不改写 tmt_px / tmt_pxs: 派生包 tmt_pxs_r 换成员, r3_tech 2026 模型年检查点复制到 r3_tech_y2 后本机 CPU 重推。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/repair_tmt_main.py member   # 重建成员 → rounds/tmt_pxs_r/{cache/pack, inputs}
  python .../repair_tmt_main.py infer    # r3_tech_y2: 5 个种子对 tmt_pxs_r 推断 2026-01-05 ~ 12-02
  python .../repair_tmt_main.py check    # 一致性门
  python .../repair_tmt_main.py stitch    # r3_tech 2016–2025 + r3_tech_y2 2026 → rounds/r3_tech_e2
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_tmt_inputs as B  # noqa: E402
import export_r3_inputs as X  # noqa: E402

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
CFG, VAR = "h05_l20", "style6"
ORIG, NEW, FULL = "r3_tech_y", "r3_tech_y2", "r3_tech_e2"
PACK, PACK_R = "tmt_pxs", "tmt_pxs_r"
END, EMPTY_DAY, ST_FROM = "2026-12-02", pd.Timestamp("2026-07-09"), pd.Timestamp("2026-11-19")
EPS = 1e-5


def _pack(name: str) -> Path:
    return ROUNDS / name / "cache" / "pack"


def _train_r2():
    os.environ.update(PRISM_ROUND=NEW, PRISM_PACK_ROUND=PACK_R, PRISM_TRAIN_DOMAIN="科技")
    import train_r2 as R
    return R


def cmd_member(_a) -> None:
    src, dst = _pack(PACK), _pack(PACK_R)
    assert not dst.exists(), f"{dst} 已存在, 不覆盖"
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    dates, symbols = pd.to_datetime(meta["dates"]), meta["symbols"]
    old = np.load(src / "member.npy")
    uni = B.investable_ext().loc[:END]
    new = uni.reindex(index=dates, columns=symbols, fill_value=False).fillna(False).to_numpy(dtype=bool)
    assert new.shape == old.shape
    added, removed = new & ~old, old & ~new
    add_days = set(dates[added.any(axis=1)])
    assert add_days == {EMPTY_DAY}, f"新增行落在别的日期: {sorted(add_days)}"
    rem_rows = np.nonzero(removed.any(axis=1))[0]
    assert all(dates[i] >= ST_FROM for i in rem_rows), "移除行落在 11-19 之前"
    from quant_core.matrix import MatrixAdapter
    st = X._daily(MatrixAdapter(), "ricequant_cn_cs_st", X.START).reindex(index=dates, columns=symbols)
    if len(rem_rows):
        assert not (removed & st.isna().to_numpy())[rem_rows].any(), "有被移除的股票当日不是 ST"
    # 07-09 之前的每一天逐格相同
    before = dates < EMPTY_DAY
    assert np.array_equal(new[before], old[before]), "07-09 之前的成员变了"
    dst.mkdir(parents=True)
    for f in src.iterdir():
        if f.name not in ("member.npy", "meta.json"):
            (dst / f.name).symlink_to(os.path.relpath(f.resolve(), dst))
    np.save(dst / "member.npy", new)
    inp = ROUNDS / PACK_R / "inputs"
    inp.mkdir()
    pd.DataFrame(new, index=dates, columns=symbols).to_parquet(inp / "member_tmt_r.parquet")
    meta["round"] = PACK_R
    meta["member_file"] = str((inp / "member_tmt_r.parquet").relative_to(ROUNDS.parent))
    meta["derived_from"] = {"pack": PACK, "changed": ["member.npy", "meta.json"], "reason": "SPEC.4.42 科技域成员缺口修复"}
    (dst / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    j, k = dates.searchsorted(EMPTY_DAY), dates.searchsorted(ST_FROM)
    report = {"empty_day": str(EMPTY_DAY.date()), "added_on_empty_day": int(new[j].sum()),
              "st_removed_from": str(ST_FROM.date()), "st_removed_cells": int(removed.sum()),
              "st_removed_names": int(removed.any(axis=0).sum()), "members_last_day": [int(old[-1].sum()), int(new[-1].sum())],
              "unchanged_through": str(dates[dates < ST_FROM][-1].date())}
    (inp / "repair_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


def cmd_infer(_a) -> None:
    import torch
    R = _train_r2()
    dev = torch.device("cpu")
    src = ROUNDS / ORIG / "checkpoints" / CFG / VAR / "Y2026"
    ck, pr, _lg = R._dirs(CFG, VAR, 2026)
    for f in sorted(src.glob("*.pt")):
        if not (ck / f.name).exists():
            shutil.copy2(f, ck / f.name)
        assert hashlib.sha256(f.read_bytes()).hexdigest() == hashlib.sha256((ck / f.name).read_bytes()).hexdigest()
    rec = torch.load(ck / "stage1_s42.pt", map_location=dev, weights_only=False)
    gp = R.GpuPackR2(_pack(PACK_R), VAR, 5, 20, 2026, dev)
    for k in ("feature_median", "feature_scale", "prior_median", "prior_scale"):
        d = float(np.max(np.abs(np.asarray(gp.norm[k]) - np.asarray(rec["norm"][k])) / np.maximum(np.abs(rec["norm"][k]), 1e-12)))
        assert d < 1e-6, f"标准化统计量 {k} 与检查点不同: {d:.2e}"
    assert gp.norm["fit_rows"] == rec["norm"]["fit_rows"] and tuple(gp.segments["train"]) == tuple(rec["segments"]["train"]) \
        and tuple(gp.segments["valid"]) == tuple(rec["segments"]["valid"]), "拟合样本或训练 / 验证段不同"
    print(f"① 标准化统计量与检查点一致; 拟合 {gp.norm['fit_rows']} 行; 测试段 {gp.segments['test']}", flush=True)
    for s in range(5):
        if (pr / f"s{s}.json").exists():
            continue
        R.T1.seed_all(s)
        m2 = R.Stage2Predictor(gp.n_feat, gp.n_prior, seq_len=20, pred_len=20, feature_dropout=R.S2_FEATDROP,
                               **({"dropout": R.S2_DROPOUT} if R.S2_DROPOUT is not None else {})).to(dev)
        m2.load_stage1(rec["model"])
        ckpt = torch.load(ck / f"stage2_s{s}.pt", map_location=dev, weights_only=False)
        m2.load_state_dict(ckpt["model"])
        df = R.predict(m2, gp)
        R._atomic_parquet(df, pr / f"s{s}.parquet")
        ic = R.daily_rank_ic(df)
        R.T1.atomic_json({"seed": s, "best_epoch": ckpt.get("best_epoch"), "rank_ic": float(ic.mean()), "days": int(len(ic))},
                         pr / f"s{s}.json")
        print(f"种子 {s}: {len(df)} 行, RankIC {float(ic.mean()):.4f}", flush=True)
    assert R.ensemble_year(CFG, VAR, 2026)


def cmd_check(_a) -> None:
    ok = True
    old_e = pd.read_parquet(ROUNDS / ORIG / "preds" / CFG / VAR / "Y2026" / "ensemble.parquet")
    new_e = pd.read_parquet(ROUNDS / NEW / "preds" / CFG / VAR / "Y2026" / "ensemble.parquet")
    print(f"行: 原 {len(old_e)} ({old_e['date'].min().date()} ~ {old_e['date'].max().date()}, {old_e['date'].nunique()} 日); "
          f"新 {len(new_e)} ({new_e['date'].min().date()} ~ {new_e['date'].max().date()}, {new_e['date'].nunique()} 日)")
    for s in range(5):
        o = pd.read_parquet(ROUNDS / ORIG / "preds" / CFG / VAR / "Y2026" / f"s{s}.parquet").set_index(["date", "symbol"])
        n = pd.read_parquet(ROUNDS / NEW / "preds" / CFG / VAR / "Y2026" / f"s{s}.parquet").set_index(["date", "symbol"])
        add_d, rem_d = n.index.difference(o.index), o.index.difference(n.index)
        assert set(add_d.get_level_values(0)) <= {EMPTY_DAY} and (len(rem_d) == 0 or rem_d.get_level_values(0).min() >= ST_FROM)
        m = o.join(n, lsuffix="_o", rsuffix="_n", how="inner")
            # 码本相同的行 (11-18 及以前) 预测差
        same = m["code_o"] == m["code_n"]
        early = m.index.get_level_values(0) < ST_FROM
        d = (m["pred_o"] - m["pred_n"]).abs()
        mx = float(d[same & early].max())
        ok &= mx <= EPS
        print(f"种子 {s}: 07-09 新增 {len(add_d)} 行, 移除 {len(rem_d)} 行; 共有 {len(m)} 行, 其中 11-18 及以前 {int(early.sum())} 行, "
              f"码本相同 {int((same & early).sum())} 行最大差 {mx:.2e}, 码本翻转 {int((~same & early).sum())} 行")
    o = old_e.set_index(["date", "symbol"])["pred"].rename("o")
    n = new_e.set_index(["date", "symbol"])["pred"].rename("n")
    j = o.to_frame().join(n, how="inner").dropna()
    rc = j.groupby(level="date").apply(lambda g: g["o"].corr(g["n"], method="spearman"))
    early = rc[rc.index < ST_FROM]
    ok &= float(early.min()) >= 0.999
    month_end = j.index.get_level_values(0).to_series().groupby(j.index.get_level_values(0).to_period("M")).max().unique()
    hold = []
    for d in sorted(month_end):
        g = j.loc[d]
        a, b = set(g.nlargest(30, "o").index), set(g.nlargest(30, "n").index)
        hold.append((str(d.date()), len(a & b)))
    ok &= all(x[1] == 30 for x in hold if pd.Timestamp(x[0]) < ST_FROM)
    day = n.groupby(level="date").size()
    print(f"集成: 共有键 {len(j)}; 逐日秩相关 11-18 及以前最小 {float(early.min()):.5f} / 11-19 起最小 {float(rc[rc.index >= ST_FROM].min()):.5f}; "
          f"月末前 30 只重合 {hold}; 新 07-09 行数 {int(day.loc[EMPTY_DAY])}, 末日 {int(day.iloc[-1])}")
    print("一致性门:", "通过" if ok else "未通过 —— 停, 不组装")
    if not ok:
        raise SystemExit(1)


def cmd_stitch(_a) -> None:
    sp = Path("preds") / CFG / VAR
    old = pd.read_parquet(ROUNDS / "r3_tech" / sp / "oos_ensemble.parquet")
    new = pd.read_parquet(ROUNDS / NEW / "preds" / CFG / VAR / "Y2026" / "ensemble.parquet")
    assert json.loads((ROUNDS / NEW / "preds" / CFG / VAR / "Y2026" / "summary.json").read_text())["year"] == 2026
    df = pd.concat([old[old["date"].dt.year < 2026], new], ignore_index=True).sort_values(["date", "symbol"])
    assert sorted(df["date"].dt.year.unique()) == list(range(2016, 2027)) and not df.duplicated(["date", "symbol"]).any()
    out = ROUNDS / FULL / sp / "oos_ensemble.parquet"
    assert not out.exists(), f"{out} 已存在, 不覆盖"
    tmp = out.with_name(out.name + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(tmp, index=False)
    os.replace(tmp, out)
    print(f"→ {out.relative_to(ROUNDS)}: {len(df)} 行, {df['date'].min().date()} ~ {df['date'].max().date()}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["member", "infer", "check", "stitch"])
    a = ap.parse_args(argv)
    {"member": cmd_member, "infer": cmd_infer, "check": cmd_check, "stitch": cmd_stitch}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
