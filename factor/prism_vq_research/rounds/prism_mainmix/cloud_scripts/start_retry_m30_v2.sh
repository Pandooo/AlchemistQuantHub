#!/bin/bash
set -u
JOB=/lakebase/panyue/aqh/logs/jobs/prism-fix-allA-m30-2026-3
mkdir -p "$JOB"
/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/retry_failed_m30_v2.sh >"$JOB/run.log" 2>&1
echo $? >"$JOB/run.exitcode"
