"""The shapes of the game's own rocks, trees and props, read from the installed game: points(unit hash)."""
import struct
import winreg
import zlib
from functools import lru_cache
from pathlib import Path
import numpy as np
from hashing import murmur64

BUNDLES = [f"env_{b}/{f}" for b in ("desert", "snow", "lava", "forest", "city") for f in ("bugs", "cyborgs", "illuminates")]
FLOATS = 4      # channel formats below this one are 1 to 4 floats; 15 to 18 are 1 to 4 half floats, all others 4 bytes


def contents():
    """The folder of the game's bundles, in any Steam library."""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
        steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    paths = [line.split('"')[3].replace("\\\\", "/") for line in (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8").splitlines() if '"path"' in line]
    for lib in [steam, *map(Path, paths)]:
        if (lib / "steamapps/common/Helldivers/contents").exists():
            return lib / "steamapps/common/Helldivers/contents"
    raise SystemExit("the game is not installed")


@lru_cache(None)
def units(bundle):
    """The units of a bundle: { name hash: bytes }."""
    data = (contents() / ("%016x" % murmur64(bundle))).read_bytes()
    version, total, _ = struct.unpack_from("<3I", data)
    assert version == 0xF0000004, "an unknown bundle format"
    raw, pos = bytearray(), 12
    while pos < len(data) and len(raw) < total:
        size = struct.unpack_from("<I", data, pos)[0]
        chunk = data[pos + 4:pos + 4 + size]
        raw += chunk if size == 0x10000 else zlib.decompress(chunk)
        pos += 4 + size
    raw = bytes(raw[:total])
    count = struct.unpack_from("<I", raw)[0]
    out, pos, kind = {}, 260 + count * 16, murmur64("unit")
    for _ in range(count):
        t, name, variants, _ = struct.unpack_from("<QQII", raw, pos)
        sizes = [struct.unpack_from("<3I", raw, pos + 24 + 12 * i)[1] for i in range(variants)]
        pos += 24 + 12 * variants
        if t == kind and variants:
            out[name] = raw[pos:pos + sizes[0]]
        pos += sum(sizes)
    return out


@lru_cache(None)
def points(unit):
    """The drawn points of a unit (n, 3), in its own size."""
    name = int(unit, 16)
    data = next((units(b)[name] for b in BUNDLES if name in units(b)), None)
    if data is None:
        raise KeyError(f"no unit {unit} on any planet")
    version, count = struct.unpack_from("<2I", data)
    assert version == 144, "an unknown unit format"
    pos, found = 8, []
    for _ in range(count):
        size = struct.unpack_from("<I", data, pos)[0]
        vertices = np.frombuffer(data, "u1", size, pos + 4)
        pos += 4 + size
        _, _, n, stride, channels = struct.unpack_from("<5I", data, pos)
        pos += 20
        at = 0
        for _ in range(channels):
            what, form = struct.unpack_from("<2I", data, pos)
            pos += 17
            wide = 4 * (form + 1) if form < FLOATS else 2 * (form - 14) if 15 <= form <= 18 else 4
            if what == 0:       # places
                v = vertices.reshape(n, stride)[:, at:at + wide].copy().view("<f4" if form < FLOATS else "<f2").astype(float)[:, :3]
            at += wide
        indices, size = struct.unpack_from("<2I", data, pos + 12)
        used = np.unique(np.frombuffer(data, "<u2" if size == 2 * indices else "<u4", indices, pos + 20))
        pos += 20 + size
        pos += 4 + 16 * struct.unpack_from("<I", data, pos)[0] + 28    # its parts, its box and its reach
        for _ in range(struct.unpack_from("<I", data, pos)[0]):
            pos += 4 + struct.unpack_from("<I", data, pos + 4)[0]
        pos += 4
        found.append(v[used])
    return np.concatenate(found)
