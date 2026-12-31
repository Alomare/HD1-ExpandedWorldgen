"""Writes a .unit of the game from a mesh made here: one node, one static actor with cooked collision.

Layout worked out from the game's ground units; tests/test_terrain.py has the tests."""
import struct
import numpy as np
from hashing import murmur64, hash32
import cook

GROUND, TOP, ROCK = "wg_ground", "wg_top", "wg_rock"        # node names: src/level.lua tells the ground from rocks by them
STATIC, DEFAULT = 0x072CE5BA, 0xF2760503   # actor and shape templates the game's ground uses
CHANNELS = [(5, 3, 0, 0, 0), (0, 2, 0, 0, 0), (1, 2, 0, 0, 0), (3, 2, 0, 0, 0), (2, 2, 0, 0, 0), (4, 1, 0, 0, 0)]
IDENTITY = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)


def frames(P, N, UV, I):
    """Tangent and binormal of each vertex, along u and v."""
    T, B = np.zeros_like(P), np.zeros_like(P)
    a, b, c = P[I[:, 0]], P[I[:, 1]], P[I[:, 2]]
    ua, ub, uc = UV[I[:, 0]], UV[I[:, 1]], UV[I[:, 2]]
    e1, e2, d1, d2 = b - a, c - a, ub - ua, uc - ua
    r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(r) < 1e-12, 1.0, r)[:, None]
    t, s = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / r, (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / r
    for k in range(3):
        np.add.at(T, I[:, k], t)
        np.add.at(B, I[:, k], s)
    T -= N * (T * N).sum(1, keepdims=True)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
    B -= N * (B * N).sum(1, keepdims=True)
    B /= np.maximum(np.linalg.norm(B, axis=1, keepdims=True), 1e-9)
    return T, B


def geometry(P, N, UV, C, batches, extent=None):
    """batches: [(slot name, triangles)] over shared vertices. C: None for a mesh without layers. extent: the lowest
    and the highest corner of the box it says to have, where that is not its own."""
    I = np.concatenate([t for _, t in batches])
    T, B = frames(P, N, UV, I)
    v = np.hstack(([] if C is None else [C]) + [P, N, -B, T, UV])  # the binormal first, against v, as the game has them
    stride, channels = 4 * v.shape[1], CHANNELS[C is None:]
    v = v.astype("<f4").tobytes()
    assert len(P) < 65536
    out = struct.pack("<I", len(v)) + v + struct.pack("<5I", 0, 0, len(P), stride, len(channels))
    for c in channels:
        out += struct.pack("<4IB", *c)
    ind = I.astype("<u2").tobytes()
    out += struct.pack("<3I", 0, 0, 0) + struct.pack("<II", I.size, len(ind)) + ind
    out += struct.pack("<I", len(batches))
    at = 0
    for k, (_, t) in enumerate(batches):
        out += struct.pack("<4I", k, at, len(t), 0)
        at += len(t)
    lo, hi = extent or (P.min(0), P.max(0))
    out += struct.pack("<7f", *lo, *hi, float(np.linalg.norm(np.maximum(np.abs(lo), np.abs(hi))) if extent else np.linalg.norm(P, axis=1).max()))
    out += struct.pack("<I", len(batches))
    for name, _ in batches:
        s = name.encode()
        out += struct.pack("<I", len(s)) + s
    return out


# An empty clip for one node: every unit has a simple animation block, even when nothing moves.
CLIP = bytes.fromhex("000000005000000000000000020000004a44443f50000000000000000100ff7fff7fff7f03082080ff7fff7fff7f0308208000c0"
                     "00000308208010c0fe020308208000800000ff7fff7fff7f1080fe02ff7fff7fff7f0300010000000000000002000000ffffffff00000000")
GROUP = 0xAFF416B3    # the visibility group every unit with a mesh carries
SURFACE = 0xAD2D3FA3  # the script data key of the surface table


def surfaces(names):
    """Script data that names what the ground sounds like under each layer of the vertex color
    (base, red, green, blue). Bullets, footsteps and explosions read it."""
    if not names:
        return struct.pack("<iI", -1, 0)
    out, at = struct.pack("<IIIiiII", 8, 0, SURFACE, -1, -1, len(names), 0x1C), 0x1C
    for k, n in enumerate(names):
        text = n.encode().ljust((len(n) + 4) // 4 * 4, b"\0")
        at += 16 + len(text)
        out += struct.pack("<IiII", k, at if k < len(names) - 1 else -1, 3, len(text)) + text
    return out


def finder(P, I, leaf=48):
    """The tree the game looks a triangle up in, to know the vertex color where something touched."""
    tri = P[I]
    mid = tri.mean(1)
    nodes, order = [], []

    def split(ix):
        t = tri[ix].reshape(-1, 3)
        me = len(nodes)
        nodes.append([t.min(0), t.max(0), 0, 0])
        if len(ix) <= leaf:
            nodes[me][2:] = [len(order), len(order) + len(ix)]
            order.extend(ix.tolist())
            return
        span = mid[ix].max(0) - mid[ix].min(0)
        ix = ix[np.argsort(mid[ix][:, int(span.argmax())], kind="stable")]
        split(ix[len(ix) // 2:])
        split(ix[:len(ix) // 2])
        nodes[me][2:] = [-len(nodes), -572662307]  # where to go on when this box is missed
    split(np.arange(len(I)))
    out = struct.pack("<6I", 1, 0, 12, len(nodes), 12, 12 + 32 * len(nodes))
    for lo, hi, a, b in nodes:
        out += struct.pack("<6f2i", *lo, *hi, a, b)
    return out, order


def unit(P, N, UV, C, batches, material, solid=None, names=None, shadow=False, node=GROUND, extent=None):
    """The bytes of a unit. P, N, UV, C: positions, normals, texture coordinates and layer colors of the
    vertices; batches: [(slot, triangles)]; material: name or hash of the material library; solid: (points,
    triangles) to collide with, False for none, None for the mesh itself; names: the four surfaces; node: the name of its only node;
    extent: see geometry()."""
    NODE = hash32(node)
    P, N, UV = (np.asarray(a, float) for a in (P, N, UV))
    batches = [(n, np.asarray(t, int).reshape(-1, 3)) for n, t in batches if len(t)]
    I = np.concatenate([t for _, t in batches])
    out = struct.pack("<II", 144, 1) + geometry(P, N, UV, C, batches, extent)
    out += CLIP + struct.pack("<I", 1) + struct.pack("<15f", 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1)
    out += struct.pack("<16f", *IDENTITY) + struct.pack("<II", 0, NODE)
    out += struct.pack("<6I", 1, NODE, 0, 1, 0, 0x23 if shadow else 0x21)
    if solid is False:
        out += struct.pack("<I", 0)
    else:
        blob = cook.cook(*(solid if solid is not None else (P, I)))
        out += struct.pack("<6I", 1, NODE, STATIC, NODE, 0, 1) + struct.pack("<3I", 3, DEFAULT, DEFAULT)
        out += struct.pack("<16f", *IDENTITY) + struct.pack("<I", len(blob)) + blob
    data = surfaces(names)
    out += (bytes(33) if solid is False else struct.pack("<I6iI", NODE, -1, -1, -1, -1, -1, -1, 1) + bytes(30)) + struct.pack("<I", len(data)) + data
    out += struct.pack("<5I", 1, GROUP, 1, 0, 0) + struct.pack("<I", 0)
    tree, order = finder(P, I)
    first = np.concatenate([np.full(len(t), k << 27) for k, (_, t) in enumerate(batches)])
    tree += (np.asarray(order) + first[order]).astype("<u4").tobytes()
    out += struct.pack("<I", len(tree)) + tree + bytes(8)
    return out + struct.pack("<Q", murmur64(material) if isinstance(material, str) else material) + bytes(8)
