"""Cliffs, peaks and the walls round a map, made of the game's own rocks and trees (a city has city.py): placed many
together, larger than the game places them, each turned its own way, on a slope of the planet's own ground.

A formation is a list of placed units for levelw.level(), with an own mesh under it (the scree) that carries
the collision where the game's units have none."""
import numpy as np
from noise import fbm, noise, smooth
import tiles

CELL, HALF = tiles.CELL, tiles.HALF
points = None  # set by the caller: unit hash -> its drawn points (n, 3)


class Kind:
    """A unit to build with: its hash, the scales it is used at, how far it may lean, its share, how much taller
    than wide it is drawn, whether it is a long one that lies along the wall or cliff, its front out, and whether it is
    stood on end, its long side (y) up."""

    def __init__(self, unit, low, high, share=1.0, lean=.12, sink=.12, tall=(1.0, 1.0), along=False, end=False):
        self.unit, self.low, self.high, self.share, self.lean, self.sink, self.tall, self.along, self.end = unit, low, high, share, lean, sink, tall, along, end


K = Kind
# front: the row that meets the ground; peak: the heights behind; foot: rubble between; crest: on top of cliffs.
KIT = {
    "desert": dict(front=[K("a292573edbc3854d", .60, 1.15, 5, .10, .14, (.8, 1.25)), K("a74c146371f1f947", 1.1, 1.9, 1, .10, .16, (1.3, 2.0))],
                   peak=[K("a292573edbc3854d", 1.3, 2.3, 6, .10, .10, (.9, 1.35)), K("a74c146371f1f947", 2.4, 3.6, 1, .10, .12, (1.7, 2.4))],
                   face=[K("a292573edbc3854d", .30, .62, 3, .12, .16, (.9, 1.2)), K("a74c146371f1f947", 1.15, 1.75, 2, .12, .16, (1.0, 1.5))], foot=[K("a74c146371f1f947", .5, .9, 1, .3, .3), K("b3f0df335d616d11", .6, 1.2, 2, .2, .3), K("59bd0fae707aeaba", .8, 1.8, 3, .5, .3)],
                   plants=[K("9d167b46de7be3e7", .8, 1.3, 2, 0, .02), K("49b8d39669ddb09c", .9, 1.3, 3, 0, .02), K("b89123f4e0583130", .9, 1.3, 3, 0, .02), K("8cff6c88a2c18c50", .8, 1.4, 1, .05, .02)]),
    "snow": dict(front=[K("8c88943671df3804", 1.1, 1.8, 2), K("af71a201c9bf5a55", 1.1, 1.9, 2), K("5d7e8b278beba91b", 1.0, 1.9, 2)], peak=[K("5d7e8b278beba91b", 1.9, 3.2, 4, .08, .12, (1.1, 1.8)), K("af71a201c9bf5a55", 1.9, 2.9, 1, .08, .12, (1.1, 1.7))],
                 face=[K("8c88943671df3804", .8, 1.15, 2, .08), K("af71a201c9bf5a55", .85, 1.2, 2, .08), K("5d7e8b278beba91b", .8, 1.1, 2, .08), K("8ccaeb9042b71c74", .8, 1.1, 1, .05)], foot=[K("56be379b33bac763", .6, 1.3, 2, .15, .2), K("776305d508f8fe55", .6, 1.1, 2, .15, .2), K("f2a346a175e00ad2", .7, 1.6, 1, .4, .2)],
                 plants=[K("fa412fd849dfcf79", 1.2, 2.2, 1, 0, .1), K("bedab6a255b72f9b", 1.2, 2.2, 1, 0, .1)]),
    "lava": dict(front=[K("9ee180a5f1abb46c", .50, .95, 4, .06, .08, (1.1, 1.9)), K("205bbdff2240bc89", 1.7, 3.2, 2, .4, .36)], peak=[K("9ee180a5f1abb46c", .8, 1.9, 5, .11, .20, (1.4, 3.2)), K("b0a86132467fe84b", 2.0, 3.6, 1, .30, .34, (1.0, 1.7))],
                 face=[K("9ee180a5f1abb46c", .32, .60, 3, .06, .08, (.9, 1.4)), K("205bbdff2240bc89", 1.6, 2.6, 2, .5, .36)], foot=[K("205bbdff2240bc89", .6, 1.1, 2, .6, .36), K("08a5e3f38d5504e6", .8, 1.8, 3, .5, .34), K("8bfa4e071ed8e2e8", .8, 1.4, 2, 0, .2)],
                 plants=[K("0e79f7a3c8ed78f4", .9, 1.3, 2, 0, .02), K("96e2eeaddde8e11c", .9, 1.3, 2, 0, .02), K("1ed9dfbe0e554ed7", 1.0, 2.0, 2, .05, .02), K("a19efaba1d97eba5", 1.2, 2.4, 1, .05, .02)]),
    "forest": dict(front=[K("1024828f5809d2f8", 2.3, 4.0, 2, .5, .30), K("fe64ef1bfce583e2", .75, 1.05, 3, .05, .08, along=True), K("298b730b9fc2f4ff", .85, 1.3, 3, .05, .08, along=True), K("33aece54438932a2", 1.0, 1.6, 2, .06, .06),
                          K("c9390efa7a2f1b91", .9, 1.4, 1, .06, .06), K("oak", 1.7, 2.4, 2, .05, .04), K("elm", 1.8, 2.5, 2, .05, .04)],
                   peak=[K("oak", 2.5, 3.6, 4, .06, .05), K("elm", 2.6, 3.8, 4, .06, .05), K("broad", 3.0, 4.2, 2, .05, .05)],
                   face=[K("1024828f5809d2f8", 1.8, 3.0, 3, .5, .30), K("fe64ef1bfce583e2", .45, .62, 2, .06, .10, along=True), K("298b730b9fc2f4ff", .55, .85, 3, .06, .10, along=True), K("33aece54438932a2", .7, 1.1, 2, .10, .10), K("61c60603c244c46c", .8, 1.2, 1, .10, .08)],
                   foot=[K("1024828f5809d2f8", .6, 1.4, 3, .6, .3), K("910189722e3a0825", .7, 1.1, 2, .05, .05), K("908199e98d385bad", .6, 1.2, 1, .1, .1)],
                   plants=[K("fe6765a797c39ef4", 1.0, 1.8, 3, 0, .02), K("35e06b87f1cba585", 1.0, 1.8, 3, 0, .02), K("0506856d0dfb98db", 1.0, 1.8, 2, 0, .02), K("21eaf693322db7c6", 1.0, 2.0, 1, .05, .02)]),
}
# Great trees: a trunk of the game with crowns of its leaves on the ends of the branches, in the trunk's own size:
# (unit, place, turn, scale). The leaves are drawn from above only, so each crown has another one upside down under it.
LEAVES = "87e4faf5b8c8e188"
TREES = {
    "oak": [("5a6c90844ee1dab1", (0, 0, 0), 0, 1.0), (LEAVES, (-.2, .5, 7.1), .4, .50), (LEAVES, (1.9, 1.7, 5.7), 2.1, .46), (LEAVES, (2.7, -.8, 4.9), 4.0, .42),
            (LEAVES, (-1.0, 2.6, 4.7), 5.2, .48), (LEAVES, (.6, -2.8, 4.4), 1.2, .44), (LEAVES, (-2.2, -.9, 5.4), 3.3, .40)],
    "elm": [("5a6c90844ee1dab1", (0, 0, 0), 0, 1.0), (LEAVES, (-.4, .3, 7.4), 2.6, .62), (LEAVES, (1.6, 1.3, 6.4), .9, .54), (LEAVES, (.9, -1.5, 5.8), 4.6, .52), (LEAVES, (-1.7, 1.2, 6.0), 3.7, .50)],
    "broad": [("3645759d5e160046", (0, 0, 0), 0, 1.0), (LEAVES, (.5, 0, 5.1), 1.7, .36), (LEAVES, (-1.3, .6, 4.1), 4.4, .30), (LEAVES, (1.6, -.9, 3.7), .3, .30)],
}


def parts_of(unit):
    """What a unit or a tree is made of: [(unit, place, turn, scale)], in its own size."""
    out = []
    for u, p, a, k in TREES.get(unit, [(unit, (0, 0, 0), 0, 1.0)]):
        out.append((u, np.array(p, float), quat(a, 0, 0), np.full(3, k)))
        if u == LEAVES:
            out.append((u, np.array(p, float) + (0, 0, .45 * k), quat(a + 1.1, np.pi, 0), k * np.array([.96, .96, .55])))
    return out


def shape_of(unit, seen={}):
    """The points of a unit or of a tree."""
    if unit not in TREES:
        return points(unit)
    if unit not in seen:
        seen[unit] = np.concatenate([turned(points(u) * k, q) + p for u, p, q, k in parts_of(unit)])
    return seen[unit]


def times(a, b):
    """Turn a after turn b."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


MORE = ("forest", "snow")  # one more of the high ones on each wall


def quat(yaw, rx, ry):
    """A turn about z after a lean about x and y, as x, y, z, w."""
    z = (0, 0, np.sin(yaw / 2), np.cos(yaw / 2))
    return times(times((np.sin(rx / 2), 0, 0, np.cos(rx / 2)), (0, np.sin(ry / 2), 0, np.cos(ry / 2))), z)


def turned(P, q):
    x, y, z, w = q
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    return P @ R.T


class Site:
    """Units being placed over a ground: height(x, y) is the ground under them."""

    def __init__(self, rng, height):
        self.r, self.height, self.units, self.taken = rng, height, [], []

    def pick(self, kinds):
        w = np.array([k.share for k in kinds], float)
        return kinds[self.r.choice(len(kinds), p=w / w.sum())]

    def put(self, kind, x, y, scale=None, front=None, base=None, yaw=None, tall=None):
        """Places a unit about (x, y), its foot in the ground; `front`: its nearest point toward -y is there
        (instead of its middle at y); yaw: how a long one is turned; tall: how much taller than wide it is drawn.
        Answers its top."""
        r = self.r
        s = scale if scale is not None else r.uniform(kind.low, kind.high)
        q = quat(yaw + r.uniform(-.14, .14) if kind.along and yaw is not None else r.uniform(0, 2 * np.pi), r.uniform(-1, 1) * kind.lean, r.uniform(-1, 1) * kind.lean)
        k = np.array([s, s, s * (tall if tall is not None else r.uniform(*kind.tall) if kind.tall[1] > kind.tall[0] else kind.tall[0])])
        if kind.end:
            q, k = times(q, quat(0, np.pi / 2, 0)), k[[0, 2, 1]]
        P = turned(shape_of(kind.unit) * k, q)
        lo, hi = P.min(0), P.max(0)
        px = x - (lo[0] + hi[0]) / 2
        py = front - lo[1] if front is not None else y - (lo[1] + hi[1]) / 2
        if base is None:  # the lowest ground under it, so that no edge hangs in the air
            foot = P[P[:, 2] < lo[2] + .25 * (hi[2] - lo[2])]
            foot = foot[::max(1, len(foot) // 60)]
            base = min(float(self.height(px + a, py + b)) for a, b, _ in foot)
        z = base
        pz = z - lo[2] - kind.sink * (hi[2] - lo[2])
        for unit, at, turn, small in parts_of(kind.unit):
            self.units.append(dict(unit="#" + unit, pos=tuple(map(float, turned(at[None] * k, q)[0] + (px, py, pz))), rot=tuple(map(float, times(q, turn))), scale=tuple(map(float, k * small))))
        self.taken.append((x, py + (lo[1] + hi[1]) / 2, max(hi[0] - lo[0], hi[1] - lo[1]) / 2))
        return pz + hi[2]

    def column(self, kinds, x, y, wide, up, most=1e9):
        """A rock `wide` metres across that stands on the lowest ground under it and reaches `up` metres over the ground
        at x, y, `most` at the highest."""
        kind = self.pick(kinds)
        P = shape_of(kind.unit)[:, [0, 2, 1] if kind.end else [0, 1, 2]]
        flat = max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))
        near = [float(self.height(x + .5 * wide * np.cos(a), y + .5 * wide * np.sin(a))) for a in np.arange(12) * np.pi / 6]
        high = min(float(self.height(x, y)) + up, most) - min(near)
        tall = high / (np.ptp(P[:, 2]) * wide / flat * (1 - kind.sink))
        return self.put(kind, x, y, scale=wide / flat, base=min(near), tall=min(max(tall, kind.tall[0]), kind.tall[1]))


# The scree: the ground rising toward the rocks to a ridge, by the metres from the border it meets the map at, and
# falling away behind them.
def scree(w):
    w = np.asarray(w, float)
    return 3.2 * smooth(1.0, 8.0, w) + 9.0 * smooth(5.0, 17.0, w) + 7.0 * smooth(12.0, 22.0, w) - 6.0 * smooth(20.0, 26.0, w) - 62.0 * smooth(23.0, 42.0, w)


BACK = 42.0   # metres from the border where the back of a wall ends
IN = np.array([0, 1.2, 2.4, 3.8, 5.2, 6.8, 8.4, 10, 11.6, 13.2, 14.8, 16.4, 18, 19.6, 21.2, 22.6, CELL])     # rows of points
BEHIND = np.array([26, 28.5, 31.5, 35, 38.5, BACK])


def front_of(front):
    """What the ground along a wall does: "r1a" is a ramp one level up, "c3b" a cliff three levels down, None is
    level. Answers the places of its points along the border and their heights over the lower end."""
    if not front:
        g = np.linspace(0, CELL, 17)
        return g, 0 * g
    pro = tiles.Profile(int(front[1]) * tiles.STEP)
    w, z = (pro.rw, pro.rz) if front[0] == "r" else (pro.w, pro.z)
    return (w, z) if front[2] == "a" else (CELL - w[::-1], z[::-1])


class Ground:
    """The ground of a wall piece without its small swells: rows from the border it meets the map at (D metres in)
    to its back, columns along that border."""

    def __init__(self, shape, front=None):
        self.shape, self.along = shape, front_of(front)
        w, z = self.along
        rows = np.concatenate([IN, BEHIND]) if shape in ("side", "dip") else IN
        if shape == "side":
            x, D = np.meshgrid(w, rows)
            self.X, self.Y = x - HALF, D - HALF
            self.across = ((1.0, 0, 0), (1.0, 0, 0))    # square to the borders it shares with the walls beside it
        elif shape in ("dip", "notch", "corner"):
            t, D = np.meshgrid(np.linspace(0, np.pi / 2, 15), rows)
            end = CELL / (np.cos(t) + np.sin(t))    # the line between the two corners of rock
            if shape == "notch":    # up to it, then steeply down
                D = np.where(D > end, np.minimum(end + (D - end) * .5, end + 4), D)
            elif shape == "corner":
                D = np.minimum(D, end)
            self.X, self.Y = D * np.cos(t) - HALF, D * np.sin(t) - HALF
            self.across = ((0, 1.0, 0), (1.0, 0, 0))
        elif shape in ("hill", "halfa", "halfb"):   # rays from the corner of rock to the borders with ground
            if shape == "hill":
                g = np.linspace(0, CELL, 10)
                far = np.concatenate([np.stack([0 * g + CELL, g], 1), np.stack([g[-2::-1], 0 * g[1:] + CELL], 1)])
            else:
                far = np.stack([0 * w + CELL, w], 1) if shape == "halfa" else np.stack([w, 0 * w + CELL], 1)
            k = 1 - rows[:, None] / CELL
            self.X, self.Y = far[:, 0] * k - HALF, far[:, 1] * k - HALF
            self.across = ((0, 1.0, 0) if shape != "halfb" else (1.0, 0, 0), (1.0, 0, 0) if shape == "hill" else None)
        else:   # plug: rings inside the borders, ground on all of them
            g = np.linspace(0, CELL, 9)[:-1] - HALF
            ring = np.concatenate([np.stack([g, 0 * g - HALF], 1), np.stack([0 * g + HALF, g], 1), np.stack([-g, 0 * g + HALF], 1), np.stack([0 * g - HALF, -g], 1), [[-HALF, -HALF]]])
            k = 1 - np.linspace(0, HALF, 11)[:, None] / HALF
            self.X, self.Y = ring[:, 0] * k, ring[:, 1] * k
            self.across = (None, None)
        self.D = self.depth(self.X, self.Y)
        self.L = self.level(self.X, self.Y)
        self.Z = self.L + self.fall(self.X, self.Y)

    def depth(self, x, y):
        """Metres from the border with ground."""
        u, v = np.asarray(x, float) + HALF, np.asarray(y, float) + HALF
        if self.shape == "side":
            return v
        if self.shape in ("hill", "halfa", "halfb"):    # rock in the lower left corner only
            return np.maximum(CELL - np.hypot(u, v), 0)
        if self.shape in ("dip", "notch", "corner"):    # ground at the lower left corner only
            return np.hypot(u, v)
        return np.maximum(np.minimum(np.minimum(u, CELL - u), np.minimum(v, CELL - v)), 0)

    def level(self, x, y):
        """How far the ground beside the wall has risen where a point lies."""
        u, v = np.asarray(x, float) + HALF, np.asarray(y, float) + HALF
        if self.shape == "side":
            at = u
        elif self.shape in ("halfa", "halfb"):          # where the ray through the point meets the border
            u, v = (u, v) if self.shape == "halfa" else (v, u)
            at = CELL * np.clip(v / np.maximum(u, 1e-6), 0, 1)
        else:
            return 0 * u
        return np.interp(at, *self.along)

    def fall(self, x, y):
        D = self.depth(x, y)
        if self.shape != "notch":
            return scree(D)
        u, v = np.asarray(x, float) + HALF, np.asarray(y, float) + HALF
        end = D * CELL / np.maximum(u + v, 1e-6)
        return scree(D) - 45 * smooth(0, 4, D - end)

    def height(self, x, y):
        return self.level(x, y) + self.fall(x, y)

    def footing(self, x, y):
        """The ground a rock stands on: the ridge goes on behind the wall, where rocks may reach over its back."""
        return float(self.level(x, y) + (self.fall(x, y) if self.shape == "notch" else scree(np.minimum(self.depth(x, y), 20))))

    def inward(self):
        """The way into the rock at each point, as two numbers."""
        u, v = self.X + HALF, self.Y + HALF
        if self.shape == "side":
            return 0 * u, 1 + 0 * v
        if self.shape in ("dip", "notch", "corner"):
            r = np.maximum(np.hypot(u, v), 1e-6)
            return u / r, v / r
        if self.shape == "plug":
            m = np.argmin(np.stack([u, CELL - u, v, CELL - v]), axis=0)
            return np.choose(m, [1, -1, 0, 0]) * 1.0, np.choose(m, [0, 0, 1, -1]) * 1.0
        return 0 * u - .5 ** .5, 0 * v - .5 ** .5


def _faces(rows, cols):
    r, c = np.meshgrid(np.arange(rows - 1), np.arange(cols - 1), indexing="ij")
    a = (r * cols + c).ravel()
    odd = ((r + c) % 2).ravel()[:, None]
    b, d, e = a + 1, a + cols, a + cols + 1
    one = np.where(odd, np.stack([a, b, e], 1), np.stack([a, b, d], 1))
    two = np.where(odd, np.stack([a, e, d], 1), np.stack([b, e, d], 1))
    return np.stack([one, two], 1).reshape(-1, 3)


def foundation(shape, biome, seed=0, front=None):
    """The ground of a wall piece as a mesh with its collision (a steeper surface, inside the rocks)."""
    if shape == "saddle":   # two corners of ground: the rise from each, up to the line between them
        return tiles._join(tiles.quarter(foundation("corner", biome, seed), 1), tiles.quarter(foundation("corner", biome, seed + 1), 3))
    g = Ground(shape, front)
    X, Y, D, Z = g.X, g.Y, g.D, g.Z.copy()
    rows, cols = X.shape
    # Uneven away from the borders it shares; the two halves of a split wall have the same swells where they meet.
    salt = 1 if shape in ("halfa", "halfb") else seed
    left, low, right, high = X + HALF, Y + HALF, HALF - X, HALF - Y
    beside = {"side": np.minimum(left, right), "plug": 0 * D + 9}.get(shape, np.minimum(left, low))
    inside = smooth(0, 4, beside) * smooth(1.5, 6, D)
    amount = (1.2 + 2.6 * smooth(8, 20, D) + 3.5 * smooth(24, 34, D)) * fbm(X / 6 + salt * 3.1, Y / 6, salt + 5, 3)
    Z += inside * np.where(D < 14, np.maximum(amount, -.8 * scree(D)), amount)
    P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    I = _faces(rows, cols)
    f = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    if f[:, 2].sum() < 0:
        I, f = I[:, ::-1], -f
    ok = np.linalg.norm(f, axis=1) > 1e-6
    I, f = I[ok], f[ok]
    N = np.zeros_like(P)
    for c in range(3):
        np.add.at(N, I[:, c], f)
    N = N.reshape(rows, cols, 3)
    if shape == "plug":
        N[:, 0] = N[:, -1] = N[:, 0] + N[:, -1]
    # Where it meets the ground or another wall, the normal lies in the plane of the border, as theirs does.
    dx, dy = g.inward()
    into = np.stack([dx[0], dy[0], 0 * dx[0]], 1)
    N[0] -= (N[0] * into).sum(1, keepdims=True) * into
    for side, t in zip((0, -1), g.across):
        if t is not None:
            N[:, side] -= (N[:, side] @ np.array(t))[:, None] * np.array(t)
    N = N.reshape(-1, 3)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    # The same layers as on the slopes of the map (tiles.tile): patches where it is gentle, stone where it is steep,
    # and stone from the very border on where a cliff comes in from the map.
    steep = smooth(.45, 1.15, np.hypot(N[:, 0], N[:, 1]) / np.maximum(N[:, 2], .05)).reshape(rows, cols)
    grit = np.clip(fbm(X / 4.0 + 3.1 * salt, Y / 4.0, salt + 41, 3) * 1.8 + .35, 0, 1)
    soft = smooth(.10, .40, fbm(X / 7.5 + 1.7 * salt, Y / 7.5 + .6 * salt, salt + 61, 2))
    off = smooth(.5, 5, D)
    green = off * np.maximum(steep * (.55 + .45 * grit), .5 * soft * grit)
    if front and front[0] == "c":
        w, z = g.along
        green = np.maximum(green, smooth(.5, 1.0, np.abs(np.gradient(z, w)))[None, :] * (1 - .25 * off * (1 - grit)))
    red = off * np.maximum(soft, .8 * grit * smooth(1, 5, D)) * (1 - .8 * steep) * (1 - green)
    C = np.stack([red.ravel(), green.ravel(), 0 * red.ravel(), np.ones(X.size)], 1)
    # The texture runs on with the length of the slopes, into the wall and along it, and meets its neighbours'.
    way = np.hypot(np.diff(X, axis=0, prepend=X[:1]), np.diff(Y, axis=0, prepend=Y[:1]))
    longer = np.cumsum(np.hypot(way, np.diff(g.fall(X, Y), axis=0, prepend=0 * X[:1])) - way, axis=0)
    u, v = X + dx * longer + HALF, Y + dy * longer + HALF
    if front:
        w, z = g.along
        more = np.concatenate([[0], np.cumsum(np.hypot(np.diff(w), np.diff(z)) - np.diff(w))])
        more *= 8 * round(more[-1] / 8) / max(more[-1], 1e-6)
        if shape == "halfb" or shape == "side":
            u = u + more
        else:
            v = v + more
    UV = np.stack([(u / CELL).ravel(), (1 - v / CELL).ravel()], 1)
    # The collision: a steeper surface inside the rocks, level behind the ridge out to the corner of the cell.
    back = 20.0
    near = D.ravel() <= (36 if shape == "dip" else CELL + .01)
    S = P.copy()
    S[:, 2] = np.where(D > back, g.L + scree(back), Z).ravel() + 26 * smooth(3.2, 7, D.ravel())
    if shape == "notch":
        S[:, 2] = P[:, 2] + 26 * smooth(3.2, 7, D.ravel())
    J = I[near[I].all(1)]
    return tiles.Part(P, N, UV, C, I, (S, J))


def closed(biome):
    """Rocks that have no open side, to stand half in a slope."""
    return {"snow": [K("125f54b5efe3fe77", 1, 1, 2, .10), K("a4a325bd1863c6cb", 1, 1, 1, .10)]}.get(biome) or [k for k in KIT[biome]["face"] if k.unit in ("a74c146371f1f947", "205bbdff2240bc89", "1024828f5809d2f8")]


# Rocks that taper to their foot look as if they hung where they stand half in a slope. Where a biome has no others these
# stand there, drawn up out of the ground at the foot of it.
COLUMNS = {"lava": [K("9ee180a5f1abb46c", 1, 1, 3, .05, .06, (.6, 3.2)), K("b0a86132467fe84b", 1, 1, 2, .10, .30, (.6, 1.6))],
           "forest": [K("1024828f5809d2f8", 1, 1, 1, .12, .28, (.7, 2.6), end=True)]}


def rubble(site, kit, spots, foot, plants):
    """Small stones and plants round the rocks: `spots` answers a random place for one."""
    r = site.r
    for kinds, count in ((kit["foot"], foot), (kit["plants"], plants)):
        for _ in range(count):
            x, y = spots()
            site.put(site.pick(kinds), x, y)


def wall(shape, biome, seed, front=None):
    """The rocks of a wall piece, standing on its foundation."""
    r = np.random.default_rng(seed * 131 + sum(map(ord, shape + biome + (front or ""))))
    kit = KIT[biome]
    if shape == "saddle":
        c = Ground("corner")
        site = Site(r, lambda x, y: c.footing(y, -x) if x > y else c.footing(-y, x))
        for off, kinds, n in ((9, kit["front"], 5), (0, kit["peak"], 2)):
            for k in range(n):
                t = ((k + .5) / n - .5) * 2 * 14
                site.put(site.pick(kinds), t * .7 + r.uniform(-2, 2), t * .7 + r.uniform(-2, 2), yaw=np.pi / 4)
        return site.units
    g = Ground(shape, front)
    site = Site(r, g.footing)
    if shape == "plug":
        for k in range(4):
            a = (k + r.uniform(-.2, .2)) * np.pi / 2 + .6
            site.put(site.pick(kit["front"]), 6.5 * np.cos(a), 6.5 * np.sin(a), yaw=a + np.pi / 2)
        site.put(site.pick(kit["peak"]), 0, 0)
        return site.units
    lo, hi = {"halfa": (0, .5), "halfb": (.5, 1)}.get(shape, (0, 1))

    def line(at, off):
        """A place `off` metres into the rock, a share `at` along the piece, and how a long rock lies there."""
        at = lo + (hi - lo) * at
        if shape == "side":
            return at * CELL - HALF, off - HALF, 0
        th = at * np.pi / 2
        if shape in ("dip", "notch"):
            return off * np.cos(th) - HALF, off * np.sin(th) - HALF, th - np.pi / 2
        return (CELL - off) * np.cos(th) - HALF, (CELL - off) * np.sin(th) - HALF, th + np.pi / 2

    def put(kinds, at, off):
        x, y, yaw = line(at, off)
        kind = site.pick(kinds)
        site.put(kind, x, y, yaw=yaw)
        return kind
    short = [k for k in kit["front"] if not k.along]
    n = {"side": 4, "dip": 4, "hill": 3, "notch": 3}.get(shape, 2) - (1 if biome == "desert" and seed % 2 and shape in ("side", "dip", "hill") else 0)
    long = False
    for k in range(n):  # the row at the foot, one long bank in it at most
        long = put(short if long or shape not in ("side", "dip") else kit["front"], (k + .5 + r.uniform(-.25, .25)) / n, r.uniform(5.5, 9.0)).along or long
    m = {"side": 2, "dip": 3, "hill": 1, "halfa": 1, "notch": 1}.get(shape, 0) + (1 if biome in MORE and shape in ("side", "dip") else 0)
    for k in range(m):  # the peaks
        far = r.uniform(17, 20) if shape in ("hill", "halfa") else r.uniform(11, 14) if shape == "notch" else r.uniform(15, 20)
        put(kit["peak"], (k + .5 + r.uniform(-.2, .2)) / m, far)
    if front and front[0] == "c":   # rocks in the cliff that comes in from the map
        w, z = g.along
        mid = float(np.interp(.5 * z.max(), z, w) if front[2] == "a" else np.interp(-.5 * z.max(), -z, w))
        rise = int(front[1])
        for k in range(1 + 2 * rise):
            at = mid + r.uniform(-1.8, 1.8) * (1 if k else .4)
            off = 1.4 + 11 * k / (1 + 2 * rise) + r.uniform(-.4, .4)
            if shape == "side":
                x, y = at - HALF, off - HALF
            else:   # along the ray to that place on the border
                q = np.array([CELL, at]) * (1 - off / np.hypot(CELL, at))
                x, y = (q if shape == "halfa" else q[::-1]) - HALF
            if biome in COLUMNS:
                site.column(COLUMNS[biome], x, y, r.uniform(6.0, 9.0), r.uniform(3.0, 5.0))
                continue
            kind = site.pick(closed(biome))
            P = shape_of(kind.unit)
            s = min(r.uniform(5.5, 9.0) / np.ptp(P[:, 2]), 8.5 / max(np.ptp(P[:, 0]), np.ptp(P[:, 1])))
            site.put(kind, x, y, scale=s, base=g.footing(x, y) - .5 * s * np.ptp(P[:, 2]))

    def spots():
        return line(r.uniform(.04, .96), r.uniform(1.2, 6.5))[:2]
    part = 1 if shape in ("side", "dip", "hill") else .5
    rubble(site, kit, spots, int(5 * part), int(4 * part))
    return site.units


def outline(Q):
    """The convex hull of points on a plane, counterclockwise."""
    def half(q):
        out = []
        for p in q:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) <= (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]):
                out.pop()
            out.append(p)
        return out[:-1]
    Q = sorted(map(tuple, Q))
    return half(Q) + half(Q[::-1])


class Cover:
    """A cliff as it is seen from its foot, in squares of half a metre: how much of it stands behind rocks."""
    WIDE = 48

    def __init__(self, shape, high, lo=0.0, hi=1.0):
        self.shape = shape
        t = (np.arange(self.WIDE) + .5) / self.WIDE
        self.t, self.z = t[(t > lo) & (t < hi)], np.arange(2.0, high - 1.0, .5)
        self.T, self.Z = np.meshgrid(self.t * CELL, self.z, indexing="ij")
        self.hidden = np.zeros(self.T.shape, bool)

    def add(self, units):
        for u in units:
            P = turned(shape_of(u["unit"][1:]) * np.array(u["scale"]), u["rot"]) + u["pos"]
            t = (P[:, 0] + HALF) / CELL if self.shape == "side" else np.arctan2(P[:, 1] + HALF, P[:, 0] + HALF) / (np.pi / 2)
            H = outline(np.stack([t * CELL, P[:, 2]], 1)[::max(1, len(P) // 300)])
            into = np.ones(self.T.shape, bool)
            for (x0, y0), (x1, y1) in zip(H, H[1:] + H[:1]):
                into &= (x1 - x0) * (self.Z - y0) >= (y1 - y0) * (self.T - x0)
            if len(H) > 2:
                self.hidden |= into
        return self

    def share(self):
        return float(self.hidden.mean())

    def bare(self, size=9):
        """The middle of the largest bare patch, along and up, and how wide it is: (t, z, metres)."""
        free = np.pad((~self.hidden).astype(float), size // 2)
        c = np.pad(free.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        n = c[size:, size:] - c[:-size, size:] - c[size:, :-size] + c[:-size, :-size]
        i, j = np.unravel_index(n.argmax(), n.shape)
        near = ~self.hidden & (np.abs(np.arange(len(self.t))[:, None] - i) <= size // 2) & (np.abs(np.arange(len(self.z)) - j) <= size // 2)
        return float(self.T[near].mean()) / CELL, float(self.Z[near].mean()), .5 * float(np.sqrt(near.sum()))


# How much of a cliff stands behind rocks at least.
COVER = {"desert": .97, "snow": .97, "lava": .97, "forest": .90}


def face(shape, a, b, rise, biome, seed, h):
    """Rocks on the cliff of a slope piece (tiles.tile), whose ground is h (tiles.heights)."""
    if biome not in KIT or "cliff" not in (a, b):
        return []
    r = np.random.default_rng(seed * 211 + rise * 17 + sum(map(ord, shape + a + b + biome)))
    n = h.shape[0] - 1

    def ground(x, y):
        u, v = min(max((x + HALF) / CELL * n, 0), n - 1e-6), min(max((y + HALF) / CELL * n, 0), n - 1e-6)
        i, j = int(u), int(v)
        u, v = u - i, v - j
        return (h[i, j] * (1 - v) + h[i, j + 1] * v) * (1 - u) + (h[i + 1, j] * (1 - v) + h[i + 1, j + 1] * v) * u
    site, high, kit = Site(r, ground), rise * tiles.STEP, KIT[biome]
    lo, hi = (0.0 if a == "cliff" else .60), (1.0 if b == "cliff" else .40)
    long = {"side": CELL, "dip": 17.0, "hill": 20.0}[shape] * (hi - lo)
    big = [k for k in kit["face"] + (kit["front"] if rise > 1 else []) if k.unit != "b0a86132467fe84b" and k.unit not in TREES]
    here = lambda t: (0 if shape == "side" else t * np.pi / 2 + (-np.pi / 2 if shape == "dip" else np.pi / 2))
    run = 4.6 + .16 * high

    def place(t, w):
        """The place a share t along the cliff and w metres in from the border at its foot."""
        if shape == "side":
            return t * CELL - HALF, w - HALF
        R = w if shape == "dip" else CELL - w
        return R * np.cos(t * np.pi / 2) - HALF, R * np.sin(t * np.pi / 2) - HALF

    def row(kinds, w, wide, tall, gap, hang=None):
        """Rocks along the line w metres in: at most `wide` across and `tall` high over their foot."""
        at = r.uniform(0, 3)
        while at < long:
            kind = site.pick(kinds)
            P = shape_of(kind.unit)
            flat = max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))
            t, d = lo + (at + r.uniform(-.8, .8)) / long * (hi - lo), w + r.uniform(-.7, .7)
            if kind.along:      # whole on this cliff
                s = min(r.uniform(kind.low, kind.high), .92 * long / flat)
                room = .5 * flat * s / long * (hi - lo)
                t = min(max(t + room, lo + room), hi - room)
            else:
                s = min(r.uniform(*tall) / (np.ptp(P[:, 2]) * (1 - kind.sink)), r.uniform(.75, 1.0) * wide / flat)
            t = min(max(t, lo), hi)
            x, y = place(t, d)
            base = None if hang is None else ground(x, y) - ((.5 if kind.along else hang) + kind.sink) * s * np.ptp(P[:, 2])
            site.put(kind, x, y, scale=s, base=base, yaw=here(t))
            at += flat * s * r.uniform(*gap)
    foot = 13.6 - run
    row(big, foot + 1.8, 9.5 + 2.0 * rise, (.55 * high, .98 * high), (.70, 1.25))
    # Higher up: rocks that are closed all round, half in the slope.
    ledge, columns = closed(biome), COLUMNS.get(biome)
    levels = int(np.ceil(high / 6.5))
    for k in range(1, levels):
        w = foot + run * (k / levels + .06) + 1.2
        if columns:
            at = r.uniform(0, 3)
            along = [q for q in kit["face"] if q.along]
            if along and k % 2:     # a long bank between them, with what grows on it
                row(along, w, 8.5 + rise, (6.0, 9.5), (1.4, 2.2), .5)
            while at < long:
                wide = r.uniform(5.5, 8.5 + rise)
                site.column(columns, *place(min(max(lo + (at + r.uniform(-.8, .8)) / long * (hi - lo), lo), hi), w + r.uniform(-.7, .7)), wide, r.uniform(2.5, 5.5), high + 1.2)
                at += wide * r.uniform(.60, .95)
        else:
            row(ledge + [q for q in kit["face"] if q.along], w, 8.5 + rise, (6.0, 9.5), (.70, 1.25), .5)
    # And over the line where two pieces of a cliff meet, up its whole height.
    for t, there in ((0, a == "cliff"), (1, b == "cliff")):
        for k in range(levels if there else 0):
            if columns:
                site.column(columns, *place(t, foot + run * (k + .5 + r.uniform(-.15, .15)) / levels + .8), r.uniform(5.5, 8.0), r.uniform(2.5, 4.5), high + 1.2)
                continue
            kind = site.pick(ledge)
            P = shape_of(kind.unit)
            s = min(r.uniform(5.5, 8.5) / np.ptp(P[:, 2]), r.uniform(6.0, 8.0) / max(np.ptp(P[:, 0]), np.ptp(P[:, 1])))
            w, t2 = foot + run * (k + .5 + r.uniform(-.15, .15)) / levels + .8, t + r.uniform(-1, 1) / 24
            x, y = place(t2, w)
            site.put(kind, x, y, scale=s, base=ground(x, y) - .5 * s * np.ptp(P[:, 2]))
    if a != b:  # boulders where a ramp and a cliff part, from the foot of one to the top of the other
        for w in np.linspace(3.5, 20.5, 6) + r.uniform(-1, 1, 6):
            x, y = place(.5 + r.uniform(-.05, .05), w)
            near = [ground(x + i, y + j) for i in (-3, 0, 3) for j in (-3, 0, 3)]
            tall = max(near) - min(near)
            if columns:
                if tall > 1.4:
                    site.column(columns, x, y, r.uniform(4.5, 7.0), r.uniform(.3, .8) * tall, high + 1.2)
                continue
            kind = site.pick(ledge)
            P = shape_of(kind.unit)
            if tall > 1.4:
                site.put(kind, x, y, scale=min((tall * r.uniform(.8, 1.15) + .6) / np.ptp(P[:, 2]), 7.5 / max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))))
    # The bare ground still seen between them, the largest patch first.
    seen = Cover(shape, high, lo, hi).add(site.units)
    for _ in range(4 + 5 * rise):
        if seen.share() >= COVER[biome]:
            break
        t, z, wide = seen.bare()
        before = len(site.units)
        if columns:
            w = next((w for w in np.arange(foot - 2.0, foot + run + 3.0, .25) if ground(*place(t, w)) >= z), foot + run)
            site.column(columns, *place(t, w), min(max(1.9 * wide, 4.0), 9.0), .55 * wide + 1.0, high + 1.2)
            seen.add(site.units[before:])
            continue
        kind = site.pick(ledge)
        P = shape_of(kind.unit)
        s = min(max(1.7 * wide, 3.5), 9.0) / min(np.ptp(P[:, 2]), np.ptp(P[:, :2], axis=0).min())
        s = min(s, 10.0 / np.ptp(P, axis=0).max())
        z = min(z, high - .40 * s * np.ptp(P[:, 2]))
        for w in np.arange(foot - 2.0, foot + run + 3.0, .25):     # where the cliff is that high
            x, y = place(t, w)
            if ground(x, y) >= z:
                break
        site.put(kind, x, y, scale=s, base=z - (.5 - kind.sink) * s * np.ptp(P[:, 2]))
        seen.add(site.units[before:])
    row(kit["foot"], 14.2, 3.2, (.8, 2.0), (1.6, 5.0))
    row(kit["foot"], foot - 1.6, 3.4, (.7, 2.2), (1.2, 3.6))
    return site.units


def pillar(biome, seed, radius, high):
    """A peak standing by itself, about 0, 0: high rocks in the middle, lower ones round them, rubble outside."""
    r = np.random.default_rng(seed * 37 + sum(map(ord, biome)) * 3)
    site = Site(r, lambda x, y: float(mound(np.hypot(x, y), radius)))
    kit = KIT[biome]
    middle = 1 if radius < 14 else 3
    for k in range(middle):
        kind = site.pick(kit["peak"])
        P = shape_of(kind.unit)
        s = high * r.uniform(.8, 1.05) * (1 if k == 0 else r.uniform(.55, .8)) / (np.ptp(P[:, 2]) * (1 - kind.sink))
        s = min(s, 2.05 * radius * (.62 if middle == 1 else .5) / max(np.ptp(P[:, 0]), np.ptp(P[:, 1])) * 1.25)
        a = r.uniform(0, 2 * np.pi)
        d = 0 if k == 0 and middle == 1 else radius * r.uniform(.22, .42)
        up = site.put(kind, d * np.cos(a + k * 2.2), d * np.sin(a + k * 2.2), scale=s)
        if k == 0:
            top, wide, x, y = up, s * max(np.ptp(P[:, 0]), np.ptp(P[:, 1])), d * np.cos(a), d * np.sin(a)
    while biome in ("desert", "snow") and top < .8 * high and wide > 7:   # rock grown out of rock, each a little narrower
        kind, wide = site.pick(kit["peak"]), .76 * wide
        P = shape_of(kind.unit)
        s = wide / max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))
        x, y = x + wide * r.uniform(-.12, .12), y + wide * r.uniform(-.12, .12)
        top = max(top + 2, site.put(kind, x, y, scale=s, base=top - (.80 if biome == "snow" else .60) * s * np.ptp(P[:, 2])))
    n = int(round(radius * .55))
    for k in range(n):
        a = (k + r.uniform(-.3, .3)) / n * 2 * np.pi
        kind = site.pick(kit["front"])
        P = shape_of(kind.unit)
        s = min(r.uniform(kind.low, kind.high), radius * .75 / max(np.ptp(P[:, 0]), np.ptp(P[:, 1])) * 1.3)
        site.put(kind, radius * .62 * np.cos(a), radius * .62 * np.sin(a), scale=s)

    def spots():
        a, d = r.uniform(0, 2 * np.pi), radius * r.uniform(.85, 1.08)
        return d * np.cos(a), d * np.sin(a)
    rubble(site, kit, spots, int(radius * .7), int(radius * .5))
    return site.units


def mound(d, radius):
    return np.asarray(1.2 + 3.0 * (radius / 10)) * (1 - smooth(radius * .35, radius * 1.12, d)) ** 1.0


def base(biome, seed, radius):
    """The mound of ground a peak stands on, with its collision."""
    rows, cols = 9, 29
    k = np.linspace(0, 1, rows)
    th = np.linspace(0, 2 * np.pi, cols)
    wob = 1 + .10 * np.sin(th * 2 + seed) + .06 * np.sin(th * 5 + seed * 2.1)
    R = (k[:, None] * radius * 1.16) * (1 + (wob - 1) * k[:, None])
    X, Y = R * np.cos(th), R * np.sin(th)
    Z = mound(np.hypot(X, Y) / wob, radius) + .5 * fbm(X / 5 + seed, Y / 5, seed + 3, 3) * (1 - k[:, None]) - .10 * k[:, None]
    P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    I = []
    for i in range(rows - 1):
        for j in range(cols - 1):
            a, b, c, d = i * cols + j, i * cols + j + 1, (i + 1) * cols + j + 1, (i + 1) * cols + j
            I += [(a, d, c)] + ([(a, c, b)] if i else [])
    I = np.array(I)
    N = np.zeros_like(P)
    f = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    for c in range(3):
        np.add.at(N, I[:, c], f)
    N = N.reshape(rows, cols, 3)
    N[:, 0] = N[:, -1] = N[:, 0] + N[:, -1]
    N[-1] = [0, 0, 1]
    N = N.reshape(-1, 3)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    grit = np.clip(fbm(X / 5 + seed, Y / 5, seed + 9, 3) * 1.6 + .4, 0, 1).ravel()
    dark = (np.clip(1.15 - k[:, None], 0, 1) * np.ones(cols)).ravel() * (.3 + .7 * grit) * np.repeat(k < .99, cols)
    C = np.stack([dark, .4 * dark * grit, 0 * dark, np.ones_like(dark)], 1)
    UV = np.stack([(P[:, 0] + HALF) / CELL, 1 - (P[:, 1] + HALF) / CELL], 1)
    S = P.copy()
    S[:, 2] += 24 * (1 - smooth(radius * .62, radius * .80, np.hypot(X, Y).ravel()))
    return tiles.Part(P, N, UV, C, I, (S, I))
