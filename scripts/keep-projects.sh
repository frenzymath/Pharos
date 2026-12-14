#!/bin/bash
# Keep the named projects' machinery running, so their main agents never have
# to. Every two minutes, for each project named on the command line:
#   - the main agent: its tmux session gone -> `pharos main start`; its footer
#     says "Goal stalled" (a provider error ended its turn) -> type "/goal resume";
#   - the verify service down -> `pharos verify up` (a port answered by another
#     process is logged, not touched);
#   - the index service down -> `pharos index up` (the same);
#   - the monitor down -> `pharos monitor up`;
#   - a worker loop dead (gone without a stop, the deadline or an error) ->
#     `pharos start`; stuck (a round past 1.5x its hard timeout) ->
#     `pharos stop --force`, then `pharos start` unless a stop was asked for;
#     any other worker fault (an error, failing rounds, silence) is logged;
#   - every four hours -> `pharos evaluate`, an independent progress evaluation;
#   - once a day -> `pharos new-directions`, a helper proposing new directions
#     (PHAROS_NEW_DIRECTIONS_EVERY seconds between them; 0 turns it off).
# It never assigns work, never writes a project's stores, and never repairs the
# host: codex versions, credentials, the network and the disk are the operator's.
#
#   tmux new-session -d -s pharos-keep "scripts/keep-projects.sh <project>..."
# Stop it, or restart it without a project, before pausing that project on
# purpose. Log: runtime/logs/keep-projects.log, one line per scan.
[ $# -gt 0 ] || { echo "usage: $0 <project>..." >&2; exit 2; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/scripts/env.sh"
cd "$ROOT" || exit 1                  # the repo root: every verb, the project named
INTERVAL=${PHAROS_KEEP_INTERVAL:-120}
EVALUATE_EVERY=14400
DIRECTIONS_EVERY=${PHAROS_NEW_DIRECTIONS_EVERY:-86400}
LOG="$PHAROS_RUNTIME/logs/keep-projects.log"
STAMPS="$PHAROS_RUNTIME/run/keep-projects"
mkdir -p "$(dirname "$LOG")" "$STAMPS"

# due <name> <seconds>: true once <seconds> have passed since the last time it
# was true; the first call starts the clock.
due() {
  local f="$STAMPS/$1"
  [ "$2" -gt 0 ] || return 1
  [ -e "$f" ] || { touch "$f"; return 1; }
  [ $(( $(date +%s) - $(stat -c %Y "$f") )) -ge "$2" ] && touch "$f"
}

# detached, so a long session never holds up the scan; its own log is the
# record. Sessions run on the project's model, as the main agent's helpers do.
bg() {
  local model
  model=$(jq -r '.model // empty' "$PHAROS_AGENTS_ROOT/$1/project.json" 2>/dev/null)
  shift
  PHAROS_CODEX_MODEL=${model:-$PHAROS_CODEX_MODEL} setsid "$@" >/dev/null 2>&1 < /dev/null &
}

while :; do
  line="$(date '+%F %T')"
  for p in "$@"; do
    acts=()
    read -r state sess _ < <(pharos main status "$p")
    case "$state" in
      down) if pharos main start "$p" >/dev/null; then acts+=(main-start); else acts+=(main-start-failed); fi ;;
      up) if tmux capture-pane -pt "=$sess:" -S -12 | grep -q 'Goal stalled'; then
            tmux send-keys -t "=$sess:" "/goal resume"; sleep 1; tmux send-keys -t "=$sess:" Enter
            acts+=(resumed)
          fi ;;
      *) acts+=(main-unknown) ;;
    esac
    read -r vstate _ < <(pharos verify status "$p")
    if [ "$vstate" = down ] || [ "$vstate" = stale ]; then
      pharos verify up "$p" >/dev/null
      read -r vstate _ < <(pharos verify status "$p")
      if [ "$vstate" = ours ]; then acts+=(verify-up); else acts+=("verify-up-failed:$vstate"); fi
    elif [ "$vstate" != ours ]; then
      acts+=("verify-$vstate")
    fi
    read -r istate _ < <(pharos index status "$p")
    if [ "$istate" = down ] || [ "$istate" = stale ]; then
      pharos index up "$p" >/dev/null
      read -r istate _ < <(pharos index status "$p")
      if [ "$istate" = ours ]; then acts+=(index-up); else acts+=("index-up-failed:$istate"); fi
    elif [ "$istate" != ours ]; then
      acts+=("index-$istate")
    fi
    read -r mstate _ < <(pharos monitor status "$p")
    if [ "$mstate" != up ]; then
      pharos monitor up "$p" >/dev/null
      read -r mstate _ < <(pharos monitor status "$p")
      if [ "$mstate" = up ]; then acts+=(monitor-up); else acts+=(monitor-up-failed); fi
    fi
    # dead and stuck loops are restarted (a stuck one is not, after a stop was
    # asked for); any other fault is logged
    while read -r w label; do
      case "$label" in
        dead|stuck?)
          if [ "$label" = "stuck?" ]; then
            pharos stop "$p/$w" --force >/dev/null
            [ -e "$PHAROS_AGENTS_ROOT/$p/workers/$w/.stop" ] && { acts+=("stopped:$w"); continue; }
          fi
          r=$(pharos start "$p/$w" | awk '{print $2}')
          if [ "$r" = started ]; then acts+=("start:$w"); else acts+=("start-${r:-failed}:$w"); fi ;;
        *) acts+=("${label// /}:$w") ;;
      esac
    done < <(pharos status "$p" --json | jq -r '.[] | .label as $l | select(["working", "stopped", "created", "deadline", "max_rounds", "terminated"] | index($l) == null) | "\(.worker) \(.label)"')
    if due "$p.evaluate" "$EVALUATE_EVERY"; then
      bg "$p" pharos evaluate "$p"; acts+=(evaluate)
    fi
    if due "$p.new-directions" "$DIRECTIONS_EVERY"; then
      bg "$p" pharos new-directions "$p"; acts+=(new-directions)
    fi
    line="$line $p:$(IFS=,; echo "${acts[*]:-ok}")"
  done
  echo "$line" >> "$LOG"
  sleep "$INTERVAL"
done
