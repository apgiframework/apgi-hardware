#!/bin/sh
# run_raw.sh COMMAND [ARGS...] - run one host program in raw-UART mode and ALWAYS give the
# UART back, whether the program ends, fails, is interrupted (Ctrl+C) or killed (TERM).
#
#   sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py live --minutes 10
#
# A SIGKILL or a power cut cannot be trapped: then run `sh tools/link.sh recover`
# (a reboot also restores the router, because take only masks it --runtime).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -gt 0 ] || { echo "usage: $0 COMMAND [ARGS...]"; exit 2; }
sh "$HERE/link.sh" take || exit 1
cleanup() { trap - EXIT INT TERM HUP; sh "$HERE/link.sh" give; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
"$@"
rc=$?
exit $rc
