"""Writes a .level of the game: units by name or hash, each with a place, a turn, a scale and, if wanted,
another material. Everything else a level may hold (volumes, flow, triggers) stays empty."""
import struct
from hashing import murmur64

# What follows the units of a level that holds nothing else: a word for each unit (where its script data is, 0
# for none; the others are added in level()), its data (the name of a shading environment,
# which the map's own replaces, and one object set, "default"), an empty path block and an empty flow with
# one root. The words at MOVED are places in the file, kept here as told from the end of the units.
EMPTY = bytes.fromhex(
    "000000000400000001000000fc7616f0020000000000803f01000000dcc773fe0300000022000000656e765f6465736572742f73"
    "686164696e675f656e7669726f6e6d656e745f3031000000010000006478b2d803000000010000000000000001000000259237fe"
    "030000000800000064656661756c7400000000000000000000000000340000000000000034000000000000003400000034000000"
    "00000000380000000000000038000000380000001800000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000009000000000000000000000000000000000000000010000000000803f0000000000000000"
    "000000000000803f0000000000000000000000000000803f0000000000000000000000000000803f0000803f0000803f0000803f"
    "000000000000000000000000000000000000803f000000000000000000000000000000000000803f000000000000000000000000"
    "000000000000803f00000000e591cfbc000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000008000000ffffffff000000000000000000000000000000000400000000000000000000000000000000000000000000"
    "000000000000000000000000e0000000fd00000000000000e8010000")
MOVED = (480, 492)
PAIRS = 488  # from here a pair for each unit (a count, 0, and where its list would be)
# The header: 128, the unit count, 1, then places (told from the end of the units) and counts (as they are).
HEAD = [(0,), (120,), (128,), 0, (128,), (184,), 0, (208,), 0, (208,), (208,), (4,), 0, (224,), 0,
        (224,), 0, (224,), 1, (480,), 0, (488,), (488,), (496,), (496,), (496,), 0, (488,), 0, 0, 0, 0,
        0, 0, 0]
SKY = "#b64401c1d0ed7b71"  # the sky dome that every piece of the game carries


def _hash(v):
    if isinstance(v, int):
        return v
    return int(v[1:], 16) if v.startswith("#") else murmur64(v)


def level(units):
    """units: dicts with unit and pos, and optionally rot (x, y, z, w), scale (a number or three), material."""
    # The game leaves out the unit whose name hash is the highest (seen in game), so a sky dome is put there.
    units = list(units) + [dict(unit=SKY, pos=(0, 0, 0))]
    body = b""
    for k, u in enumerate(units):
        s = u.get("scale", 1.0)
        s = (s, s, s) if isinstance(s, (int, float)) else s
        body += struct.pack("<QQQ", 0xFFFFFFFFFFFE0001 if k == len(units) - 1 else murmur64(f"unit {k}"), _hash(u["unit"]), _hash(u.get("material") or 0))
        body += struct.pack("<10f2I", *u["pos"], *u.get("rot", (0, 0, 0, 1)), *s, 0, 0)
    more = len(units) - 1
    end = 152 + len(body)

    def moved(v):
        return end + v + (4 * more if v else 0) + (8 * more if v > PAIRS else 0)
    head = [128, len(units), 1] + [moved(v[0]) if isinstance(v, tuple) else v for v in HEAD]
    tail = bytearray(EMPTY)
    for at in MOVED:
        struct.pack_into("<I", tail, at, moved(struct.unpack_from("<I", tail, at)[0]))
    return struct.pack("<38I", *head) + body + bytes(4 * more) + bytes(tail[:PAIRS]) + bytes(tail[PAIRS:]) * len(units)
