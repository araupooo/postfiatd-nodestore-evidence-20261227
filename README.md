# postfiatd NodeStore analysis

Technical analysis of node storage in postfiatd at pinned commit
`0085a1ff885d6a446369cf73a4430f75af22be55`: node objects and keys, the database and backend interfaces,
Memory/none/NuDB/RocksDB backends, the 9-byte on-disk blob format, the
nodeobject codec and base-127 varint, positive/negative caching, batch
writing and import, and rotating-backend copy-forward. Every source claim
cites an exact `path:line` in the pinned tree.

A stdlib-only Python model (`evidence/2026-12-27-nodestore/harness/model.py`)
re-implements those rules and checks them on synthetic inputs (58 cases).
It does not execute postfiatd.

## Layout

- `evidence/2026-12-27-nodestore/REPORT.md` — cited analysis
- `evidence/2026-12-27-nodestore/INDEX.md` — file index and reproduction steps
- `evidence/2026-12-27-nodestore/harness/model.py` — synthetic model
- `evidence/2026-12-27-nodestore/logs/` — unedited harness output (JSON + log)
- `evidence/2026-12-27-nodestore/scripts/verify-upstream-pin.sh` — anchor check
- `evidence/2026-12-27-nodestore/MANIFEST.sha256` — checksums of the evidence set
- `ci-evidence.md` — what CI runs and what it proves

## Reproduce

```sh
python3 evidence/2026-12-27-nodestore/harness/model.py
bash evidence/2026-12-27-nodestore/scripts/verify-upstream-pin.sh
cd evidence/2026-12-27-nodestore && sha256sum -c MANIFEST.sha256
```
