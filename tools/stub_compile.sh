#!/bin/sh
# stub_compile.sh - syntax-check every sketch with g++ against tools/stub_arduino/.
# A fast check that needs no Arduino core; it does NOT replace the real arduino:zephyr
# build, which CI runs (.github/workflows/check.yml, job "firmware").
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
CXX=${CXX:-g++}
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
fail=0
for ino in "$ROOT"/*/*/*.ino; do
  dir=$(dirname "$ino")
  name=$(basename "$ino" .ino)
  [ "$(basename "$dir")" = "$name" ] || continue          # Arduino rule: folder name = sketch name
  printf '#include <Arduino.h>\n#include "%s"\n' "$ino" > "$TMP/$name.cpp"
  if "$CXX" -std=gnu++17 -fsyntax-only -Wall -Wno-unused-function -Wno-unused-variable \
       -I"$ROOT/tools/stub_arduino" -I"$dir" "$TMP/$name.cpp" 2> "$TMP/$name.err"; then
    echo "[PASS] stub syntax check: ${dir#$ROOT/}"
  else
    echo "[FAIL] stub syntax check: ${dir#$ROOT/}"; sed 's/^/    /' "$TMP/$name.err" | head -40; fail=1
  fi
done
exit $fail
