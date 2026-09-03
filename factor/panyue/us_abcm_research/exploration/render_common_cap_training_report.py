#!/usr/bin/env python3
"""Render US ABCM v0.3.30 training, inference and 20-group diagnostics as HTML."""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import io
import json
import math
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch


GROUP_MODES = ("hold_short", "hold_long")
GROUP_ARTIFACTS = (
    "group_nav",
    "group_returns",
    "long_short_nav",
    "long_short_returns",
    "turnover",
    "period_audit",
    "membership",
)


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"JSON object required: {path}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_epochs(path: Path) -> list[dict]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    if (
        not rows
        or [row.get("epoch") for row in rows]
        != list(range(1, len(rows) + 1))
    ):
        raise ValueError(f"epoch metrics empty or non-contiguous: {path}")
    if any(
        row.get("schema") != "aqh.us_abcm.epoch_metrics.v5"
        for row in rows
    ):
        raise ValueError(
            "v0.3.35 report requires epoch_metrics.v5; "
            "旧 v1/v2 字段语义为 10/20 窗口, 拒绝按新语义解析"
        )
    return rows


def number(value: object) -> float:
    return math.nan if value is None else float(value)


def fmt(value: object, digits: int = 6) -> str:
    value = number(value)
    return "—" if not np.isfinite(value) else f"{value:.{digits}f}"


def series(rows: list[dict], group: str, key: str) -> np.ndarray:
    return np.asarray(
        [number(row[group].get(key)) for row in rows],
        dtype=np.float64,
    )


def metric_mean(metrics: dict, key: str) -> float:
    return number(metrics.get(key, {}).get("mean"))


def figure_data(fig: plt.Figure) -> str:
    out = io.BytesIO()
    fig.savefig(out, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(out.getvalue()).decode("ascii")


def training_chart(rows: list[dict], best_epoch: int) -> str:
    epochs = np.arange(1, len(rows) + 1)
    fig, axes = plt.subplots(
        2, 2, figsize=(14, 9), constrained_layout=True
    )

    ax = axes[0, 0]
    ax.plot(
        epochs, series(rows, "train", "total"),
        label="train total", lw=2,
    )
    ax.plot(
        epochs, series(rows, "validation", "total"),
        label="validation total", lw=2,
    )
    ax.axvline(
        best_epoch, color="#dc2626", ls="--",
        label=f"best epoch {best_epoch}",
    )
    ax.set(title="Total loss", xlabel="epoch")
    ax.grid(alpha=.25)
    ax.legend()

    ax = axes[0, 1]
    for group, style in (("train", "-"), ("validation", "--")):
        for key, color in (
            ("mse", "#2563eb"),
            ("rsq", "#7c3aed"),
            ("orth", "#059669"),
        ):
            ax.plot(
                epochs, series(rows, group, key),
                ls=style, color=color, label=f"{group} {key}",
            )
    ax.axvline(best_epoch, color="#dc2626", ls=":")
    ax.set(title="Loss components", xlabel="epoch")
    ax.grid(alpha=.25)
    ax.legend(fontsize=8, ncol=2)

    loss_ax = axes[1, 0]
    metric_ax = loss_ax.twinx()
    loss_ax.plot(
        epochs, series(rows, "validation", "total"),
        color="#111827", label="validation total", lw=2,
    )
    loss_ax.plot(
        epochs, series(rows, "validation", "mse"),
        color="#6b7280", label="validation mse",
    )
    metric_ax.plot(
        epochs, series(rows, "validation", "faithful_r2"),
        color="#dc2626", label="log-cap weighted R2", lw=2,
    )
    metric_ax.plot(
        epochs, series(rows, "validation", "faithful_r2_equal"),
        color="#f59e0b", label="equal-weight R2",
    )
    metric_ax.plot(
        epochs, series(rows, "validation", "alpha_ic_long"),
        color="#0d9488", label="alpha IC_long",
    )
    loss_ax.axvline(best_epoch, color="#dc2626", ls=":")
    loss_ax.set(
        title="Validation: total/MSE vs R2/IC_long",
        xlabel="epoch", ylabel="loss",
    )
    metric_ax.set_ylabel("R2 / correlation")
    loss_ax.grid(alpha=.25)
    lines = loss_ax.get_lines()[:2] + metric_ax.get_lines()
    loss_ax.legend(
        lines, [line.get_label() for line in lines],
        fontsize=8, ncol=2,
    )

    ax = axes[1, 1]
    ax.plot(
        epochs, series(rows, "gradient", "preclip_mean"),
        label="grad mean",
    )
    ax.plot(
        epochs, series(rows, "gradient", "preclip_max"),
        label="grad max",
    )
    ax.plot(
        epochs, series(rows, "gradient", "clip_rate"),
        label="clip rate",
    )
    ax.axhline(
        15., color="#dc2626", ls="--", label="clip threshold 15"
    )
    ax.axvline(best_epoch, color="#dc2626", ls=":")
    ax.set(title="Gradient diagnostics", xlabel="epoch")
    ax.grid(alpha=.25)
    ax.legend(fontsize=8)
    return figure_data(fig)


def read_group_outputs(
        root: Path, diagnostic: dict, pack: dict,
) -> tuple[dict, dict[str, dict[str, pd.DataFrame]]]:
    summary_path = root / "summary.json"
    summary = read_json(summary_path)
    reference = diagnostic.get("group_diagnostics")
    if not isinstance(reference, dict):
        raise ValueError("diagnostic summary 缺 group_diagnostics")
    if reference.get("summary_sha256") != sha256_file(summary_path):
        raise ValueError("group summary SHA 与 diagnostic summary 不一致")
    expected = {
        # ★ 必须与 train_r1.DIAGNOSTIC_GROUP_SCHEMA_VERSION 同步升版 (已两次因漏改而失败):
        #   1 -> 2 (0.3.32 日历档改固定交易日档), 2 -> 3 (0.3.34 分组档与标签窗解耦),
        #   3 -> 4 (0.3.35 分组权重改等权, raw_weight 恒 1)
        "schema_version": 4,
        "artifact_kind": "research_group_diagnostic_non_serving",
        "formal_eligible": False,
        "model_year": int(diagnostic["model_year"]),
        "pack_sha256": pack["pack_sha256"],
        "score_sha256": diagnostic["selected_score_sha256"],
        "group_count": 20,
        "single_side_cost": 0.0015,
        "modes": list(GROUP_MODES),
    }
    for key, value in expected.items():
        if summary.get(key) != value:
            raise ValueError(
                f"group summary {key}={summary.get(key)!r} != {value!r}"
            )
    outputs: dict[str, dict[str, pd.DataFrame]] = {}
    for mode in GROUP_MODES:
        mode_meta = summary["mode_summaries"][mode]
        if set(mode_meta.get("files", {})) != set(GROUP_ARTIFACTS):
            raise ValueError(f"{mode} group files 字段漂移")
        mode_outputs: dict[str, pd.DataFrame] = {}
        for artifact in GROUP_ARTIFACTS:
            path = root / mode / f"{artifact}.parquet"
            if (
                not path.is_file()
                or path.stat().st_size == 0
                or sha256_file(path) != mode_meta["files"][artifact]
            ):
                raise ValueError(f"{mode}/{artifact} 缺失、为空或 SHA 漂移")
            mode_outputs[artifact] = pd.read_parquet(path)
        group_nav = mode_outputs["group_nav"]
        group_returns = mode_outputs["group_returns"]
        long_short_nav = mode_outputs["long_short_nav"]
        if list(group_nav.columns) != [
            f"G{index:02d}" for index in range(1, 21)
        ]:
            raise ValueError(f"{mode} group_nav 必须是 G01...G20")
        if not group_nav.index.equals(group_returns.index):
            raise ValueError(f"{mode} group NAV/return 日期轴不一致")
        if list(long_short_nav.columns) != [
            "long", "short", "long_short"
        ]:
            raise ValueError(f"{mode} long/short 列漂移")
        outputs[mode] = mode_outputs
    return summary, outputs


def group_chart(
        outputs: dict[str, dict[str, pd.DataFrame]],
) -> str:
    fig, axes = plt.subplots(
        2, 2, figsize=(15, 10), constrained_layout=True
    )
    mode_titles = {
        "hold_short": "Short-horizon hold",
        "hold_long": "Long-horizon hold",
    }
    colors = plt.cm.viridis(np.linspace(0.05, 0.95, 20))
    for row, mode in enumerate(GROUP_MODES):
        group_nav = outputs[mode]["group_nav"]
        long_short_nav = outputs[mode]["long_short_nav"]
        ax = axes[row, 0]
        for index, column in enumerate(group_nav.columns):
            edge = column in {"G01", "G20"}
            ax.plot(
                group_nav.index,
                group_nav[column],
                color=colors[index],
                lw=2.5 if edge else 1.0,
                alpha=1.0 if edge else .72,
                label=column,
            )
        ax.axhline(1.0, color="#64748b", lw=.8, ls=":")
        ax.set_title(f"{mode_titles[mode]} 20-group NAV")
        ax.grid(alpha=.2)
        ax.legend(fontsize=7, ncol=5)

        ax = axes[row, 1]
        for column, color in (
            ("long", "#15803d"),
            ("short", "#b91c1c"),
            ("long_short", "#1d4ed8"),
        ):
            ax.plot(
                long_short_nav.index,
                long_short_nav[column],
                label=column, color=color, lw=2,
            )
        ax.axhline(1.0, color="#64748b", lw=.8, ls=":")
        ax.set_title(f"{mode_titles[mode]} long / short / long-short")
        ax.grid(alpha=.2)
        ax.legend()
    return figure_data(fig)


def epoch_table(rows: list[dict], best_epoch: int) -> str:
    output = []
    for row in rows:
        epoch = int(row["epoch"])
        train = row["train"]
        val = row["validation"]
        grad = row["gradient"]
        early = row["early_stop"]
        klass = ' class="best"' if epoch == best_epoch else ""
        output.append(
            f"<tr{klass}><td>{epoch}</td>"
            f"<td>{fmt(train.get('total'))}</td>"
            f"<td>{fmt(val.get('total'))}</td>"
            f"<td>{fmt(val.get('mse'))}</td>"
            f"<td>{fmt(val.get('faithful_r2'))}</td>"
            f"<td>{fmt(val.get('faithful_r2_equal'))}</td>"
            f"<td>{fmt(val.get('alpha_ic_long'))}</td>"
            f"<td>{fmt(grad.get('preclip_mean'))}</td>"
            f"<td>{fmt(grad.get('clip_rate'))}</td>"
            f"<td>{early.get('patience')}</td></tr>"
        )
    return "".join(output)


def group_table(group_summary: dict) -> str:
    labels = {"hold_short": "短窗持有", "hold_long": "长窗持有"}
    rows = []
    for mode in GROUP_MODES:
        item = group_summary["mode_summaries"][mode]
        rows.append(
            f"<tr><td>{labels[mode]}</td>"
            f"<td>{item['signal_count']}</td>"
            f"<td>{item['eligible_count_min']}–"
            f"{item['eligible_count_max']}</td>"
            f"<td>{item['group_size_min']}–"
            f"{item['group_size_max']}</td>"
            f"<td>{fmt(item['final_group_nav']['G01'])}</td>"
            f"<td>{fmt(item['final_group_nav']['G20'])}</td>"
            f"<td>{fmt(item['g20_minus_g01_final_nav'])}</td>"
            f"<td>{fmt(item['final_long_nav'])}</td>"
            f"<td>{fmt(item['final_short_nav'])}</td>"
            f"<td>{fmt(item['final_long_short_nav'])}</td>"
            f"<td>{fmt(item['total_long_short_turnover'], 4)}</td>"
            f"<td>{fmt(item['unpriced_exit_weight_sum'], 4)}</td>"
            f"</tr>"
        )
    return "".join(rows)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(value, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def build(args: argparse.Namespace) -> tuple[str, dict]:
    rows = read_epochs(args.epoch_metrics)
    checkpoint = torch.load(
        args.checkpoint, map_location="cpu", weights_only=False
    )
    manifest = checkpoint["manifest"]
    diagnostic = read_json(args.diagnostic_summary)
    pack = read_json(args.pack_verification)
    group_summary, group_outputs = read_group_outputs(
        args.group_root, diagnostic, pack
    )
    env_text = (
        args.environment.read_text(encoding="utf-8", errors="replace")
        if args.environment and args.environment.is_file()
        else ""
    )

    best_epoch = int(manifest["best_epoch"])
    if not 1 <= best_epoch <= len(rows):
        raise ValueError(f"best epoch outside epoch metrics: {best_epoch}")
    first, best, last = rows[0], rows[best_epoch - 1], rows[-1]
    metrics = diagnostic["per_seed"][str(args.seed)]
    weighted_oos = metric_mean(metrics, "oos_r2")
    equal_oos = metric_mean(metrics, "oos_r2_equal_weight")
    ic_long_oos = metric_mean(metrics, "ic_long")
    stopped = (
        int(last["early_stop"]["patience"])
        >= int(last["early_stop"]["patience_limit"])
    )
    universe = pack.get("universe_audit", {})
    interval = pack.get("identity_interval_audit", {})
    mode_summaries = group_summary["mode_summaries"]
    short_hold = mode_summaries["hold_short"]
    long_hold = mode_summaries["hold_long"]
    limitations = [
        "证券身份来自 2026-08-31 当前快照，属于 NON_PIT 研究敏感性。",
        "CEAD 的 2014 FMP 坏价尚未修复；rank-CDF 限制其训练幅度，但不表示数据问题消失。",
        "分组净值是复权收盘价后验经济排序诊断：T+1 无价权重留现金，退出无价收益按 0 并逐期审计；它不是 RQAlpha 执行回测。",
        "仅 daily/2019/S1，不能证明 seed 稳定性，不得进入 serving/formal 或自动续训 2020。",
    ]
    summary = {
        "schema": "aqh.us_abcm.common_stock_logcap_training_report.v2",
        "status": "COMPLETE",
        "formal_eligible": False,
        "suite": "common_stock_logcap_r2_v0329",
        "candidate": "common_logcap_r2",
        "path": manifest["path"],
        "model_year": int(manifest["model_year"]),
        "seed": int(manifest["seed"]),
        "epochs_run": len(rows),
        "best_epoch": best_epoch,
        "stopped_by_patience": stopped,
        "best_weighted_val_r2": number(manifest["best_val_r2"]),
        "best_equal_weight_val_r2": number(
            best["validation"]["faithful_r2_equal"]
        ),
        "train_total_start": number(first["train"]["total"]),
        "train_total_end": number(last["train"]["total"]),
        "validation_total_start": number(
            first["validation"]["total"]
        ),
        "validation_total_end": number(last["validation"]["total"]),
        "diagnostic_oos_weighted_r2": weighted_oos,
        "diagnostic_oos_equal_r2": equal_oos,
        "diagnostic_oos_ic_long": ic_long_oos,
        "symbol_count": int(pack["symbol_count"]),
        "universe_audit": universe,
        "identity_interval_audit": interval,
        "pack_sha256": pack["pack_sha256"],
        "early_stop_policy": manifest["early_stop_policy"],
        "group_output_root": str(args.group_root),
        "group_diagnostics": group_summary,
        "limitations": limitations,
    }

    conclusion = (
        f"本轮共训练 {len(rows)} 个 epoch，最佳市值加权验证 R² "
        f"在第 {best_epoch} 轮（{fmt(manifest['best_val_r2'])}）。"
    )
    conclusion += (
        "随后连续 20 轮未刷新，按 patience=20 早停并恢复最佳权重。"
        if stopped else "本轮未由 patience=20 触发早停。"
    )
    conclusion += (
        "市值调整后仍是首轮最好，说明它没有消除后续验证解释力回落。"
        if best_epoch == 1
        else "市值调整后最佳点晚于首轮，说明早停曲线出现了可学习区间。"
    )
    group_conclusion = (
        "2019 费后分组结果："
        f"短窗持有 G20−G01 期末净值差 "
        f"{fmt(short_hold['g20_minus_g01_final_nav'])}、"
        f"多空净值 {fmt(short_hold['final_long_short_nav'])}；"
        f"长窗持有 G20−G01 期末净值差 "
        f"{fmt(long_hold['g20_minus_g01_final_nav'])}、"
        f"多空净值 {fmt(long_hold['final_long_short_nav'])}。"
        "这些数值用于判断 alpha 的经济排序，不替代正式交易回测。"
    )

    cards = (
        ("正股数量", pack["symbol_count"]),
        ("训练轮数", len(rows)),
        ("最佳 epoch", best_epoch),
        ("最佳加权 val R²", fmt(manifest["best_val_r2"])),
        (
            "最佳点等权 val R²",
            fmt(best["validation"]["faithful_r2_equal"]),
        ),
        ("2019 OOS 加权 R²", fmt(weighted_oos)),
        ("2019 OOS 等权 R²", fmt(equal_oos)),
        ("2019 OOS IC_long", fmt(ic_long_oos)),
        ("短窗多空期末净值", fmt(short_hold["final_long_short_nav"])),
        ("长窗多空期末净值", fmt(long_hold["final_long_short_nav"])),
    )
    cards_html = "".join(
        '<div class="card"><span>'
        f"{html.escape(str(key))}</span><strong>"
        f"{html.escape(str(value))}</strong></div>"
        for key, value in cards
    )
    limits_html = "".join(
        f"<li>{html.escape(item)}</li>" for item in limitations
    )
    source_items = [
        ("epoch metrics", args.epoch_metrics),
        ("checkpoint", args.checkpoint),
        ("diagnostic summary", args.diagnostic_summary),
        ("pack verification", args.pack_verification),
        ("group summary", args.group_root / "summary.json"),
    ]
    for mode in GROUP_MODES:
        for artifact in GROUP_ARTIFACTS:
            source_items.append((
                f"{mode} {artifact}",
                args.group_root / mode / f"{artifact}.parquet",
            ))
    source_html = "".join(
        f"<tr><td>{html.escape(label)}</td><td><code>"
        f"{html.escape(str(value))}</code></td></tr>"
        for label, value in source_items
    )
    env_html = (
        "<details><summary>远端环境与代码指纹</summary>"
        f"<pre>{html.escape(env_text)}</pre></details>"
        if env_text else ""
    )
    train_chart = training_chart(rows, best_epoch)
    groups_chart = group_chart(group_outputs)
    universe_json = html.escape(json.dumps(
        pack.get("universe_policy", {}),
        ensure_ascii=False, sort_keys=True,
    ))
    weighting_json = html.escape(json.dumps(
        pack.get("market_cap_weighting", {}),
        ensure_ascii=False, sort_keys=True,
    ))

    html_text = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>US ABCM 正股 + 市值早停 + 20 组报告</title>
<style>
:root{{--bg:#f4f6fb;--panel:#fff;--ink:#111827;--muted:#64748b;--line:#dbe3ef}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
main{{max-width:1500px;margin:auto;padding:28px}}
.sub{{color:var(--muted)}}
.cards{{display:grid;grid-template-columns:repeat(5,minmax(150px,1fr));gap:12px;margin:18px 0}}
.card,.panel{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;margin:15px 0;box-shadow:0 5px 18px #0f172a0b}}
.card{{margin:0}}.card span{{display:block;color:var(--muted);font-size:12px}}.card strong{{font-size:20px}}
.conclusion{{border-left:5px solid #b91c1c;font-size:16px}}
img{{width:100%}}
table{{border-collapse:collapse;width:100%}}
th,td{{padding:7px 9px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}}
tr.best{{background:#fef2f2;font-weight:650}}
.scroll{{overflow:auto;max-height:620px}}
code,pre{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
@media(max-width:1000px){{.cards{{grid-template-columns:repeat(2,1fr)}}main{{padding:14px}}}}
</style></head><body><main>
<h1>US ABCM：只保留正股 + 市值加权早停 + 2019 分组诊断</h1>
<div class="sub">daily · 2019 pre-roll · S1=990203 · 16α/16risk · 阿里云 RTX PRO 5000 · NON_PIT 研究诊断</div>
<div class="cards">{cards_html}</div>
<section class="panel conclusion"><h2>结论</h2>
<p>{html.escape(conclusion)}</p><p>{html.escape(group_conclusion)}</p></section>

<section class="panel"><h2>训练与验证曲线</h2>
<p>第三张图同时展示验证 total/MSE、市值加权 R²、原等权 R²和 alpha IC_long；只有市值加权 R²参与早停。</p>
<img alt="training curves" src="data:image/png;base64,{train_chart}"></section>

<section class="panel"><h2>2019 月度/周度 20 组与多空净值</h2>
<p>G01 为最低分、G20 为最高分；组内按信号日 log 相对市值加权，T+1 收盘建仓，单边费率 0.0015。</p>
<img alt="group and long-short curves" src="data:image/png;base64,{groups_chart}">
<div class="scroll"><table><thead><tr>
<th>频率</th><th>信号数</th><th>正股数范围</th><th>每组数量</th>
<th>G01 期末</th><th>G20 期末</th><th>G20−G01</th>
<th>多头</th><th>空头</th><th>多空</th><th>多空换手</th><th>无价退出权重累计</th>
</tr></thead><tbody>{group_table(group_summary)}</tbody></table></div></section>

<section class="panel"><h2>Loss 变化</h2><table><thead><tr>
<th>指标</th><th>epoch 1</th><th>best epoch</th><th>最后 epoch</th>
</tr></thead><tbody>
<tr><td>train total</td><td>{fmt(first['train']['total'])}</td><td>{fmt(best['train']['total'])}</td><td>{fmt(last['train']['total'])}</td></tr>
<tr><td>validation total</td><td>{fmt(first['validation']['total'])}</td><td>{fmt(best['validation']['total'])}</td><td>{fmt(last['validation']['total'])}</td></tr>
<tr><td>validation MSE</td><td>{fmt(first['validation']['mse'])}</td><td>{fmt(best['validation']['mse'])}</td><td>{fmt(last['validation']['mse'])}</td></tr>
<tr><td>log-cap weighted R²</td><td>{fmt(first['validation']['faithful_r2'])}</td><td>{fmt(best['validation']['faithful_r2'])}</td><td>{fmt(last['validation']['faithful_r2'])}</td></tr>
<tr><td>equal-weight R²</td><td>{fmt(first['validation']['faithful_r2_equal'])}</td><td>{fmt(best['validation']['faithful_r2_equal'])}</td><td>{fmt(last['validation']['faithful_r2_equal'])}</td></tr>
<tr><td>alpha IC_long</td><td>{fmt(first['validation']['alpha_ic_long'])}</td><td>{fmt(best['validation']['alpha_ic_long'])}</td><td>{fmt(last['validation']['alpha_ic_long'])}</td></tr>
</tbody></table></section>

<section class="panel"><h2>正股与市值口径</h2>
<p><code>{universe_json}</code></p><p><code>{weighting_json}</code></p>
<table><tbody>
<tr><td>输入价格轴</td><td>{universe.get('source_symbols','—')}</td></tr>
<tr><td>matrix 可建模池总数</td><td>{universe.get('pool_symbols_total','—')}</td></tr>
<tr><td>池外剔除</td><td>{universe.get('off_pool_dropped','—')}</td></tr>
<tr><td>universe 事实源</td><td>{universe.get('universe_source_matrix','—')}</td></tr>
<tr><td>最终 pack 正股</td><td>{pack['symbol_count']}</td></tr>
<tr><td>支持区间 stock-days</td><td>{interval.get('supported_stock_days','—')}</td></tr>
<tr><td>支持区间事实源</td><td>{interval.get('support_source_matrix','—')}</td></tr>
</tbody></table></section>

<section class="panel"><h2>逐 epoch 明细</h2><div class="scroll">
<table><thead><tr><th>epoch</th><th>train total</th><th>val total</th>
<th>val MSE</th><th>weighted R²</th><th>equal R²</th><th>IC_long</th>
<th>grad mean</th><th>clip rate</th><th>patience</th></tr></thead>
<tbody>{epoch_table(rows,best_epoch)}</tbody></table></div></section>

<section class="panel"><h2>限制与边界</h2><ul>{limits_html}</ul></section>
<section class="panel"><h2>可复核产物</h2>
<div class="scroll"><table><tbody>{source_html}</tbody></table></div>{env_html}</section>
</main></body></html>"""
    return html_text, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epoch-metrics", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--diagnostic-summary", type=Path, required=True)
    parser.add_argument("--group-root", type=Path, required=True)
    parser.add_argument("--pack-verification", type=Path, required=True)
    parser.add_argument("--environment", type=Path)
    parser.add_argument("--seed", type=int, default=990203)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    html_text, summary = build(args)
    atomic_text(args.output, html_text)
    atomic_text(
        args.output.with_suffix(".json"),
        json.dumps(
            summary, ensure_ascii=False, indent=2, sort_keys=True
        ) + "\n",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
