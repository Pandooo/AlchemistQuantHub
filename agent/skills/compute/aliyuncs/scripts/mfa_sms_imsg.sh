#!/usr/bin/env bash
# Low-latency Aliyun Bastionhost SMS MFA via the local Messages database.
#
# Preconditions:
#   1. bastion.py login has reached the MFA prompt in --run.
#   2. imsg and jq can read ~/Library/Messages/chat.db.
#
# A global Messages row-id baseline is captured before "SMS" is sent.  The
# helper then combines an armed imsg watcher with two low-latency compensators:
# an imsg history scan without timestamp filters, plus a read-only row-id scan
# of the same Messages database.  It captures only a newer inbound Aliyun
# verification message and immediately submits the code.  The code stays in
# memory, is passed over stdin, and is never printed by this script.

set -euo pipefail
set +x

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$HERE/../../../../.." && pwd)
PY="$ROOT/.venv/bin/python3"
BASTION="$HERE/bastion.py"

remote=panyue
session=default
rundir=
asset_line=1
checkpoint_seconds=(30 60 90 120)
legacy_timeout=
selftest=0
message_db="${HOME}/Library/Messages/chat.db"

usage() {
    printf '%s\n' \
        "usage: mfa_sms_imsg.sh --run <fresh-rundir> [--remote panyue]" \
        "                        [--session default|ecs|rtx5000]" \
        "                        [--line 1]" \
        "       fixed SMS checkpoints: 30s, 60s, 90s, 120s" \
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
        --timeout)
            # Backward-compatible parser only.  A short timeout previously
            # caused valid SMS messages arriving near 30s to be discarded.
            # The helper now always observes all four fixed checkpoints.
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

extract_otp() {
    local event baseline row_id text
    event=$1
    baseline=${2:-0}
    row_id=$(jq -er '.id // 0' <<<"$event" 2>/dev/null) || return 1
    ((row_id > baseline)) || return 1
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

sqlite_otp_since() {
    local baseline absolute_deadline remaining command_timeout events event otp
    baseline=$1
    absolute_deadline=$2
    command -v sqlite3 >/dev/null || return 2
    [[ -r "$message_db" ]] || return 2
    remaining=$((absolute_deadline - SECONDS))
    ((remaining > 0)) || return 124
    command_timeout=$remaining
    ((command_timeout > 3)) && command_timeout=3
    events=$(run_bounded "$command_timeout" sqlite3 -readonly -json "$message_db" \
        "SELECT ROWID AS id, is_from_me, text
           FROM message
          WHERE ROWID > $baseline
            AND is_from_me = 0
            AND text IS NOT NULL
          ORDER BY ROWID ASC
          LIMIT 100;" 2>/dev/null) || return 2
    [[ -n "$events" ]] || return 1
    while IFS= read -r event; do
        if otp=$(extract_otp "$event" "$baseline"); then
            printf '%s' "$otp"
            return 0
        fi
    done < <(jq -c '.[]?' <<<"$events" 2>/dev/null)
    return 1
}

history_otp_since() {
    local baseline absolute_deadline remaining command_timeout chats chat_ids chat_id events event otp
    baseline=$1
    absolute_deadline=$2
    remaining=$((absolute_deadline - SECONDS))
    ((remaining > 0)) || return 124
    command_timeout=$remaining
    ((command_timeout > 3)) && command_timeout=3
    chats=$(run_imsg "$command_timeout" chats --limit 60 --json 2>/dev/null) || return 2
    chat_ids=$(jq -r '.id // empty' <<<"$chats" 2>/dev/null) || return 2
    [[ -n "$chat_ids" ]] || return 1
    while IFS= read -r chat_id; do
        [[ "$chat_id" =~ ^[0-9]+$ ]] || continue
        remaining=$((absolute_deadline - SECONDS))
        ((remaining > 0)) || return 124
        command_timeout=$remaining
        ((command_timeout > 3)) && command_timeout=3
        # Do not add a chat-timestamp filter here. imsg 0.5.0 may expose a
        # freshly inserted message before that projection has caught up. The
        # monotonic row-id gate is the sole freshness rule.
        events=$(run_imsg "$command_timeout" history --chat-id "$chat_id" --limit 5 --json 2>/dev/null) || continue
        while IFS= read -r event; do
            if otp=$(extract_otp "$event" "$baseline"); then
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
    from_me='{"id":102,"is_from_me":true,"text":"【阿里云】您的验证码是654321，工作人员不会索取，请勿泄漏。"}'
    unrelated='{"id":103,"is_from_me":false,"text":"普通短信 112233"}'
    variant='{"id":104,"is_from_me":false,"text":"阿里云：本次登录验证码为 234567，请勿告知他人。"}'
    [[ "$(extract_otp "$sample" 100)" == 123456 ]]
    [[ "$(extract_otp "$variant" 100)" == 234567 ]]
    ! extract_otp "$stale" 100 >/dev/null
    ! extract_otp "$from_me" 100 >/dev/null
    ! extract_otp "$unrelated" 100 >/dev/null
    [[ "${checkpoint_seconds[*]}" == "30 60 90 120" ]]
    checkpoint_count=${#checkpoint_seconds[@]}
    checkpoint_index=0
    report_due_checkpoints 29 2>/dev/null
    ((checkpoint_index == 0))
    report_due_checkpoints 30 2>/dev/null
    ((checkpoint_index == 1))
    report_due_checkpoints 59 2>/dev/null
    ((checkpoint_index == 1))
    report_due_checkpoints 60 2>/dev/null
    ((checkpoint_index == 2))
    report_due_checkpoints 90 2>/dev/null
    ((checkpoint_index == 3))
    report_due_checkpoints 120 2>/dev/null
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
        '[mfa-sms] --timeout is deprecated; using fixed checkpoints 30s/60s/90s/120s' >&2
fi
[[ -x "$PY" ]] || {
    printf 'missing project Python: %s\n' "$PY" >&2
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
# Capture the global Messages watermark before arming either consumer.  Prefer
# the database aggregate when available because it is independent of chat
# ordering; retain the imsg-derived watermark for portability and take the
# larger value.  No message body leaves the helper.
baseline_imsg=$(latest_row_id 2>/dev/null || true)
baseline_sqlite=$(sqlite_latest_row_id 2>/dev/null || true)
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

"$PY" "$BASTION" send SMS --enter --remote "$remote" --session "$session" --run "$rundir" >/dev/null

checkpoint_count=${#checkpoint_seconds[@]}
final_checkpoint=${checkpoint_seconds[$((checkpoint_count - 1))]}
checkpoint_index=0
started_at=$SECONDS

printf '[mfa-sms] armed checkpoints: 30s, 60s, 90s, 120s\n' >&2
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
    if otp=$(sqlite_otp_since "$baseline_row_id" "$deadline"); then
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
    if otp=$(history_otp_since "$baseline_row_id" "$deadline"); then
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
        'no new Aliyun SMS code arrived after checkpoints 30s/60s/90s/120s' >&2
    exit 124
}

# Stop watching as soon as the one-time code is captured.
stop_watcher

status=$("$PY" "$BASTION" status --remote "$remote" --session "$session" --run "$rundir" 2>&1 || true)
screen=$("$PY" "$BASTION" screen --remote "$remote" --session "$session" --run "$rundir" 2>&1 || true)
if [[ "$status" != *'session : ALIVE'* || "$status" == *'child   : exited'* || "$screen" != *'Mfa Code'* ]]; then
    rundir="${rundir%/}-relogin-$(date -u +%Y%m%dT%H%M%SZ)"
    "$PY" "$BASTION" login --remote "$remote" --session "$session" --run "$rundir" >/dev/null
fi

printf '%s\n' "$otp" | "$PY" "$BASTION" mfa --code-stdin --line "$asset_line" --remote "$remote" --session "$session" --run "$rundir"
unset otp
printf 'MFA_RUN_DIR=%s\n' "$rundir"
