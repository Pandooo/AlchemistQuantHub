#!/usr/bin/env python3
"""bput —— 经堡垒机 pty 通道把文件送到阿里云资产机 (Linux 原生, 进程内驱动)。

为什么走 pty 而不是 scp/sftp
----------------------------
堡垒机每建一条新连接都要一次 MFA, 而 MFA 码只能由人手输 —— scp 传一次就要打断
用户一次。pty 通道在 login + mfa 之后已经认证过, 复用它零打扰。代价是数据必须
编码成"能安全打进终端的一行文本", 并受 pty 行长上限约束。

为什么直接 import 团队版 bastion 而不是 subprocess 调它
------------------------------------------------------
每块数据都要往远端跑一条命令。走 subprocess 的话每块要付一次 python 启动 (在
Windows 上还要再套一层 wsl.exe), 几百块就是几分钟纯开销。本脚本在 Linux 上直接
复用 bastion.py 的 FIFO 写入与哨兵等待逻辑, 每块只剩一次 FIFO 写 + 轮询。
**刻意不自己重写 pty 协议** —— 那才是真正的风险面。

三条硬约束 (都是踩出来的)
-------------------------
1. pty 行长上限 MAX_CANON≈4096, 超长**静默截断**且不报错 → 必须切块, 且
   块长 + 命令包装 < _LINE_BUDGET。
2. 数据刻意**不加引号**: base64 标准字母表 (A-Za-z0-9+/=) 在 shell 里没有一个
   特殊字符, 也不含前导 '-', 裸着传就少一层解析风险。
3. 静默截断是这条路唯一的风险点 → **强制 sha256 双向对账**, 不一致非零退出且
   不落地目标文件。

用法 (在 Linux / WSL 内)
------------------------
  # 多文件: 打 tar.gz 一次传完, 保留相对 repo 的路径结构
  python3 agent/skills/aliyun/aliyun-access/scripts/bput.py \
      quant_core/matrix/delta_archive.py tests/x.py --dest /lakebase/<user>/workspace/<project>

  # 单文件: 直传到远端绝对路径
  python3 .../bput.py logs/a.txt --to /lakebase/<user>/workspace/tmp/a.txt

  # 只算分块计划, 不连远端
  python3 .../bput.py <files> --dest /lakebase/<user>/workspace/x --dry-run

可选: --remote team · --run <rundir> · --chunk 3600 · --timeout 90
      --restart (忽略远端残留重传) · --keep-stage (保留远端暂存文件)

共享包使用 /tmp/aqh-team-access/<remote>，默认 remote=team。
不能把会话目录放到 /mnt 下；IPC 依赖原生文件系统的 FIFO。
上传须复用独立的 ecs 会话，不能向正运行 GPU/数据库 hub 的终端写入 shell 命令。
多文件 tar 相对当前工作目录保留路径；路径不在当前目录下时仅保留文件名。

退出码: 0 成功 · 2 会话不在 · 3 对账不一致 · 1 其它失败
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import os
import posixpath
import re
import sys
import tarfile
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
# scripts -> aliyuncs -> compute -> skills -> agent -> ROOT
ROOT = Path.cwd()

if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import bastion as tb                                    # noqa: E402  (同目录兄弟模块)
from bastion_session import alive, paths, read_pid      # noqa: E402

_LINE_BUDGET = 4000          # MAX_CANON≈4096, 留 96 字节余量
_SENTINEL_COST = 30          # bastion.run 会追加 `; echo "__AQH""_EOC__$?"` 与 CR
# 取值一律走 TAG=值 而不是从自由文本里捞数字/十六进制: 命令回显、shell 报错里
# 都可能带着暂存路径 (/tmp/aqh_bput_<hex>.b64), 裸正则会把路径里的字符当成结果。
# 实测踩过 (回环自测): 暂存不存在时报“远端残留 29 字符”, 29 是从路径 hex 里捞的。
_LEN_RE = re.compile(r"LEN=(\d+)")
_SHA_RE = re.compile(r"SHA=([0-9a-f]{64})")


def _say(msg: str = "", end: str = "\n") -> None:
    sys.stdout.write(msg + end)
    sys.stdout.flush()


# ── 会话 ────────────────────────────────────────────────────────

def _detect_rundir(remote: str, explicit: str) -> str | None:
    """按"哪个 daemon 活着"选 rundir, 而不是写死一个路径。"""
    cands = [explicit] if explicit else [f"/tmp/aqh-team-access/{remote}"]
    for c in cands:
        if c and alive(read_pid(paths(c))):
            return c
    return None


def _remote(rundir: str, shell_cmd: str, timeout: float = 90.0) -> tuple[int, str]:
    """在资产机跑一条命令, 返回 (远端退出码, 哨兵之前的输出)。

    复用 bastion 的 split-string 哨兵: 完整 token 只出现在输出里, 不会命中命令回显。
    """
    since = tb._log_size(rundir)
    tb._write_fifo(rundir, f"{shell_cmd}; {tb._EOC_EMIT}".encode() + b"\r")
    tb._wait(rundir, r"__AQH_EOC__\d+", timeout=timeout, since=since)
    new = tb._read_new(rundir, since)
    m = tb._EOC_RE.search(new)
    if not m:
        return 124, new
    body = new[: m.start()]
    # 丢掉命令回显首行。长命令的回显会折行, 但我们只在短命令上读输出。
    return int(m.group(1)), "\n".join(body.split("\n")[1:]).strip()


# ── 载荷构造 ────────────────────────────────────────────────────

def _arcname(p: Path) -> str:
    """tar 内路径: 落在 repo 内就用相对 repo 的路径, 否则退化为文件名。"""
    rp = p.resolve()
    try:
        return rp.relative_to(ROOT).as_posix()
    except ValueError:
        return rp.name


def _build_payload(opt) -> tuple[bytes, str, list[str]]:
    srcs = [Path(s) for s in opt.paths]
    missing = [str(s) for s in srcs if not s.is_file()]
    if missing:
        raise SystemExit(f"[bput] 不是文件或不存在: {', '.join(missing)}")
    if opt.to:
        if len(srcs) != 1:
            raise SystemExit("[bput] --to 只接受单个文件; 多文件请用 --dest")
        return srcs[0].read_bytes(), "raw", [srcs[0].name]

    buf = io.BytesIO()
    names: list[str] = []
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for s in sorted(srcs, key=str):
            arc = _arcname(s)
            names.append(arc)
            tf.add(s, arcname=arc)
    return buf.getvalue(), "tgz", names


def _chunk_size(opt, stage: str) -> int:
    overhead = len(f"printf %s  >> {stage}") + _SENTINEL_COST
    n = min(opt.chunk, _LINE_BUDGET - overhead)
    if n < 200:
        raise SystemExit(f"[bput] 远端暂存路径过长, 可用块长仅 {n} 字符")
    return n


# ── 传输 ────────────────────────────────────────────────────────

def _prefix_ok(rundir: str, stage: str, b64: str, have: int) -> bool:
    """远端已有的前 have 个字符是否真的是本次载荷的前缀 (续传的前提)。"""
    want = hashlib.sha256(b64[:have].encode("ascii")).hexdigest()
    rc, out = _remote(rundir, f"echo SHA=$(head -c {have} {stage} | sha256sum | cut -d' ' -f1)",
                      timeout=60)
    m = _SHA_RE.search(out)
    return rc == 0 and m is not None and m.group(1) == want


def _send_chunks(opt, rundir: str, stage: str, b64: str, step: int) -> int:
    total = len(b64)
    n_chunks = (total + step - 1) // step
    start = 0

    if opt.restart:
        _remote(rundir, f"rm -f {stage}", timeout=60)
    else:
        rc, out = _remote(rundir, f"echo LEN=$([ -f {stage} ] && wc -c < {stage} || echo 0)",
                          timeout=60)
        m = _LEN_RE.search(out)
        have = int(m.group(1)) if (rc == 0 and m) else 0
        if 0 < have < total and have % step == 0 and _prefix_ok(rundir, stage, b64, have):
            start = have
            _say(f"[bput] 续传: 远端已有 {have}/{total} 字符 "
                 f"({have // step}/{n_chunks} 块), 前缀校验通过")
        elif have:
            _say(f"[bput] 远端残留 {have} 字符对不上本次载荷, 清掉重传")
            _remote(rundir, f"rm -f {stage}", timeout=60)

    t0 = time.perf_counter()
    for i in range(start // step, n_chunks):
        piece = b64[i * step:(i + 1) * step]
        # 裸传: base64 字母表在 shell 里无特殊字符, 不加引号 → 少一层解析风险
        cmd = f"printf %s {piece} >> {stage}"
        for attempt in (1, 2):
            rc, out = _remote(rundir, cmd, timeout=opt.timeout)
            if rc == 0:
                break
            if attempt == 2:
                _say(f"\n[bput] 第 {i + 1}/{n_chunks} 块失败 (rc={rc})。已传部分保留在"
                     f"远端 {stage}, 重跑本命令可续传")
                _say(out[-500:])
                return 1
            time.sleep(1.0)
        el = time.perf_counter() - t0
        _say(f"\r[bput] 已传 {i + 1}/{n_chunks} 块  {el:.1f}s", end="")
    _say()
    return 0


def _verify_and_land(opt, rundir: str, stage: str, sha: str, total: int,
                     mode: str, names: list[str]) -> int:
    """先对账, 只有 sha 一致才落地 —— 静默截断是这条路唯一的风险点。"""
    blob = stage[:-4] + (".tgz" if mode == "tgz" else ".bin")
    rc, out = _remote(rundir, f"echo LEN=$(wc -c < {stage}); base64 -d {stage} > {blob} "
                              f"&& echo SHA=$(sha256sum {blob} | cut -d' ' -f1)", timeout=120)
    m_len, m_sha = _LEN_RE.search(out), _SHA_RE.search(out)
    got_len = int(m_len.group(1)) if m_len else -1
    got_sha = m_sha.group(1) if m_sha else ""
    _say(f"[bput] 远端 base64 {got_len} 字符 (本地 {total})")
    _say(f"[bput] 远端 sha256 {got_sha or '<无>'}")
    _say(f"[bput] 本地 sha256 {sha}")
    if rc != 0 or got_len != total or got_sha != sha:
        _say(f"[bput] X 对账不一致 —— 不落地。暂存保留在远端供排查: {stage} {blob}")
        return 3
    _say("[bput] OK 对账一致")

    if mode == "tgz":
        dest = opt.dest.rstrip("/") or "/"
        listing = " ".join(posixpath.join(dest, n) for n in names)
        rc, out = _remote(rundir, f"mkdir -p {dest} && tar xzf {blob} -C {dest} "
                                  f"&& ls -l {listing}", timeout=120)
    else:
        parent = posixpath.dirname(opt.to) or "/"
        rc, out = _remote(rundir, f"mkdir -p {parent} && mv {blob} {opt.to} "
                                  f"&& echo SHA=$(sha256sum {opt.to} | cut -d' ' -f1) "
                                  f"&& ls -l {opt.to}", timeout=120)
    if rc != 0:
        _say(f"[bput] 落地失败 (rc={rc}):\n{out[-800:]}")
        return 1
    _say(out)

    if not opt.keep_stage:
        _remote(rundir, f"rm -f {stage} {blob}", timeout=60)
    return 0


# ── main ────────────────────────────────────────────────────────

def main() -> int:
    if os.name == "nt":
        raise SystemExit(
            "[bput] 本脚本是 Linux 原生版 (直接驱动 pty FIFO), Windows 上跑不了。\n"
            "       使用共享包入口：py access.py put <文件> --to <本人已授权的远端路径>"
        )

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="本地文件 (可多个)")
    ap.add_argument("--dest", default="", help="远端目录 (多文件 tar 模式)")
    ap.add_argument("--to", default="", help="远端绝对文件路径 (单文件模式)")
    ap.add_argument("--remote", default="team")
    ap.add_argument("--run", default="", help="显式指定 rundir (默认自动探测)")
    ap.add_argument("--chunk", type=int, default=3600, help="每块 base64 字符数")
    ap.add_argument("--timeout", type=float, default=90.0, help="单块超时秒")
    ap.add_argument("--restart", action="store_true", help="忽略远端残留, 从头重传")
    ap.add_argument("--keep-stage", action="store_true", help="保留远端暂存文件")
    ap.add_argument("--dry-run", action="store_true", help="只算分块计划, 不连远端")
    opt = ap.parse_args()

    if not opt.dest and not opt.to:
        raise SystemExit("[bput] 必须给 --dest <远端目录> 或 --to <远端文件绝对路径>")
    if opt.dest and opt.to:
        raise SystemExit("[bput] --dest 与 --to 互斥")

    target = opt.to or opt.dest
    if not re.fullmatch(r"/[A-Za-z0-9._/-]+", target) or ".." in target.split("/") or target == "/":
        raise SystemExit("[bput] 远端路径须为无空格的绝对路径，不支持根目录或路径跳转")
    payload, mode, names = _build_payload(opt)
    sha = hashlib.sha256(payload).hexdigest()
    b64 = base64.b64encode(payload).decode("ascii")
    stage = f"/tmp/aqh_bput_{sha[:16]}.b64"
    step = _chunk_size(opt, stage)
    n_chunks = (len(b64) + step - 1) // step

    _say(f"[bput] 载荷 {mode}  {len(payload)}B -> base64 {len(b64)} 字符")
    _say(f"[bput] 成员 {len(names)} 个: {', '.join(names[:6])}"
         + (" ..." if len(names) > 6 else ""))
    _say(f"[bput] 块长 {step}  块数 {n_chunks}  暂存 {stage}")
    _say(f"[bput] 目标 {opt.to or opt.dest}")
    _say(f"[bput] sha256 {sha}")
    if opt.dry_run:
        _say("[bput] --dry-run: 不连远端, 到此为止")
        return 0

    rundir = _detect_rundir(opt.remote, opt.run)
    if rundir is None:
        _say(f"[bput] 找不到共享包会话 /tmp/aqh-team-access/{opt.remote}")
        _say("[bput] 先使用 access.py ecs connect / auth / select 建立本人资产机会话")
        return 2
    _say(f"[bput] rundir {rundir}")

    if _send_chunks(opt, rundir, stage, b64, step) != 0:
        return 1
    return _verify_and_land(opt, rundir, stage, sha, len(b64), mode, names)


if __name__ == "__main__":
    raise SystemExit(main())
