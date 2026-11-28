#!/usr/bin/env python3
"""
Lossless reader / writer for Run8 industry configuration files (*.ind).

The file is parsed into plain dicts / lists (so it can go to the browser as JSON)
and every field is kept, including the unexplained ones: ``dumps(loads(data))``
reproduces ``data`` byte for byte. r8lib's classes are not used here because they
re-split legacy space-delimited tags on load and cannot read version-1 producer
records (the stock SouthernCA Config.ind).

Layout (little-endian)::

    file      int32 version, int32 industry_count, industry...
    industry  int32 reserved, str name, str local_name, str tag,
              u8 process_in_blocks, int32 n, track[n], int32 m, producer[m]
    track     int32 reserved, int32 route_prefix, int32 section, int32 direction
    producer  int32 version, u8 car_type, u8 produce_empties, int32 hours,
              int32 capacity, int32 n, str tags[n]
              [version >= 2 only: int32 m, str filters[m]]
    str       int32 byte_length, UTF-16 code units each rotated left 4 bits
"""

import struct

FILE_VERSION = 1
INDUSTRY_RESERVED = 1
TRACK_RESERVED = 1
PRODUCER_VERSION = 2

# Producer car-type byte -> Run8 name (from the R8-Industry-Tool's r8CarTypes.csv).
CAR_TYPES = {
    1: "Acid Tank Car",
    2: "Amtrak Autorack Car",
    3: "Autorack Car",
    4: "Ballast Hopper",
    5: "Box Car",
    7: "Centerbeam Flat Car",
    8: "Covered Hopper",
    9: "Two Bay Covered Hopper",
    10: "Gondola",
    11: "Open Hopper",
    12: "Passenger Car",
    13: "Piggyback Flat Car",
    14: "Refrigerator Car",
    15: "Tank Car",
    16: "Well Car",
    17: "BethGon",
    18: "PlasticPellet Hopper",
    19: "Woodchip Hopper",
    20: "Box Autoparts",
    21: "Bulkhead Flat",
    23: "CoilCar",
    24: "AggregateHopper",
    26: "Maintenance Of Way",
}


class IndFileError(ValueError):
    """The data is not a readable industry file, or a document cannot be written."""


class _Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise IndFileError(f"Unexpected end of file at byte {self.pos}")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def i32(self):
        return struct.unpack('<i', self.take(4))[0]

    def u8(self):
        return self.take(1)[0]

    def count(self):
        n = self.i32()
        # Every counted item is at least 4 bytes, so a larger count is corruption.
        if n < 0 or n > (len(self.data) - self.pos) // 4:
            raise IndFileError(f"Implausible record count {n} at byte {self.pos - 4}")
        return n

    def string(self):
        n = self.i32()
        if n % 2:
            raise IndFileError(f"Odd string length {n} at byte {self.pos - 4}")
        raw = self.take(n)
        chars = []
        for (v,) in struct.iter_unpack('<H', raw):
            chars.append(chr(((v << 4) | (v >> 12)) & 0xFFFF))
        return ''.join(chars)


def _i32(value):
    try:
        return struct.pack('<i', int(value))
    except (struct.error, TypeError, ValueError):
        raise IndFileError(f"Not a 32-bit integer: {value!r}")


def _u8(value):
    try:
        return struct.pack('<B', int(value))
    except (struct.error, TypeError, ValueError):
        raise IndFileError(f"Not a byte value: {value!r}")


def _string(text):
    if not isinstance(text, str):
        raise IndFileError(f"Not a string: {text!r}")
    out = bytearray()
    for ch in text:
        v = ord(ch)
        if v > 0xFFFF:
            raise IndFileError(f"Character {ch!r} cannot be stored in an industry file")
        out += struct.pack('<H', ((v >> 4) | (v << 12)) & 0xFFFF)
    return _i32(len(out)) + bytes(out)


def _read_producer(r):
    producer = {
        "version": r.i32(),
        "car_type": r.u8(),
        "empties": r.u8(),
        "hours": r.i32(),
        "capacity": r.i32(),
    }
    producer["tags"] = [r.string() for _ in range(r.count())]
    producer["filters"] = ([r.string() for _ in range(r.count())]
                           if producer["version"] >= 2 else [])
    return producer


def _read_industry(r):
    industry = {
        "reserved": r.i32(),
        "name": r.string(),
        "local_name": r.string(),
        "tag": r.string(),
        "blocks": r.u8(),
    }
    industry["tracks"] = [
        {"reserved": r.i32(), "route": r.i32(), "section": r.i32(), "direction": r.i32()}
        for _ in range(r.count())
    ]
    industry["producers"] = [_read_producer(r) for _ in range(r.count())]
    return industry


def loads(data):
    """Parse industry-file bytes into ``{"version", "industries": [...]}``."""
    r = _Reader(bytes(data))
    version = r.i32()
    if version != FILE_VERSION:
        raise IndFileError(f"Unsupported industry file version {version}")
    industries = [_read_industry(r) for _ in range(r.count())]
    if r.pos != len(r.data):
        raise IndFileError(f"{len(r.data) - r.pos} unread bytes after the last industry")
    return {"version": version, "industries": industries}


def _write_producer(p):
    # Filters only exist from version 2, so adding one to a legacy rule upgrades it.
    version = int(p.get("version", PRODUCER_VERSION))
    filters = p.get("filters") or []
    if filters and version < 2:
        version = PRODUCER_VERSION
    out = bytearray()
    out += _i32(version) + _u8(p["car_type"]) + _u8(p["empties"])
    out += _i32(p["hours"]) + _i32(p["capacity"])
    tags = p.get("tags") or []
    out += _i32(len(tags)) + b''.join(_string(t) for t in tags)
    if version >= 2:
        out += _i32(len(filters)) + b''.join(_string(f) for f in filters)
    return bytes(out)


def _write_industry(ind):
    out = bytearray()
    out += _i32(ind.get("reserved", INDUSTRY_RESERVED))
    out += _string(ind["name"]) + _string(ind["local_name"]) + _string(ind["tag"])
    out += _u8(ind["blocks"])
    out += _i32(len(ind["tracks"]))
    for t in ind["tracks"]:
        out += _i32(t.get("reserved", TRACK_RESERVED))
        out += _i32(t["route"]) + _i32(t["section"]) + _i32(t["direction"])
    out += _i32(len(ind["producers"]))
    for p in ind["producers"]:
        out += _write_producer(p)
    return bytes(out)


def dumps(doc):
    """Serialize a document (as returned by :func:`loads`) back to bytes."""
    try:
        industries = doc["industries"]
        out = bytearray()
        out += _i32(doc.get("version", FILE_VERSION)) + _i32(len(industries))
        for ind in industries:
            out += _write_industry(ind)
    except (KeyError, TypeError, AttributeError) as e:
        raise IndFileError(f"Malformed industry document: {e!r}")
    return bytes(out)
