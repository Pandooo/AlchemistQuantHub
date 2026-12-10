#!/usr/bin/env bash
# Low-latency Aliyun Bastionhost SMS MFA via the local Messages database.
#
# Preconditions:
#   1. bastion.py login has reached the MFA prompt in --run.
#   2. imsg and jq can read ~/Library/Messages/chat.db.
#
# A global Messages row-id baseline is captured before "SMS" is sent. The
# helper combines an armed imsg watcher with two low-latency compensators:
# imsg history scans over both recent and database-discovered chat ids, plus a
# read-only row-id/time scan of the Messages database. The fresh-rundir login
# timestamp closes the race where Aliyun auto-sends the SMS before the helper
# captures its baseline. The code stays in memory, is passed over stdin, and
# is never printed by this script.

set -euo pipefail
set +x

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
_find_root() {
    local d
    for d in "$PWD" "$HERE"; do
        while [[ "$d" != "/" ]]; do
            if [[ -f "$d/config/auto_compute.yaml" || -e "$d/.git" ]]; then
                printf '%s\n' "$d"
                return 0
            fi
            d=$(dirname "$d")
        done
    done
    printf '%s\n' "$PWD"
}
ROOT="${AQH_WORKSPACE_ROOT:-$(_find_root)}"
if [[ -n "${AQH_PYTHON:-}" ]]; then
    PY="$AQH_PYTHON"
elif [[ -x "$ROOT/.venv/bin/python3" ]]; then
    PY="$ROOT/.venv/bin/python3"
else
    PY="$(command -v python3 || true)"
fi
BASTION="$HERE/aqh_bastion.py"
DRIVER="$HERE/aqh_bastion_session.py"

remote="${AQH__PROJECT__USER:-${AQH_USER:-}}"
session=default
rundir=
asset_line=1
checkpoint_seconds=(60 180 360 600)
legacy_timeout=
selftest=0
direct_prompt=
message_db="${HOME}/Library/Messages/chat.db"

usage() {
    printf '%s\n' \
        "usage: mfa_sms_imsg.sh --run <fresh-rundir> [--remote <user>]" \
        "                        [--session default|ecs|rtx5000]" \
        "                        [--line 1]" \
        "                        [--direct-prompt 'sftp>']" \
        "       fixed SMS checkpoints: 60s, 180s, 360s, 600s" \
        "       mfa_sms_imsg.sh --selftest"
}

while (($#)); do
    case "$1" in
        --run)
            rundir=${2:?missing value for --run}
            shift 2
            ;;
        --remote)
            remote=${2:?missing value for --remote}
            shift 2
            ;;
        --session)
            session=${2:?missing value for --session}
            shift 2
            ;;
        --line)
            asset_line=${2:?missing value for --line}
            shift 2
            ;;
        --direct-prompt)
            # Generic PTY mode (for example SFTP): submit the fresh code
            # directly through in.fifo and wait for this post-MFA prompt.
            direct_prompt=${2:?missing value for --direct-prompt}
            shift 2
            ;;
        --timeout)
            # Backward-compatible parser only.
            # The helper now always observes all three fixed checkpoints.
            legacy_timeout=${2:?missing value for --timeout}
            shift 2
            ;;
        --selftest)
            selftest=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            printf 'unknown argument: %s\n' "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

event_created_epoch() {
    jq -er '
        if (.created_epoch? | type) == "number" then
            .created_epoch | floor
        elif (.created_at? | type) == "string" then
            .created_at
            | sub("\\.[0-9]+Z$"; "Z")
            | fromdateiso8601
        else
            empty
        end
    ' <<<"$1" 2>/dev/null
}

extract_otp() {
    local event baseline auth_started_epoch row_id created_epoch text fresh=0
    event=$1
    baseline=${2:-0}
    auth_started_epoch=${3:-0}
    row_id=$(jq -er '.id // 0' <<<"$event" 2>/dev/null) || return 1
    if ((row_id > baseline)); then
        fresh=1
    elif [[ "$auth_started_epoch" =~ ^[1-9][0-9]*$ ]]; then
        created_epoch=$(event_created_epoch "$event") || return 1
        ((created_epoch >= auth_started_epoch)) && fresh=1
    fi
    ((fresh == 1)) || return 1
    text=$(jq -er '
        select((.is_from_me == false) or (.is_from_me == 0))
        | .text // empty
    ' <<<"$event" 2>/dev/null) || return 1
    if [[ "$text" =~ 阿里云.*验证码[^0-9]*([0-9]{6})([^0-9]|$) ]]; then
        printf '%s' "${BASH_REMATCH[1]}"
        return 0
    fi
    return 1
}

run_bounded() {
    local seconds
    seconds=$1
    shift
    [[ "$seconds" =~ ^[1-9][0-9]*$ ]] || return 2
    # alarm survives exec; a stuck local DB read is therefore bounded.
    perl -e 'alarm shift @ARGV; exec @ARGV' "$seconds" "$@"
}

run_imsg() {
    local seconds
    seconds=$1
    shift
    run_bounded "$seconds" imsg "$@"
}

latest_row_id() {
    local chats chat_ids chat_id history row_id max_id=0
    chats=$(run_imsg 3 chats --limit 30 --json 2>/dev/null) || return 1
    chat_ids=$(jq -r '.id // empty' <<<"$chats" 2>/dev/null) || return 1
    [[ -n "$chat_ids" ]] || return 1
    while IFS= read -r chat_id; do
        [[ "$chat_id" =~ ^[0-9]+$ ]] || continue
        history=$(run_imsg 3 history --chat-id "$chat_id" --limit 1 --json 2>/dev/null) || continue
        row_id=$(jq -r '.id // empty' <<<"$history" 2>/dev/null | head -1) || continue
        [[ "$row_id" =~ ^[0-9]+$ ]] || continue
        ((row_id > max_id)) && max_id=$row_id
    done <<<"$chat_ids"
    ((max_id > 0)) || return 1
    printf '%s' "$max_id"
}

sqlite_latest_row_id() {
    local row_id
    command -v sqlite3 >/dev/null || return 1
    [[ -r "$message_db" ]] || return 1
    row_id=$(run_bounded 3 sqlite3 -readonly "$message_db" \
        'SELECT COALESCE(MAX(ROWID), 0) FROM message;' 2>/dev/null) || return 1
    [[ "$row_id" =~ ^[1-9][0-9]*$ ]] || return 1
    printf '%s' "$row_id"
}

sqlite_candidate_chat_ids() {
    local baseline auth_started_epoch absolute_deadline remaining command_timeout
    baseline=$1
    auth_started_epoch=$2
    absolute_deadline=$3
    command -v sqlite3 >/dev/null || return 1
    [[ -r "$message_db" ]] || return 1
    remaining=$((absolute_deadline - SECONDS))
    ((remaining > 0)) || return 124
    command_timeout=$remaining
    ((command_timeout > 3)) && command_timeout=3
    run_bounded "$command_timeout" sqlite3 -readonly "$message_db" \
        "SELECT cmj.chat_id
           FROM message AS m
           JOIN chat_message_join AS cmj ON cmj.message_id = m.ROWID
          WHERE m.is_from_me = 0
            AND (
                m.ROWID > $baseline
                OR CAST(
                    (CASE
                        WHEN m.date > 1000000000000
                            THEN m.date / 1000000000
                        ELSE m.date
                     END) + 978307200
                    AS INTEGER
                ) >= $auth_started_epoch
            )
          GROUP BY cmj.chat_id
          ORDER BY MAX(m.ROWID) DESC
          LIMIT 100;" 2>/dev/null
}

sqlite_otp_since() {
    local baseline auth_started_epoch absolute_deadline remaining command_timeout events event otp
    baseline=$1
    auth_started_epoch=$2
    absolute_deadline=$3
    command -v sqlite3 >/dev/null || return 2
    [[ -r "$message_db" ]] || return 2
    remaining=$((absolute_deadline - SECONDS))
    ((remaining > 0)) || return 124
    command_timeout=$remaining
    ((command_timeout > 3)) && command_timeout=3
    events=$(run_bounded "$command_timeout" sqlite3 -readonly -json "$message_db" \
        "SELECT ROWID AS id,
                is_from_me,
                text,
                CAST(
                    (CASE
                        WHEN date > 1000000000000
                            THEN date / 1000000000
                        ELSE date
                     END) + 978307200
                    AS INTEGER
                ) AS created_epoch
           FROM message
          WHERE is_from_me = 0
            AND text IS NOT NULL
            AND (
                ROWID > $baseline
                OR CAST(
                    (CASE
                        WHEN date > 1000000000000
                            THEN date / 1000000000
                        ELSE date
                     END) + 978307200
                    AS INTEGER
                ) >= $auth_started_epoch
            )
          ORDER BY ROWID ASC
          LIMIT 100;" 2>/dev/null) || return 2
    [[ -n "$events" ]] || return 1
    while IFS= read -r event; do
        if otp=$(extract_otp "$event" "$baseline" "$auth_started_epoch"); then
            printf '%s' "$otp"
            return 0
        fi
    done < <(jq -c '.[]?' <<<"$events" 2>/dev/null)
    return 1
}

history_otp_since() {
    local baseline auth_started_epoch absolute_deadline remaining command_timeout
    local chats chats_rc=0 recent_chat_ids candidate_chat_ids chat_ids chat_id
    local events event otp
    baseline=$1
    auth_started_epoch=$2
    absolute_deadline=$3
    remaining=$((absolute_deadline - SECONDS))
    ((remaining > 0)) || return 124
    command_timeout=$remaining
    ((command_timeout > 3)) && command_timeout=3
    candidate_chat_ids=$(
        sqlite_candidate_chat_ids \
            "$baseline" "$auth_started_epoch" "$absolute_deadline" 2>/dev/null || true
    )
    recent_chat_ids=
    if chats=$(run_imsg "$command_timeout" chats --limit 60 --json 2>/dev/null); then
        recent_chat_ids=$(jq -r '.id // empty' <<<"$chats" 2>/dev/null) || chats_rc=2
    else
        chats_rc=2
    fi
    chat_ids=$(
        printf '%s\n%s\n' "$candidate_chat_ids" "$recent_chat_ids" \
            | awk '/^[0-9]+$/ && !seen[$0]++'
    )
    if [[ -z "$chat_ids" ]]; then
        if ((chats_rc == 0)); then
            return 1
        fi
        return 2
    fi
    while IFS= read -r chat_id; do
        [[ "$chat_id" =~ ^[0-9]+$ ]] || continue
        remaining=$((absolute_deadline - SECONDS))
        ((remaining > 0)) || return 124
        command_timeout=$remaining
        ((command_timeout > 3)) && command_timeout=3
        # Candidate chat ids come directly from chat_message_join as well as
        # imsg's recent-chat projection. This catches a newly used virtual
        # sender whose chat has not moved into the recent list yet, including
        # attributedBody-only messages that sqlite3 itself cannot decode.
        events=$(run_imsg "$command_timeout" history --chat-id "$chat_id" --limit 5 --json 2>/dev/null) || continue
        while IFS= read -r event; do
            if otp=$(extract_otp "$event" "$baseline" "$auth_started_epoch"); then
                printf '%s' "$otp"
                return 0
            fi
        done <<<"$events"
    done <<<"$chat_ids"
    return 1
}

report_due_checkpoints() {
    local elapsed checkpoint next_checkpoint
    elapsed=$1
    while ((checkpoint_index < checkpoint_count)); do
        checkpoint=${checkpoint_seconds[$checkpoint_index]}
        ((elapsed >= checkpoint)) || break
        if ((checkpoint_index + 1 < checkpoint_count)); then
            next_checkpoint=${checkpoint_seconds[$((checkpoint_index + 1))]}
            printf '[mfa-sms] checkpoint %ss: MISS; continuing to %ss\n' \
                "$checkpoint" "$next_checkpoint" >&2
        else
            printf '[mfa-sms] checkpoint %ss: MISS\n' "$checkpoint" >&2
        fi
        ((checkpoint_index += 1))
    done
}

if ((selftest)); then
    sample='{"id":101,"is_from_me":false,"text":"【阿里云】您的验证码是123456，工作人员不会索取，请勿泄漏。"}'
    stale='{"id":100,"is_from_me":false,"text":"【阿里云】您的验证码是999999，工作人员不会索取，请勿泄漏。"}'
    fresh_before_watermark='{"id":100,"created_at":"2026-07-24T10:00:27.938Z","is_from_me":false,"text":"【阿里云】您的验证码是345678，工作人员不会索取，请勿泄漏。"}'
    old_before_watermark='{"id":100,"created_at":"2026-07-24T09:59:59.938Z","is_from_me":false,"text":"【阿里云】您的验证码是456789，工作人员不会索取，请勿泄漏。"}'
    from_me='{"id":102,"is_from_me":true,"text":"【阿里云】您的验证码是654321，工作人员不会索取，请勿泄漏。"}'
    unrelated='{"id":103,"is_from_me":false,"text":"普通短信 112233"}'
    variant='{"id":104,"is_from_me":false,"text":"阿里云：本次登录验证码为 234567，请勿告知他人。"}'
    auth_started_epoch=1784887220
    [[ "$(extract_otp "$sample" 100 "$auth_started_epoch")" == 123456 ]]
    [[ "$(extract_otp "$variant" 100 "$auth_started_epoch")" == 234567 ]]
    [[ "$(extract_otp "$fresh_before_watermark" 100 "$auth_started_epoch")" == 345678 ]]
    ! extract_otp "$stale" 100 "$auth_started_epoch" >/dev/null
    ! extract_otp "$old_before_watermark" 100 "$auth_started_epoch" >/dev/null
    ! extract_otp "$from_me" 100 "$auth_started_epoch" >/dev/null
    ! extract_otp "$unrelated" 100 "$auth_started_epoch" >/dev/null
    [[ "${checkpoint_seconds[*]}" == "60 180 360 600" ]]
    checkpoint_count=${#checkpoint_seconds[@]}
    checkpoint_index=0
    report_due_checkpoints 59 2>/dev/null
    ((checkpoint_index == 0))
    report_due_checkpoints 60 2>/dev/null
    ((checkpoint_index == 1))
    report_due_checkpoints 179 2>/dev/null
    ((checkpoint_index == 1))
    report_due_checkpoints 180 2>/dev/null
    ((checkpoint_index == 2))
    report_due_checkpoints 359 2>/dev/null
    ((checkpoint_index == 2))
    report_due_checkpoints 360 2>/dev/null
    ((checkpoint_index == 3))
    report_due_checkpoints 599 2>/dev/null
    ((checkpoint_index == 3))
    report_due_checkpoints 600 2>/dev/null
    ((checkpoint_index == 4))
    printf 'mfa_sms_imsg selftest: PASS\n'
    exit 0
fi

[[ -n "$rundir" ]] || {
    usage >&2
    exit 2
}
[[ "$session" =~ ^[A-Za-z0-9_.-]+$ ]] || {
    printf '%s\n' '--session contains invalid characters' >&2
    exit 2
}
[[ "$asset_line" =~ ^[1-9][0-9]*$ ]] || {
    printf '%s\n' '--line must be a positive integer' >&2
    exit 2
}
if [[ -n "$legacy_timeout" ]]; then
    [[ "$legacy_timeout" =~ ^[1-9][0-9]*$ ]] || {
        printf '%s\n' '--timeout must be a positive integer' >&2
        exit 2
    }
    printf '%s\n' \
        '[mfa-sms] --timeout is deprecated; using fixed checkpoints 60s/180s/360s/600s' >&2
fi
[[ -x "$PY" ]] || {
    printf 'missing project Python: %s\n' "$PY" >&2
    exit 2
}
if [[ -z "$remote" ]]; then
    remote=$("$PY" -c '
import sys
sys.path.insert(0, sys.argv[1])
import aqh_bastion
try:
    print(aqh_bastion.default_remote())
except SystemExit:
    print(aqh_bastion._resolve_project_user())
' "$HERE" 2>/dev/null || true)
fi
[[ -n "$remote" ]] || {
    printf '%s\n' 'unable to resolve --remote: pass --remote <user>, set AQH__PROJECT__USER / AQH_USER, or configure config/auto_compute.yaml' >&2
    exit 2
}
command -v imsg >/dev/null || {
    printf '%s\n' 'imsg is required' >&2
    exit 2
}
command -v jq >/dev/null || {
    printf '%s\n' 'jq is required' >&2
    exit 2
}
[[ -r "$rundir/daemon.pid" ]] || {
    printf 'fresh rundir is missing daemon.pid: %s\n' "$rundir" >&2
    exit 2
}
auth_started_epoch=$(
    "$PY" -c \
        'import os, sys; print(int(os.path.getmtime(sys.argv[1])))' \
        "$rundir/daemon.pid"
)
[[ "$auth_started_epoch" =~ ^[1-9][0-9]*$ ]] || {
    printf '%s\n' 'unable to determine bastion login start time' >&2
    exit 2
}

tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/aqh-imsg-mfa.XXXXXX")
fifo="$tmpdir/events.fifo"
watch_err="$tmpdir/watch.stderr"
watch_pid=

stop_watcher() {
    local attempt
    [[ -n "${watch_pid:-}" ]] || return 0
    if kill -0 "$watch_pid" 2>/dev/null; then
        kill "$watch_pid" 2>/dev/null || true
        for attempt in 1 2 3 4 5 6 7 8 9 10; do
            kill -0 "$watch_pid" 2>/dev/null || break
            sleep 0.05
        done
        kill -9 "$watch_pid" 2>/dev/null || true
    fi
    wait "$watch_pid" 2>/dev/null || true
    watch_pid=
}

cleanup() {
    stop_watcher
    exec 9>&- 2>/dev/null || true
    rm -rf "$tmpdir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkfifo "$fifo"
# Capture the global Messages watermark before arming either consumer. Prefer
# the constant-time database aggregate because a 30-chat imsg walk creates a
# race with SMS that Aliyun may auto-send as soon as the MFA prompt appears.
# The login-start timestamp remains a second freshness gate for a message that
# arrived before this helper could capture its row-id baseline.
baseline_sqlite=$(sqlite_latest_row_id 2>/dev/null || true)
baseline_imsg=
if [[ ! "$baseline_sqlite" =~ ^[1-9][0-9]*$ ]]; then
    baseline_imsg=$(latest_row_id 2>/dev/null || true)
fi
baseline_row_id=0
[[ "$baseline_imsg" =~ ^[1-9][0-9]*$ ]] && baseline_row_id=$baseline_imsg
if [[ "$baseline_sqlite" =~ ^[1-9][0-9]*$ ]] && ((baseline_sqlite > baseline_row_id)); then
    baseline_row_id=$baseline_sqlite
fi
[[ "$baseline_row_id" =~ ^[1-9][0-9]*$ ]] || {
    printf '%s\n' 'unable to determine imsg message row-id baseline' >&2
    exit 1
}

# Open both ends before launching imsg so the watcher cannot block on opening
# the FIFO.  The history fallback covers imsg versions that miss filesystem
# events when stdout is redirected.
exec 9<>"$fifo"
imsg watch --json --debounce 100ms --since-rowid "$baseline_row_id" >"$fifo" 2>"$watch_err" &
watch_pid=$!

if ! kill -0 "$watch_pid" 2>/dev/null; then
    printf '%s\n' \
        '[mfa-sms] imsg watch unavailable; continuing with history/database polling' >&2
    sed -n '1,20p' "$watch_err" >&2
    wait "$watch_pid" 2>/dev/null || true
    watch_pid=
fi

if [[ -n "$direct_prompt" ]]; then
    printf 'SMS\r' >"$rundir/in.fifo"
else
    "$PY" "$BASTION" send SMS --enter --remote "$remote" --session "$session" --run "$rundir" >/dev/null
fi

checkpoint_count=${#checkpoint_seconds[@]}
final_checkpoint=${checkpoint_seconds[$((checkpoint_count - 1))]}
checkpoint_index=0
started_at=$SECONDS

printf '[mfa-sms] armed checkpoints: 60s, 180s, 360s, 600s\n' >&2
otp=
deadline=$((started_at + final_checkpoint))
consecutive_history_failures=0
history_degraded=0
sqlite_degraded=0
while ((SECONDS < deadline)); do
    if [[ -n "$watch_pid" ]] && IFS= read -r -t 1 event <&9; then
        if otp=$(extract_otp "$event" "$baseline_row_id"); then
            break
        fi
    fi
    if otp=$(sqlite_otp_since "$baseline_row_id" "$auth_started_epoch" "$deadline"); then
        break
    else
        sqlite_rc=$?
        case "$sqlite_rc" in
            1)
                sqlite_degraded=0
                ;;
            2)
                if ((sqlite_degraded == 0)); then
                    printf '%s\n' \
                        '[mfa-sms] direct row-id poll unavailable; imsg history remains active' >&2
                    sqlite_degraded=1
                fi
                ;;
            124)
                report_due_checkpoints "$((SECONDS - started_at))"
                break
                ;;
            *)
                printf 'Messages database fallback failed with rc=%s\n' "$sqlite_rc" >&2
                ;;
        esac
    fi
    if otp=$(history_otp_since "$baseline_row_id" "$auth_started_epoch" "$deadline"); then
        break
    else
        history_rc=$?
        case "$history_rc" in
            1)
                consecutive_history_failures=0
                ;;
            2)
                # A transient chat.db lock/read timeout must not discard the
                # other SMS consumers.  Every individual command and the outer
                # deadline remain independently bounded.
                ((consecutive_history_failures += 1))
                if ((consecutive_history_failures >= 5 && history_degraded == 0)); then
                    printf '%s\n' \
                        '[mfa-sms] imsg history degraded; other SMS consumers remain active' >&2
                    history_degraded=1
                fi
                sleep 0.2
                ;;
            124)
                report_due_checkpoints "$((SECONDS - started_at))"
                break
                ;;
            *)
                printf 'imsg history fallback failed with rc=%s\n' "$history_rc" >&2
                exit "$history_rc"
                ;;
        esac
    fi
    if [[ -n "$watch_pid" ]] && ! kill -0 "$watch_pid" 2>/dev/null; then
        printf '%s\n' \
            '[mfa-sms] imsg watch exited; continuing with history/database polling' >&2
        sed -n '1,20p' "$watch_err" >&2
        wait "$watch_pid" 2>/dev/null || true
        watch_pid=
    fi
    report_due_checkpoints "$((SECONDS - started_at))"
done

[[ -n "$otp" ]] || {
    report_due_checkpoints "$final_checkpoint"
    printf '%s\n' \
        'no fresh Aliyun SMS code arrived after checkpoints 60s/180s/360s/600s' >&2
    exit 124
}

# Stop watching as soon as the one-time code is captured.
stop_watcher

if [[ -n "$direct_prompt" ]]; then
    status=$("$PY" "$DRIVER" --run "$rundir" status 2>&1 || true)
    screen=$("$PY" "$DRIVER" --run "$rundir" screen 2>&1 || true)
    if [[ "$status" != *'ALIVE'* || "$status" == *'child   : exited'* || "$screen" != *'Mfa Code'* ]]; then
        printf '%s\n' 'generic MFA PTY is no longer at the MFA prompt' >&2
        exit 1
    fi
    # Do not place the one-time code in argv or stdout.
    printf '%s\r' "$otp" >"$rundir/in.fifo"
    unset otp
    "$PY" "$DRIVER" --run "$rundir" wait "$direct_prompt" --timeout 30 >/dev/null
    printf '[mfa-sms] generic PTY accepted MFA; prompt=%s\n' "$direct_prompt"
else
    status=$("$PY" "$BASTION" status --remote "$remote" --session "$session" --run "$rundir" 2>&1 || true)
    screen=$("$PY" "$BASTION" screen --remote "$remote" --session "$session" --run "$rundir" 2>&1 || true)
    if [[ "$status" != *'session : ALIVE'* || "$status" == *'child   : exited'* || "$screen" != *'Mfa Code'* ]]; then
        rundir="${rundir%/}-relogin-$(date -u +%Y%m%dT%H%M%SZ)"
        "$PY" "$BASTION" login --remote "$remote" --session "$session" --run "$rundir" >/dev/null
    fi

    printf '%s\n' "$otp" | "$PY" "$BASTION" mfa --code-stdin --line "$asset_line" --remote "$remote" --session "$session" --run "$rundir"
    unset otp
fi
printf 'MFA_RUN_DIR=%s\n' "$rundir"
