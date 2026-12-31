"""Cooks a triangle mesh into the collision format of the game (PhysX 3.2, NXS MESH version 9 with a
quantized R-tree). Worked out from the 393 meshes inside the game's units; check(blob) reads one back."""
import struct
import numpy as np

LEAF = 4      # triangles in a leaf, as the game's meshes have (the format allows 16)
WIDTH = 8     # boxes in a page of the tree
PAGE = 128    # bytes of a page
EMPTY = 0x10  # what an unused slot points at (its box is inside out, so nothing goes there)


def _order(tri):
    """Triangles sorted so that runs of LEAF and pages of WIDTH leaves lie close together."""
    c = tri.mean(1)
    out = []
    unit = LEAF * WIDTH

    def split(ix):
        if len(ix) <= LEAF:
            out.append(ix)
            return
        span = c[ix].max(0) - c[ix].min(0)
        ix = ix[np.argsort(c[ix][:, int(span.argmax())], kind="stable")]
        # Cut on whole pages, then on whole leaves, so that only the last leaf is short.
        step = unit if len(ix) > unit else LEAF
        half = max(step, int(round(len(ix) / 2 / step)) * step)
        if half >= len(ix):
            half = len(ix) - (len(ix) % step or step)
        split(ix[:half])
        split(ix[half:])
    split(np.arange(len(tri)))
    return np.concatenate(out)


def _edges(I, V):
    """The flags of each triangle: 8, 16, 32 for an edge with no neighbour or that bends outward by more than
    5.7 degrees (cosine 0.995). The low three do not follow the shape in the game's meshes; 7 is the usual value."""
    n = np.cross(V[I[:, 1]] - V[I[:, 0]], V[I[:, 2]] - V[I[:, 0]])
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    seen = {}
    for t, (a, b, c) in enumerate(I):
        for e, (p, q) in enumerate(((a, b), (b, c), (c, a))):
            seen.setdefault((min(p, q), max(p, q)), []).append((t, e))
    flags = np.full(len(I), 7, "u1")
    for sides in seen.values():
        out = len(sides) != 2
        if not out:
            (t0, _), (t1, e1) = sides
            far = V[I[t1][(e1 + 2) % 3]] - V[I[t0][0]]
            out = float(far @ n[t0]) < 0 and float(n[t0] @ n[t1]) < 0.995
        if out:
            for t, e in sides:
                flags[t] |= 8 << e
    return flags


def cook(V, I):
    V = np.asarray(V, "<f4").reshape(-1, 3)
    I = np.asarray(I, int).reshape(-1, 3)
    assert len(V) < 65536 and len(I) < (1 << 28)
    order = _order(V[I])
    I = I[order]
    tri = V[I]
    small = len(V) <= 256
    head = b"NXS\x01MESH" + struct.pack("<IIfII", 9, 2 | (4 if small else 8), 0.001, len(V), len(I)) + V.tobytes()
    head += I.astype("u1" if small else "<u2").tobytes()
    top = len(I) - 1
    head += struct.pack("<I", top) + order.astype("u1" if top <= 255 else "<u2" if top <= 65535 else "<u4").tobytes()

    lo, hi = V.min(0).astype(float), V.max(0).astype(float)
    pad = 1e-4 + (hi - lo + 2e-4) * 1.5 / 65535
    bmin, bmax = lo - pad, hi + pad
    inv = 1.0 / (bmax - bmin + 1e-4)
    scale = (bmax - bmin) / 65535.0

    # Leaves, then levels of boxes over them until one holds at most WIDTH pages of roots.
    boxes = []
    for a in range(0, len(I), LEAF):
        t = tri[a:a + LEAF].reshape(-1, 3)
        boxes.append((t.min(0), t.max(0), (a << 4) | (min(LEAF, len(I) - a) - 1)))
    levels = [boxes]
    while len(levels[-1]) > WIDTH:
        below = levels[-1]
        up = []
        for p in range(0, len(below), WIDTH):
            g = below[p:p + WIDTH]
            up.append((np.min([x[0] for x in g], 0), np.max([x[1] for x in g], 0), ("page", p // WIDTH)))
        levels.append(up)
    levels.reverse()
    first, at = [], 0
    for lv in levels:
        first.append(at)
        at += (len(lv) + WIDTH - 1) // WIDTH
    pages = b""
    for k, lv in enumerate(levels):
        for p in range(0, len(lv), WIDTH):
            q = np.zeros((6, WIDTH), int)
            q[:3] = 65535
            ptr = [EMPTY] * WIDTH
            for s, (a, b, link) in enumerate(lv[p:p + WIDTH]):
                # One inwards, as the game's own: the search widens each box by one, and a side at 0 or
                # 65535 then wraps round, so nothing ever hits the mesh (seen in game).
                q[:3, s] = np.floor((a - bmin) * inv * 65535) + 1
                q[3:, s] = np.ceil((b - bmin) * inv * 65535) - 1
                ptr[s] = (first[k + 1] + link[1]) * PAGE if isinstance(link, tuple) else link
            pages += q.astype(">u2").tobytes() + struct.pack(">8I", *ptr)
    roots = (len(levels[0]) + WIDTH - 1) // WIDTH
    tree = b"RTRE" + struct.pack(">I", 1) + b"".join(struct.pack(">4f", *v, 0.0) for v in (bmin, bmax, inv)) + struct.pack(">4f", *scale, -0.0)
    tree += struct.pack(">6I", WIDTH, roots, len(levels), at * WIDTH, at, 0) + pages
    reach = float(max(np.abs(lo).max(), np.abs(hi).max()))
    tail = struct.pack("<f", reach * 2.0 ** -22) + struct.pack("<6f", *lo, *hi) + struct.pack("<I", len(I)) + _edges(I, V).tobytes()
    return head + tree + tail


def check(b, gap=0.0):
    """Every triangle must be reached from the root through boxes that hold it once they are widened by the
    one step the game's search adds. Returns the triangle count."""
    o = 8
    _, flags, _, nv, nt = struct.unpack_from("<IIfII", b, o)
    o += 20
    V = np.frombuffer(b, "<f4", nv * 3, o).reshape(-1, 3)
    o += nv * 12
    kind = "u1" if flags & 4 else "<u2"
    I = np.frombuffer(b, kind, nt * 3, o).reshape(-1, 3).astype(int)
    o += nt * 3 * (1 if flags & 4 else 2)
    top = struct.unpack_from("<I", b, o)[0]
    o += 4 + nt * (1 if top <= 255 else 2 if top <= 65535 else 4)
    assert b[o:o + 4] == b"RTRE"
    f = struct.unpack_from(">16f", b, o + 8)
    _, roots, levels, _, total, _ = struct.unpack_from(">6I", b, o + 72)
    o += 96
    bmin, scale = np.array(f[:3]), np.array(f[12:15])
    seen = np.zeros(nt, bool)
    slack = np.maximum(scale * 2, 1e-4)

    def walk(page, level, lo, hi):
        q = np.frombuffer(b, ">u2", 48, o + page * PAGE).reshape(6, 8).astype(float)
        ptr = struct.unpack_from(">8I", b, o + page * PAGE + 96)
        for s in range(8):
            if ptr[s] == EMPTY and q[0, s] == 65535:
                continue
            assert q[:3, s].min() > 0 and q[3:, s].max() < 65535, "a box at the end of the range"
            a, c = bmin + (q[:3, s] - 1) * scale, bmin + (q[3:, s] + 1) * scale
            assert (a >= lo - slack).all() and (c <= hi + slack).all(), "a box sticks out of its parent"
            if level == levels - 1:
                first, n = ptr[s] >> 4, (ptr[s] & 15) + 1
                t = V[I[first:first + n]].reshape(-1, 3)
                assert (t >= a - gap).all() and (t <= c + gap).all(), "a triangle sticks out of its leaf"
                seen[first:first + n] = True
            else:
                assert ptr[s] % PAGE == 0 and ptr[s] // PAGE < total
                walk(ptr[s] // PAGE, level + 1, a, c)
    big = np.full(3, 1e9)
    for p in range(roots):
        walk(p, 0, -big, big)
    assert seen.all(), f"{(~seen).sum()} triangles out of reach"
    return nt
