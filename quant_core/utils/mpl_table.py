"""matplotlib 统计表格通用渲染器 (strategy / factor charts 共用).

样式约定 (与 strategy Period Stats 表一致): 深蓝表头 + 高亮汇总行 + 斑马纹。
本模块只做渲染 — 指标计算留在各域 charts (因子 IC/覆盖 vs 策略换手/持仓语义不同)。
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HEADER_BG = "#2f5597"
HIGHLIGHT_BG = "#dce6f4"
ZEBRA_BG = "#f5f7fa"
EDGE = "#d9d9d9"


def render_stats_table(
    headers: list[str],
    cells: list[list[str]],
    path: Path,
    *,
    title: str,
    highlight_rows: tuple[int, ...] = (0,),
    fontsize: float = 10.5,
    fig_width: float = 13.5,
) -> bool:
    """渲染表格 PNG. highlight_rows 为 cells 内行号 (0-based, 如全区间汇总行)."""
    if not cells:
        return False
    fig_h = 0.62 + 0.42 * (len(cells) + 1)
    fig, ax = plt.subplots(figsize=(fig_width, fig_h))
    ax.axis("off")
    table = ax.table(cellText=cells, colLabels=headers, loc="center", cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(fontsize)
    table.scale(1.0, 1.55)
    for (row, _col), cell in table.get_celld().items():
        cell.set_edgecolor(EDGE)
        if row == 0:
            cell.set_facecolor(HEADER_BG)
            cell.set_text_props(color="white", fontweight="bold")
        elif (row - 1) in highlight_rows:
            cell.set_facecolor(HIGHLIGHT_BG)
            cell.set_text_props(fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor(ZEBRA_BG)
    ax.set_title(title, pad=14)
    try:
        fig.tight_layout()
    except Exception:
        pass
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True
