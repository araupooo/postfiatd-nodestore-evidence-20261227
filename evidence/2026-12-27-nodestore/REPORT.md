# postfiatd NodeStore: node storage, fetch/store, cache, backends

Pinned source commit: `0085a1ff885d6a446369cf73a4430f75af22be55`. All citations are `path:line` in that tree,
verified with `grep -n` on a local checkout. The accompanying harness is a
stdlib-only synthetic model; it does not execute postfiatd.

## 1. Objects and keys

A `NodeObject` is a type, a 256-bit hash, and a variable-length blob; the
header notes no check that the hash matches the data
(`src/xrpld/nodestore/NodeObject.h:40`). Types are `hotUNKNOWN=0`,
`hotLEDGER=1`, `hotACCOUNT_NODE=3`, `hotTRANSACTION_NODE=4`, and
`hotDUMMY=512` for an invalid or missing object
(`src/xrpld/nodestore/NodeObject.h:32`). The key size is 32 bytes
(`src/xrpld/nodestore/NodeObject.h:52`). Construction goes through
`createObject` (`src/xrpld/nodestore/NodeObject.h:83`).

Backend return codes are `ok`, `notFound`, `dataCorrupt`, `unknown`,
`backendError`, with `customCode=100` for extensions
(`src/xrpld/nodestore/Types.h:44`). Batch constants:
`batchWritePreallocationSize=256` (`src/xrpld/nodestore/Types.h:34`) and
`batchWriteLimitSize=65536` (`src/xrpld/nodestore/Types.h:40`).

## 2. Database interface

`Database` (`src/xrpld/nodestore/Database.h:51`) persists all ledger data as
node objects (`src/xrpld/nodestore/Database.h:44`). It exposes
`importDatabase` (`src/xrpld/nodestore/Database.h:84`), `store`
(`src/xrpld/nodestore/Database.h:105`), `fetchNodeObject`
(`src/xrpld/nodestore/Database.h:141`, returning `nullptr` when the object
is known absent, not found, or failed to load,
`src/xrpld/nodestore/Database.h:129`), `asyncFetch`
(`src/xrpld/nodestore/Database.h:160`), and `sweep`, which removes expired
positive and negative cache entries (`src/xrpld/nodestore/Database.h:165`).

Import walks the source with `for_each` and flushes a batch whenever it
reaches 256 objects, plus a final non-empty remainder
(`src/xrpld/nodestore/detail/Database.cpp:200`,
`src/xrpld/nodestore/detail/Database.cpp:231`,
`src/xrpld/nodestore/detail/Database.cpp:236`).

## 3. Backend interface and factories

`Backend` (`src/xrpld/nodestore/Backend.h:39`) requires `fetch`
(`src/xrpld/nodestore/Backend.h:98`), `fetchBatch`
(`src/xrpld/nodestore/Backend.h:102`), `store`
(`src/xrpld/nodestore/Backend.h:111`), `storeBatch`
(`src/xrpld/nodestore/Backend.h:118`), `for_each`
(`src/xrpld/nodestore/Backend.h:130`), `getWriteLoad`
(`src/xrpld/nodestore/Backend.h:134`), and `setDeletePath`
(`src/xrpld/nodestore/Backend.h:138`).

The manager selects a factory by the configured `type`, case-insensitively,
and fails when the type is empty or unknown
(`src/xrpld/nodestore/detail/ManagerImp.cpp:45`,
`src/xrpld/nodestore/detail/ManagerImp.cpp:106`). It opens the backend and
wraps it in `DatabaseNodeImp`
(`src/xrpld/nodestore/detail/ManagerImp.cpp:73`). Registered backend names:
`Memory` (`src/xrpld/nodestore/backend/MemoryFactory.cpp:235`), `none`
(`src/xrpld/nodestore/backend/NullFactory.cpp:128`), `NuDB`
(`src/xrpld/nodestore/backend/NuDBFactory.cpp:384`), and `RocksDB`
(`src/xrpld/nodestore/backend/RocksDBFactory.cpp:480`).

NuDB compresses on store and decompresses on fetch
(`src/xrpld/nodestore/backend/NuDBFactory.cpp:213`,
`src/xrpld/nodestore/backend/NuDBFactory.cpp:255`). RocksDB instead stores
the plain encoded blob through a `BatchWriter`
(`src/xrpld/nodestore/backend/RocksDBFactory.cpp:354`,
`src/xrpld/nodestore/backend/RocksDBFactory.cpp:370`) and decodes on fetch
(`src/xrpld/nodestore/backend/RocksDBFactory.cpp:300`). The batch writer
blocks producers once the pending set reaches the 65536 limit
(`src/xrpld/nodestore/detail/BatchWriter.cpp:46`) and writes the swapped-out
set via its callback (`src/xrpld/nodestore/detail/BatchWriter.cpp:105`).

## 4. On-disk blob format

`EncodedBlob` writes 8 prefix bytes (zero; older code stored a ledger index
there), one type byte at offset 8, then the payload; the key is the 32-byte
hash (`src/xrpld/nodestore/detail/EncodedBlob.h:36`,
`src/xrpld/nodestore/detail/EncodedBlob.h:100`). Payloads up to the
preallocated 9+1024-byte buffer avoid heap allocation
(`src/xrpld/nodestore/detail/EncodedBlob.h:69`).

`DecodedBlob` mirrors the layout (`src/xrpld/nodestore/detail/DecodedBlob.cpp:32`):
success requires more than 9 bytes and a type in
{hotUNKNOWN, hotLEDGER, hotACCOUNT_NODE, hotTRANSACTION_NODE}
(`src/xrpld/nodestore/detail/DecodedBlob.cpp:64`); any other type byte, or a
body-less record, fails. Note the type is a single byte, so `hotDUMMY=512`
can never round-trip through this format; it exists only in memory.

## 5. Codec and varint

The NuDB codec prefixes a varint type: 0 uncompressed, 1 LZ4, 2 masked
inner node, 3 full inner node (`src/xrpld/nodestore/detail/codec.h:101`).
Decompression dispatches on that type and throws on anything else
(`src/xrpld/nodestore/detail/codec.h:111`,
`src/xrpld/nodestore/detail/codec.h:207`). Type 2 carries a 16-bit mask plus
one 32-byte hash per set bit and expands to the 525-byte inner-node body;
an empty mask, a short record, or trailing bytes all throw
(`src/xrpld/nodestore/detail/codec.h:137`). Type 3 requires exactly
16*32 hash bytes (`src/xrpld/nodestore/detail/codec.h:188`). Compression
recognises a 525-byte inner node and emits type 2 below 16 present hashes,
type 3 at 16 (`src/xrpld/nodestore/detail/codec.h:222`); everything else is
LZ4 (type 1), since uncompressed output is no longer produced
(`src/xrpld/nodestore/detail/codec.h:291`).

The varint is base-127, not base-128: digits are `v % 127` with the high bit
as continuation (`src/xrpld/nodestore/detail/varint.h:103`), so 127 encodes
as two bytes. Reading returns 0 consumed on truncation or overflow
(`src/xrpld/nodestore/detail/varint.h:57`).

## 6. Cache, fetch, and store

`DatabaseNodeImp` builds a `TaggedCache` only when `cache_size` or
`cache_age` is non-zero, and rejects negative values
(`src/xrpld/nodestore/detail/DatabaseNodeImp.h:48`). Store writes through to
the backend, then canonicalizes into the cache, replacing a negative entry
(`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:26`).

Fetch checks the cache first (`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:78`).
A cached `hotDUMMY` is a negative hit and returns `nullptr` without touching
the backend (`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:134`). On a
cache miss the backend is queried
(`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:90`): an `ok` result is
canonicalized into the cache, and an `ok`-but-null result installs a
`hotDUMMY` negative entry
(`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:103`); `notFound` and
`dataCorrupt` write no negative entry, so they are re-queried next time
(`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:117`). `fetchBatch` splits
cache hits from misses and only sends misses to the backend
(`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:145`,
`src/xrpld/nodestore/detail/DatabaseNodeImp.cpp:177`).

## 7. Rotating database

`DatabaseRotating` holds a writable and an archive backend; old backends are
rotated out and deleted (`src/xrpld/nodestore/DatabaseRotating.h:28`).
Fetch tries writable first, then archive
(`src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:149`). An archive hit is
copied forward into the writable backend only when `duplicate` is set or a
rotation is in flight; the in-flight case also increments a copy-forward
counter, because the archive is about to be deleted and a cache-only copy
would not survive (`src/xrpld/nodestore/DatabaseRotating.h:59`,
`src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:207`). Ordinary archive
reads outside rotation are not copied.

## 8. Model results

`harness/model.py` checks these rules on synthetic inputs: base-127 varint
round-trips and truncation, the 9-byte blob format and its type gate, codec
types 0/2/3 including mask expansion and every throw path, positive and
negative cache behaviour, rotating copy-forward conditions, and import
flush thresholds. Type 1 LZ4 payload bytes are framed, not reproduced.

- Cases: 58 passed / 58 total
- Digest (SHA-256 of canonical case list): `414e11240a48ccac149a47861d7f00aa05fc166e24abeb246e6a4dc6c8fd72bd`
- Logs: `logs/harness.json`, `logs/harness.log` (unedited)
- The model does not execute postfiatd.
