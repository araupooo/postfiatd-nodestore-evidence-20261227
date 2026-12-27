# Index

Pinned source commit: `0085a1ff885d6a446369cf73a4430f75af22be55`.

| File | Contents |
|---|---|
| `REPORT.md` | Cited NodeStore analysis and model results |
| `INDEX.md` | This index |
| `harness/model.py` | Stdlib synthetic model, 58 cases, does not execute postfiatd |
| `logs/harness.json` | Unedited harness JSON output |
| `logs/harness.log` | Unedited harness log output |
| `scripts/verify-upstream-pin.sh` | Anchor check against a pinned checkout |
| `clean-clone-transcript.txt` | Clean-clone rerun transcript |
| `MANIFEST.sha256` | SHA-256 of the seven files above |

Digest: `414e11240a48ccac149a47861d7f00aa05fc166e24abeb246e6a4dc6c8fd72bd` (58/58 passed).

## Reproduce

```sh
python3 evidence/2026-12-27-nodestore/harness/model.py
bash evidence/2026-12-27-nodestore/scripts/verify-upstream-pin.sh
cd evidence/2026-12-27-nodestore && sha256sum -c MANIFEST.sha256
```

Set `UPSTREAM_DIR` to a checkout of the pinned commit for the anchor check
to grep the cited lines; without it the script verifies the pin string and
anchor list recorded here and in `REPORT.md`.
