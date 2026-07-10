#!/usr/bin/env python3
"""
Tabletop Simulator WorkshopUpload decoder

Currently supports:
    - int32
    - double
    - bool
    - string
    - nested objects

Unknown types are dumped with offsets so they can be reverse engineered.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def tell(self):
        return self.pos

    def seek(self, pos):
        self.pos = pos

    def read(self, n):
        b = self.data[self.pos:self.pos+n]
        self.pos += n
        return b

    def u8(self):
        return self.read(1)[0]

    def i32(self):
        return struct.unpack("<i", self.read(4))[0]

    def f64(self):
        return struct.unpack("<d", self.read(8))[0]

    def cstring(self):
        start = self.pos

        while self.data[self.pos] != 0:
            self.pos += 1

        s = self.data[start:self.pos].decode("utf8")
        self.pos += 1
        return s


TYPE_DOUBLE = 0x01
TYPE_STRING = 0x02
TYPE_OBJECT = 0x03
TYPE_DICTIONARY = 0x04
TYPE_BOOL = 0x08
TYPE_INT = 0x10


def parse_string(r):
    length = r.i32()

    raw = r.read(length)

    if raw.endswith(b"\0"):
        raw = raw[:-1]

    return raw.decode("utf8")


def parse_value(r, t, depth=0):

    if t == TYPE_STRING:
        return parse_string(r)

    if t == TYPE_INT:
        return r.i32()

    if t == TYPE_DOUBLE:
        return r.f64()

    if t == TYPE_BOOL:
        return bool(r.u8())

    if t == TYPE_OBJECT:
        return parse_object(r, depth + 1)

    if t == TYPE_DICTIONARY:
        return parse_object(r, depth + 1)

    #
    # Unknown type
    #

    print()
    print("=" * 70)
    print(f"UNKNOWN TYPE 0x{t:02X}")
    print(f"offset : 0x{r.tell():08X}")

    preview = r.data[r.tell():r.tell()+64]
    print(preview.hex(" "))

    raise RuntimeError("Unknown type")


def parse_object(r, depth=0):

    start = r.tell()

    length = r.i32()

    end = start + length

    obj = {}

    while r.tell() < end:

        t = r.u8()

        #
        # End marker
        #

        if t == 0:
            break

        key = r.cstring()

        value = parse_value(r, t, depth)

        obj[key] = value

    #
    # Jump to expected end.
    #

    r.seek(end)

    return obj

def fix_arrays(obj):

    if isinstance(obj, dict):

        obj = {k: fix_arrays(v) for k, v in obj.items()}

        keys = list(obj.keys())

        if keys and all(k.isdigit() for k in keys):

            indices = sorted(int(k) for k in keys)

            if indices == list(range(len(indices))):
                return [obj[str(i)] for i in indices]

        return obj

    if isinstance(obj, list):
        return [fix_arrays(x) for x in obj]

    return obj


def main():

    path = Path("WorkshopUpload")

    data = path.read_bytes()

    print("File size :", len(data))

    r = Reader(data)

    root = parse_object(r)
    root = fix_arrays(root)

    with open("output.json", "w", encoding="utf8") as f:
        json.dump(root, f, indent=4, ensure_ascii=False)

    print()
    print("Finished.")
    print("Reader position :", r.tell())
    print("Expected        :", len(data))


if __name__ == "__main__":
    main()
