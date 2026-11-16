#!/usr/bin/env python3
"""绿联 NAS (UGREEN DXP) 内网数据池接入驱动 — 纯 stdlib。

职责: 发现 / 诊断 / 挂载 / 链接 NAS 上的 market 数据池, 让它以 raw 源形态接入 .data。
不负责: 数据加工 (level2 7z → parquet 由加工作业负责)、matrix 构建 (走 quant_core.matrix)。

设计要点 (踩过的坑, 勿回退):
  1. 判可达绝不用 ping / nc — 开着 TUN 代理时两者全是假阳性 (fake-ip 网段会 accept 连接并伪造 ICMP)。
     只信真实协议握手: smbutil view / curl --noproxy / SSH banner。
  2. curl 必须带 --noproxy '*' — 环境里的 HTTP_PROXY 会把内网请求发去代理, NO_PROXY 通常只含 localhost。
  3. 刚切换 Wi-Fi 时 ARP 表未填充, 同网段也会报 "No route to host"。判定前先广播 ping 填 ARP。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parents[5]

# 代理软件常用的 fake-ip 网段: 路由指向这里 = 探测结果不可信
FAKE_IP_PREFIXES = ("198.18.", "198.19.", "100.64.", "172.16.")
TUNNEL_IFACE_RE = re.compile(r"^(utun|ppp|ipsec|tun|tap)\d*$")

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "host": "192.168.31.127",
    "mdns_host": "dxp2800gt-7649.local",
    "lan_prefix": "192.168.31.",
    "share": "market",
    "username": "",
    "password": "",
    "web_port": 9999,
    "sftp_port": 22,
    # 池内分层 (share 内的相对路径) → .data 落点
    #
    # 两种接入形态, 按「数据有多重 / 要不要反复随机读」分:
    #   links — symlink 直挂 NAS。适合**又大又不常读**的原始归档 (level2 7z 近 5TB,
    #           搬回本地既放不下也没意义, 加工作业顺序读一遍就够)。
    #   sync  — rsync 到本地真实目录。适合**衍生高频 parquet** (2026-09-16 用户定):
    #           因子/回测要反复随机读, 走 SMB 每次都过网, 本地盘能快一个量级。
    "links": {
        # 保留: 老消费端仍按 .data/raw/ugreen 寻址 (2026-09-16 用户要求暂留)
        "derived": {"pool_subpath": "derived", "data_path": ".data/raw/ugreen"},
        "level2": {"pool_subpath": "level2_xianyu", "data_path": ".data/raw/level2_xianyu"},
        # MAC/深南静态图片资源 (45G, 9.1 万文件): Web 回放按需单文件读, 不做批量随机读
        "static": {"pool_subpath": "shennan/static", "data_path": ".data/static"},
    },
    "sync": {
        "derived": {"pool_subpath": "derived", "data_path": ".data/raw/derived"},
    },
    # 脚本自挂时的挂载点父目录 (无需 sudo; Finder 挂的 /Volumes/<share> 会被优先复用)
    "mount_root": "~/mnt",
}


# --------------------------------------------------------------------------- 配置


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict[str, Any]:
    """settings.yaml > settings.example.yaml > DEFAULTS, 再叠加 AQH__DATA_SOURCES__UGREEN__* 环境变量。"""
    cfg = dict(DEFAULTS)
    for name in ("settings.example.yaml", "settings.yaml"):
        path = PROJECT_ROOT / "config" / name
        if not path.exists():
            continue
        try:
            import yaml  # 项目依赖; 缺失时降级到 DEFAULTS

            loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # pragma: no cover - 配置损坏时不阻断诊断
            print(f"[warn] 读取 {path.name} 失败, 忽略: {exc}", file=sys.stderr)
            continue
        section = (loaded.get("data_sources") or {}).get("ugreen")
        if not isinstance(section, dict):
            # ★ 2026-09-16 实测: config/settings.yaml 的凭据块写成了 `data_source:`
            #   (单数), 而全仓消费端读的都是 `data_sources:` (复数) —— 于是整块 13 个源
            #   的凭据**一个都没生效**。表现是 rsync daemon 密码取不到, pull 静默退回
            #   SMB 挂载点, 实测 3.4 MB/s vs daemon 36 MB/s, 差 10.7 倍。
            #   这里只兜住 ugreen 这一段 (本脚本只读它), 不去改用户的配置文件。
            alt = (loaded.get("data_source") or {}).get("ugreen")
            if isinstance(alt, dict):
                print(f"[warn] {path.name}: 凭据块的键是 `data_source:` (单数), "
                      f"全仓读的是 `data_sources:` (复数)。本脚本已兜住 ugreen 段, "
                      f"但其余源的凭据仍然失效 —— 建议把该键改成复数。", file=sys.stderr)
                section = alt
        if isinstance(section, dict):
            cfg = _deep_merge(cfg, section)

    prefix = "AQH__DATA_SOURCES__UGREEN__"
    for env_key, env_val in os.environ.items():
        if not env_key.startswith(prefix):
            continue
        key = env_key[len(prefix) :].lower()
        if key in cfg and isinstance(cfg[key], bool):
            cfg[key] = env_val.strip().lower() in ("1", "true", "yes", "on")
        elif key in cfg and isinstance(cfg[key], int):
            try:
                cfg[key] = int(env_val)
            except ValueError:
                pass
        else:
            cfg[key] = env_val
    return cfg


# --------------------------------------------------------------------------- 底层探针


def _run(cmd: list[str], timeout: float = 8.0) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"


def local_lan_addr(lan_prefix: str) -> str | None:
    """本机是否持有目标网段的地址。"""
    _, out, _ = _run(["ifconfig"], timeout=5)
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("inet ") and lan_prefix in line:
            return line.split()[1]
    return None


def route_info(host_ip: str) -> dict[str, str]:
    _, out, _ = _run(["route", "-n", "get", host_ip], timeout=5)
    info: dict[str, str] = {}
    for line in out.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            k = k.strip()
            if k in ("gateway", "interface", "destination"):
                info[k] = v.strip()
    return info


def is_proxy_hijacked(route: dict[str, str]) -> bool:
    """路由被 TUN 代理接管 → ping/nc 全是假阳性。"""
    iface = route.get("interface", "")
    gw = route.get("gateway", "")
    if TUNNEL_IFACE_RE.match(iface):
        return True
    return any(gw.startswith(p) for p in FAKE_IP_PREFIXES)


def warm_arp(lan_prefix: str) -> None:
    """刚切 Wi-Fi 时 ARP 表为空会误报 No route to host — 广播一次填表。"""
    bcast = f"{lan_prefix}255"
    _run(["ping", "-c", "2", "-W", "500", bcast], timeout=6)


def resolve_mdns(mdns_host: str) -> str | None:
    _, out, _ = _run(["dscacheutil", "-q", "host", "-a", "name", mdns_host], timeout=6)
    for line in out.splitlines():
        if line.startswith("ip_address:"):
            return line.split(":", 1)[1].strip()
    return None


def probe_tcp(host: str, port: int, timeout: float = 3.0) -> dict[str, Any]:
    """TCP 握手 + banner。banner 是区分真连接与代理假连接的关键探针。"""
    result: dict[str, Any] = {"port": port, "connected": False, "banner": None, "error": None}
    try:
        s = socket.create_connection((host, port), timeout=timeout)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    result["connected"] = True
    try:
        s.settimeout(timeout)
        data = s.recv(64)
        result["banner"] = data[:48].decode("latin-1", "replace") if data else ""
    except Exception:
        result["banner"] = None  # SMB/HTTP 由客户端先说话, 无 banner 属正常
    finally:
        s.close()
    return result


def probe_smb_shares(host: str, username: str = "", password: str = "") -> dict[str, Any]:
    """smbutil view — SMB 层真实握手, 同时拿到共享清单。"""
    if username:
        target = f"//{quote(username, safe='')}:{quote(password, safe='')}@{host}" if password else f"//{username}@{host}"
        cmd = ["smbutil", "view", target]
    else:
        cmd = ["smbutil", "view", "-g", f"//{host}"]
    rc, out, err = _run(cmd, timeout=10)
    shares: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in ("Disk", "Pipe", "Printer"):
            shares.append(parts[0])
    return {"ok": rc == 0, "returncode": rc, "shares": shares, "stderr": err.strip()[:300]}


def probe_http(host: str, port: int) -> dict[str, Any]:
    """--noproxy '*' 是必须的: 环境代理会劫持内网请求。"""
    rc, out, err = _run(
        ["curl", "-s", "-m", "5", "--noproxy", "*", "-o", "/dev/null", "-w", "%{http_code}", f"http://{host}:{port}/"],
        timeout=8,
    )
    code = out.strip() or "000"
    return {"ok": rc == 0 and code != "000", "http_code": code, "error": err.strip()[:200] or None}


# --------------------------------------------------------------------------- 挂载 / 链接


def list_smb_mounts() -> list[dict[str, str]]:
    _, out, _ = _run(["mount"], timeout=5)
    mounts = []
    for line in out.splitlines():
        if "smbfs" not in line:
            continue
        m = re.match(r"^(//[^ ]+) on (.+?) \(smbfs", line)
        if m:
            mounts.append({"source": m.group(1), "mountpoint": m.group(2)})
    return mounts


def find_share_mount(host: str, share: str) -> dict[str, str] | None:
    """找到 <host>/<share> 已有的挂载点 (含 Finder 手动挂的 /Volumes/<share>)。"""
    for mnt in list_smb_mounts():
        src = mnt["source"]
        if src.endswith(f"/{share}") and (host in src or True):
            # source 形如 //user@192.168.31.127/market; host 可能是 mDNS 名, 故宽松匹配 share 结尾
            if host in src or f"/{share}" == src[src.rfind("/") :]:
                return mnt
    return None


def mountpoint_readable(mountpoint: str) -> tuple[bool, str | None]:
    """stale mount 检测: NAS 断开后挂载点残留, listdir 会抛 ENOTCONN / EIO。"""
    try:
        os.listdir(mountpoint)
        return True, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def do_mount(cfg: dict[str, Any], host_ip: str, use_password: bool) -> tuple[bool, str, str]:
    """挂载 share, 返回 (ok, mountpoint, message)。优先 Keychain 免密 (-N)。"""
    share = cfg["share"]
    user = cfg.get("username") or ""
    if not user:
        return False, "", "settings.yaml 未配置 data_sources.ugreen.username, 无法挂载"

    mount_root = Path(os.path.expanduser(cfg.get("mount_root") or "~/mnt"))
    mountpoint = mount_root / f"ugreen_{share}"
    mountpoint.mkdir(parents=True, exist_ok=True)

    if use_password and cfg.get("password"):
        target = f"//{quote(user, safe='')}:{quote(str(cfg['password']), safe='')}@{host_ip}/{share}"
        cmd = ["mount_smbfs", target, str(mountpoint)]
        mode = "密码"
    else:
        cmd = ["mount_smbfs", "-N", f"//{quote(user, safe='')}@{host_ip}/{share}", str(mountpoint)]
        mode = "Keychain 免密"

    rc, _, err = _run(cmd, timeout=25)
    if rc == 0:
        return True, str(mountpoint), f"已挂载 ({mode}) → {mountpoint}"
    try:
        mountpoint.rmdir()  # 挂载失败则不留空目录
    except OSError:
        pass
    return False, "", f"挂载失败 ({mode}): {err.strip() or f'rc={rc}'}"


def sync_links(cfg: dict[str, Any], pool_root: str, apply: bool) -> list[dict[str, Any]]:
    """把 .data 下的 symlink 对齐到当前实际挂载点。"""
    results = []
    for name, spec in (cfg.get("links") or {}).items():
        link_path = PROJECT_ROOT / spec["data_path"]
        target = Path(pool_root) / spec["pool_subpath"]
        entry: dict[str, Any] = {
            "name": name,
            "link": str(link_path.relative_to(PROJECT_ROOT)),
            "target": str(target),
            "target_exists": target.is_dir(),
        }

        if link_path.is_symlink():
            current = os.readlink(link_path)
            entry["current"] = current
            if current == str(target):
                entry["action"] = "ok" if target.is_dir() else "dangling"
            else:
                entry["action"] = "relink"
        elif link_path.exists():
            entry["action"] = "blocked_real_path"  # 同名真实目录, 不擅自删
        else:
            entry["action"] = "create"

        if apply and entry["action"] in ("relink", "create") and target.is_dir():
            link_path.parent.mkdir(parents=True, exist_ok=True)
            if link_path.is_symlink():
                link_path.unlink()
            link_path.symlink_to(target)
            entry["applied"] = True
        results.append(entry)
    return results


# --------------------------------------------------------------------------- 诊断


@dataclass
class Diagnosis:
    verdict: str = "UNKNOWN"
    host: str = ""
    resolved_ip: str | None = None
    local_lan_addr: str | None = None
    route: dict[str, str] = field(default_factory=dict)
    proxy_hijacked: bool = False
    smb: dict[str, Any] = field(default_factory=dict)
    http: dict[str, Any] = field(default_factory=dict)
    sftp: dict[str, Any] = field(default_factory=dict)
    mount: dict[str, Any] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)


def diagnose(cfg: dict[str, Any], quick: bool = False) -> Diagnosis:
    d = Diagnosis(host=cfg["host"])
    lan_prefix = cfg["lan_prefix"]

    # L1 网段
    d.local_lan_addr = local_lan_addr(lan_prefix)
    if not d.local_lan_addr:
        d.hints.append(f"本机没有 {lan_prefix}x 地址 — 不在 NAS 所在局域网 (换了 Wi-Fi / 在公司网络)")

    # ARP 预热: 刚切网络时不做这步会误判 No route to host
    if d.local_lan_addr:
        warm_arp(lan_prefix)

    # mDNS: IP 可能因 DHCP 变化, 主机名更稳
    d.resolved_ip = resolve_mdns(cfg["mdns_host"]) if cfg.get("mdns_host") else None
    host_ip = d.resolved_ip or cfg["host"]
    if d.resolved_ip and d.resolved_ip != cfg["host"]:
        d.hints.append(f"mDNS 解析到 {d.resolved_ip}, 与 settings 里的 host={cfg['host']} 不一致 (DHCP 变更?), 本次按 mDNS 结果连接")

    # L2 路由劫持检测
    d.route = route_info(host_ip)
    d.proxy_hijacked = is_proxy_hijacked(d.route)
    if d.proxy_hijacked:
        d.hints.append(
            f"路由被隧道接管 (interface={d.route.get('interface')}, gateway={d.route.get('gateway')}) — "
            "ping / nc 结果不可信, 需给代理加内网直连规则 (bypass 192.168.31.0/24)"
        )

    # L3 真实握手
    d.smb = probe_smb_shares(host_ip, cfg.get("username", ""), cfg.get("password", ""))
    if not quick:
        d.http = probe_http(host_ip, int(cfg.get("web_port") or 9999))
        d.sftp = probe_tcp(host_ip, int(cfg.get("sftp_port") or 22))
        if d.sftp.get("connected") and not (d.sftp.get("banner") or "").startswith("SSH-"):
            d.hints.append("SFTP 端口连上但无 SSH banner — 服务未开或被代理伪造连接")
        elif not d.sftp.get("connected"):
            d.hints.append(f"SFTP ({cfg.get('sftp_port')}) 不可用: {d.sftp.get('error')} — 需在 NAS 后台开启 SSH 服务")

    # L4 挂载
    mnt = find_share_mount(host_ip, cfg["share"]) or find_share_mount(cfg["host"], cfg["share"])
    if mnt:
        readable, err = mountpoint_readable(mnt["mountpoint"])
        d.mount = {**mnt, "readable": readable, "error": err}
        if not readable:
            d.hints.append(f"挂载点 {mnt['mountpoint']} 已失效 (stale) — 跑 connect 会自动 umount -f 后重挂")
    else:
        d.mount = {"mountpoint": None, "readable": False, "error": "未挂载"}

    # L5 symlink
    pool_root = d.mount.get("mountpoint")
    if pool_root:
        d.links = sync_links(cfg, pool_root, apply=False)
    else:
        d.links = [
            {
                "name": n,
                "link": s["data_path"],
                "target": None,
                "action": "no_mount",
                "link_is_symlink": (PROJECT_ROOT / s["data_path"]).is_symlink(),
            }
            for n, s in (cfg.get("links") or {}).items()
        ]

    # 结论
    if d.mount.get("readable"):
        d.verdict = "ONLINE"
    elif d.smb.get("ok"):
        d.verdict = "REACHABLE_NOT_MOUNTED"
    elif d.proxy_hijacked:
        d.verdict = "PROXY_HIJACKED"
    elif not d.local_lan_addr:
        d.verdict = "NOT_IN_LAN"
    else:
        d.verdict = "UNREACHABLE"
    return d


VERDICT_TEXT = {
    "ONLINE": "✅ 在线 — 已挂载且可读",
    "REACHABLE_NOT_MOUNTED": "🟡 可达但未挂载 — 跑 connect 即可接入",
    "PROXY_HIJACKED": "🔶 路由被代理隧道接管 — 探测不可信, 给代理加内网 bypass 后重试",
    "NOT_IN_LAN": "⛔ 不在 NAS 内网 — 本机网段与 NAS 不同 (换 Wi-Fi 或用 VPN 回内网)",
    "UNREACHABLE": "⛔ 同网段但连不上 — NAS 关机 / 休眠 / 路由器开了 AP 隔离",
}


def print_diagnosis(d: Diagnosis) -> None:
    print(f"绿联 NAS 诊断: {VERDICT_TEXT.get(d.verdict, d.verdict)}\n")
    print(f"  本机内网地址   : {d.local_lan_addr or '(不在目标网段)'}")
    print(f"  NAS 地址       : {d.resolved_ip or d.host}{' (mDNS)' if d.resolved_ip else ''}")
    if d.route:
        print(f"  路由           : interface={d.route.get('interface')} gateway={d.route.get('gateway', '直连')}")
    smb_state = "OK" if d.smb.get("ok") else f"FAIL ({d.smb.get('stderr') or d.smb.get('returncode')})"
    print(f"  SMB 握手       : {smb_state}" + (f"  共享={d.smb['shares']}" if d.smb.get("shares") else ""))
    if d.http:
        print(f"  Web (9999)     : {'OK http_code=' + d.http['http_code'] if d.http.get('ok') else 'FAIL'}")
    if d.sftp:
        banner = d.sftp.get("banner")
        print(f"  SFTP (22)      : {'OK ' + banner.strip() if banner and banner.startswith('SSH-') else 'FAIL/未开启'}")
    print(f"  挂载点         : {d.mount.get('mountpoint') or '(未挂载)'}"
          + ("" if d.mount.get("readable") else f"  [{d.mount.get('error')}]"))
    print("  .data 链接     :")
    for link in d.links:
        print(f"    - {link['link']}: {link.get('action')}"
              + (f" → {link['target']}" if link.get("target") else ""))
    if d.hints:
        print("\n提示:")
        for h in d.hints:
            print(f"  • {h}")


# --------------------------------------------------------------------------- 命令


def cmd_doctor(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    d = diagnose(cfg, quick=args.quick)
    if args.json:
        print(json.dumps(asdict(d), ensure_ascii=False, indent=2))
    else:
        print_diagnosis(d)
    return 0 if d.verdict in ("ONLINE", "REACHABLE_NOT_MOUNTED") else 1


def cmd_connect(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    d = diagnose(cfg, quick=True)
    host_ip = d.resolved_ip or cfg["host"]

    # stale 挂载先卸掉
    if d.mount.get("mountpoint") and not d.mount.get("readable"):
        mp = d.mount["mountpoint"]
        print(f"[1/3] 挂载点 {mp} 已失效, 强制卸载…")
        _run(["umount", "-f", mp], timeout=20)
        d.mount = {"mountpoint": None, "readable": False, "error": "已卸载"}

    mountpoint = d.mount.get("mountpoint") if d.mount.get("readable") else None
    if mountpoint:
        print(f"[1/3] 复用已有挂载: {mountpoint}")
    else:
        if not d.smb.get("ok"):
            print(f"[1/3] 无法挂载 — {VERDICT_TEXT.get(d.verdict, d.verdict)}")
            for h in d.hints:
                print(f"      • {h}")
            return 1
        ok, mountpoint, msg = do_mount(cfg, host_ip, use_password=args.password)
        print(f"[1/3] {msg}")
        if not ok:
            if not args.password:
                print("      提示: Keychain 里没有凭据时, 加 --password 用 settings.yaml 里的密码挂载,")
                print("            或先跑 `ugreen_nas.py keychain` 把密码存进 Keychain。")
            return 1

    readable, err = mountpoint_readable(mountpoint)
    print(f"[2/3] 挂载点可读性: {'OK' if readable else 'FAIL ' + str(err)}")
    if not readable:
        return 1

    links = sync_links(cfg, mountpoint, apply=True)
    print("[3/3] .data symlink:")
    failed = False
    for link in links:
        mark = "✓" if link.get("applied") or link.get("action") == "ok" else "✗"
        print(f"      {mark} {link['link']} → {link['target']}  [{link['action']}]")
        if link["action"] == "blocked_real_path":
            print(f"        ⚠ 该路径是真实目录而非 symlink, 未覆盖 — 请人工确认后移除再重跑")
            failed = True
        elif not link.get("target_exists"):
            print(f"        ⚠ 目标不存在于池中 — 检查 settings 里的 links.{link['name']}.pool_subpath")
            failed = True
    return 1 if failed else 0


def cmd_disconnect(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    for name, spec in (cfg.get("links") or {}).items():
        link_path = PROJECT_ROOT / spec["data_path"]
        if link_path.is_symlink():
            link_path.unlink()
            print(f"已移除 symlink: {spec['data_path']}")
        else:
            print(f"跳过 (非 symlink 或不存在): {spec['data_path']}")

    if args.umount:
        d = diagnose(cfg, quick=True)
        mp = d.mount.get("mountpoint")
        if mp:
            rc, _, err = _run(["umount", mp], timeout=20)
            if rc != 0:
                rc, _, err = _run(["umount", "-f", mp], timeout=20)
            print(f"卸载 {mp}: {'OK' if rc == 0 else 'FAIL ' + err.strip()}")
        else:
            print("无已挂载的 share")
    return 0


def cmd_status(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    d = diagnose(cfg, quick=True)
    print(f"{VERDICT_TEXT.get(d.verdict, d.verdict)}")
    print(f"  挂载点: {d.mount.get('mountpoint') or '(未挂载)'}")
    for link in d.links:
        print(f"  {link['link']}: {link.get('action')}")
    return 0 if d.verdict == "ONLINE" else 1


def cmd_shares(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    d_ip = resolve_mdns(cfg["mdns_host"]) or cfg["host"]
    res = probe_smb_shares(d_ip, cfg.get("username", ""), cfg.get("password", ""))
    if not res["ok"]:
        print(f"列共享失败 (rc={res['returncode']}): {res['stderr']}")
        return 1
    print(f"NAS {d_ip} 上的 SMB 共享:")
    for s in res["shares"]:
        print(f"  - {s}")
    return 0


def cmd_ls(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    d = diagnose(cfg, quick=True)
    mp = d.mount.get("mountpoint")
    if not mp or not d.mount.get("readable"):
        print(f"池未挂载: {VERDICT_TEXT.get(d.verdict, d.verdict)}")
        return 1
    target = Path(mp) / args.path if args.path else Path(mp)
    if not target.exists():
        print(f"路径不存在: {target}")
        return 1
    entries = sorted(os.listdir(target))[: args.limit]
    print(f"{target}  ({len(entries)} 项, 上限 {args.limit})")
    for e in entries:
        p = target / e
        kind = "d" if p.is_dir() else "-"
        size = "" if p.is_dir() else f"  {p.stat().st_size / 1024 / 1024:.1f}M"
        print(f"  {kind} {e}{size}")
    return 0


def _rsync_daemon(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """rsync daemon 配置; 未启用或缺密码时返回 None (调用方回退 SMB 挂载点)。"""
    r = cfg.get("rsync") or {}
    if not r.get("enabled") or not r.get("module"):
        return None
    pwd = r.get("password") or os.environ.get("AQH__DATA_SOURCES__UGREEN__RSYNC__PASSWORD", "")
    if not pwd:
        return None
    host = resolve_mdns(cfg.get("mdns_host", "")) or cfg["host"]
    return {
        "url_base": f"rsync://{r.get('username','')}@{host}:{int(r.get('port') or 873)}/{r['module']}",
        "password": str(pwd),
    }


def _run_rsync(cmd: list[str], password: str | None) -> int:
    """跑 rsync; 密码经 RSYNC_PASSWORD 环境变量传 —— 不落盘, 也不出现在 ps 命令行。"""
    env = dict(os.environ)
    if password:
        env["RSYNC_PASSWORD"] = password
    return subprocess.run(cmd, env=env).returncode


def _base_rsync_flags(args: argparse.Namespace) -> list[str]:
    # macOS 自带 openrsync (兼容 rsync 2.6.9): 不认 --info=progress2 / --human-readable /
    # --no-perms 等新选项。下面是实测通过的最小兼容集, 改动前先用小目录验证。
    cmd = ["rsync", "-rlt", "--partial", "--stats",
           "--exclude", ".DS_Store", "--exclude", "._*", "--exclude", ".Spotlight-V100"]
    if getattr(args, "delete", False):
        cmd.append("--delete")
    if getattr(args, "bwlimit", None):
        cmd += ["--bwlimit", str(args.bwlimit)]
    if getattr(args, "dry_run", False):
        # openrsync 只认短选项。★ -n 下 --stats 的 "Number of files transferred" 恒为 0
        # (2026-10-07 实测: 实有 141 个差异文件仍报 0), 不能据此判"已一致";
        # 加 -v 逐个列出将传输的文件, 以列表为准。
        cmd += ["-n", "-v"]
    for pattern in getattr(args, "exclude", None) or []:
        cmd += ["--exclude", pattern]
    if getattr(args, "update_only", False):
        # 跳过接收端更新的文件 —— 本地重算过的产物 (如 cn_cs_factor_1d) 比 NAS 新,
        # 不加 -u 会被 NAS 旧版静默覆盖 (rsync 只比大小+mtime, 不分新旧方向)。
        cmd.append("-u")
    if getattr(args, "progress", False):
        cmd.append("--progress")
    return cmd


def _pool_root(cfg: dict[str, Any]) -> str | None:
    mnt = find_share_mount(cfg["host"], cfg["share"])
    if not mnt:
        return None
    ok, _ = mountpoint_readable(mnt["mountpoint"])
    return mnt["mountpoint"] if ok else None


def cmd_push(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """把本地目录推到 NAS 池 (镜像结构, 断点续传)。

    通道优先级: rsync daemon (873) > SMB 挂载点。
    daemon 模式两端各有一个 rsync 进程, 增量协商真正生效; SMB 挂载点只有本地一端,
    会退化成"带 stat 的 cp" —— 数据量大或文件多时差距明显。
    """
    src = Path(args.source).resolve()
    if not src.is_dir():
        print(f"源目录不存在: {src}")
        return 1

    cmd = _base_rsync_flags(args)
    via = args.via
    daemon = _rsync_daemon(cfg) if via in ("auto", "daemon") else None
    if via == "daemon" and not daemon:
        print("rsync daemon 未配置或缺密码 — 填 config/settings.yaml 的 data_sources.ugreen.rsync.password")
        return 1

    if daemon:
        dst = f"{daemon['url_base']}/{args.dest.strip('/')}/"
        print(f"push [rsync daemon]: {src}  →  {dst}" + ("  (DRY-RUN)" if args.dry_run else ""))
        return _run_rsync(cmd + [f"{src}/", dst], daemon["password"])

    pool = _pool_root(cfg)
    if not pool:
        print("NAS 未挂载且 rsync daemon 不可用 — 先跑 connect, 或配 rsync.password")
        return 1
    dst_path = Path(pool) / args.dest
    dst_path.mkdir(parents=True, exist_ok=True)
    print(f"push [SMB 挂载点]: {src}  →  {dst_path}" + ("  (DRY-RUN)" if args.dry_run else ""))
    return _run_rsync(cmd + [f"{src}/", str(dst_path)], None)


def cmd_pull(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """从 NAS 池拉回本地 (push 的反向) —— NAS 定时拉取新数据后, 本地取回增量。

    默认**不删本地多出的文件** (无 --delete), 因为本地可能有 NAS 还没有的历史。
    默认**不覆盖本地更新的文件** (-u), 因为本地可能重算过某些产物而 NAS 仍是旧版;
    确需以 NAS 为准回滚时加 --overwrite-newer。
    通道优先级同 push: rsync daemon > SMB 挂载点。
    """
    dst = Path(args.dest).resolve()
    dst.mkdir(parents=True, exist_ok=True)

    args.update_only = not getattr(args, "overwrite_newer", False)
    cmd = _base_rsync_flags(args)
    via = args.via
    daemon = _rsync_daemon(cfg) if via in ("auto", "daemon") else None
    if via == "daemon" and not daemon:
        print("rsync daemon 未配置或缺密码 — 填 config/settings.yaml 的 data_sources.ugreen.rsync.password")
        return 1

    if daemon:
        src = f"{daemon['url_base']}/{args.source.strip('/')}/"
        print(f"pull [rsync daemon]: {src}  →  {dst}" + ("  (DRY-RUN)" if args.dry_run else ""))
        return _run_rsync(cmd + [src, str(dst)], daemon["password"])

    pool = _pool_root(cfg)
    if not pool:
        print("NAS 未挂载且 rsync daemon 不可用 — 先跑 connect, 或配 rsync.password")
        return 1
    src_path = Path(pool) / args.source
    if not src_path.is_dir():
        print(f"NAS 上不存在: {src_path}")
        return 1
    print(f"pull [SMB 挂载点]: {src_path}  →  {dst}" + ("  (DRY-RUN)" if args.dry_run else ""))
    return _run_rsync(cmd + [f"{src_path}/", str(dst)], None)


def cmd_sync(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """把 NAS 上的衍生数据同步成本地真实目录 (rsync), 而不是 symlink。

    与 `pull` 的区别: pull 是"随便拉哪个目录到哪儿"的通用工具, sync 跑的是
    **配置里登记好的那几个集合** —— 日常维护只要 `sync` 一条命令, 不必记路径。

    ★ 通道优先 daemon (873): daemon 模式两端各有一个 rsync 进程, 增量协商真正生效;
      SMB 挂载点模式只有本地一端, 会退化成"带 stat 的 cp"。实测 36 MB/s vs 3.4 MB/s。
    """
    entries = cfg.get("sync") or {}
    names = args.only or sorted(entries)
    unknown = [n for n in names if n not in entries]
    if unknown:
        print(f"未登记的同步集合: {unknown}; 可用: {sorted(entries)}")
        return 2

    if not _rsync_daemon(cfg) and args.via != "smb":
        print("⚠ rsync daemon 不可用 (缺密码?) —— 会退回 SMB 挂载点, 实测慢约 10 倍。"
              "大批量同步前先把 daemon 密码配好。")

    rc = 0
    for name in names:
        e = entries[name]
        dst = PROJECT_ROOT / e["data_path"]
        before = sum(1 for _ in dst.rglob("*") if _.is_file()) if dst.is_dir() else 0
        print(f"\n─── sync {name}: NAS:{e['pool_subpath']} → {e['data_path']} "
              f"(本地现有 {before:,} 文件) ───")
        sub_args = argparse.Namespace(
            source=e["pool_subpath"], dest=str(dst), dry_run=args.dry_run,
            progress=args.progress, delete=args.delete, bwlimit=args.bwlimit, via=args.via,
            overwrite_newer=args.overwrite_newer)
        r = cmd_pull(cfg, sub_args)
        rc = rc or r
        if not args.dry_run and dst.is_dir():
            after = sum(1 for _ in dst.rglob("*") if _.is_file())
            print(f"  本地 {before:,} → {after:,} 文件")
    return rc


def cmd_verify(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """校验本地与 NAS 的一致性: 文件数 / 总字节 / 抽样内容比对。"""
    import hashlib
    import random

    pool = _pool_root(cfg)
    if not pool:
        print("NAS 未挂载 — 先跑 connect")
        return 1
    src, dst = Path(args.source).resolve(), Path(pool) / args.dest

    def scan(root: Path) -> dict[str, int]:
        out = {}
        for p in root.rglob("*"):
            if p.is_file() and p.name not in (".DS_Store",) and not p.name.startswith("._"):
                out[str(p.relative_to(root))] = p.stat().st_size
        return out

    print(f"扫描 {src} …"); a = scan(src)
    print(f"扫描 {dst} …"); b = scan(dst)

    only_src = sorted(set(a) - set(b))
    only_dst = sorted(set(b) - set(a))
    size_diff = sorted(k for k in set(a) & set(b) if a[k] != b[k])

    print(f"\n本地 {len(a)} 文件 / {sum(a.values())/1024**3:.1f} GB")
    print(f"NAS  {len(b)} 文件 / {sum(b.values())/1024**3:.1f} GB")
    print(f"  仅本地有: {len(only_src)}   仅 NAS 有: {len(only_dst)}   大小不一致: {len(size_diff)}")
    for label, items in (("仅本地", only_src), ("仅NAS", only_dst), ("大小不符", size_diff)):
        for k in items[:5]:
            print(f"    [{label}] {k}")
        if len(items) > 5:
            print(f"    [{label}] … 另有 {len(items)-5} 项")

    common = sorted(set(a) & set(b))
    n = min(args.sample, len(common))
    bad = []
    if n:
        print(f"\n抽样校验 {n} 个文件的内容 (md5)…")
        for k in random.Random(0).sample(common, n):
            h1 = hashlib.md5((src / k).read_bytes()).hexdigest()
            h2 = hashlib.md5((dst / k).read_bytes()).hexdigest()
            if h1 != h2:
                bad.append(k)
        print(f"  内容不一致: {len(bad)}")
        for k in bad[:5]:
            print(f"    {k}")

    ok = not (only_src or size_diff or bad)
    print(f"\n结论: {'✅ 一致' if ok else '❌ 有差异, 重跑 push 补齐'}")
    return 0 if ok else 1


def level2_archive_path(date: str, cfg: dict[str, Any] | None = None) -> Path | None:
    """按交易日定位 level2 原始 7z 包。date 形如 '20170103'。找不到返回 None。

    池内月目录有**两套历史命名**, 必须都支持 (2026-09-09 实测):
      2017–2021: <year>/<MM>/<YYYYMMDD>.7z          例 2017/01/20170103.7z
      2022–:     <year>/<YYYYMM>/<YYYYMMDD>.7z      例 2022/202201/20220104.7z
    另有错名目录 (如 2026/260202/ 实为 202602), 故最后兜底全年扫描。

    走 .data/raw/level2_xianyu symlink 寻址, 顺带绕开 SMB 上中文目录名的 NFD 分解问题
    (zsh glob 匹配不到 '股票level2', Python 经 symlink 则无碍)。
    """
    cfg = cfg or load_config()
    spec = (cfg.get("links") or {}).get("level2") or {}
    root = PROJECT_ROOT / spec.get("data_path", ".data/raw/level2_xianyu")
    if not root.is_dir():
        return None

    year, month = date[:4], date[4:6]
    for month_dir in (month, f"{year}{month}"):          # 两套命名
        p = root / year / month_dir / f"{date}.7z"
        if p.exists():
            return p

    year_dir = root / year                               # 兜底: 错名目录 (如 260202)
    if year_dir.is_dir():
        for sub in year_dir.iterdir():
            if sub.is_dir():
                p = sub / f"{date}.7z"
                if p.exists():
                    return p
    return None


def cmd_level2(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    if args.date:
        p = level2_archive_path(args.date, cfg)
        if not p:
            print(f"未找到 {args.date} 的 level2 包")
            return 1
        print(f"{p}  ({p.stat().st_size / 1024**3:.2f} GB)")
        return 0

    # 无 date → 全池盘点 (含命名不一致 / 缺月检测)
    spec = (cfg.get("links") or {}).get("level2") or {}
    root = PROJECT_ROOT / spec.get("data_path", ".data/raw/level2_xianyu")
    if not root.is_dir():
        print("level2 池未接入 — 先跑 connect")
        return 1
    print(f"{'年':<6}{'包数':>6}{'体积':>10}  月目录命名")
    total = 0
    for yd in sorted(p for p in root.iterdir() if p.is_dir()):
        subs = sorted(p.name for p in yd.iterdir() if p.is_dir())
        pkgs = list(yd.rglob("*.7z"))
        size = sum(f.stat().st_size for f in pkgs)
        total += size
        style = "两位(旧)" if subs and len(subs[0]) == 2 else "六位(新)"
        odd = [s for s in subs if len(s) == 6 and not s.startswith(yd.name)]
        note = f"  ⚠ 错名目录 {odd}" if odd else ""
        print(f"{yd.name:<6}{len(pkgs):>6}{size / 1024**4:>9.2f}T  {style} ({len(subs)} 月){note}")
    print(f"{'合计':<6}{'':>6}{total / 1024**4:>9.2f}T")
    return 0


def ensure_connected(cfg: dict[str, Any] | None = None, quiet: bool = True) -> tuple[bool, str]:
    """幂等复链 — 供自动化 (launchd) 与消费端代码共用的入口。

    返回 (ok, message)。已在线时几乎零成本 (只做一次 mount 表检查 + listdir)。
    消费端用法::

        from ugreen_nas import ensure_connected
        ok, msg = ensure_connected()
        if not ok:
            raise RuntimeError(f"绿联 NAS 不可用: {msg}")
    """
    cfg = cfg or load_config()

    # 快路径: 挂载点可读且 symlink 已就位 → 直接返回, 不做任何网络探测
    mnt = find_share_mount(cfg["host"], cfg["share"])
    if mnt:
        readable, _ = mountpoint_readable(mnt["mountpoint"])
        if readable:
            links = sync_links(cfg, mnt["mountpoint"], apply=False)
            if all(link.get("action") == "ok" for link in links):
                return True, f"已在线: {mnt['mountpoint']}"
            links = sync_links(cfg, mnt["mountpoint"], apply=True)
            fixed = [link["name"] for link in links if link.get("applied")]
            if not quiet and fixed:
                print(f"[ugreen] 已修复 symlink: {', '.join(fixed)}")
            return True, f"已修复链接: {fixed}"

    # 慢路径: 完整诊断 + 挂载
    d = diagnose(cfg, quick=True)
    if d.verdict not in ("ONLINE", "REACHABLE_NOT_MOUNTED"):
        return False, VERDICT_TEXT.get(d.verdict, d.verdict)

    host_ip = d.resolved_ip or cfg["host"]
    mountpoint = d.mount.get("mountpoint") if d.mount.get("readable") else None
    if not mountpoint:
        if d.mount.get("mountpoint"):  # stale, 先卸
            _run(["umount", "-f", d.mount["mountpoint"]], timeout=20)
        ok, mountpoint, msg = do_mount(cfg, host_ip, use_password=bool(cfg.get("password")))
        if not ok:
            return False, msg
        if not quiet:
            print(f"[ugreen] {msg}")

    links = sync_links(cfg, mountpoint, apply=True)
    bad = [link for link in links if link["action"] == "blocked_real_path" or not link.get("target_exists")]
    if bad:
        return False, f"链接异常: {[link['name'] for link in bad]}"
    return True, f"已接入: {mountpoint}"


def cmd_ensure(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    ok, msg = ensure_connected(cfg, quiet=args.quiet)
    if not args.quiet or not ok:
        print(f"[ugreen] {'OK' if ok else 'FAIL'}: {msg}")
    return 0 if ok else 1


LAUNCH_AGENT_LABEL = "com.aqh.ugreen.autolink"

# 网络配置一变就触发 (切 Wi-Fi / 插拔网线 / VPN 起落), 无需轮询;
# StartInterval 只作兜底, 防事件漏触发。
LAUNCH_AGENT_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{label}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python}</string>
        <string>{script}</string>
        <string>ensure</string>
        <string>--quiet</string>
    </array>
    <key>WatchPaths</key>
    <array>
        <string>/etc/resolv.conf</string>
        <string>/Library/Preferences/SystemConfiguration/NetworkInterfaces.plist</string>
        <string>/Library/Preferences/SystemConfiguration/com.apple.airport.preferences.plist</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>StartInterval</key>
    <integer>1800</integer>
    <key>StandardOutPath</key>
    <string>{log}</string>
    <key>StandardErrorPath</key>
    <string>{log}</string>
    <key>WorkingDirectory</key>
    <string>{cwd}</string>
</dict>
</plist>
"""


def _agent_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"


def cmd_install_agent(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """安装 launchd agent: 网络变化时自动复链。"""
    python = PROJECT_ROOT / ".venv" / "bin" / "python3"
    if not python.exists():
        python = Path(sys.executable)
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)

    plist_path = _agent_plist_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(
        LAUNCH_AGENT_PLIST.format(
            label=LAUNCH_AGENT_LABEL,
            python=python,
            script=Path(__file__).resolve(),
            log=log_dir / "ugreen_autolink.log",
            cwd=PROJECT_ROOT,
        ),
        encoding="utf-8",
    )
    print(f"已写入 {plist_path}")

    _run(["launchctl", "unload", str(plist_path)], timeout=10)  # 幂等重载
    rc, _, err = _run(["launchctl", "load", str(plist_path)], timeout=10)
    if rc != 0:
        print(f"launchctl load 失败: {err.strip()}")
        return 1
    print(f"已加载 {LAUNCH_AGENT_LABEL} — 网络变化时自动复链, 兜底每 30 分钟一次")
    print(f"日志: logs/ugreen_autolink.log")
    return 0


def cmd_uninstall_agent(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    plist_path = _agent_plist_path()
    if not plist_path.exists():
        print("未安装")
        return 0
    _run(["launchctl", "unload", str(plist_path)], timeout=10)
    plist_path.unlink()
    print(f"已卸载并删除 {plist_path}")
    return 0


def cmd_keychain(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """把 settings.yaml 里的凭据写进 macOS Keychain, 之后 mount_smbfs -N 免密挂载。"""
    user, pwd = cfg.get("username"), cfg.get("password")
    if not user or not pwd:
        print("settings.yaml 的 data_sources.ugreen.username / password 未填, 无法写入 Keychain")
        return 1
    host_ip = resolve_mdns(cfg["mdns_host"]) or cfg["host"]
    rc, _, err = _run(
        ["security", "add-internet-password", "-a", user, "-s", host_ip, "-r", "smb ", "-w", str(pwd), "-U"],
        timeout=15,
    )
    print(f"写入 Keychain ({user}@{host_ip}): {'OK' if rc == 0 else 'FAIL ' + err.strip()}")
    if rc == 0:
        print("之后 connect 会走 -N 免密挂载, 无需再把密码送上命令行")
    return rc


def main() -> int:
    p = argparse.ArgumentParser(description="绿联 NAS 内网数据池接入驱动")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="四层诊断 (网段/路由劫持/真实握手/挂载/链接)")
    d.add_argument("--json", action="store_true")
    d.add_argument("--quick", action="store_true", help="跳过 HTTP/SFTP 探针")
    d.set_defaults(func=cmd_doctor)

    c = sub.add_parser("connect", help="幂等接入: 发现/挂载 + 对齐 .data symlink")
    c.add_argument("--password", action="store_true", help="用 settings.yaml 里的密码挂载 (默认走 Keychain 免密)")
    c.set_defaults(func=cmd_connect)

    dc = sub.add_parser("disconnect", help="移除 .data symlink")
    dc.add_argument("--umount", action="store_true", help="同时卸载 SMB 挂载")
    dc.set_defaults(func=cmd_disconnect)

    s = sub.add_parser("status", help="一行简报")
    s.set_defaults(func=cmd_status)

    sh = sub.add_parser("shares", help="列出 NAS 上的 SMB 共享")
    sh.set_defaults(func=cmd_shares)

    ls = sub.add_parser("ls", help="浏览池内容")
    ls.add_argument("path", nargs="?", default="")
    ls.add_argument("--limit", type=int, default=40)
    ls.set_defaults(func=cmd_ls)

    kc = sub.add_parser("keychain", help="把 settings 凭据写入 macOS Keychain (之后免密挂载)")
    kc.set_defaults(func=cmd_keychain)

    ps = sub.add_parser("push", help="把本地目录推到 NAS 池 (镜像结构, 断点续传)")
    ps.add_argument("source", help="本地源目录, 如 .data/raw/ricequant")
    ps.add_argument("dest", help="NAS 池内相对路径, 如 ricequant")
    ps.add_argument("--dry-run", action="store_true")
    ps.add_argument("--progress", action="store_true", help="逐文件进度 (文件多时会刷屏)")
    ps.add_argument("--delete", action="store_true", help="删除 NAS 上源已不存在的文件 (镜像语义)")
    ps.add_argument("--bwlimit", type=int, help="限速 KB/s, 与其他任务共享带宽时用")
    ps.add_argument("--via", choices=["auto", "daemon", "smb"], default="auto",
                    help="通道: auto=有 daemon 配置就用(默认) / daemon=强制 873 / smb=强制挂载点")
    ps.set_defaults(func=cmd_push)

    pl = sub.add_parser("pull", help="从 NAS 池拉回本地 (push 的反向)")
    pl.add_argument("source", help="NAS 池内相对路径, 如 ricequant")
    pl.add_argument("dest", help="本地目标目录, 如 .data/raw/ricequant")
    pl.add_argument("--dry-run", action="store_true")
    pl.add_argument("--progress", action="store_true")
    pl.add_argument("--delete", action="store_true", help="删除本地多出的文件 (慎用: 本地可能有 NAS 没有的历史)")
    pl.add_argument("--exclude", action="append", metavar="PATTERN",
                    help="排除路径 (相对源目录, 可多次), 如某数据集 manifest 为 FAILED 时整目录排除")
    pl.add_argument("--overwrite-newer", action="store_true",
                    help="连本地比 NAS 新的文件也覆盖 (默认 -u 跳过, 防本地重算产物被旧版覆盖)")
    pl.add_argument("--bwlimit", type=int, help="限速 KB/s")
    pl.add_argument("--via", choices=["auto", "daemon", "smb"], default="auto",
                    help="通道: auto=有 daemon 配置就用(默认) / daemon=强制 873 / smb=强制挂载点")
    pl.set_defaults(func=cmd_pull)

    sy = sub.add_parser("sync", help="把登记的衍生数据集 rsync 成本地真实目录 (derived)")
    sy.add_argument("--only", nargs="+", help="只同步指定集合 (默认全部登记项)")
    sy.add_argument("--dry-run", action="store_true")
    sy.add_argument("--progress", action="store_true")
    sy.add_argument("--delete", action="store_true",
                    help="删除本地多出的文件 (NAS 侧删过文件时才用)")
    sy.add_argument("--overwrite-newer", action="store_true",
                    help="连本地比 NAS 新的文件也覆盖 (默认 -u 跳过)")
    sy.add_argument("--bwlimit", type=int, help="限速 KB/s")
    sy.add_argument("--via", choices=["auto", "daemon", "smb"], default="auto")
    sy.set_defaults(func=cmd_sync)

    vf = sub.add_parser("verify", help="校验本地与 NAS 一致性 (文件数/字节/抽样 md5)")
    vf.add_argument("source")
    vf.add_argument("dest")
    vf.add_argument("--sample", type=int, default=20, help="抽样做内容校验的文件数")
    vf.set_defaults(func=cmd_verify)

    l2 = sub.add_parser("level2", help="level2 归档寻址 / 全池盘点 (兼容两套月目录命名)")
    l2.add_argument("date", nargs="?", help="交易日 YYYYMMDD; 省略则全池盘点")
    l2.set_defaults(func=cmd_level2)

    en = sub.add_parser("ensure", help="幂等复链 (供 launchd / 消费端调用; 已在线时零网络探测)")
    en.add_argument("--quiet", action="store_true", help="仅在失败时输出")
    en.set_defaults(func=cmd_ensure)

    ia = sub.add_parser("install-agent", help="安装 launchd agent: 网络变化时自动复链")
    ia.set_defaults(func=cmd_install_agent)

    ua = sub.add_parser("uninstall-agent", help="卸载 launchd agent")
    ua.set_defaults(func=cmd_uninstall_agent)

    args = p.parse_args()
    return args.func(load_config(), args)


if __name__ == "__main__":
    sys.exit(main())
