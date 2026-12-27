# CI evidence

Two workflows run on push and manual dispatch:

- `.github/workflows/ci.yml` reruns the harness, asserts
  `passed == total` and `overall_pass`, byte-compares fresh JSON/log output
  against the committed logs, runs the upstream-pin anchor check, verifies
  `MANIFEST.sha256`, confirms a one-byte tamper is detected, and repeats the
  harness plus manifest check in a clean clone with byte-identical output.
- `.github/workflows/tamper-abort.yml` appends one byte to a copy of the
  evidence set and requires `sha256sum -c MANIFEST.sha256` to exit non-zero.

Expected harness result: 58 passed / 58 total, digest
`414e11240a48ccac149a47861d7f00aa05fc166e24abeb246e6a4dc6c8fd72bd`.

CI proves the synthetic model is deterministic, the committed logs match a
fresh run, and the manifest detects tampering. It does not build or execute
postfiatd; source claims rest on the `path:line` citations in `REPORT.md`
against pinned commit `0085a1ff885d6a446369cf73a4430f75af22be55`, checkable with
`scripts/verify-upstream-pin.sh` and `UPSTREAM_DIR` set to that checkout.
