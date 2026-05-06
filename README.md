# proto-vs-json-compression

When does compressed protobuf beat compressed JSON? Run `bench.py` to find out.

```
.venv/bin/python bench.py
```

## Results

Sizes in bytes. Δ columns = `(proto − json) / json`; **negative means protobuf is smaller**.

| Scenario | json | jsonGZ | jsonZS | jsonBR | proto | protGZ | protZS | protBR | Δraw | ΔGZ | ΔZS | ΔBR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| small_object (one tiny record) | 83 | 97 | 84 | 82 | 38 | 58 | 47 | 42 | −54.2% | −40.2% | −44.0% | −48.8% |
| numeric_heavy (15 numeric fields) | 261 | 196 | 193 | 176 | 108 | 125 | 117 | 112 | −58.6% | −36.2% | −39.4% | −36.4% |
| string_heavy (one long natural-language body) | 3640 | 370 | 341 | 326 | 3613 | 356 | 327 | 313 | −0.7% | −3.8% | −4.1% | −4.0% |
| sparse_optionals_dense_json (JSON keeps nulls) | 213 | 104 | 96 | 91 | 11 | 31 | 20 | 15 | −94.8% | −70.2% | −79.2% | −83.5% |
| sparse_optionals_omit_json (JSON omits unset) | 27 | 47 | 36 | 31 | 11 | 31 | 20 | 15 | −59.3% | −34.0% | −44.4% | −51.6% |
| nested_tree (depth 5, fanout 3 ≈ 364 nodes) | 16228 | 3170 | 2750 | 2634 | 4399 | 2825 | 2492 | 2384 | −72.9% | −10.9% | −9.4% | −9.5% |
| repeated_orders×10 (homogeneous list) | 1004 | 293 | 260 | 231 | 366 | 267 | 243 | 255 | −63.5% | −8.9% | −6.5% | +10.4% |
| repeated_orders×100 (homogeneous list) | 9955 | 1639 | 1319 | 1239 | 3668 | 1690 | 1541 | 1440 | −63.2% | **+3.1%** | +16.8% | +16.2% |
| repeated_orders×1000 (homogeneous list) | 99512 | 14533 | 11363 | 10555 | 36688 | 14426 | 12863 | 11783 | −63.1% | −0.7% | +13.2% | +11.6% |
| status_events×100 (low-cardinality strings) | 6674 | 770 | 681 | 593 | 2318 | 659 | 549 | 503 | −65.3% | −14.4% | −19.4% | −15.2% |
| status_events×1000 (low-cardinality strings) | 67926 | 6209 | 4894 | 4535 | 24090 | 5410 | 4613 | 4215 | −64.5% | −12.9% | −5.7% | −7.1% |
| bool_bag (20 booleans) | 231 | 102 | 95 | 80 | 20 | 40 | 29 | 24 | −91.3% | −60.8% | −69.5% | −70.0% |
| int_array×100 (uint, max=127; proto packs) | 328 | 199 | 185 | 156 | 102 | 122 | 111 | 106 | −68.9% | −38.7% | −40.0% | −32.1% |
| int_array×1000 (uint, max=127; proto packs) | 3142 | 1374 | 1299 | 1117 | 1003 | 929 | 947 | 903 | −68.1% | −32.4% | −27.1% | −19.2% |
| int_array×1000 (uint, max=2³¹−1; proto packs) | 10484 | 5401 | 4785 | 4586 | 4882 | 4438 | 4435 | 4285 | −53.4% | −17.8% | −7.3% | −6.6% |
| uuid_list×100 (high-entropy strings) | 3909 | 2243 | 1997 | 2006 | 3800 | 2202 | 2051 | 1930 | −2.8% | −1.8% | +2.7% | −3.8% |
| uuid_list×1000 (high-entropy strings) | 39009 | 22408 | 19239 | 19458 | 38000 | 22052 | 20022 | 18998 | −2.6% | −1.6% | +4.1% | −2.4% |
| binary_blob×1024B (proto bytes vs JSON base64) | 1382 | 1092 | 1095 | 1081 | 1027 | 1050 | 1037 | 1031 | −25.7% | −3.8% | −5.3% | −4.6% |
| binary_blob×65536B (proto bytes vs JSON base64) | 87398 | 66238 | 65833 | 65745 | 65540 | 65578 | 65550 | 65545 | −25.0% | −1.0% | −0.4% | −0.3% |

Compression: gzip level 9, zstd level 19, brotli quality 11.

## Takeaways

- **Protobuf almost always wins on raw bytes** (often 50–90% smaller).
- **After compression the gap narrows sharply.** General-purpose compressors recover most of JSON's verbosity.
- **Compressed protobuf still wins on**: tiny records, sparse optionals, packed numeric arrays, low-cardinality enum-ish strings, booleans.
- **Compressed JSON can match or beat protobuf on**: long homogeneous lists where field-name repetition compresses to almost nothing (see `repeated_orders×100`, where gzipped JSON is 3% *smaller* than gzipped protobuf), and large opaque blobs.
- High-entropy strings (UUIDs) and natural-language text are roughly a wash — the payload, not the framing, dominates.
