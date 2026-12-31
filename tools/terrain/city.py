"""The ground of a city: slopes laid out as lawns with stone edges and flights of stairs, fronts of buildings under
the higher levels, the pavement before the blocks round the map, the places of its towers. The buildings themselves are
in buildings.py.

Flat faces with the materials of the game's ground (the rest of tools/terrain has that) and of its park (LAWN).
Pieces that share a border look the same there."""
import numpy as np
import buildings
from buildings import PAINT, ROAD, SMOOTH, Shell, ears, lots
import formations
import tiles

CELL, HALF, STEP = tiles.CELL, tiles.HALF, tiles.STEP
LAWN, GRASS = 0x9c5478e6b25037de, "m_parkgrass"     # material library of the game's park, and its only material
RISE = .25          # metres a stair
STONE, COPING = (.30, .31, .32, 1), (.42, .43, .44, 1)      # edges of lawns and stairs, on the material of the road's lines
KERBS = (1.5, 8.0, 16.0, 22.5)      # metres up a slope where an edge of stone runs across it
TURF = .05          # metres the grass lies over the ground that is walked on


def joined(parts):
    """Drawn parts as one."""
    parts = [p for p in parts if p]
    at, P, N, UV, C, T = 0, [], [], [], [], []
    for p in parts:
        P.append(p.P), N.append(p.N), UV.append(p.UV), C.append(p.C)
        T += [(slot, t + at) for slot, t in p.batches]
        at += len(p.P)
    q = tiles.Part(np.vstack(P), np.vstack(N), np.vstack(UV), np.vstack(C), np.vstack([t for _, t in T]), parts[0].solid)
    q.batches = T
    return q


def stairs():
    """The rows of a ramp's stairs: (from, to, height), as the ramp of the other planets rises (tiles.ramp)."""
    w = np.linspace(0, CELL, 4801)
    z = tiles.ramp(w, STEP)
    n = int(round(STEP / RISE))
    at = np.interp((np.arange(n) + .5) * RISE, z, w)
    return list(zip(np.concatenate([[0], at]), np.concatenate([at, [CELL]]), np.arange(n + 1) * RISE))


class Plan:
    """The ground of a piece as a sheet: s from 0 to 1 along it, w metres from its low border."""

    def __init__(self, shape):
        self.shape = shape
        self.n = 1 if shape == "side" else 8

    def at(self, s, w):
        s, w = np.broadcast_arrays(np.asarray(s, float), np.asarray(w, float))
        if self.shape == "side":
            return np.stack([s * CELL - HALF, w - HALF], -1)
        R = w if self.shape == "dip" else CELL - w
        return np.stack([R * np.cos(s * np.pi / 2) - HALF, R * np.sin(s * np.pi / 2) - HALF], -1)

    def cols(self, s0, s1):
        return np.linspace(s0, s1, max(1, int(round(self.n * (s1 - s0)))) + 1)

    def sheet(self, s, slot, s0, s1, w0, w1, z0, z1, red):
        """A strip from w0 (at height z0) to w1 (at z1); red: paving at both."""
        c = self.cols(s0, s1)
        a, b = self.at(c, w0), self.at(c, w1)
        if self.shape == "dip":         # its low side lies inside the circle
            c, a, b = c[::-1], a[::-1], b[::-1]
        z = np.zeros(len(c) - 1)
        Q = np.stack([np.column_stack([q, z + h]) for q, h in ((a[:-1], z0), (a[1:], z0), (b[1:], z1), (b[:-1], z1))], 1)
        n = np.cross(Q[:, 2] - Q[:, 0], Q[:, 3] - Q[:, 1])
        if abs(z1 - z0) < 1e-9 and n[:, 2].sum() < 0:
            Q = Q[:, ::-1]
        k = 1 / CELL
        UV = np.stack([(Q[..., 0] + HALF) * k, 1 - (Q[..., 1] + Q[..., 2] + HALF) * k], -1)
        C = np.zeros((len(Q), 4, 4))
        C[..., 3] = 1
        C[..., 0] = np.where(np.isclose(Q[..., 2], z0) & (z1 != z0), red[0], red[1]) if z1 != z0 else red[0]
        if z1 == z0 and red[0] != red[1]:
            d = np.hypot(Q[..., 0] + HALF, Q[..., 1] + HALF)
            w = Q[..., 1] + HALF if self.shape == "side" else d if self.shape == "dip" else CELL - d
            C[..., 0] = red[0] + (red[1] - red[0]) * np.clip((w - w0) / (w1 - w0), 0, 1)
        s.quads(slot, Q, UV, C)

    def corner(self, s, z):
        """The ground past the quarter circle, out to the corner of the cell."""
        if self.shape == "side":
            return
        c = np.linspace(0, np.pi / 2, self.n + 1)
        a = np.stack([CELL * np.cos(c) - HALF, CELL * np.sin(c) - HALF], 1)
        far = CELL / np.maximum(np.cos(c), np.sin(c))
        b = np.stack([far * np.cos(c) - HALF, far * np.sin(c) - HALF], 1)
        Q = np.stack([np.column_stack([a[:-1], 0 * c[1:] + z]), np.column_stack([b[:-1], 0 * c[1:] + z]), np.column_stack([b[1:], 0 * c[1:] + z]), np.column_stack([a[1:], 0 * c[1:] + z])], 1)
        for q in Q:
            s.flat(ROAD, q)

    def front(self, s0, s1, w):
        """The line of a building front w metres in, and how its ends are pushed out."""
        if self.shape == "side":
            return self.at(np.array([s0, s1]), w), None
        c = np.linspace(s0, s1, max(1, int(round(5 * (s1 - s0)))) + 1)
        if self.shape == "dip":
            c = c[::-1]
        way = np.stack([np.cos(c * np.pi / 2), np.sin(c * np.pi / 2)], 1) * (-1 if self.shape == "dip" else 1)
        return self.at(c, w), (way[0], way[-1])


FACE = 13.0                     # metres from the low border of a slope piece to its front
SIDEWALK, EDGE = 10.6, 15.6     # where the paving before and behind a front ends


def solid(plan, sectors, rise):
    """The collision of a slope: its ramps smooth, its fronts upright. Points and triangles."""
    P, I = [], []

    def add(a, b, za, zb):
        """Quads between two lines on the plan at heights za and zb."""
        n = len(P)
        k = len(a)
        P.extend([(*q, float(z)) for q, z in zip(a, np.broadcast_to(za, k))] + [(*q, float(z)) for q, z in zip(b, np.broadcast_to(zb, k))])
        for i in range(k - 1):
            I.extend([(n + i, n + i + 1, n + k + i + 1), (n + i, n + k + i + 1, n + k + i)])
    for s0, s1, kind in sectors:
        c = plan.cols(s0, s1)
        if kind == "ramp":
            w = np.linspace(0, CELL, 17)
            z = tiles.ramp(w, STEP)
            for w0, w1, z0, z1 in zip(w, w[1:], z, z[1:]):
                add(plan.at(c, w0), plan.at(c, w1), z0, z1)
        else:
            f = np.linspace(s0, s1, max(1, int(round(5 * (s1 - s0)))) + 1) if plan.shape != "side" else c
            add(plan.at(f, 0), plan.at(f, FACE), 0, 0)
            add(plan.at(f, FACE), plan.at(f, FACE), 0, rise * STEP)
            add(plan.at(f, FACE), plan.at(f, CELL), rise * STEP, rise * STEP)
    if len(sectors) > 1:        # the wall between stairs and a front
        w = np.sort(np.append(np.linspace(0, CELL, 17), [FACE - 1e-3, FACE]))
        line = plan.at(np.full(19, sectors[0][1]), w)
        add(line, line, tiles.ramp(w, STEP), np.where(w < FACE, 0.0, rise * STEP))
    if plan.shape != "side":
        t = np.linspace(0, np.pi / 2, 9)
        a = CELL * np.stack([np.cos(t), np.sin(t)], 1) - HALF
        far = (CELL / np.maximum(np.cos(t), np.sin(t)))[:, None]
        add(a, far * np.stack([np.cos(t), np.sin(t)], 1) - HALF, *([rise * STEP] * 2 if plan.shape == "dip" else (0, 0)))
    P, I = np.array(P, float), np.array(I)
    n = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    ok = np.linalg.norm(n, axis=1) > 1e-6
    I, n = I[ok], n[ok]
    down = n[:, 2] < -1e-9
    I[down] = I[down][:, ::-1]
    upright = np.abs(n[:, 2]) < 1e-9 * np.linalg.norm(n, axis=1) + 1e-9
    return P, np.vstack([I, I[upright][:, ::-1]])      # upright faces from both sides


def facing(s, slot, Q, toward, color, uv=None, N=None):
    """Faces turned so that they are seen from the side `toward` points to."""
    Q = np.asarray(Q, float).reshape(-1, 4, 3)
    uv = np.full((len(Q), 4, 2), .6) if uv is None else np.asarray(uv, float).reshape(-1, 4, 2)
    N = None if N is None else np.asarray(N, float).reshape(-1, 4, 3)
    n = np.cross(Q[:, 2] - Q[:, 0], Q[:, 3] - Q[:, 1])
    back = (n * np.broadcast_to(np.asarray(toward, float), n.shape)).sum(1) < 0
    Q, uv = Q.copy(), uv.copy()
    Q[back], uv[back] = Q[back][:, ::-1], uv[back][:, ::-1]
    if N is not None:
        N = N.copy()
        N[back] = N[back][:, ::-1]
    s.quads(slot, Q, uv, color, N)


def lines(a, b, every):
    """From a to b, with every whole multiple of `every` between them."""
    k = np.arange(np.ceil(a / every - 1e-6), np.floor(b / every + 1e-6) + 1) * every
    return np.unique(np.round(np.concatenate([[a], k[(k > a + 1e-3) & (k < b - 1e-3)], [b]]), 6))


def uphill(plan, s):
    """The way up a slope on the plan, at a place along it."""
    s = np.asarray(s, float)
    if plan.shape == "side":
        return np.stack([0 * s, 0 * s + 1], -1)
    return np.stack([np.cos(s * np.pi / 2), np.sin(s * np.pi / 2)], -1) * (1 if plan.shape == "dip" else -1)


def bank(s, plan, slot, s0, s1, w0, w1, lift, red=0.0):
    """The sloping ground of a ramp. Grass is seen as round, with the plain middle of the park's picture on it, folded
    back and forth: on the border of a piece it is the same everywhere."""
    S, W = np.meshgrid(lines(s0, s1, .125), lines(w0, w1, 1.5), indexing="ij")
    P = np.concatenate([plan.at(S, W), (tiles.ramp(W, STEP) + lift)[..., None]], -1)
    e = .05
    rise = (tiles.ramp(np.minimum(W + e, CELL), STEP) - tiles.ramp(np.maximum(W - e, 0), STEP)) / (2 * e)
    N = np.concatenate([-uphill(plan, S) * rise[..., None], np.ones(S.shape + (1,))], -1)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    four = lambda a: np.stack([a[:-1, :-1], a[1:, :-1], a[1:, 1:], a[:-1, 1:]], 2).reshape(-1, 4, a.shape[-1])
    if slot == GRASS:
        fold = lambda t: .315 + .37 * np.abs((t + 1) % 2 - 1)
        uv = np.stack([fold(S * 4), fold(W / 6)], -1)
    else:
        uv = np.stack([(P[..., 0] + HALF) / CELL, 1 - (P[..., 1] + P[..., 2] + HALF) / CELL], -1)
    facing(s, slot, four(P), (0, 0, 1), (red, 0, 0, 1), four(uv), four(N))


def kerb(s, plan, s0, s1, w, high=.20, wide=.20):
    """An edge of stone across a slope, w metres up it."""
    c = lines(s0, s1, .125)
    lo, hi, z = plan.at(c, w - wide), plan.at(c, w + wide), float(tiles.ramp(w, STEP)) + high
    foot, back = float(tiles.ramp(max(w - wide, 0), STEP)) - .1, float(tiles.ramp(min(w + wide, CELL), STEP)) - .1
    at = lambda q, h: np.column_stack([q, np.full(len(q), h)])
    row = lambda a, b: np.stack([a[:-1], a[1:], b[1:], b[:-1]], 1)
    up = np.column_stack([uphill(plan, (c[:-1] + c[1:]) / 2), 0 * c[1:]])
    facing(s, PAINT, row(at(lo, foot), at(lo, z)), -up, STONE)
    facing(s, PAINT, row(at(hi, back), at(hi, z)), up, STONE)
    facing(s, PAINT, row(at(lo, z), at(hi, z)), (0, 0, 1), COPING)
    for k, way in ((0, -1), (-1, 1)):       # its ends, seen where something else begins
        d = (plan.at(c[1], w) - plan.at(c[0], w)) if k == 0 else (plan.at(c[-1], w) - plan.at(c[-2], w))
        facing(s, PAINT, [[(*lo[k], foot), (*hi[k], back), (*hi[k], z), (*lo[k], z)]], (*(d * way), 0), STONE)


def flights(shape, a, b, seed):
    """Where along a slope stairs go up: on straight ones only, the rest is lawn."""
    if shape != "side" or a != "ramp" or b != "ramp":
        return []
    return [(.30, .70)] if seed % 2 else [(.41, .59)]


def flight(s, plan, s0, s1):
    """Stairs from the foot of a slope to its top, a light edge on each, between two walls that go up with them."""
    rows = stairs()
    for w0, w1, z in rows:
        nose = .07 if z > 0 else 0
        if nose:
            plan.sheet(s, PAINT, s0, s1, w0, w0 + nose, z, z, (0, 0))
            s.C[-1][:, :3], s.UV[-1][:] = STONE[:3], .6
        plan.sheet(s, SMOOTH if 0 < z < STEP else ROAD, s0, s1, w0 + nose, w1, z, z, (.97, .97) if 0 < z < STEP else (0, 0))
        if w1 < CELL:
            plan.sheet(s, SMOOTH, s0, s1, w1, w1, z, z + RISE, (.35, .55))
    for at in (s0, s1):
        w = lines(KERBS[0] - .2, KERBS[3] + .2, 1.5)
        mid, z = plan.at(at, w), tiles.ramp(w, STEP)
        a, b, up = mid + (.24, 0), mid - (.24, 0), z + .42
        for k in range(len(w) - 1):
            facing(s, PAINT, [[(*a[k], z[k] - .3), (*a[k + 1], z[k + 1] - .3), (*a[k + 1], up[k + 1]), (*a[k], up[k])]], (1, 0, 0), STONE)
            facing(s, PAINT, [[(*b[k], z[k] - .3), (*b[k + 1], z[k + 1] - .3), (*b[k + 1], up[k + 1]), (*b[k], up[k])]], (-1, 0, 0), STONE)
            facing(s, PAINT, [[(*a[k], up[k]), (*a[k + 1], up[k + 1]), (*b[k + 1], up[k + 1]), (*b[k], up[k])]], (0, 0, 1), COPING)
        for k, way in ((0, -1), (-1, 1)):
            facing(s, PAINT, [[(*a[k], z[k] - .3), (*b[k], z[k] - .3), (*b[k], up[k]), (*a[k], up[k])]], (0, way, 0), STONE)


def cheek(s, plan, high):
    """The wall between a lawn and a front, on the line in the middle of a piece, both sides of it."""
    w = np.unique(np.concatenate([lines(0, CELL, 1.5), [FACE]]))
    d = plan.at(.5 + 1e-3, 12.0) - plan.at(.5 - 1e-3, 12.0)
    d /= np.linalg.norm(d)
    p, z = plan.at(.5, w), tiles.ramp(w, STEP)
    for k in range(len(w) - 1):
        under = w[k] < FACE - 1e-6
        lo, hi = ((-.3, -.3), (z[k] + .32, z[k + 1] + .32)) if under else ((z[k] - .3, z[k + 1] - .3), (high, high))
        for way in (1, -1):
            facing(s, SMOOTH, [[(*p[k], lo[0]), (*p[k + 1], lo[1]), (*p[k + 1], hi[1]), (*p[k], hi[0])]], (*(d * way), 0), (.6, 0, 0, 1),
                   [[(w[k] / CELL, -lo[0] / CELL), (w[k + 1] / CELL, -lo[1] / CELL), (w[k + 1] / CELL, -hi[1] / CELL), (w[k] / CELL, -hi[0] / CELL)]])
        if under:       # its coping
            a, b, e = p + d * .17, p - d * .17, (z[k] + .34, z[k + 1] + .34)
            facing(s, PAINT, [[(*a[k], e[0]), (*a[k + 1], e[1]), (*b[k + 1], e[1]), (*b[k], e[0])]], (0, 0, 1), COPING)
            for q, way in ((a, 1), (b, -1)):
                facing(s, PAINT, [[(*q[k], e[0] - .16), (*q[k + 1], e[1] - .16), (*q[k + 1], e[1]), (*q[k], e[0])]], (*(d * way), 0), STONE)


def borders(shape, a, b, high):
    """The ground along the four borders of a slope piece: [(points, the way out)]."""
    g = np.linspace(-HALF, HALF, 9)
    level = lambda axis, end, z: (np.stack([np.full(9, end * HALF) if axis == 0 else g, g if axis == 0 else np.full(9, end * HALF), np.full(9, z)], 1), (end, 0) if axis == 0 else (0, end))

    def rising(kind, place, out):
        """place(w): the point of a border w metres up the slope."""
        if kind == "ramp":
            w = np.linspace(0, CELL, 17)
            return [(np.column_stack([place(w), tiles.ramp(w, STEP)]), out)]
        return [(np.column_stack([place(w), np.full(len(w), z)]), out) for w, z in ((np.linspace(0, FACE, 5), 0.0), (np.linspace(FACE, CELL, 5), high))]
    if shape == "side":
        return [level(1, -1, 0.0), level(1, 1, high)] + rising(a, lambda w: np.stack([0 * w - HALF, w - HALF], 1), (-1, 0)) + rising(b, lambda w: np.stack([0 * w + HALF, w - HALF], 1), (1, 0))
    u = (lambda w: w - HALF) if shape == "dip" else (lambda w: HALF - w)
    z = high if shape == "dip" else 0.0
    return [level(0, 1, z), level(1, 1, z)] + rising(a, lambda w: np.stack([u(w), 0 * w - HALF], 1), (0, -1)) + rising(b, lambda w: np.stack([0 * w - HALF, u(w)], 1), (-1, 0))


def flap(s, points, out, low=.05, slot=ROAD):
    """A strip under the first centimetres of the piece beside this one, so that no light comes through where they
    meet."""
    P = np.asarray(points, float) - (0, 0, low)
    o = np.array([*out, 0.0])
    Q = np.stack([P[:-1] - .1 * o, P[1:] - .1 * o, P[1:] + .25 * o, P[:-1] + .25 * o], 1)
    uv = np.stack([(Q[..., 0] + HALF) / CELL, 1 - (Q[..., 1] + Q[..., 2] + HALF) / CELL], -1)
    facing(s, slot, Q, (0, 0, 1), (0, 0, 0, 1), uv)


def slope(shape, a, b, rise, seed):
    """The parts of a slope piece of a city: { ground, lawn, top, front, signs }, the last three only where it has a
    front. ground carries the collision of all."""
    plan = Plan(shape)
    sectors = [(0.0, 1.0, a)] if a == b else [(0.0, .5, a), (.5, 1.0, b)]
    ground, lawn, top, walls, signs = Shell(), Shell(), Shell(), Shell(), []
    high = rise * STEP
    r = np.random.default_rng(seed * 401 + rise * 31 + sum(map(ord, shape + a + b)))
    for s0, s1, kind in sectors:
        if kind == "ramp":
            up = flights(shape, a, b, seed)
            for c0, c1 in up:
                flight(ground, plan, c0, c1)
            edges = [s0] + [c for q in up for c in q] + [s1]
            for c0, c1 in zip(edges[::2], edges[1::2]):
                bank(ground, plan, ROAD, c0, c1, 0, KERBS[0], 0)
                bank(ground, plan, SMOOTH, c0, c1, KERBS[0], KERBS[3], -.06, .5)
                bank(ground, plan, ROAD, c0, c1, KERBS[3], CELL, 0)
                bank(lawn, plan, GRASS, c0, c1, KERBS[0], KERBS[3], TURF)
                for w in KERBS:
                    kerb(ground, plan, c0, c1, w)
        else:
            for slot, w0, w1, red in ((ROAD, 0, SIDEWALK - .5, (0, 0)), (SMOOTH, SIDEWALK - .5, SIDEWALK, (0, .97)), (SMOOTH, SIDEWALK, FACE + .6, (.97, .97))):
                plan.sheet(ground, slot, s0, s1, w0, w1, 0, 0, red)
            for slot, w0, w1, red in ((SMOOTH, FACE - .2, EDGE, (.97, .97)), (SMOOTH, EDGE, EDGE + .5, (.97, 0)), (ROAD, EDGE + .5, CELL, (0, 0))):
                plan.sheet(top, slot, s0, s1, w0, w1, high, high, red)
            plan.sheet(ground, ROAD, s0, s1, FACE + .6, CELL, -.25, -.25, (0, 0))      # seen when the top is hidden
            path, ends = plan.front(s0, s1, FACE)
            signs += buildings.facade(walls, r, path, ends, high)
    plan.corner(top if shape == "dip" and b == a == "cliff" else ground, high if shape == "dip" else 0.0)
    if a != b:
        cheek(ground, plan, high)
    for points, out in borders(shape, a, b, high):
        flap(top if a == b == "cliff" and points[:, 2].min() > 1 else ground, points, out)
    P, I = solid(plan, sectors, rise)
    return dict(ground=ground.part((P, I)), lawn=lawn.part(), top=top.part(), front=walls.part(), signs=signs)


LAMP, TREE, HEDGE, CAR, TRUCK = "15cd2f3d71be262b", "4e5b696992fee9b9", "d0d79641839e2dbd", "e6e175f315aad804", "44da117dab4af1f9"


def prop(unit, x, y, z, turn=0.0, scale=1.0):
    """A unit of the game with its middle at x, y and its foot at z."""
    P, c = formations.points(unit) * scale, (np.cos(turn), np.sin(turn))
    mid = (P.min(0) + P.max(0)) / 2
    return dict(unit="#" + unit, pos=(float(x - (mid[0] * c[0] - mid[1] * c[1])), float(y - (mid[0] * c[1] + mid[1] * c[0])), float(z - P[:, 2].min() - .03)),
                rot=(0.0, 0.0, float(np.sin(turn / 2)), float(np.cos(turn / 2))), scale=float(scale))


def dress(shape, a, b, rise, seed):
    """What stands on a slope piece."""
    plan, r, out = Plan(shape), np.random.default_rng(seed * 613 + rise * 7 + sum(map(ord, shape + a + b))), []
    kind = lambda s: a if s < .5 else b
    along = lambda s: float(np.arctan2(*uphill(plan, s)[::-1]))     # the way up, as an angle
    for c in flights(shape, a, b, seed):
        for s, side in zip(c, (-1, 1)):
            for w, turn in ((KERBS[0] - .5, 0), (KERBS[3] + .5, np.pi)):
                out.append(prop(LAMP, *plan.at(s + side * .03, w), tiles.ramp(w, STEP), turn, 1.6))
    lawn = [s for s in ((.12, .88) if shape == "side" and flights(shape, a, b, seed) else (.16, .5, .84) if shape != "side" else (.2, .8)) if kind(s) == "ramp" and (a == b or abs(s - .5) > .1)]
    for s in lawn:                          # hedges along the edges of stone, trees between them
        for w in (KERBS[1] + 1.1, KERBS[2] + 1.1):
            if r.random() < .6:
                k = min(.55, .30 * CELL / 8.7) if shape == "side" else .42
                out.append(prop(HEDGE, *plan.at(s, w), tiles.ramp(w, STEP) - .15, along(s), k))
        for w in (4.8, 12.6, 19.6):
            if r.random() < .5:
                out.append(prop(TREE, *plan.at(s + r.uniform(-.05, .05), w + r.uniform(-.8, .8)), tiles.ramp(w, STEP) - .2, r.uniform(0, 6), r.uniform(.55, .95)))
    if shape == "side" and a == b == "cliff":
        for s in (.17, .83):
            out.append(prop(LAMP, *plan.at(s, SIDEWALK + .5), 0, 0, 1.6))
        if r.random() < .7:
            out.append(prop(CAR if r.random() < .7 else TRUCK, *plan.at(r.uniform(.3, .7), 6.6), 0, r.choice((-1, 1)) * np.pi / 2 + r.normal(0, .12)))
    return out


def street(shape, seed):
    """What stands on the pavement of a wall piece on level ground."""
    r = np.random.default_rng(seed * 733 + sum(map(ord, shape)))
    if shape != "side":
        return []
    out = [prop(LAMP, x, -11.2, 0, np.pi, 1.6) for x in (-6, 6)]
    for x in (-10.5, -2, 2, 10.5):
        if r.random() < .5:
            out.append(prop(TREE, x + r.uniform(-.5, .5), -10.9, 0, r.uniform(0, 6), r.uniform(.6, .9)))
    return out


def across(shape, up):
    """Places on a wall piece beside a slope: (metres along the border from its low end, metres in from it) to a point.
    up: whether the border's low end comes first."""
    flip = (lambda t: t) if up else (lambda t: CELL - t)
    if shape == "side":
        return lambda t, d: (flip(t) - HALF, d - HALF)
    run = lambda t, d: (t - HALF) * (HALF - d) / HALF if t > HALF else t - HALF
    return (lambda t, d: (HALF - d, run(flip(t), d))) if shape == "halfa" else (lambda t, d: (run(flip(t), d), HALF - d))


def joint(shape, front):
    """The front of a slope beside a wall piece, carried on to the houses there: (shell, signs)."""
    s, place, high = Shell(), across(shape, front[2] == "a"), int(front[1]) * STEP
    a, b, up = place(FACE, 0), place(FACE, 5.5), np.subtract(place(FACE + 1, 0), place(FACE, 0))
    if np.linalg.det([np.subtract(b, a), up]) < 0:     # what is high lies on the left of the way
        a, b = b, a
    return s, buildings.facade(s, None, [a, b], None, high)


def pavement(shape, front=None):
    """The ground before the blocks of a wall piece, with the collision of the whole cell. front: what the ground
    beside it does (formations.front_of)."""
    s = Shell()
    P, I = [], []

    def add(a, b, za, zb):
        n = len(P)
        P.extend([(*a[0], za[0]), (*a[1], za[1]), (*b[1], zb[1]), (*b[0], zb[0])])
        I.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
    deep = 5.5
    if not front and shape not in ("halfa", "halfb"):       # one level under everything, paved but for a strip beside the map
        g = np.array([-12, -11.6, -11.4, -8, 8, 11.4, 11.6, 12])
        u, v = np.meshgrid(g + HALF, g + HALF)
        D = {"side": v, "dip": np.maximum(u, v), "notch": np.maximum(u, v), "hill": np.minimum(CELL - u, CELL - v),
             "saddle": np.minimum(np.maximum(CELL - u, v), np.maximum(u, CELL - v)), "plug": np.minimum(np.minimum(u, CELL - u), np.minimum(v, CELL - v))}[shape]
        red = np.where(D > .5, .97, 0)
        for i in range(len(g) - 1):
            for j in range(len(g) - 1):
                c = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                if D[i:i + 2, j:j + 2].min() < 5 or (i, j) == (3, 3):
                    s.flat(SMOOTH if red[i, j] or red[i + 1, j + 1] else ROAD, [(g[q], g[p], 0) for p, q in c], [(red[p, q], 0, 0, 1) for p, q in c])
        s.flat(ROAD, [(-12, -12, -.04), (12, -12, -.04), (12, 12, -.04), (-12, 12, -.04)])
        add([(-12, -12), (12, -12)], [(-12, 12), (12, 12)], (0, 0), (0, 0))
        low, high = 0.0, 0.0
    else:
        kind, rise, up = (front[0], int(front[1]) * STEP, front[2] == "a") if front else (None, 0.0, True)
        place = across(shape, up)
        rows = [(a, b, z) for a, b, z in stairs()] if kind == "r" else [(0, HALF, 0.0), (HALF, FACE, 0.0), (FACE, CELL, rise)]
        smooth_rows = [(a, b, float(tiles.ramp(a, STEP)), float(tiles.ramp(b, STEP))) for a, b in zip(np.linspace(0, CELL, 17), np.linspace(0, CELL, 17)[1:])] if kind == "r" else [(0, HALF, 0, 0), (HALF, FACE, 0, 0), (FACE, CELL, rise, rise)]
        face = lambda q: q if np.cross(np.subtract(q[1], q[0]), np.subtract(q[2], q[0]))[2] > 0 else q[::-1]
        for a, b, z in rows:
            level = z in (0.0, rise)
            q = [(*place(a, 0), z), (*place(b, 0), z), (*place(b, deep), z), (*place(a, deep), z)]
            if not level:
                s.flat(SMOOTH, face(q), (.97, 0, 0, 1))
            for d0, d1, r0, r1 in ((0, .4, 0, 0), (.4, .6, 0, .97), (.6, deep, .97, .97)) if level else ():
                q = [(*place(a, d0), z), (*place(b, d0), z), (*place(b, d1), z), (*place(a, d1), z)]
                red = [(r0, 0, 0, 1)] * 2 + [(r1, 0, 0, 1)] * 2
                turned = face(q) is not q
                s.flat(SMOOTH, face(q), red[::-1] if turned else red)
            if b < CELL and kind == "r":
                p, o, z1 = place(b, 0), place(b, deep), z + RISE
                way = np.subtract(p, place(a, 0))
                n = np.array([o[1] - p[1], p[0] - o[0]])
                p, o = (p, o) if n @ way < 0 else (o, p)        # it is seen from the low side
                s.wall(SMOOTH, p, o, z, z1, 0, (.45, 0, 0, 1))
        for a, b, z0, z1 in smooth_rows:
            add([place(a, 0), place(b, 0)], [place(a, deep), place(b, deep)], (z0, z1), (z0, z1))
        if kind == "c":
            p, o = place(FACE, 0), place(FACE, deep)
            add([p, o], [p, o], (0, 0), (rise, rise))
        poly = {"side": [(-12, -8), (12, -8), (12, 12), (-12, 12)], "halfa": [(-12, -12), (8, -12), (8, 8)], "halfb": [(-12, -12), (8, 8), (-12, 8)]}[shape]
        s.floor(ROAD, poly, -.05)       # under the blocks, seen when they are hidden
        low, high = 0.0, rise
    if shape != "dip" and shape != "notch" and shape != "saddle":     # under the first centimetres of the map
        g = np.linspace(-HALF, HALF, 9)
        for axis, end in {"side": [(1, -1)], "halfa": [(0, 1)], "halfb": [(1, 1)], "hill": [(0, 1), (1, 1)]}.get(shape, [(0, -1), (0, 1), (1, -1), (1, 1)]):
            line = lambda w, z: np.column_stack([np.full(len(w), end * HALF), w, z] if axis == 0 else [w, np.full(len(w), end * HALF), z])
            out = (end, 0) if axis == 0 else (0, end)
            if not front:
                flap(s, line(g, 0 * g), out)
            elif kind == "r":
                w = np.linspace(0, CELL, 17)
                flap(s, line((w if up else CELL - w) - HALF, tiles.ramp(w, STEP)), out, .15)
            else:
                for w, z in ((np.linspace(0, FACE, 5), 0.0), (np.linspace(FACE, CELL, 5), rise)):
                    flap(s, line((w if up else CELL - w) - HALF, 0 * w + z), out)
    top = high + 26.0
    for line, back, _ in lots(shape, 3):        # upright from the street up to where nothing gets, and a lid
        line = np.array(line, float)
        ring = line if back is None else np.vstack([line, back])
        n = len(line)
        for k in range(n if back is None else n - 1):
            a, b = line[k], line[(k + 1) % n]
            add([a, b], [a, b], (low - 1, low - 1), (top, top))
        for t in ears(ring):
            m = len(P)
            P.extend([(*ring[i], top) for i in t])
            I.append((m, m + 1, m + 2))
    P, I = np.array(P, float), np.array(I)
    n = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    ok = np.linalg.norm(n, axis=1) > 1e-6
    I, n = I[ok], n[ok]
    I[n[:, 2] < -1e-9] = I[n[:, 2] < -1e-9][:, ::-1]
    side = np.abs(n[:, 2]) < 1e-9
    return s.part((P, np.vstack([I, I[side][:, ::-1]])))


# ---- towers on the ground of the map -----------------------------------------------------------------------------

def plot(radius):
    """What stands on a free place this wide: [(x, y, width, depth, height as a share)]."""
    if radius < 14:
        w = 1.42 * radius
        return [(0, 0, w, w, 1.0)]
    w = .70 * radius
    return [(-w * .54, -w * .54, w, w, 1.0), (w * .56, -w * .50, w * .9, w * .9, .55), (w * .54, w * .56, w * .95, w * .95, .78), (-w * .56, w * .56, w * .9, w * .8, .40)]


def plinth(radius):
    """The pavement towers stand on, with boxes of collision for them."""
    s = Shell()
    e = .78 * radius if radius < 14 else .76 * radius
    k, z = .25, .16
    s.floor(SMOOTH, [(-e, -e), (e, -e), (e, e), (-e, e)], z, (.97, 0, 0, 1))
    c = [(-e - k * .4, -e - k * .4), (e + k * .4, -e - k * .4), (e + k * .4, e + k * .4), (-e - k * .4, e + k * .4)]
    i = [(-e, -e), (e, -e), (e, e), (-e, e)]
    for a in range(4):
        b = (a + 1) % 4
        Q = [(*c[a], -.2), (*c[b], -.2), (*i[b], z), (*i[a], z)]
        s.quads(SMOOTH, [Q], [[((q[0] + HALF) / CELL, 1 - (q[1] + q[2] + HALF) / CELL) for q in Q]], (.5, 0, 0, 1))
    P = [(x, y, z) for x, y in i]
    I = [(0, 1, 2), (0, 2, 3)]
    for x, y, w, d, _ in plot(radius):
        n = len(P)
        q = [(x - w / 2, y - d / 2), (x + w / 2, y - d / 2), (x + w / 2, y + d / 2), (x - w / 2, y + d / 2)]
        P += [(*p, h) for h in (-1.0, 30.0) for p in q]
        for a in range(4):
            b = (a + 1) % 4
            I += [(n + a, n + b, n + b + 4), (n + a, n + b + 4, n + a + 4)]
        I += [(n + 4, n + 5, n + 6), (n + 4, n + 6, n + 7)]
    return s.part((np.array(P, float), np.array(I)))
