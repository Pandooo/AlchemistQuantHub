"""PRISM-VQ 特征消融 (SPEC.4.17): 输入特征 Alpha158 → 标准因子库的非 AI 因子 (起点 ≤ 2010-02-01, 共 415 个)。

两步:
  export (本地, 因子库只在本地): StateIndex 选因子 → 读 result 域分数 → 按 r2 训练包的日期 × 股票对齐, 前向填充
         (低频因子 / 停牌缺口 / 停更因子的尾部), 每个因子一个 parquet
         → rounds/r2_lib/inputs/factors/<CODE>.parquet + rounds/r2_lib/inputs/factor_list.csv
  build  (云端 quant01, 只需 numpy / pandas): 读因子面板 + r2 训练包 → 两个训练包
         rounds/r2_libraw/cache/pack   特征 = 原值
         rounds/r2_librank/cache/pack  特征 = 每日以当日沪深300 成分分布为尺子的百分位, (百分位 − 0.5) × 3.46
         标签 / 成分 / 首日下标 / 先验从 r2 训练包复制, 日期与股票逐一一致; 之后训练器照旧按模型年稳健标准化。
  build --variants cat (SPEC.4.18): r2 的 Alpha158 原值 + r2_librank 的因子库截面百分位直接拼接
         → rounds/r2_libcat/cache/pack (需先建好 r2_librank)。
  export-ai (本地, SPEC.4.20): AI 因子 (去同源副本、去沪深300 无数据者) 同法对齐 → rounds/r2_lib/inputs/ai_factors/ + ai_factor_list.csv
  build --variants ai (云端): r2_libcat 特征 ‖ AI 因子截面百分位 → rounds/r2_libai/cache/pack (起点前保持缺失, 由训练器逐年启用)。
  build --variants a158ai (云端, SPEC.4.21): r2 的 Alpha158 ‖ AI 因子截面百分位 → rounds/r2_a158ai/cache/pack。
  export-tl (本地, SPEC.4.23): 通联复现因子 (tonglian_factors 标准入库 255 个, 2020-01 起) 同法对齐 + 去同源副本
         → rounds/r2_lib/inputs/tl_factors/ + tl_factor_list.csv
  build --variants tl (云端): r2_libcat 特征 ‖ 通联因子截面百分位 → rounds/r2_libtl/cache/pack (起点前保持缺失, 由训练器逐年启用)。
  build --variants tlai (云端, SPEC.4.26): r2_libtl 特征 ‖ AI 因子截面百分位 → rounds/r2_libtlai/cache/pack (846 个);
         meta 写 feature_group (a158 / lib / tl / ai), 供训练器按组设启用门槛。

用法 (AQH 根目录):
    .venv/bin/python3 factor/panyue/prism_vq_research/exploration/build_pack_lib.py export
    ~/.venvs/aqh-cpu/bin/python factor/panyue/prism_vq_research/exploration/build_pack_lib.py build --workers 16
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
PROJECT = ROOT / "factor/panyue/prism_vq_research"
R2_PACK = PROJECT / "rounds/r2/cache/pack"
INPUTS = PROJECT / "rounds/r2_lib/inputs"
OUT_ROUNDS = {"raw": "r2_libraw", "rank": "r2_librank", "cat": "r2_libcat", "ai": "r2_libai", "a158ai": "r2_a158ai",
              "tl": "r2_libtl", "tlai": "r2_libtlai"}
AI_INCLUDE = re.compile(r"^(INTERNAL_AI_|REMOTE_HY_SCORES|REMOTE_GF_AGRU|REMOTE_GF_FTRANS9$|REMOTE_DF_TRA$|RNN_)")   # SPEC.4.20
TL_RESEARCH = "factor/panyue/tonglian_factors"                                                                  # SPEC.4.23
# 追加特征组: 选取规则 / 面板目录 / 清单名 (导出与组包共用)
GROUPS = {
    "ai": {"pick": lambda e: e["entity_code"].str.match(AI_INCLUDE), "dir": "ai_factors", "list": "ai_factor_list"},
    "tl": {"pick": lambda e: e["research_path"].astype(str).str.rstrip("/") == TL_RESEARCH, "dir": "tl_factors",
           "list": "tl_factor_list"},
}
DUP_DAYS = 240                           # 去同源副本: 抽样日数 (每对取两者在成分上都有 >30 个值的日子, 至少 20 天)
DUP_CORR = 0.995                         # 截面秩相关高于此视为同源副本, 只留止期最晚的一份
START_MAX = "2010-02-01"                 # 分数起点不晚于此日 (覆盖 2010-02-02 起的训练期)
AI_PATTERN = re.compile(r"INTERNAL_AI|RNN|GRU|LSTM|ABCM|DTLC|TRANSFORMER|_SCORES", re.I)   # 防御: AI 因子一律排除
RANK_SCALE = 3.46                        # 与标签截面秩同一尺度 (均匀分布标准差 1)


def _log(msg: str) -> None:
    print(f"[lib {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _r2_meta() -> dict:
    return json.loads((R2_PACK / "meta.json").read_text(encoding="utf-8"))


def _read_score(path: Path, symbols: list[str]) -> pd.DataFrame:
    """标准因子分数 (宽表 日期 × 股票; 日期列名 date 或 trade_dt), 只取训练包股票。"""
    import pyarrow.parquet as pq
    names = pq.ParquetFile(path).schema_arrow.names
    dcol = "date" if "date" in names else "trade_dt"
    tab = pq.read_table(path, columns=[dcol] + [s for s in symbols if s in names]).to_pandas()
    df = tab.set_index(dcol) if dcol in tab.columns else tab
    df.index = pd.to_datetime(df.index)
    return df[~df.index.duplicated(keep="last")].sort_index().astype("float64")


def select_factors() -> pd.DataFrame:
    from quant_core.state_index import query
    import pyarrow.parquet as pq
    ents = pd.DataFrame(query.list_entities(entity_type="factor_standard"))
    ents = ents[ents["lifecycle_state"] == "registered"]
    rows = []
    for _, e in ents.iterrows():
        p = ROOT / ".data/factor/result" / e["entity_code"].lower() / "score.parquet"
        if not p.exists() or AI_PATTERN.search(e["entity_code"]):
            continue
        names = pq.ParquetFile(p).schema_arrow.names
        dcol = "date" if "date" in names else "trade_dt"
        d = pd.to_datetime(pq.read_table(p, columns=[dcol]).column(dcol).to_pandas())
        if d.min() <= pd.Timestamp(START_MAX):
            rows.append({"code": e["entity_code"], "name": e["display_name"], "category": e["category"],
                         "origin": e["origin"], "start": d.min().date(), "end": d.max().date(),
                         "path": str(p.relative_to(ROOT))})
    return pd.DataFrame(rows).sort_values("code").reset_index(drop=True)


def cmd_export(a) -> int:
    meta = _r2_meta()
    dates, symbols = pd.DatetimeIndex(pd.to_datetime(meta["dates"])), meta["symbols"]
    sel = select_factors()
    _log(f"选出 {len(sel)} 个因子 (起点 ≤ {START_MAX}, 排除 AI); 训练包 {len(dates)} 日 × {len(symbols)} 股")
    if a.max_factors:
        sel = sel.head(a.max_factors)
    fdir = INPUTS / "factors"
    fdir.mkdir(parents=True, exist_ok=True)
    stats = []
    for i, r in sel.iterrows():
        out = fdir / f"{r['code']}.parquet"
        df = _read_score(ROOT / r["path"], symbols)
        aligned = df.reindex(df.index.union(dates)).ffill().reindex(index=dates, columns=symbols)
        aligned = aligned.astype("float32")
        tmp = out.with_suffix(".tmp")
        # 浮点日频值字典编码反而变大: 关字典 + 字节流拆分 + zstd 9, 日频因子约小 40% (上传走堡垒机 SFTP)
        aligned.to_parquet(tmp, compression="zstd", compression_level=9, use_byte_stream_split=True, use_dictionary=False)
        os.replace(tmp, out)
        stats.append({"code": r["code"], "src_last": str(df.index.max().date()),
                      "nan_share": float(aligned.isna().to_numpy().mean()), "mb": out.stat().st_size / 1e6})
        if i % 50 == 0:
            _log(f"{i + 1}/{len(sel)} {r['code']} ({stats[-1]['mb']:.1f} MB)")
    lst = sel.merge(pd.DataFrame(stats), on="code")
    lst.to_csv(INPUTS / "factor_list.csv", index=False, encoding="utf-8")
    _log(f"导出完成: {len(lst)} 个, 共 {lst['mb'].sum():.0f} MB; 源分数止于 2026-08-17 之前的 "
         f"{int((pd.to_datetime(lst['src_last']) < dates[-1]).sum())} 个 (停更后沿用末值, SPEC.4.17)")
    return 0


def _dup_map(codes: list[str], last: dict[str, str], slices: dict[str, np.ndarray], mem: np.ndarray) -> dict[str, str]:
    """同源副本: 抽样日上逐日截面秩相关 (成分股, 两两共同非缺失) 取均值 > DUP_CORR 视为副本, 留止期最晚的一份。
    按清单顺序逐对贪心 (已判为副本的不再参与), 与 SPEC.4.20 首版逐对抽样的判定规则相同, 只是相关矩阵一次算完。
    阈值附近的对随抽样日而变: AI 组 REMOTE_DF_TRA/INTERNAL_AI_TRA_PUBLIC 本抽样 0.993 (首版 60 日抽样 >0.995, 判副本);
    AI 清单沿用首版结果, 不重导。"""
    F = len(codes)
    acc, cnt = np.zeros((F, F)), np.zeros((F, F))
    for k in range(mem.shape[0]):
        x = np.stack([slices[c][k] for c in codes], axis=1)[mem[k]]          # [成分股, F]
        if x.shape[0] < 31:
            continue
        df = pd.DataFrame(x).rank()
        c = df.corr(min_periods=31).to_numpy()
        ok = ~np.isnan(c)
        acc[ok] += c[ok]
        cnt[ok] += 1
    corr = np.where(cnt >= 20, acc / np.maximum(cnt, 1), np.nan)
    dup_of: dict[str, str] = {}
    for i, c1 in enumerate(codes):
        for j in range(i + 1, F):
            c2 = codes[j]
            if c1 in dup_of or c2 in dup_of or not corr[i, j] > DUP_CORR:
                continue
            drop, keep = (c1, c2) if last[c1] < last[c2] else (c2, c1)
            dup_of[drop] = keep
    return dup_of


def cmd_export_group(a) -> int:
    """SPEC.4.20 (AI) / 4.23 (通联): 追加特征组导出 (对齐 / 前向填充同 export); 去掉沪深300 成分上全缺的与同源副本。"""
    from quant_core.state_index import query
    g = GROUPS[a.group]
    meta = _r2_meta()
    dates, symbols = pd.DatetimeIndex(pd.to_datetime(meta["dates"])), meta["symbols"]
    member = pd.read_parquet(ROOT / ".data/factor/result/research/panyue/prism_vq_priors/hs300_member.parquet")
    member = member.reindex(index=dates, columns=symbols).fillna(False).astype(bool).to_numpy()
    ents = pd.DataFrame(query.list_entities(entity_type="factor_standard"))
    ents = ents[(ents["lifecycle_state"] == "registered") & g["pick"](ents)]
    fdir = INPUTS / g["dir"]
    fdir.mkdir(parents=True, exist_ok=True)
    samp = np.sort(np.random.default_rng(0).choice(np.nonzero(member.sum(axis=1) > 30)[0], DUP_DAYS, replace=False))
    slices, rows = {}, []
    for k, (_, e) in enumerate(ents.sort_values("entity_code").iterrows()):
        path = ROOT / ".data/factor/result" / e["entity_code"].lower() / "score.parquet"
        if not path.exists():
            continue
        df = _read_score(path, symbols)
        aligned = df.reindex(df.index.union(dates)).ffill().reindex(index=dates, columns=symbols).astype("float32")
        x = aligned.to_numpy()
        on = (~np.isnan(x)) & member
        if not on.any():
            _log(f"{e['entity_code']}: 沪深300 成分上无数据, 不用")
            continue
        tmp = fdir / f"{e['entity_code']}.tmp"
        aligned.to_parquet(tmp, compression="zstd", compression_level=9, use_byte_stream_split=True, use_dictionary=False)
        os.replace(tmp, fdir / f"{e['entity_code']}.parquet")
        slices[e["entity_code"]] = x[samp]
        rows.append({"code": e["entity_code"], "name": e["display_name"], "origin": e["origin"],
                     "src_first": str(df.index.min().date()), "first_on_member": str(dates[on.any(axis=1).argmax()].date()),
                     "src_last": str(df.index.max().date()), "path": str(path.relative_to(ROOT)),
                     "nan_share_member": float(np.isnan(x[member]).mean())})
        if k % 50 == 0:
            _log(f"{a.group} {k + 1}/{len(ents)} {e['entity_code']}")
    lst = pd.DataFrame(rows)
    dup_of = _dup_map(list(lst["code"]), dict(zip(lst["code"], lst["src_last"])), slices, member[samp])
    lst["dup_of"] = lst["code"].map(dup_of)
    use = lst[lst["dup_of"].isna()].reset_index(drop=True)
    for code in dup_of:
        (fdir / f"{code}.parquet").unlink(missing_ok=True)
    lst.to_csv(INPUTS / f"{g['list']}_all.csv", index=False, encoding="utf-8")
    use.drop(columns=["dup_of"]).to_csv(INPUTS / f"{g['list']}.csv", index=False, encoding="utf-8")
    _log(f"{a.group}: 候选 {len(lst)} 个, 同源副本 {len(dup_of)} 个 ({dup_of}), 采用 {len(use)} 个")
    return 0


def _feature_groups(names: list[str]) -> list[str]:
    """SPEC.4.26: 每个特征所属组 (a158 = Alpha158 / lib = 因子库 415 / tl = 通联 / ai = AI 因子), 按各清单判定。"""
    sets = {"a158": set(_r2_meta()["feature_names"]), "lib": set(pd.read_csv(INPUTS / "factor_list.csv")["code"])}
    for g in ("tl", "ai"):
        f = INPUTS / f"{GROUPS[g]['list']}.csv"
        sets[g] = set(pd.read_csv(f)["code"]) if f.exists() else set()
    out = []
    for n in names:
        hit = [g for g, st in sets.items() if n in st]
        assert len(hit) == 1, f"{n} 组别不唯一: {hit}"
        out.append(hit[0])
    return out


def _build_ai(meta: dict, base: str = "cat", out_key: str = "ai", group: str = "ai") -> int:
    """SPEC.4.20 / 4.21 / 4.23: 底座特征 (cat = r2_libcat 的 573 个; r2 = Alpha158 158 个) ‖ 追加组 (AI / 通联) 截面百分位 (起点前保持缺失)。"""
    g = GROUPS[group]
    cat_pack = R2_PACK if base == "r2" else PROJECT / "rounds" / OUT_ROUNDS[base] / "cache" / "pack"
    cmeta = json.loads((cat_pack / "meta.json").read_text(encoding="utf-8"))
    assert cmeta["dates"] == meta["dates"] and cmeta["symbols"] == meta["symbols"]
    ai = pd.read_csv(INPUTS / f"{g['list']}.csv")
    D, S = len(meta["dates"]), len(meta["symbols"])
    t0 = time.time()
    raw = np.empty((D, S, len(ai)), dtype=np.float32)
    for j, code in enumerate(ai["code"]):
        df = pd.read_parquet(INPUTS / g["dir"] / f"{code}.parquet")
        assert [str(x.date()) for x in df.index] == meta["dates"] and list(df.columns) == meta["symbols"], code
        raw[:, :, j] = df.to_numpy(dtype=np.float32)
    member = np.load(R2_PACK / "member.npy")
    _, _, rk = _rank_block((0, D, raw, member))
    m = member[:, :, None] & ~np.isnan(rk)
    _log(f"{group} 因子 {len(ai)} 个截面百分位 {time.time() - t0:.0f}s: 成分股均值 {rk[m].mean():+.4f} 范围 [{rk[m].min():.3f}, {rk[m].max():.3f}]")
    base = np.load(cat_pack / "feat_raw.npy", mmap_mode="r")
    arr = np.concatenate([np.asarray(base, dtype=np.float32), rk], axis=2)
    out = PROJECT / "rounds" / OUT_ROUNDS[out_key] / "cache" / "pack"
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "feat_raw.tmp.npy", arr)
    os.replace(out / "feat_raw.tmp.npy", out / "feat_raw.npy")
    for name in ("labels.npy", "member.npy", "first_idx.npy", *sorted(x.name for x in R2_PACK.glob("prior_raw_*.npy"))):
        shutil.copyfile(R2_PACK / name, out / name)
    m2 = dict(cmeta)
    names = list(cmeta["feature_names"]) + list(ai["code"])
    m2.update(round=OUT_ROUNDS[out_key], feature_names=names, feature_group=_feature_groups(names),
              feature_source=cmeta.get("feature_source", "alpha158 (r2)") + f" + {group} factors cs_pct (SPEC.4.20/4.21/4.23)",
              **{f"{group}_feature_list_csv": str((INPUTS / f"{g['list']}.csv").relative_to(ROOT))},
              base_pack=str(cat_pack.relative_to(PROJECT)), built_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    (out / "meta.json.tmp").write_text(json.dumps(m2, ensure_ascii=False), encoding="utf-8")
    os.replace(out / "meta.json.tmp", out / "meta.json")
    _log(f"{OUT_ROUNDS[out_key]} 训练包完成 → {out} ({arr.shape[2]} 个特征)")
    return 0


def _rank_block(args) -> tuple[int, int, np.ndarray]:
    """[d0, d1) 日的截面百分位: 以当日成分 (非缺失) 的分布为尺子, 并列取中; 尺子少于 2 只时为缺失。"""
    d0, d1, feat, member = args
    out = np.full(feat[d0:d1].shape, np.nan, dtype=np.float32)
    for k, d in enumerate(range(d0, d1)):
        x = feat[d]                                   # [S, F]
        for f in range(x.shape[1]):
            col = x[:, f]
            ref = np.sort(col[member[d] & ~np.isnan(col)])
            if len(ref) < 2:
                continue
            ok = ~np.isnan(col)
            q = col[ok]
            pct = (np.searchsorted(ref, q, "left") + np.searchsorted(ref, q, "right")) / (2.0 * len(ref))
            out[k, ok, f] = ((pct - 0.5) * RANK_SCALE).astype(np.float32)
    return d0, d1, out


def _build_cat(meta: dict, lst: pd.DataFrame) -> int:
    """SPEC.4.18: 特征层合成 = Alpha158 原值 (r2 训练包) ‖ 因子库截面百分位 (r2_librank 训练包), 沿特征维拼接。"""
    rank_pack = PROJECT / "rounds" / OUT_ROUNDS["rank"] / "cache" / "pack"
    rmeta = json.loads((rank_pack / "meta.json").read_text(encoding="utf-8"))
    assert rmeta["dates"] == meta["dates"] and rmeta["symbols"] == meta["symbols"], "r2_librank 与 r2 训练包日期/股票不一致"
    assert rmeta["feature_names"] == list(lst["code"]), "r2_librank 的因子顺序与清单不一致"
    t0 = time.time()
    a158 = np.load(R2_PACK / "feat_raw.npy", mmap_mode="r")
    lib = np.load(rank_pack / "feat_raw.npy", mmap_mode="r")
    assert a158.shape[:2] == lib.shape[:2] and a158.shape[2] == len(meta["feature_names"])
    arr = np.concatenate([np.asarray(a158, dtype=np.float32), np.asarray(lib, dtype=np.float32)], axis=2)
    _log(f"拼接 Alpha158 {a158.shape[2]} + 因子库 {lib.shape[2]} = {arr.shape[2]} 个特征 ({arr.nbytes / 2**30:.1f} GiB) {time.time() - t0:.0f}s")
    out = PROJECT / "rounds" / OUT_ROUNDS["cat"] / "cache" / "pack"
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "feat_raw.tmp.npy", arr)
    os.replace(out / "feat_raw.tmp.npy", out / "feat_raw.npy")
    for name in ("labels.npy", "member.npy", "first_idx.npy", *sorted(x.name for x in R2_PACK.glob("prior_raw_*.npy"))):
        shutil.copyfile(R2_PACK / name, out / name)
    m2 = dict(meta)
    m2.update(round=OUT_ROUNDS["cat"], feature_names=list(meta["feature_names"]) + list(lst["code"]),
              feature_source="alpha158 (r2) + factor_standard cs_pct (r2_librank), SPEC.4.18",
              feature_transform="alpha158 raw | cs_pct_vs_member_x3.46", feature_ffill=True,
              feature_list_csv=str((INPUTS / "factor_list.csv").relative_to(ROOT)),
              base_pack="rounds/r2/cache/pack + rounds/r2_librank/cache/pack", built_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    (out / "meta.json.tmp").write_text(json.dumps(m2, ensure_ascii=False), encoding="utf-8")
    os.replace(out / "meta.json.tmp", out / "meta.json")
    _log(f"{OUT_ROUNDS['cat']} 训练包完成 → {out}")
    return 0


def cmd_build(a) -> int:
    meta = _r2_meta()
    dates, symbols = meta["dates"], meta["symbols"]
    lst = pd.read_csv(INPUTS / "factor_list.csv")
    if a.variants == ["cat"]:
        return _build_cat(meta, lst)
    if a.variants == ["ai"]:
        return _build_ai(meta)
    if a.variants == ["a158ai"]:
        return _build_ai(meta, base="r2", out_key="a158ai")
    if a.variants == ["tl"]:
        return _build_ai(meta, base="cat", out_key="tl", group="tl")
    if a.variants == ["tlai"]:
        return _build_ai(meta, base="tl", out_key="tlai", group="ai")
    assert not {"cat", "ai", "a158ai", "tl", "tlai"} & set(a.variants), "cat / ai / a158ai / tl / tlai 需单独构建"
    D, S, F = len(dates), len(symbols), len(lst)
    t0 = time.time()
    feat = np.empty((D, S, F), dtype=np.float32)
    for j, code in enumerate(lst["code"]):
        df = pd.read_parquet(INPUTS / "factors" / f"{code}.parquet")
        assert [str(x.date()) for x in df.index] == dates and list(df.columns) == symbols, f"{code} 日期/股票与 r2 训练包不一致"
        feat[:, :, j] = df.to_numpy(dtype=np.float32)
    _log(f"因子面板载入 {D}×{S}×{F} ({feat.nbytes / 2**30:.1f} GiB) {time.time() - t0:.0f}s; 缺失占比 {np.isnan(feat).mean():.2%}")
    member = np.load(R2_PACK / "member.npy")
    assert member.shape == (D, S)

    variants = a.variants
    for v in variants:
        out = PROJECT / "rounds" / OUT_ROUNDS[v] / "cache" / "pack"
        out.mkdir(parents=True, exist_ok=True)
        if v == "raw":
            arr = feat
        else:
            t1 = time.time()
            arr = np.full_like(feat, np.nan)
            step = max(1, D // (a.workers * 4))
            jobs = [(i, min(D, i + step), feat, member) for i in range(0, D, step)]
            if a.workers > 1:
                import multiprocessing as mp
                with mp.get_context("fork").Pool(a.workers) as pool:
                    for d0, d1, blk in pool.imap_unordered(_rank_block, jobs):
                        arr[d0:d1] = blk
            else:
                for j in jobs:
                    d0, d1, blk = _rank_block(j)
                    arr[d0:d1] = blk
            # 抽查: 成分股的百分位均值应≈0、落在 ±1.73 内
            m = member[:, :, None] & ~np.isnan(arr)
            vals = arr[m]
            _log(f"截面百分位 {time.time() - t1:.0f}s: 成分股均值 {vals.mean():+.4f} 范围 [{vals.min():.3f}, {vals.max():.3f}]")
        tmp = out / "feat_raw.tmp.npy"
        np.save(tmp, arr)
        os.replace(tmp, out / "feat_raw.npy")
        for name in ("labels.npy", "member.npy", "first_idx.npy", *sorted(x.name for x in R2_PACK.glob("prior_raw_*.npy"))):
            shutil.copyfile(R2_PACK / name, out / name)
        m2 = dict(meta)
        m2.update(round=OUT_ROUNDS[v], feature_names=list(lst["code"]), feature_source="factor_standard (SPEC.4.17)",
                  feature_transform=("raw" if v == "raw" else "cs_pct_vs_member_x3.46"), feature_ffill=True,
                  feature_list_csv=str((INPUTS / "factor_list.csv").relative_to(ROOT)), base_pack="rounds/r2/cache/pack",
                  built_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        (out / "meta.json.tmp").write_text(json.dumps(m2, ensure_ascii=False), encoding="utf-8")
        os.replace(out / "meta.json.tmp", out / "meta.json")
        _log(f"{OUT_ROUNDS[v]} 训练包完成 → {out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--max-factors", type=int, default=0, help="冒烟: 只导出前 N 个")
    b = sub.add_parser("build")
    b.add_argument("--variants", nargs="+", default=["raw", "rank"], choices=["raw", "rank", "cat", "ai", "a158ai", "tl", "tlai"])
    b.add_argument("--workers", type=int, default=8)
    sub.add_parser("export-ai").set_defaults(group="ai")
    sub.add_parser("export-tl").set_defaults(group="tl")
    a = ap.parse_args(argv)
    return {"export": cmd_export, "build": cmd_build, "export-ai": cmd_export_group, "export-tl": cmd_export_group}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
