"""
Compare compressed protobuf vs compressed JSON across scenarios that probe
different payload shapes. Goal: identify when compressed protobuf is smaller.

Run: .venv/bin/python bench.py
"""
from __future__ import annotations

import gzip
import json
import random
import string
import zlib
from dataclasses import dataclass
from typing import Any, Callable

import brotli
import zstandard
from google.protobuf import json_format

import schema_pb2 as pb

# ----- deterministic data generators -----------------------------------------
RNG = random.Random(42)

LOREM = (
    "Lorem ipsum dolor sit amet, consectetur adipiscing elit. "
    "Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. "
    "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris "
    "nisi ut aliquip ex ea commodo consequat. Duis aute irure dolor in "
    "reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla "
    "pariatur. Excepteur sint occaecat cupidatat non proident, sunt in "
    "culpa qui officia deserunt mollit anim id est laborum."
)
REGIONS = ["us-east-1", "us-west-2", "eu-west-1", "ap-south-1", "sa-east-1"]
SKUS = ["WIDGET-A", "WIDGET-B", "GADGET-X", "GADGET-Y", "DOODAD-Z"]


def rand_str(n: int) -> str:
    return "".join(RNG.choices(string.ascii_letters + string.digits, k=n))


def rand_uuid() -> str:
    h = "".join(RNG.choices("0123456789abcdef", k=32))
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


# ----- scenario builders ------------------------------------------------------
# Each builder returns (proto_message, dict_for_json, label).
# We deliberately build the JSON dict from the SAME data, not via
# proto->json_format, so we can also probe "sparse JSON" (omit nones) vs
# "dense JSON" (emit nulls) which is a real-world choice.


def s_small_object():
    msg = pb.SmallObject(id=12345, name="Ada Lovelace",
                         email="ada@example.com", age=36, active=True)
    d = {"id": 12345, "name": "Ada Lovelace",
         "email": "ada@example.com", "age": 36, "active": True}
    return msg, d, "small_object (one tiny record)"


def s_numeric_heavy():
    msg = pb.NumericHeavy(
        id=987654321, ts_ms=1_704_067_200_000,
        cpu=0.7321, mem=0.5512, disk_read=12345.67, disk_write=8910.11,
        net_in=998877.66, net_out=556677.88,
        errors=3, requests=15234,
        p50=12.34, p95=87.65, p99=187.21,
        clock_skew_ns=-12345, uptime_s=86_400_000,
    )
    d = json_format.MessageToDict(msg, preserving_proto_field_name=True,
                                  always_print_fields_with_no_presence=True)
    return msg, d, "numeric_heavy (15 numeric fields)"


def s_string_heavy():
    body = (LOREM + " ") * 8
    msg = pb.StringHeavy(title="On the Origin of Widgets",
                         body=body, author="Charles Widget")
    d = {"title": msg.title, "body": msg.body, "author": msg.author}
    return msg, d, "string_heavy (one long natural-language body)"


def s_sparse_optionals_proto_native():
    # Only id + 2 fields set out of 20 optional ones.
    msg = pb.SparseOptionals(id=1, a="hello", x=42)
    # JSON variant 1: dense — emit all keys with nulls (common in untyped APIs).
    d_dense = {"id": 1, "a": "hello", "b": None, "c": None, "d": None,
               "e": None, "f": None, "g": None, "h": None, "i": None,
               "j": None, "x": 42, "y": None, "z": None,
               "lat": None, "lon": None, "flag1": None, "flag2": None,
               "flag3": None, "flag4": None, "flag5": None}
    return msg, d_dense, "sparse_optionals_dense_json (JSON keeps nulls)"


def s_sparse_optionals_omit():
    msg = pb.SparseOptionals(id=1, a="hello", x=42)
    # JSON variant 2: sparse — drop unset keys (best-case JSON).
    d_sparse = {"id": 1, "a": "hello", "x": 42}
    return msg, d_sparse, "sparse_optionals_omit_json (JSON omits unset)"


def _build_tree(depth: int, fanout: int, label_len: int = 6) -> tuple[pb.TreeNode, dict]:
    label = rand_str(label_len)
    weight = RNG.randint(0, 100)
    if depth == 0:
        return pb.TreeNode(label=label, weight=weight), {
            "label": label, "weight": weight, "children": []}
    msg = pb.TreeNode(label=label, weight=weight)
    kids = []
    for _ in range(fanout):
        cm, cd = _build_tree(depth - 1, fanout, label_len)
        msg.children.append(cm)
        kids.append(cd)
    return msg, {"label": label, "weight": weight, "children": kids}


def s_nested_tree():
    msg, d = _build_tree(depth=5, fanout=3)
    return msg, d, "nested_tree (depth 5, fanout 3 ≈ 364 nodes)"


def s_repeated_orders(n: int):
    msg = pb.OrderList()
    arr = []
    for i in range(n):
        o = pb.Order(
            order_id=1_000_000 + i,
            user_id=RNG.randint(1, 50_000),
            sku=RNG.choice(SKUS),
            qty=RNG.randint(1, 5),
            price=round(RNG.uniform(5, 500), 2),
            placed_at=1_700_000_000 + i * 60,
        )
        msg.orders.append(o)
        arr.append({"order_id": o.order_id, "user_id": o.user_id,
                    "sku": o.sku, "qty": o.qty, "price": o.price,
                    "placed_at": o.placed_at})
    return msg, {"orders": arr}, f"repeated_orders×{n} (homogeneous list)"


def s_status_events(n: int):
    status_names = {1: "ACTIVE", 2: "PENDING", 3: "CANCELLED",
                    4: "REFUNDED", 5: "COMPLETED"}
    msg = pb.StatusEventList()
    arr = []
    for i in range(n):
        s_int = RNG.randint(1, 5)
        e = pb.StatusEvent(id=i, status=s_int,
                           region=RNG.choice(REGIONS),
                           ts=1_700_000_000 + i)
        msg.events.append(e)
        arr.append({"id": i, "status": status_names[s_int],
                    "region": e.region, "ts": e.ts})
    return msg, {"events": arr}, f"status_events×{n} (low-cardinality strings)"


def s_bool_bag():
    bools = [RNG.random() < 0.5 for _ in range(20)]
    msg = pb.BoolBag(id=1, **{f"b{i+1}": bools[i] for i in range(20)})
    d = {"id": 1, **{f"b{i+1}": bools[i] for i in range(20)}}
    return msg, d, "bool_bag (20 booleans)"


def s_int_array(n: int, max_val: int):
    vals = [RNG.randint(0, max_val) for _ in range(n)]
    msg = pb.IntArray(values=vals)
    d = {"values": vals}
    return msg, d, f"int_array×{n} (uint, max={max_val}; proto packs)"


def s_uuid_list(n: int):
    ids = [rand_uuid() for _ in range(n)]
    msg = pb.UuidList(ids=ids)
    d = {"ids": ids}
    return msg, d, f"uuid_list×{n} (high-entropy strings)"


def s_binary_blob(n: int):
    blob = RNG.randbytes(n)
    msg = pb.BinaryBlob(payload=blob)
    # JSON has no native bytes — apps base64-encode.
    import base64
    d = {"payload": base64.b64encode(blob).decode("ascii")}
    return msg, d, f"binary_blob×{n}B (proto bytes vs JSON base64)"


# ----- compression helpers ---------------------------------------------------
ZCTX = zstandard.ZstdCompressor(level=19)  # high but realistic


def gzip_size(data: bytes) -> int:
    # mtime=0 to avoid timestamp jitter; level=9 for max.
    return len(gzip.compress(data, compresslevel=9, mtime=0))


def zstd_size(data: bytes) -> int:
    return len(ZCTX.compress(data))


def brotli_size(data: bytes) -> int:
    return len(brotli.compress(data, quality=11))


# ----- runner ----------------------------------------------------------------
@dataclass
class Row:
    name: str
    json_raw: int
    json_gz: int
    json_zstd: int
    json_br: int
    proto_raw: int
    proto_gz: int
    proto_zstd: int
    proto_br: int


def measure(name: str, msg, d) -> Row:
    js = json.dumps(d, separators=(",", ":")).encode("utf-8")
    pr = msg.SerializeToString()
    return Row(
        name=name,
        json_raw=len(js),
        json_gz=gzip_size(js),
        json_zstd=zstd_size(js),
        json_br=brotli_size(js),
        proto_raw=len(pr),
        proto_gz=gzip_size(pr),
        proto_zstd=zstd_size(pr),
        proto_br=brotli_size(pr),
    )


def fmt_row(r: Row) -> str:
    def pct(p: int, j: int) -> str:
        if j == 0:
            return "  —  "
        delta = (p - j) / j * 100.0
        sign = "+" if delta >= 0 else ""
        return f"{sign}{delta:5.1f}%"

    return (
        f"{r.name:<58}"
        f"{r.json_raw:>8} {r.json_gz:>7} {r.json_zstd:>7} {r.json_br:>7}  "
        f"{r.proto_raw:>8} {r.proto_gz:>7} {r.proto_zstd:>7} {r.proto_br:>7}  "
        f"{pct(r.proto_raw, r.json_raw):>7} "
        f"{pct(r.proto_gz, r.json_gz):>7} "
        f"{pct(r.proto_zstd, r.json_zstd):>7} "
        f"{pct(r.proto_br, r.json_br):>7}"
    )


def main():
    builders: list[Callable[[], tuple[Any, Any, str]]] = [
        s_small_object,
        s_numeric_heavy,
        s_string_heavy,
        s_sparse_optionals_proto_native,
        s_sparse_optionals_omit,
        s_nested_tree,
        lambda: s_repeated_orders(10),
        lambda: s_repeated_orders(100),
        lambda: s_repeated_orders(1000),
        lambda: s_status_events(100),
        lambda: s_status_events(1000),
        s_bool_bag,
        lambda: s_int_array(100, 127),       # small ints, varint sweet spot
        lambda: s_int_array(1000, 127),
        lambda: s_int_array(1000, 2**31 - 1),  # large ints, varint hurts less
        lambda: s_uuid_list(100),
        lambda: s_uuid_list(1000),
        lambda: s_binary_blob(1024),
        lambda: s_binary_blob(64 * 1024),
    ]

    rows: list[Row] = []
    for b in builders:
        msg, d, name = b()
        rows.append(measure(name, msg, d))

    header = (
        f"{'scenario':<58}"
        f"{'json':>8} {'jsonGZ':>7} {'jsonZS':>7} {'jsonBR':>7}  "
        f"{'proto':>8} {'protGZ':>7} {'protZS':>7} {'protBR':>7}  "
        f"{'Δraw':>7} {'ΔGZ':>7} {'ΔZS':>7} {'ΔBR':>7}"
    )
    print(header)
    print("-" * len(header))
    for r in rows:
        print(fmt_row(r))

    print()
    print("Δ = (proto - json) / json. Negative = protobuf is smaller.")
    print()
    print("Compressed-protobuf wins (negative ΔGZ):")
    for r in rows:
        if r.proto_gz < r.json_gz:
            saved = (r.json_gz - r.proto_gz) / r.json_gz * 100
            print(f"  {r.name:<58} −{saved:5.1f}% gzip "
                  f"({r.json_gz} → {r.proto_gz} bytes)")
    print()
    print("Compressed-JSON wins (positive ΔGZ):")
    for r in rows:
        if r.proto_gz >= r.json_gz:
            lost = (r.proto_gz - r.json_gz) / r.json_gz * 100
            print(f"  {r.name:<58} +{lost:5.1f}% gzip "
                  f"({r.json_gz} → {r.proto_gz} bytes)")


if __name__ == "__main__":
    main()
