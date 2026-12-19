#!/bin/sh
# run_raw.sh COMMAND [ARGS...] - run one host program in raw-UART mode and ALWAYS give the
# UART back, whether the program ends, fails, is interrupted (Ctrl+C) or killed (TERM/HUP).
#
#   sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py live --minutes 10
#
# The program runs as a tracked child and the wrapper waits for it interruptibly, so a
# signal sent to this script alone is forwarded to the program, which is reaped before the
# UART is given back. A SIGKILL or a power cut cannot be trapped: then run
# `sh tools/link.sh recover` (a reboot also restores the router: take masks it --runtime).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -gt 0 ] || { echo "usage: $0 COMMAND [ARGS...]"; exit 2; }
sh "$HERE/link.sh" take || exit 1          # a failed take rolls itself back
child=""
given=0
give_back() { [ "$given" = 1 ] || { given=1; sh "$HERE/link.sh" give; }; }
on_signal() {
  sig=$1; code=$2
  trap '' INT TERM HUP
  if [ -n "$child" ] && kill -0 "$child" 2>/dev/null; then
    kill -"$sig" "$child" 2>/dev/null
    wait "$child" 2>/dev/null
  fi
  give_back
  exit "$code"
}
trap 'give_back' EXIT
trap 'on_signal INT 130' INT
trap 'on_signal TERM 143' TERM
trap 'on_signal HUP 129' HUP
"$@" &
child=$!
wait "$child"
rc=$?
child=""
exit $rc
