#!/usr/bin/env bash
# Verify the pinned-commit anchors cited in REPORT.md.
# With UPSTREAM_DIR set to a checkout of the pinned commit, each anchor
# line is grepped in that tree (read-only). Without it, the recorded pin
# and anchor list in the evidence set are checked instead.
set -euo pipefail
PIN="0085a1ff885d6a446369cf73a4430f75af22be55"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
grep -q "$PIN" "$HERE/REPORT.md"
grep -q "$PIN" "$HERE/INDEX.md"
echo "pin recorded: $PIN"

# file|line|expected-substring
ANCHORS=(
  "src/xrpld/nodestore/NodeObject.h|32|enum NodeObjectType"
  "src/xrpld/nodestore/NodeObject.h|52|keyBytes = 32"
  "src/xrpld/nodestore/Types.h|34|batchWritePreallocationSize = 256"
  "src/xrpld/nodestore/Types.h|40|batchWriteLimitSize = 65536"
  "src/xrpld/nodestore/Database.h|51|class Database"
  "src/xrpld/nodestore/Backend.h|39|class Backend"
  "src/xrpld/nodestore/detail/ManagerImp.cpp|45|ManagerImp::make_Backend"
  "src/xrpld/nodestore/backend/NuDBFactory.cpp|384|return \"NuDB\""
  "src/xrpld/nodestore/backend/RocksDBFactory.cpp|480|return \"RocksDB\""
  "src/xrpld/nodestore/detail/DatabaseNodeImp.cpp|79|cache_ ? cache_->fetch(hash)"
  "src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp|212|duplicate || rotationInFlight_"
  "src/xrpld/nodestore/detail/varint.h|103|write_varint"
  "src/xrpld/nodestore/detail/codec.h|111|nodeobject_decompress"
)

if [ -n "${UPSTREAM_DIR:-}" ] && [ -d "$UPSTREAM_DIR" ]; then
  for a in "${ANCHORS[@]}"; do
    IFS='|' read -r file line needle <<< "$a"
    actual="$(sed -n "${line}p" "$UPSTREAM_DIR/$file")"
    case "$actual" in
      *"$needle"*) echo "anchor OK $file:$line" ;;
      *) echo "anchor MISMATCH $file:$line: $actual" >&2; exit 1 ;;
    esac
  done
  echo "upstream anchors verified against $UPSTREAM_DIR"
else
  echo "UPSTREAM_DIR not set; recorded anchors:"
  printf '%s\n' "${ANCHORS[@]}"
fi
echo "pin check passed"
