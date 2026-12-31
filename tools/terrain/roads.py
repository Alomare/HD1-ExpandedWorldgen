"""The streets of a city: pieces of one cell with a road along y, its lanes painted as the game paints its own, and
crossings. Between its cells the game leaves a strip of plain road 3 m wide, level with the ground: every piece
ends in it, at its sides and where a road stops, so that they meet anything the game puts beside them.

A unit of these has three materials: the road (which can crack), the same without cracks, and the paint."""
import numpy as np
import formations
from formations import K, Site, quat, turned
from noise import fbm, smooth
import tiles

CELL, HALF = tiles.CELL, tiles.HALF
ROAD, SMOOTH, PAINT = "m_city_roads", "m_city_roads_no_cracks", "m_lines_01"
KERB, OVER = .13, .035                          # how high a pavement stands, and paint lies over the road
WHITE, AMBER, RED = (1.0, 1.0, 1.0), (1.5, 1.05, .25), (1.73, .43, .42)

# How a street is cut across: (from, to) of each raised strip; paint: (x, width, color, dash, gap) of its lines.
STYLE = {
    "street": dict(raised=[(-9, -5.2), (5.2, 9)], paint=[(-.16, .12, AMBER, 0, 0), (.16, .12, AMBER, 0, 0), (-4.7, .14, WHITE, 0, 0), (4.7, .14, WHITE, 0, 0)]),
    "avenue": dict(raised=[(-1.7, 1.7)], paint=[(-2.3, .14, AMBER, 0, 0), (2.3, .14, AMBER, 0, 0), (-6.6, .16, WHITE, 3, 3), (6.6, .16, WHITE, 3, 3), (-11, .14, WHITE, 0, 0), (11, .14, WHITE, 0, 0)]),
    "express": dict(raised=[(-.45, .45), (-10.4, -9.8), (9.8, 10.4)], paint=[(-1.1, .2, AMBER, 0, 0), (1.1, .2, AMBER, 0, 0), (-4.0, .16, WHITE, 4, 4), (4.0, .16, WHITE, 4, 4), (-6.9, .16, WHITE, 4, 4), (6.9, .16, WHITE, 4, 4), (-9.4, .2, WHITE, 0, 0), (9.4, .2, WHITE, 0, 0)]),
    "mall": dict(raised=[(-9.5, 9.5)], paint=[(-8.7, .10, WHITE, 0, 0), (8.7, .10, WHITE, 0, 0), (-3.4, .10, AMBER, 0, 0), (3.4, .10, AMBER, 0, 0)]),
}
WALLED = {"express": .95}                       # barriers instead of kerbs, as high as this
KINDS = tuple(STYLE)
COUNT = 3                                       # pieces of each
SLOPED = ("street", "avenue", "express")        # those that also go up a level


class Mesh:
    def __init__(self):
        self.P, self.N, self.C, self.UV, self.T, self.S = [], [], [], [], {ROAD: [], SMOOTH: [], PAINT: []}, []

    def sheet(self, slot, P, C, UV=None, solid=True):
        """A grid of points (rows, columns, 3) as a surface; its front is where rows cross columns."""
        P = np.asarray(P, float)
        r, c = P.shape[:2]
        at = sum(len(p) for p in self.P)
        dr = np.gradient(P, axis=0) if r > 1 else np.zeros_like(P)
        dc = np.gradient(P, axis=1)
        N = np.cross(dc, dr)
        N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-9)
        UV = np.stack([(P[..., 0] + HALF) / CELL, 1 - (P[..., 1] + P[..., 2] + HALF) / CELL], 2) if UV is None else UV
        self.P.append(P.reshape(-1, 3)); self.N.append(N.reshape(-1, 3)); self.UV.append(np.asarray(UV, float).reshape(-1, 2))
        self.C.append(np.broadcast_to(np.asarray(C, float), (r, c, 4)).reshape(-1, 4))
        I = [t for i in range(r - 1) for j in range(c - 1) for a in [at + i * c + j] for t in ((a, a + 1, a + c + 1), (a, a + c + 1, a + c))]
        self.T[slot] += I
        if solid:
            self.S += I

    def flaps(self, lift, low=.05):
        """Strips under the first centimetres of the pieces beside this one, so that no light comes through where they
        meet."""
        y = np.linspace(-HALF, HALF, 17)
        for end in (-1, 1):
            a, b = sorted((end * (HALF - .1), end * (HALF + .25)))
            X, Y = np.meshgrid([a, b], y)
            self.sheet(ROAD, np.stack([X, Y, lift(Y) - low], 2), (0, 0, 0, 1), solid=False)
            X, Y = np.meshgrid([-HALF, HALF], [a, b])
            self.sheet(ROAD, np.stack([X, Y, 0 * Y + float(lift(end * HALF)) - low], 2), (0, 0, 0, 1), solid=False)

    def part(self):
        P, N, C, UV = (np.vstack(a) for a in (self.P, self.N, self.C, self.UV))
        T = {}
        for slot, t in self.T.items():
            t = np.array(t, int).reshape(-1, 3)
            size = np.linalg.norm(np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]]), axis=1)
            T[slot] = t[size > 1e-7]
        S = np.array(self.S, int)
        size = np.linalg.norm(np.cross(P[S[:, 1]] - P[S[:, 0]], P[S[:, 2]] - P[S[:, 0]]), axis=1)
        S = S[size > 1e-7]
        ids, back = np.unique(S, return_inverse=True)
        p = tiles.Part(P, N, UV, C, np.vstack([T[k] for k in T]), (P[ids], back.reshape(-1, 3)))
        p.batches = [(k, t) for k, t in T.items() if len(t)]
        return p


def worn(x, y, seed, paved):
    """The layers of the road: red is paving, green its cracks."""
    crack = smooth(.22, .5, fbm(x / 6.0 + seed * 2.3, y / 6.0 - seed * 1.1, seed + 17, 3)) * smooth(0, 3, np.minimum(HALF - np.abs(x), HALF - np.abs(y)))
    stain = .22 * np.clip(fbm(x / 5.0 - seed, y / 9.0 + seed, seed + 27, 2) + .3, 0, 1) * smooth(0, 2, np.minimum(HALF - np.abs(x), HALF - np.abs(y)))
    red = np.maximum(paved, stain)
    return np.stack([red, .95 * crack, 0 * red, np.ones_like(red)], -1)


def _rows(sloped):
    if sloped:
        return np.linspace(-HALF, HALF, 17)
    return np.linspace(-HALF, HALF, 13)


def paint(m, lift, x, y0, y1, wide, color, rows):
    """A line along y, on the road as it rises."""
    y = np.unique(np.concatenate([[y0, y1], rows[(rows > y0) & (rows < y1)]]))
    P = np.stack([np.stack([np.full(len(y), x + d), y, lift(y) + OVER], 1) for d in (-wide / 2, wide / 2)], 1)
    m.sheet(PAINT, P, (*color, 1), np.full((len(y), 2, 2), .6), solid=False)


def bar(m, lift, x0, x1, y0, y1, color):
    P = [[[x0, y0, lift(y0) + OVER], [x1, y0, lift(y0) + OVER]], [[x0, y1, lift(y1) + OVER], [x1, y1, lift(y1) + OVER]]]
    m.sheet(PAINT, P, (*color, 1), np.full((2, 2, 2), .6), solid=False)


def street(style, seed, sloped=False):
    """A street along y; sloped: up one level toward +y."""
    y = _rows(sloped)
    lift = (lambda v: tiles.ramp(np.asarray(v, float) + HALF, tiles.STEP)) if sloped else (lambda v: 0 * np.asarray(v, float))
    m, raised, high = Mesh(), sorted(STYLE[style]["raised"]), WALLED.get(style, KERB)

    def strip(x0, x1, z0, z1, paved, slot):
        n = max(2, int(np.ceil((x1 - x0) / 2.0)) + 1)
        x, z = np.linspace(x0, x1, n), np.linspace(z0, z1, n)
        X, Y = np.meshgrid(x, y)
        P = np.stack([X, Y, lift(Y) + z], 2)
        m.sheet(slot, P, worn(X, Y, seed, np.full(X.shape, paved)) * ([1, 0, 1, 1] if slot == SMOOTH else [1, 1, 1, 1]))
    at = -HALF
    for a, b in raised:
        strip(at, a, 0, 0, 0.0, ROAD)
        lean = .10 if high < .5 else .16
        strip(a, a + lean, 0, high, .45, SMOOTH)
        strip(a + lean, b - lean, high, high, .97, SMOOTH)
        strip(b - lean, b, high, 0, .45, SMOOTH)
        for end, s in ((-HALF, 1), (HALF, -1)):  # its ends, seen where the road stops
            z = float(lift(end))
            q = np.array([[[a, end, z], [b, end, z]], [[a + lean, end, z + high], [b - lean, end, z + high]]])
            m.sheet(SMOOTH, q if s > 0 else q[:, ::-1], (.5, 0, 0, 1))
        at = b
    strip(at, HALF, 0, 0, 0.0, ROAD)
    for x, wide, color, dash, gap in STYLE[style]["paint"]:
        if not dash:
            paint(m, lambda v: lift(v) + (KERB if style == "mall" else 0), x, -HALF, HALF, wide, color, y)
        else:
            for k in range(int(CELL / (dash + gap))):
                y0 = -HALF + gap / 2 + k * (dash + gap)
                paint(m, lift, x, y0, y0 + dash, wide, color, y)
    r = np.random.default_rng(seed * 97 + len(style))
    if style == "mall" and not sloped:          # joints between the slabs
        for k in range(8):
            bar(m, lambda v: KERB, -8.6, 8.6, -10.5 + 3 * k, -10.46 + 3 * k, (.25, .25, .28))
    elif not sloped and seed % 3 == 2:          # a crossing for walkers
        lane = [(-4.6, 4.6)] if style == "street" else [(-10.8, -2.4), (2.4, 10.8)] if style == "avenue" else []
        for a, b in lane:
            for x in np.arange(a + .3, b - .5, 1.1):
                bar(m, lift, x, x + .6, -1.6, 1.6, WHITE)
    elif not sloped:                            # arrows on the lanes
        for x, way in {"street": [(-2.4, -1), (2.4, 1)], "avenue": [(-4.4, -1), (4.4, 1), (-8.8, -1), (8.8, 1)], "express": [(-2.6, -1), (2.6, 1), (-8.2, -1), (8.2, 1)]}.get(style, []):
            c = r.uniform(-6, 6)
            bar(m, lift, x - .08, x + .08, min(c, c - 2.2 * way), max(c, c - 2.2 * way), WHITE)
            tip = np.array([[[x - .45, c, OVER], [x + .45, c, OVER]], [[x, c + 1.2 * way, OVER], [x, c + 1.2 * way, OVER]]])
            m.sheet(PAINT, tip if way > 0 else tip[::-1], (*WHITE, 1), np.full((2, 2, 2), .6), solid=False)
    m.flaps(lift)
    return m.part()


def disc(m, radius, z0, z1, paved, slot, inner=0.0, n=28):
    th = np.linspace(0, 2 * np.pi, n + 1)
    R = np.array([radius, inner])
    P = np.stack([np.stack([k * np.cos(th), k * np.sin(th), np.full(n + 1, z)], 1) for k, z in zip(R, (z0, z1))], 0)
    m.sheet(slot, P, (paved, 0, 0, 1))


def crossing(seed):
    """Where streets meet: plain road, a crossing for walkers on each side, and in the middle a box (1), a
    roundabout (2) or a square with a pattern (3)."""
    m = Mesh()
    g = np.linspace(-HALF, HALF, 13)
    X, Y = np.meshgrid(g, g)
    m.sheet(ROAD, np.stack([X, Y, 0 * X], 2), worn(X, Y, seed + 40, 0 * X))
    flat = lambda v: 0 * np.asarray(v, float)
    for s in (-1, 1):
        for x in np.arange(-8.4, 8.0, 1.15):
            a, b = sorted((s * 9.2, s * 11.2))
            bar(m, flat, x, x + .62, a, b, WHITE)
            P = np.array([[[a, x, OVER], [b, x, OVER]], [[a, x + .62, OVER], [b, x + .62, OVER]]])
            m.sheet(PAINT, P, (*WHITE, 1), np.full((2, 2, 2), .6), solid=False)
    kind = (seed - 1) % 3
    def ring(r, wide, color, n=36):
        th = np.linspace(0, 2 * np.pi, n + 1)
        P = np.stack([np.stack([k * np.cos(th), k * np.sin(th), np.full(n + 1, OVER)], 1) for k in (r + wide, r)], 0)
        m.sheet(PAINT, P, (*color, 1), np.full((2, n + 1, 2), .6), solid=False)
    if kind == 0:
        for k in np.arange(-4.5, 4.6, 1.5):
            bar(m, flat, k - .05, k + .05, -5, 5, AMBER)
            bar(m, flat, -5, 5, k - .05, k + .05, AMBER)
    elif kind == 1:
        ring(7.6, .14, WHITE)
        ring(4.9, .16, AMBER)
        disc(m, 4.6, 0, KERB * 1.5, .5, SMOOTH, 4.45)
        disc(m, 4.45, KERB * 1.5, KERB * 1.5, .97, SMOOTH)
    else:
        for r, wide, color in ((2.0, .12, AMBER), (4.0, .22, WHITE), (6.4, .12, AMBER)):
            ring(r, wide, color)
    m.flaps(flat)
    return m.part()


# What stands beside the roads; those of the game's that carry collision, and signs that need none.
LAMP, TREE, HEDGE, CAR, TRUCK, SANDBAGS = "15cd2f3d71be262b", "4e5b696992fee9b9", "d0d79641839e2dbd", "e6e175f315aad804", "44da117dab4af1f9", "b097fe8187c52adb"
SIGNS = ("f53ce2d534c0af34", "d54ccdf8a8c6569a")
RUBBLE = ("d663ee7d8e4b5994", "b98c46f4df569db1", "207d201f2222ede9")


def dress(style, seed, sloped=False):
    r = np.random.default_rng(seed * 311 + sum(map(ord, style)) + sloped)
    lift = (lambda y: float(tiles.ramp(y + HALF, tiles.STEP))) if sloped else (lambda y: 0.0)
    units = []

    def put(unit, x, y, z=0.0, turn=0.0, scale=1.0):
        P = formations.points(unit) * scale
        c = np.cos(turn), np.sin(turn)
        mid = (P.min(0) + P.max(0)) / 2
        units.append(dict(unit="#" + unit, pos=(float(x - (mid[0] * c[0] - mid[1] * c[1])), float(y - (mid[0] * c[1] + mid[1] * c[0])), float(lift(y) + z - P[:, 2].min() - .03)),
                          rot=(0.0, 0.0, float(np.sin(turn / 2)), float(np.cos(turn / 2))), scale=float(scale)))
    lamp = 1.75
    if style == "street":
        for s in (-1, 1):
            for y in (-7, 5):
                put(LAMP, s * 5.9, y + r.uniform(-1, 1), KERB, np.pi if s > 0 else 0, lamp)
            for y in (-11, -1, 9)[seed % 2:]:
                if not sloped:
                    put(TREE, s * 7.6, y + r.uniform(-1, 1), KERB, r.uniform(0, 6), r.uniform(.65, .95))
    elif style == "avenue":
        put(LAMP, 0, -10.5, KERB, 0, lamp * 1.1)
        put(LAMP, 0, 10.5, KERB, np.pi, lamp * 1.1)
        if not sloped:
            for y in (-5.2, 5.2):
                put(HEDGE, 0, y, KERB, 0, .95)
            put(TREE, 0, 0, KERB, r.uniform(0, 6), 1.0)
    elif style == "express":
        for y in (-6, 6):
            put(LAMP, -10.1, y, .9, 0, lamp)
            put(LAMP, 10.1, y, .9, np.pi, lamp)
    elif style == "mall":
        for s in (-1, 1):
            for y in (-8, 0, 8):
                put(TREE if (y + seed) % 2 else HEDGE, s * 6.2, y + r.uniform(-.6, .6), KERB, 0 if (y + seed) % 2 == 0 else r.uniform(0, 6), r.uniform(.8, 1.05))
        put(SIGNS[seed % 2], 0, r.uniform(-5, 5), KERB, r.uniform(-.4, .4), 1.1)
    if style in ("street", "avenue", "express") and not sloped:
        lanes = {"street": (2.6,), "avenue": (4.4, 8.8), "express": (2.6, 5.4, 8.1)}[style]
        for _ in range(int(r.integers(0, 3))):  # left where they stood
            s = r.choice((-1, 1))
            put(r.choice((CAR, CAR, TRUCK)), s * r.choice(lanes) + r.uniform(-.4, .4), r.uniform(-8, 8), 0, (0 if s > 0 else np.pi) + r.normal(0, .25))
        if r.random() < .6:
            put(r.choice(RUBBLE), r.uniform(-9, 9), r.uniform(-9, 9), 0, r.uniform(0, 6), r.uniform(.8, 1.2))
    return units


def corners(seed):
    """What stands on a crossing."""
    units = []
    P = lambda u, s: formations.points(u) * s
    def put(unit, x, y, z, turn, scale):
        units.append(dict(unit="#" + unit, pos=(float(x), float(y), float(z - P(unit, scale)[:, 2].min() - .03)), rot=(0.0, 0.0, float(np.sin(turn / 2)), float(np.cos(turn / 2))), scale=float(scale)))
    if (seed - 1) % 3 == 1:
        put(TREE, 0, 0, KERB * 1.5, 0, 1.5)
        for k in range(4):
            a = k * np.pi / 2 + np.pi / 4
            put(SIGNS[1], 3.3 * np.cos(a), 3.3 * np.sin(a), KERB * 1.5, a + np.pi / 2, .7)
    for k in range(4):
        a = k * np.pi / 2 + np.pi / 4
        put(LAMP, 11.2 * np.sign(np.cos(a)), 11.2 * np.sign(np.sin(a)), 0, a + np.pi, 1.75)
    return units


def catalogue():
    """(name, style, seed, sloped) of every piece; crossings have the style None."""
    return [(f"road_{s}_{v}", s, v, False) for s in KINDS for v in range(1, COUNT + 1)] + [(f"climb_{s}_{v}", s, v, True) for s in SLOPED for v in (1, 2)] + [(f"cross_{v}", None, v, False) for v in range(1, COUNT + 1)]
