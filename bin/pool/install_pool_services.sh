#!/usr/bin/env bash
# install_pool_services.sh — 池机 systemd 三件套安装 (lakebase-mount / aqh-scheduler / aqh-web)
#
# 用法 (池机 root):
#   bin/pool/install_pool_services.sh            # 安装/更新单元 + enable (不动现有挂载)
#   bin/pool/install_pool_services.sh --adopt-mount  # 额外: 停掉裸 nohup 挂载并交给 systemd 接管
#
# 前置:
#   /root/.lakebase.env  含 LAKEBASE_TOKEN=<挂载令牌> (0600)
#   /root/.aqh_web.env   可选, 含 AQH_WEB_HOST / AQH_WEB_PORT / AQH_SCHEDULE_TOKEN
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNITS=(lakebase-mount.service aqh-scheduler.service aqh-web.service)

if [ ! -f /root/.lakebase.env ]; then
  echo "✗ 缺 /root/.lakebase.env (LAKEBASE_TOKEN=...) — 先创建 (chmod 600)" >&2
  exit 1
fi

for unit in "${UNITS[@]}"; do
  install -m 644 "$HERE/$unit" "/etc/systemd/system/$unit"
  echo "✓ 安装 $unit"
done
systemctl daemon-reload
systemctl enable aqh-scheduler.service aqh-web.service lakebase-mount.service >/dev/null 2>&1
echo "✓ enable 完成"

if [ "${1:-}" = "--adopt-mount" ]; then
  echo "→ 接管 lakebase 挂载 (停裸进程 → systemd 启动)"
  pkill -f "lakebase-client-latest mount" || true
  sleep 2
  systemctl start lakebase-mount.service
  sleep 5
  timeout 5 ls /lakebasedata >/dev/null && echo "✓ 挂载接管成功" || { echo "✗ 挂载探针失败" >&2; exit 1; }
fi

systemctl restart aqh-scheduler.service aqh-web.service
sleep 2
systemctl is-active lakebase-mount aqh-scheduler aqh-web | paste <(printf '%s\n' lakebase-mount aqh-scheduler aqh-web) -
echo "✓ 池侧服务就绪 (监控页: http://<AQH_WEB_HOST>:8000/schedule)"
