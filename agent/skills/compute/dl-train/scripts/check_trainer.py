#!/usr/bin/env python3
"""Static gate for a PyTorch trainer: resume protection, GPU-resident data and completion markers.

Usage: python check_trainer.py <train_*.py> [<train_*.py> ...]
Exit code 0 = no FAIL (WARN allowed), 1 = at least one FAIL. Heuristics only; read the flagged lines.
"""
import re
import sys
from pathlib import Path


def functions(source: str) -> dict[str, str]:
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
    funcs = functions(src)
    names = list(funcs)
    code = re.sub(r"#.*", "", src)
    res = []

    def add(level, rule, detail):
        res.append((level, rule, detail))

    delegates = bool(re.search(r"\b\w+\.fit\(", code)) and "def fit(" not in src
    resume = re.search(r"([\w\.]+\.resume\.pt|\w*resume\w*\.pt)", code)
    atomic = len(re.findall(r"os\.replace\(", code))
    rng = all(k in code for k in ("torch.get_rng_state", "torch.set_rng_state"))
    if delegates:
        add("PASS", "ep 级中继", "训练循环来自导入的训练器 (已对那个文件单独检查)")
    elif resume and atomic and rng:
        add("PASS", "ep 级中继", f"断点文件 {resume.group(1)}; 原子替换 {atomic} 处; 含随机数状态")
    elif resume and atomic:
        add("WARN", "ep 级中继", "有断点与原子写入, 但未保存 / 恢复随机数状态 (续训后数据顺序与丢弃不可复现)")
    else:
        add("FAIL", "ep 级中继", "未找到 .resume.pt + os.replace 的逐轮断点")

    if delegates or re.search(r"load_state_dict\([^)]*resume|resume[^\n]*load_state_dict", code) or (resume and "resume.exists()" in code):
        add("PASS", "续训优先", "启动时检测断点")
    else:
        add("FAIL", "续训优先", "未看到启动时检测断点")

    unlink = re.search(r"resume[^\n]{0,40}unlink\(|unlink\([^\n]{0,40}resume", code)
    add("PASS" if (unlink or delegates) else "WARN", "正式检查点后删断点", "找到" if unlink else "未找到 (断点残留会让已完成的任务被误判为未完成)")

    seeds = [k for k in ("torch.manual_seed", "np.random.seed", "torch.cuda.manual_seed_all") if k in code]
    if "seed_all(" in code:
        seeds += ["seed_all"]
    n_seeds = len(set(seeds))
    add("PASS" if n_seeds >= 3 else "FAIL" if not seeds else "WARN", "种子固定", f"{n_seeds}/3")

    resident = len(re.findall(r"\.to\((?:self\.)?dev(?:ice)?\)", code))
    add("PASS" if resident >= 2 else "FAIL", "数据常驻 GPU", f"to(device) {resident} 处")
    batch_src = "\n".join(v for k, v in funcs.items() if k in ("batch", "_batch_gpu", "batch_gpu", "gather"))
    leaks = re.findall(r"torch\.from_numpy|\.cpu\(\)|\.numpy\(\)|pd\.", batch_src)
    add("PASS" if batch_src and not leaks else "WARN" if not batch_src else "FAIL", "取样不走主机",
        "取样函数内无主机 / 显存往返" if batch_src and not leaks else f"batch 内发现 {sorted(set(leaks))}")
    loop_src = next((v for k, v in funcs.items() if k in ("fit", "train_one", "train")), "")
    syncs = len(re.findall(r"\.cpu\(\)|\.item\(\)|float\(", loop_src))
    add("PASS" if syncs <= 6 else "WARN", "每轮只同步一次", f"训练循环内 .cpu()/.item()/float() 共 {syncs} 处" if loop_src else "本文件不含训练循环 (由导入的训练器负责)")
    if re.search(r"autocast|bfloat16|float16", code) and not re.search(r"float32", code):
        add("WARN", "精度", "使用低精度或 autocast: 须与 float32 基准逐值对账")
    loop = re.search(r"for\s+\w+\s+in\s+(?:range\(.*\)|order|\w+):\s*\n(?:.*\n){0,6}?.*\.backward\(\)", code)
    in_loop = loop and re.search(r"torch\.from_numpy|\.to\((?:self\.)?dev(?:ice)?\)|\.cpu\(\)|\.item\(\)", loop.group(0))
    add("FAIL" if in_loop else "PASS", "训练步内无搬运 / 同步", "训练步内发现主机搬运或同步" if in_loop else "未发现")
    if "clip_grad_norm_" in code:
        add("PASS", "梯度裁剪", "已设置")
    has_norm = bool(re.search(r"[\'\"]norm[\'\"]\s*:", code))
    add("PASS" if has_norm else "WARN", "检查点带标准化统计量", "检查点含标准化统计量 (供重放核对)" if has_norm else "未找到 norm 字段")

    parquet = [m.start() for m in re.finditer(r"to_parquet\(|_atomic_parquet\(", code)]
    marker = [m.start() for m in re.finditer(r"atomic_json\(|json\.dump\(", code)]
    if parquet and marker and max(marker) > max(parquet):
        add("PASS", "完成标志最后写", "json 标志写在预测文件之后")
    elif parquet and marker:
        add("WARN", "完成标志最后写", "存在早于预测文件写入的 json, 确认完成标志不是其中之一")
    else:
        add("WARN", "完成标志最后写", "未同时找到预测文件与 json 标志的写入")
    add("PASS" if "model.eval()" in code and "no_grad" in code else "FAIL", "预测关梯度", "eval + no_grad" if "no_grad" in code else "预测未用 no_grad")
    return res


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    failed = 0
    for name in sys.argv[1:]:
        path = Path(name)
        print(f"== {path.name}")
        for level, rule, detail in check(path):
            print(f"  [{level}] {rule}: {detail}")
            failed += level == "FAIL"
    print("RESULT", "FAIL" if failed else "PASS", f"({failed} 项不通过)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
