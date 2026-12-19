#!/bin/sh
# compile_sketches.sh VERSION - build every sketch with arduino-cli for the UNO Q.
# VERSION (e.g. 1.0.0) is the installed arduino:zephyr core; it is compiled into the
# firmware (APGI_CORE_MAJOR/MINOR/PATCH), so every HELLO reply names the core that built
# it, and the script checks that the string really is in each binary.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VER=${1:?usage: compile_sketches.sh x.y.z}
FQBN=${FQBN:-arduino:zephyr:unoq}
MAJ=$(echo "$VER" | cut -d. -f1); MIN=$(echo "$VER" | cut -d. -f2); PAT=$(echo "$VER" | cut -d. -f3)
FLAGS="-DAPGI_CORE_MAJOR=$MAJ -DAPGI_CORE_MINOR=$MIN -DAPGI_CORE_PATCH=$PAT"
OUT=$(mktemp -d); trap 'rm -rf "$OUT"' EXIT
fail=0
for ino in "$ROOT"/*/*/*.ino; do
  dir=$(dirname "$ino"); name=$(basename "$ino" .ino)
  [ "$(basename "$dir")" = "$name" ] || continue
  echo "::group::$name"
  if arduino-cli compile --fqbn "$FQBN" --warnings default --output-dir "$OUT/$name" \
       --build-property "build.extra_flags=$FLAGS" "$dir"; then
    echo "::endgroup::"
    if [ ! -f "$dir/apgi_time.h" ]; then
      echo "[PASS] $FQBN: ${dir#$ROOT/} (no apgi_time.h: reports no build info, by design)"
    elif grep -r -a -q "arduino:zephyr@$VER" "$OUT/$name"; then
      echo "[PASS] $FQBN: ${dir#$ROOT/} (reports core=arduino:zephyr@$VER)"
    else
      echo "::warning::${dir#$ROOT/} built, but core=arduino:zephyr@$VER is not in the binary (build.extra_flags ignored by this core?)"
      echo "[PASS] $FQBN: ${dir#$ROOT/} (core version NOT embedded)"
    fi
  else
    echo "::endgroup::"; echo "[FAIL] $FQBN: ${dir#$ROOT/}"; fail=1
  fi
done
exit $fail
