#!/usr/bin/env python3
"""Static engineering gate for GPU PyTorch trainers.

Checks resume-checkpoint safety, atomic writes, RNG state persistence,
GPU-resident sampling, minimal host syncs, and no_grad inference.

Usage:
    python check_trainer.py <train_script.py> [<train_script2.py> ...]

Exit code:
    0 = no FAIL (WARN allowed, inspect manually)
    1 = at least one FAIL (do not launch on GPU until fixed)
    2 = invalid arguments
"""
import re
import sys
from pathlib import Path


def extract_blocks(source: str) -> dict[str, str]:
    out, name, lines = {}, None, []
    for line in source.splitlines():
        m = re.match(r"\s*(?:def|class)\s+(\w+)", line)
        if m:
            if name:
                out[name] = "\n".join(lines)
            name, lines = m.group(1), [line]
        elif name:
            lines.append(line)
    if name:
        out[name] = "\n".join(lines)
    return out


def check(path: Path) -> list[tuple[str, str, str]]:
    src = path.read_text(encoding="utf-8")
    blocks = extract_blocks(src)
    code = re.sub(r"#.*", "", src)
    res: list[tuple[str, str, str]] = []

    def add(level: str, rule: str, detail: str) -> None:
        res.append((level, rule, detail))

    delegates = bool(re.search(r"\b\w+\.fit(?:_with_resume)?\(", code)) and "def fit" not in src
    resume = re.search(r"([\w\.]+\.resume\.pt|\w*resume\w*\.pt)", code)
    atomic = len(re.findall(r"os\.replace\(", code))
    rng = all(k in code for k in ("torch.get_rng_state", "torch.set_rng_state"))
    if delegates:
        add("PASS", "逐轮原子断点", "训练循环委托给导入模块（请对该训练器文件单独执行门禁检查）")
    elif resume and atomic and rng:
        add("PASS", "逐轮原子断点", f"断点模式 {resume.group(1)}；原子替换 {atomic} 处；已保存/恢复 RNG 状态")
    elif resume and atomic:
        add("WARN", "逐轮原子断点", "存在断点与原子替换，但未保存/恢复随机数状态（续训后打乱顺序与丢弃不可复现）")
    else:
        add("FAIL", "逐轮原子断点", "未检测到 .resume.pt 与 os.replace 原子断点保存")

    if delegates or re.search(r"load_state_dict\([^)]*resume|resume[^\n]*load_state_dict", code) or (
        resume and "resume" in code and ".exists()" in code
    ):
        add("PASS", "启动续训优先", "检测到启动时优先检查断点文件")
    else:
        add("FAIL", "启动续训优先", "未检测到启动时检查并恢复断点")

    unlink = re.search(r"resume[^\n]{0,40}unlink\(|unlink\([^\n]{0,40}resume", code)
    add(
        "PASS" if (unlink or delegates) else "WARN",
        "正式落盘后清断点",
        "已清理断点" if (unlink or delegates) else "未发现清理断点逻辑（残留断点会导致已完成任务被误判重跑）",
    )

    seeds = [k for k in ("torch.manual_seed", "np.random.seed", "torch.cuda.manual_seed_all") if k in code]
    if re.search(r"\bseed_(?:all|everything)\(", code):
        seeds.append("seed_helper")
    n_seeds = len(set(seeds))
    add("PASS" if n_seeds >= 3 else "FAIL" if not seeds else "WARN", "随机种子固定", f"命中 {n_seeds}/3 类")

    resident = len(re.findall(r"\.to\((?:self\.)?(?:dev(?:ice)?|model_device)\)", code))
    add("PASS" if resident >= 2 else "FAIL", "数据常驻 GPU", f"检测到 .to(device) {resident} 处")

    batch_src = "\n".join(
        v for k, v in blocks.items() if k in ("batch", "_batch_gpu", "batch_gpu", "get_batch", "sample_batch", "gather")
    )
    leaks = re.findall(r"torch\.from_numpy|\.cpu\(\)|\.numpy\(\)|pd\.", batch_src)
    add(
        "PASS" if batch_src and not leaks else "WARN" if not batch_src else "FAIL",
        "取样零主机往返",
        "取样函数内无主机/显存往返" if batch_src and not leaks else (
            "未识别标准命名取样函数（请人工确认取样在显存内完成）" if not batch_src else f"取样函数内发现主机操作 {sorted(set(leaks))}"
        ),
    )

    loop_src = next((v for k, v in blocks.items() if k in ("fit", "fit_with_resume", "train_one", "train_epoch", "train")), "")
    syncs = len(re.findall(r"\.cpu\(\)|\.item\(\)|float\(", loop_src))
    add(
        "PASS" if syncs <= 6 else "WARN",
        "每轮最少主机同步",
        f"训练循环内 .cpu()/.item()/float() 共 {syncs} 处" if loop_src else "本文件不含主训练循环（由导入模块负责）",
    )

    if re.search(r"autocast|bfloat16|float16", code) and not re.search(r"float32", code):
        add("WARN", "数值精度", "检测到低精度或 autocast：请与 float32 基准做逐值对账")

    loop = re.search(r"for\s+\w+\s+in\s+(?:range\(.*\)|order|\w+):\s*\n(?:.*\n){0,8}?.*\.backward\(\)", code)
    in_loop = loop and re.search(r"torch\.from_numpy|\.to\((?:self\.)?dev(?:ice)?\)|\.cpu\(\)|\.item\(\)", loop.group(0))
    add("FAIL" if in_loop else "PASS", "训练步内无搬运同步", "训练步内发现主机搬运或同步" if in_loop else "未发现")

    if "clip_grad_norm_" in code:
        add("PASS", "梯度裁剪", "已启用 clip_grad_norm_")

    has_norm = bool(re.search(r"['\"]norm['\"]\s*:", code))
    add(
        "PASS" if has_norm else "WARN",
        "检查点固化标准化统计量",
        "检查点含 norm 字段" if has_norm else "未找到 norm 字段（推理须使用训练期统计量，禁止重拟合）",
    )

    has_uni_gate = bool(
        re.search(r"min_listing_days|universe_rules|ipo365|label_masked_to_member", code)
    )
    add(
        "PASS" if has_uni_gate else "WARN",
        "标准股票池三项硬约束",
        "检测到标准股票池/新股365日门禁校验"
        if has_uni_gate
        else "未检测到 min_listing_days>=365 / universe_rules 校验（常规 A 股训练须在特征与标签中剔除停牌、ST 与上市不满 365 自然日新股）",
    )

    parquet = [m.start() for m in re.finditer(r"to_parquet\(|atomic_parquet\(|_atomic_parquet\(", code)]
    marker = [m.start() for m in re.finditer(r"atomic_json(?:_save)?\(|json\.dump\(", code)]
    if parquet and marker and max(marker) > max(parquet):
        add("PASS", "完成标志后置写入", "JSON 标志写在预测文件落盘之后")
    elif parquet and marker:
        add("WARN", "完成标志后置写入", "存在早于预测文件写入的 JSON，请确认最终完成标志在预测落盘之后")
    else:
        add("WARN", "完成标志后置写入", "未同时检测到预测数据与完成标志 JSON 的写入")

    add(
        "PASS" if ("model.eval()" in code and "no_grad" in code) else "FAIL",
        "推理关闭梯度",
        "已启用 model.eval() + no_grad" if ("model.eval()" in code and "no_grad" in code) else "推理路径缺少 model.eval() 或 no_grad",
    )
    return res


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    failed = 0
    for name in sys.argv[1:]:
        path = Path(name)
        if not path.is_file():
            print(f"== {name}\n  [FAIL] 文件存在性: 找不到文件 {path}")
            failed += 1
            continue
        print(f"== {path.name}")
        for level, rule, detail in check(path):
            print(f"  [{level}] {rule}: {detail}")
            failed += level == "FAIL"
    print("RESULT", "FAIL" if failed else "PASS", f"({failed} 项不通过)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
