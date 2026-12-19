#!/bin/sh
# fetch_golden.sh - download the SSOT golden vectors pinned in common/golden_pin.json
# into golden/golden_vectors.json and check their sha256. Needs curl and python3.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PIN="$ROOT/common/golden_pin.json"
get() { python3 -c "import json,sys; print(json.load(open('$PIN'))[sys.argv[1]])" "$1"; }
REPO=$(get repo); COMMIT=$(get commit); FILE=$(get path); SHA=$(get sha256)
mkdir -p "$ROOT/golden"
OUT="$ROOT/golden/golden_vectors.json"
curl -fsSL "https://raw.githubusercontent.com/$REPO/$COMMIT/$FILE" -o "$OUT.tmp"
GOT=$(python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$OUT.tmp")
if [ "$GOT" != "$SHA" ]; then
  echo "sha256 mismatch: got $GOT, pinned $SHA" >&2; rm -f "$OUT.tmp"; exit 1
fi
mv "$OUT.tmp" "$OUT"
echo "golden vectors $REPO@$(echo "$COMMIT" | cut -c1-12) -> golden/golden_vectors.json"
