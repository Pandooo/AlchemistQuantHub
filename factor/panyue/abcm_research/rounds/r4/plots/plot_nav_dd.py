"""Plot R4 vs R3 NAV and drawdown comparison charts for all 5 experiments."""
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from pathlib import Path

plt.rcParams['font.family'] = 'PingFang HK'
plt.rcParams['axes.unicode_minus'] = False

R4_COLOR = '#2563eb'
R3_COLOR = '#ea580c'
R4_ONLY_COLOR = '#7c3aed'
PLOT_DIR = Path(__file__).parent

df = pd.read_parquet(PLOT_DIR / 'nav_panels_combined.parquet')

experiments = {
    'daily': {'title': 'Daily 因子', 'has_r3': True},
    'intraday': {'title': 'Intraday 30min 因子', 'has_r3': True},
    'weekly_recut': {'title': 'Weekly 因子 (2026H1 重切)', 'has_r3': True},
    'long_tree': {'title': 'Long Tree (华源长 ensemble)', 'has_r3': True},
    'short_tree': {'title': 'Short Tree (华源短 ensemble, R4-only)', 'has_r3': False},
}


def get_col(exp, mode, version):
    for col in df.columns:
        parts = col.split('|')
        if parts[0] == exp and parts[2] == mode and version in parts[3]:
            return col
    return None


def compute_drawdown(nav):
    running_max = nav.expanding().max()
    return nav / running_max - 1.0


# === Individual experiment figures (4 fair_r4_r3 + 1 short) ===
for exp, info in experiments.items():
    has_r3 = info['has_r3']
    if has_r3:
        fig, axes = plt.subplots(2, 2, figsize=(16, 10), constrained_layout=True)
    else:
        fig, axes = plt.subplots(2, 2, figsize=(16, 10), constrained_layout=True)

    fig.suptitle(info['title'] + ' — R4 vs R3 对比', fontsize=16, fontweight='bold')

    for j, mode in enumerate(['monthly', 'weekly']):
        mode_label = '月度调仓' if mode == 'monthly' else '周度调仓'

        # NAV subplot (top row)
        ax_nav = axes[0, j]
        r4_col = get_col(exp, mode, 'r4')
        r4_nav = df[r4_col].dropna()
        ax_nav.plot(r4_nav.index, r4_nav.values, color=R4_COLOR, linewidth=1.2, label='R4 8x8', alpha=0.9)

        if has_r3:
            r3_col = get_col(exp, mode, 'r3')
            r3_nav = df[r3_col].dropna()
            ax_nav.plot(r3_nav.index, r3_nav.values, color=R3_COLOR, linewidth=1.2, label='R3 16x16', alpha=0.9)

        ax_nav.set_title(mode_label + ' — 净值', fontsize=12)
        ax_nav.set_ylabel('NAV')
        ax_nav.legend(loc='upper left', fontsize=9)
        ax_nav.grid(True, alpha=0.3)
        ax_nav.xaxis.set_major_locator(mdates.YearLocator())
        ax_nav.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))

        # Drawdown subplot (bottom row)
        ax_dd = axes[1, j]
        r4_dd = compute_drawdown(r4_nav)
        ax_dd.fill_between(r4_dd.index, r4_dd.values * 100, 0, color=R4_COLOR, alpha=0.3, label='R4 8x8 DD')
        ax_dd.plot(r4_dd.index, r4_dd.values * 100, color=R4_COLOR, linewidth=0.8)

        if has_r3:
            r3_dd = compute_drawdown(r3_nav)
            ax_dd.fill_between(r3_dd.index, r3_dd.values * 100, 0, color=R3_COLOR, alpha=0.2, label='R3 16x16 DD')
            ax_dd.plot(r3_dd.index, r3_dd.values * 100, color=R3_COLOR, linewidth=0.8)

        ax_dd.set_title(mode_label + ' — 回撤', fontsize=12)
        ax_dd.set_ylabel('Drawdown (%)')
        ax_dd.set_xlabel('日期')
        ax_dd.legend(loc='lower left', fontsize=9)
        ax_dd.grid(True, alpha=0.3)
        ax_dd.xaxis.set_major_locator(mdates.YearLocator())
        ax_dd.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))

    fig.savefig(PLOT_DIR / f'nav_dd_{exp}.png', dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'Saved: nav_dd_{exp}.png')

# === Summary comparison: all experiments weekly NAV normalized ===
fig, axes = plt.subplots(1, 2, figsize=(18, 7), constrained_layout=True)
fig.suptitle('全实验 R4 vs R3 周度/月度净值对比 (归一化)', fontsize=16, fontweight='bold')

for j, mode in enumerate(['monthly', 'weekly']):
    mode_label = '月度调仓' if mode == 'monthly' else '周度调仓'
    ax = axes[j]

    for exp, info in experiments.items():
        r4_col = get_col(exp, mode, 'r4')
        if r4_col is None:
            continue
        r4_nav = df[r4_col].dropna()
        r4_nav_norm = r4_nav / r4_nav.iloc[0]
        ax.plot(r4_nav_norm.index, r4_nav_norm.values, linewidth=1.5, label=f'{exp} R4', alpha=0.85)

        if info['has_r3']:
            r3_col = get_col(exp, mode, 'r3')
            if r3_col is None:
                continue
            r3_nav = df[r3_col].dropna()
            r3_nav_norm = r3_nav / r3_nav.iloc[0]
            ax.plot(r3_nav_norm.index, r3_nav_norm.values, linewidth=1.0, linestyle='--', label=f'{exp} R3', alpha=0.6)

    ax.set_title(mode_label, fontsize=13)
    ax.set_ylabel('Normalized NAV')
    ax.set_xlabel('日期')
    ax.legend(loc='upper left', fontsize=7, ncol=2)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))

fig.savefig(PLOT_DIR / 'summary_comparison.png', dpi=150, bbox_inches='tight')
plt.close(fig)
print('Saved: summary_comparison.png')

# === Drawdown summary: all experiments weekly drawdown ===
fig, axes = plt.subplots(1, 2, figsize=(18, 7), constrained_layout=True)
fig.suptitle('全实验 R4 vs R3 回撤对比', fontsize=16, fontweight='bold')

for j, mode in enumerate(['monthly', 'weekly']):
    mode_label = '月度调仓' if mode == 'monthly' else '周度调仓'
    ax = axes[j]

    for exp, info in experiments.items():
        r4_col = get_col(exp, mode, 'r4')
        if r4_col is None:
            continue
        r4_nav = df[r4_col].dropna()
        r4_dd = compute_drawdown(r4_nav) * 100
        ax.plot(r4_dd.index, r4_dd.values, linewidth=1.2, label=f'{exp} R4', alpha=0.85)

        if info['has_r3']:
            r3_col = get_col(exp, mode, 'r3')
            if r3_col is None:
                continue
            r3_nav = df[r3_col].dropna()
            r3_dd = compute_drawdown(r3_nav) * 100
            ax.plot(r3_dd.index, r3_dd.values, linewidth=1.0, linestyle='--', label=f'{exp} R3', alpha=0.6)

    ax.set_title(mode_label, fontsize=13)
    ax.set_ylabel('Drawdown (%)')
    ax.set_xlabel('日期')
    ax.legend(loc='lower left', fontsize=7, ncol=2)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))

fig.savefig(PLOT_DIR / 'summary_drawdown.png', dpi=150, bbox_inches='tight')
plt.close(fig)
print('Saved: summary_drawdown.png')

print('\nAll plots saved to:', PLOT_DIR)
