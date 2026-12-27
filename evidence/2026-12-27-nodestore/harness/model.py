#!/usr/bin/env python3
"""Synthetic stdlib model of postfiatd NodeStore storage rules.

This model re-implements, on synthetic inputs only, the base-127 varint,
the 9-byte EncodedBlob/DecodedBlob database format, the nodeobject codec
type dispatch (0 uncompressed, 2 masked inner node, 3 full inner node;
type 1 LZ4 payload bytes are framed, not reproduced), positive/negative
cache behaviour, rotating-backend copy-forward conditions, and batch /
import flush thresholds read from the pinned source. It does not execute
postfiatd and does not link or load any upstream code.
"""
import hashlib
import json
import struct
import sys

HOT_UNKNOWN, HOT_LEDGER, HOT_ACCOUNT, HOT_TX, HOT_DUMMY = 0, 1, 3, 4, 512
KEY_BYTES = 32
BATCH_PREALLOC, BATCH_LIMIT = 256, 65536
STATUS = {"ok": 0, "notFound": 1, "dataCorrupt": 2, "unknown": 3,
          "backendError": 4, "customCode": 100}
INNER_PREFIX_PLACEHOLDER = 0x4E4F4445  # synthetic stand-in, value not modelled


def write_varint(v):
    out = bytearray()
    while True:
        d = v % 127
        v //= 127
        if v:
            d |= 0x80
        out.append(d)
        if not v:
            return bytes(out)


def read_varint(buf):
    """Mirror detail/varint.h: returns (value, consumed) or (None, 0)."""
    if not buf:
        return None, 0
    n = 0
    while buf[n] & 0x80:
        n += 1
        if n >= len(buf):
            return None, 0
    n += 1
    if n > len(buf):
        return None, 0
    if n == 1 and buf[0] == 0:
        return 0, 1
    t = 0
    for i in range(n - 1, -1, -1):
        t0 = t
        t = t * 127 + (buf[i] & 0x7F)
        if t <= t0 and not (i == n - 1 and t0 == 0):
            # upstream overflow guard: t <= t0 after a step
            if t0 != 0:
                return None, 0
    return t, n


def size_varint(v):
    n = 0
    while True:
        v //= 127
        n += 1
        if v == 0:
            return n


def encode_blob(obj_type, data, key):
    assert len(key) == KEY_BYTES
    return key, b"\x00" * 8 + bytes([obj_type & 0xFF]) + data


def decode_blob(value):
    """Return (success, type, data) mirroring DecodedBlob."""
    data_bytes = max(0, len(value) - 9)
    obj_type = value[8] if len(value) > 8 else HOT_UNKNOWN
    if len(value) > 9 and obj_type in (HOT_UNKNOWN, HOT_LEDGER,
                                       HOT_ACCOUNT, HOT_TX):
        return True, obj_type, value[9:9 + data_bytes]
    return False, obj_type, b""


def inner_node_body(hashes):
    """525-byte v1 inner-node body: 8 prefix + kind + prefix + 16*32."""
    assert len(hashes) == 16
    return (struct.pack(">II", 0, 0) + bytes([HOT_UNKNOWN])
            + struct.pack(">I", INNER_PREFIX_PLACEHOLDER)
            + b"".join(hashes))


def codec_compress_inner(hashes):
    present = [(i, h) for i, h in enumerate(hashes) if h != b"\x00" * 32]
    n = len(present)
    if n < 16:
        mask = 0
        for i, _ in present:
            mask |= 0x8000 >> i
        return write_varint(2) + struct.pack(">H", mask) + b"".join(
            h for _, h in present)
    return write_varint(3) + b"".join(h for _, h in present)


def codec_decompress(buf):
    """Types 0/2/3 fully; type 1 returns framed payload marker."""
    type_, vn = read_varint(buf)
    if vn == 0:
        raise ValueError("nodeobject decompress")
    rest = buf[vn:]
    if type_ == 0:
        return rest
    if type_ == 1:
        return ("lz4-framed", rest)
    if type_ == 2:
        if len(rest) < 2 + 32:
            raise ValueError("short inner node")
        mask = struct.unpack(">H", rest[:2])[0]
        rest = rest[2:]
        if mask == 0:
            raise ValueError("empty inner node")
        hashes = []
        for i in range(16):
            if mask & (0x8000 >> i):
                if len(rest) < 32:
                    raise ValueError("short inner node subsize")
                hashes.append(rest[:32])
                rest = rest[32:]
            else:
                hashes.append(b"\x00" * 32)
        if rest:
            raise ValueError("long inner node")
        return inner_node_body(hashes)
    if type_ == 3:
        if len(rest) != 16 * 32:
            raise ValueError("short full inner node")
        return inner_node_body([rest[i * 32:(i + 1) * 32]
                                for i in range(16)])
    raise ValueError(f"bad type={type_}")


class SyntheticDB:
    """DatabaseNodeImp cache/fetch semantics over a dict backend."""

    def __init__(self, cache=True):
        self.backend = {}
        self.cache = {} if cache else None
        self.backend_fetches = 0

    def store(self, obj_type, data, key):
        self.backend[key] = (obj_type, data)
        if self.cache is not None:
            self.cache[key] = (obj_type, data)  # replaces negative entry

    def fetch(self, key, backend_status="ok"):
        if self.cache is not None and key in self.cache:
            entry = self.cache[key]
            return None if entry[0] == HOT_DUMMY else entry
        self.backend_fetches += 1
        if backend_status != "ok":
            return None  # notFound/dataCorrupt: no negative entry written
        entry = self.backend.get(key)
        if self.cache is not None:
            self.cache[key] = entry if entry else (HOT_DUMMY, b"")
        return entry

    def fetch_batch(self, keys):
        return [self.fetch(k) for k in keys]


class Rotating:
    def __init__(self):
        self.writable, self.archive = {}, {}
        self.rotation_in_flight = False
        self.copy_forwards = 0

    def fetch(self, key, duplicate=False):
        if key in self.writable:
            return self.writable[key]
        entry = self.archive.get(key)
        if entry is not None and (duplicate or self.rotation_in_flight):
            if not duplicate:
                self.copy_forwards += 1
            self.writable[key] = entry
        return entry


def import_flushes(count):
    flushes, batch = [], 0
    for _ in range(count):
        batch += 1
        if batch >= BATCH_PREALLOC:
            flushes.append(batch)
            batch = 0
    if batch:
        flushes.append(batch)
    return flushes


def raises(fn):
    try:
        fn()
        return False
    except ValueError:
        return True


def main():
    cases = []

    def check(name, cond):
        cases.append({"name": name, "pass": bool(cond)})

    key = bytes(range(32))
    h = [bytes([i + 1]) * 32 for i in range(16)]
    zero = b"\x00" * 32

    for v in (0, 1, 126, 127, 128, 16129, 16130, 525, 2**32 - 1):
        enc = write_varint(v)
        check(f"varint-roundtrip-{v}",
              read_varint(enc) == (v, len(enc)) and size_varint(v) == len(enc))
    check("varint-base127-not-128", write_varint(127) == b"\x80\x01")
    check("varint-truncated", read_varint(b"\x80") == (None, 0))
    check("varint-empty", read_varint(b"") == (None, 0))
    check("type-values", (HOT_UNKNOWN, HOT_LEDGER, HOT_ACCOUNT, HOT_TX,
                          HOT_DUMMY) == (0, 1, 3, 4, 512))
    check("key-bytes-32", KEY_BYTES == 32)
    check("status-values", STATUS == {"ok": 0, "notFound": 1,
          "dataCorrupt": 2, "unknown": 3, "backendError": 4,
          "customCode": 100})
    check("batch-constants", (BATCH_PREALLOC, BATCH_LIMIT) == (256, 65536))

    k, blob = encode_blob(HOT_ACCOUNT, b"payload", key)
    check("encoded-key-is-hash", k == key)
    check("encoded-prefix-8-zero-type-at-8",
          blob[:8] == b"\x00" * 8 and blob[8] == HOT_ACCOUNT
          and blob[9:] == b"payload" and len(blob) == 16)
    for t in (HOT_UNKNOWN, HOT_LEDGER, HOT_ACCOUNT, HOT_TX):
        _, b = encode_blob(t, b"x", key)
        check(f"decoded-success-type-{t}", decode_blob(b) == (True, t, b"x"))
    check("decoded-rejects-type-2", decode_blob(b"\x00" * 8 + b"\x02x")[0] is False)
    check("decoded-rejects-8-bytes", decode_blob(b"\x00" * 8)[0] is False)
    check("decoded-rejects-9-bytes-no-body",
          decode_blob(b"\x00" * 8 + b"\x03")[0] is False)
    check("decoded-data-bytes", decode_blob(b"\x00" * 8 + b"\x01abcd")[2] == b"abcd")
    _, big = encode_blob(HOT_TX, b"y" * 2000, key)
    check("encoded-large-payload", len(big) == 2009
          and decode_blob(big)[2] == b"y" * 2000)

    check("codec-type0-uncompressed", codec_decompress(b"\x00abc") == b"abc")
    check("codec-type1-framed", codec_decompress(b"\x01zz")[0] == "lz4-framed")
    check("codec-bad-type-4", raises(lambda: codec_decompress(b"\x04zz")))
    check("codec-empty-throws", raises(lambda: codec_decompress(b"")))
    sparse = [h[0]] + [zero] * 14 + [h[15]]
    enc2 = codec_compress_inner(sparse)
    check("codec-inner-sparse-type2-mask",
          enc2[0] == 2 and struct.unpack(">H", enc2[1:3])[0] == 0x8001
          and len(enc2) == 1 + 2 + 64)
    check("codec-inner-sparse-roundtrip-525",
          codec_decompress(enc2) == inner_node_body(sparse)
          and len(codec_decompress(enc2)) == 525)
    enc15 = codec_compress_inner(h[:15] + [zero])
    check("codec-inner-15-still-type2", enc15[0] == 2 and len(enc15) == 483)
    enc16 = codec_compress_inner(h)
    check("codec-inner-16-type3", enc16[0] == 3 and len(enc16) == 513)
    check("codec-inner-full-roundtrip",
          codec_decompress(enc16) == inner_node_body(h))
    check("codec-type2-mask0-throws",
          raises(lambda: codec_decompress(b"\x02\x00\x00" + h[0])))
    check("codec-type2-short-throws",
          raises(lambda: codec_decompress(b"\x02\x80\x00" + b"\x01" * 10)))
    check("codec-type2-long-throws",
          raises(lambda: codec_decompress(enc2 + b"X")))
    check("codec-type3-wrong-size-throws",
          raises(lambda: codec_decompress(b"\x03" + b"\x01" * 100)))

    db = SyntheticDB()
    db.store(HOT_ACCOUNT, b"data", key)
    check("db-store-fetch-hit", db.fetch(key) == (HOT_ACCOUNT, b"data"))
    check("db-cache-hit-no-backend", db.backend_fetches == 0)
    miss = b"\xff" * 32
    check("db-miss-negative-cached",
          db.fetch(miss) is None and db.cache[miss][0] == HOT_DUMMY)
    n = db.backend_fetches
    check("db-negative-hit-no-backend",
          db.fetch(miss) is None and db.backend_fetches == n)
    db.store(HOT_LEDGER, b"now", miss)
    check("db-store-replaces-negative", db.fetch(miss) == (HOT_LEDGER, b"now"))
    db2 = SyntheticDB()
    check("db-notfound-status-no-negative",
          db2.fetch(key, "notFound") is None and key not in db2.cache)
    check("db-corrupt-status-no-negative",
          db2.fetch(key, "dataCorrupt") is None and key not in db2.cache)
    db3 = SyntheticDB(cache=False)
    db3.store(HOT_TX, b"t", key)
    check("db-no-cache-fetches-backend",
          db3.fetch(key) == (HOT_TX, b"t") and db3.fetch(key) is not None
          and db3.backend_fetches == 2)
    db4 = SyntheticDB()
    db4.store(HOT_ACCOUNT, b"a", key)
    batch = db4.fetch_batch([key, miss, key])
    check("db-fetch-batch-mixed",
          batch[0] == (HOT_ACCOUNT, b"a") and batch[1] is None
          and batch[2] == batch[0])

    rot = Rotating()
    rot.writable[key] = (HOT_ACCOUNT, b"w")
    rot.archive[key] = (HOT_ACCOUNT, b"a")
    check("rot-writable-first", rot.fetch(key) == (HOT_ACCOUNT, b"w"))
    rot2 = Rotating()
    rot2.archive[key] = (HOT_ACCOUNT, b"a")
    check("rot-archive-ordinary-no-copy",
          rot2.fetch(key) == (HOT_ACCOUNT, b"a") and key not in rot2.writable)
    check("rot-archive-duplicate-copies",
          rot2.fetch(key, duplicate=True) == (HOT_ACCOUNT, b"a")
          and rot2.writable[key] == (HOT_ACCOUNT, b"a")
          and rot2.copy_forwards == 0)
    rot3 = Rotating()
    rot3.archive[key] = (HOT_TX, b"a")
    rot3.rotation_in_flight = True
    check("rot-inflight-ordinary-copies-forward",
          rot3.fetch(key) == (HOT_TX, b"a") and key in rot3.writable
          and rot3.copy_forwards == 1)
    check("rot-miss-both", Rotating().fetch(key) is None)

    check("import-flush-256", import_flushes(256) == [256])
    check("import-flush-remainder", import_flushes(300) == [256, 44])
    check("import-flush-empty", import_flushes(0) == [])
    check("import-flush-two-full", import_flushes(512) == [256, 256])

    passed = sum(1 for c in cases if c["pass"])
    canonical = json.dumps(cases, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    for c in cases:
        print(f"{'PASS' if c['pass'] else 'FAIL'} {c['name']}",
              file=sys.stderr)
    print(f"passed={passed} total={len(cases)} digest={digest}",
          file=sys.stderr)
    print("synthetic model only; postfiatd was not executed",
          file=sys.stderr)
    json.dump({"model": "nodestore-synthetic", "executed_postfiatd": False,
               "passed": passed, "total": len(cases), "digest": digest,
               "overall_pass": passed == len(cases), "cases": cases},
              sys.stdout, indent=2, sort_keys=True)
    print()
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
