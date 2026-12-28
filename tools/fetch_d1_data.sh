#!/bin/sh
# fetch_d1_data.sh - download the public messages used to score the D1 extractor into
# D1_gated_agent/data/public/ (not committed) and check each sha256. Needs curl and python3.
set -eu
DIR=$(cd "$(dirname "$0")/.." && pwd)/D1_gated_agent/data
mkdir -p "$DIR/public"
python3 -c "
import json
for name, p in json.load(open('$DIR/public_pin.json')).items(): print(name, p['url'], p['sha256'])" |
while read -r NAME URL SHA; do
  OUT="$DIR/public/$NAME"
  curl -fsSL "$URL" -o "$OUT.tmp"
  GOT=$(python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$OUT.tmp")
  if [ "$GOT" != "$SHA" ]; then echo "$NAME: sha256 mismatch: got $GOT, pinned $SHA" >&2; rm -f "$OUT.tmp"; exit 1; fi
  mv "$OUT.tmp" "$OUT"; echo "$NAME ok"
done
