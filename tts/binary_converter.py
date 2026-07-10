"""
Tabletop Simulator binary save decoder.

The binary format is a custom typed key-value serialization used by TTS
for WorkshopUpload files.  The root object is a flat dict; numeric-keyed
dicts are automatically promoted to lists.
"""

from __future__ import annotations

import struct

TYPE_DOUBLE = 0x01
TYPE_STRING = 0x02
TYPE_OBJECT = 0x03
TYPE_DICTIONARY = 0x04
TYPE_BOOL = 0x08
TYPE_INT = 0x10

_KNOWN_TYPES = {TYPE_DOUBLE, TYPE_STRING, TYPE_OBJECT, TYPE_DICTIONARY, TYPE_BOOL, TYPE_INT, 0x00}


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def tell(self):
        return self.pos

    def seek(self, pos):
        self.pos = pos

    def read(self, n):
        b = self.data[self.pos:self.pos + n]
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
        s = self.data[start:self.pos].decode("utf-8")
        self.pos += 1
        return s


def _parse_string(r: _Reader) -> str:
    length = r.i32()
    raw = r.read(length)
    if raw.endswith(b"\x00"):
        raw = raw[:-1]
    return raw.decode("utf-8")


def _parse_value(r: _Reader, t: int, depth: int = 0):
    if t == TYPE_STRING:
        return _parse_string(r)
    if t == TYPE_INT:
        return r.i32()
    if t == TYPE_DOUBLE:
        return r.f64()
    if t == TYPE_BOOL:
        return bool(r.u8())
    if t in (TYPE_OBJECT, TYPE_DICTIONARY):
        return _parse_object(r, depth + 1)
    raise RuntimeError(f"Unknown type 0x{t:02X} at offset 0x{r.tell():08X}")


def _parse_object(r: _Reader, depth: int = 0) -> dict:
    start = r.tell()
    length = r.i32()
    end = start + length

    obj = {}
    while r.tell() < end:
        t = r.u8()
        if t == 0:
            break
        key = r.cstring()
        obj[key] = _parse_value(r, t, depth)

    r.seek(end)
    return obj


def _fix_arrays(obj):
    """Promote numeric-keyed dicts (0, 1, 2 …) to lists."""
    if isinstance(obj, dict):
        obj = {k: _fix_arrays(v) for k, v in obj.items()}
        keys = list(obj.keys())
        if keys and all(k.isdigit() for k in keys):
            indices = sorted(int(k) for k in keys)
            if indices == list(range(len(indices))):
                return [obj[str(i)] for i in indices]
        return obj
    if isinstance(obj, list):
        return [_fix_arrays(x) for x in obj]
    return obj


def is_binary_save(data: bytes) -> bool:
    """Return True if *data* looks like a TTS binary save."""
    if len(data) < 5:
        return False
    # The first 4 bytes are a little-endian int32 equal to the total file length.
    (length,) = struct.unpack_from("<i", data, 0)
    if length != len(data):
        return False
    # Byte at offset 4 is the first field's type byte (or 0x00 for empty object).
    return data[4] in _KNOWN_TYPES


def decode_binary_save(data: bytes) -> dict:
    """Parse TTS binary save *data* and return it as a plain Python dict/list tree."""
    r = _Reader(data)
    root = _parse_object(r)
    return _fix_arrays(root)
