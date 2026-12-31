"""Rolling ground to walk on: dunes, drifts, wooded hills and craters, over a square of 1, 4 or 9 cells, flat at
their outer borders. A square is cut into its cells, each a unit and a level by itself, whose heights
src/land.lua knows like those of a slope."""
import functools
import numpy as np
import formations
from formations import K, Site
from noise import fbm, noise, smooth
import tiles
import volcano

CELL, HALF = tiles.CELL, tiles.HALF
STEP = 1.5                                      # metres between the points of the mesh
COUNT = {1: 2, 2: 3, 3: 2}                      # how many there are of each width, in cells
STEEPEST = 0.70                                 # metres up a metre of way: over it nothing walks

# What stands on them; everything here carries collision but the plants.
ON = {
    "desert": dict(big=[K("a74c146371f1f947", .5, 1.0, 2, .3, .35), K("b3f0df335d616d11", .6, 1.1, 1, .2, .3), K("b117427e50f31a61", .8, 1.5, 1, .1, .35)], count=(1, 3), small=[K("59bd0fae707aeaba", .6, 1.4, 3, .5, .3)], plants=(3, 7)),
    "snow": dict(big=[K("56be379b33bac763", .7, 1.4, 2, .15, .3), K("776305d508f8fe55", .6, 1.0, 2, .15, .3), K("f2a346a175e00ad2", .8, 1.7, 1, .3, .2)], count=(1, 4), small=[K("56be379b33bac763", .3, .5, 2, .3, .3)], plants=(1, 4)),
    "lava": dict(big=[K("205bbdff2240bc89", .5, 1.0, 3, .5, .35), K("a19efaba1d97eba5", 1.2, 2.2, 1, .05, .02), K("a67cb9f1ea449b45", 1.2, 2.6, 1, .15, .15)], count=(2, 5), small=[K("205bbdff2240bc89", .2, .4, 2, .6, .3)], plants=(3, 7)),
    "forest": dict(big=[K("5a6c90844ee1dab1", 1.5, 2.7, 3, .05, .05), K("3645759d5e160046", 1.5, 2.8, 2, .05, .05), K("21eaf693322db7c6", 1.2, 2.2, 1, .05, .02), K("1024828f5809d2f8", .7, 1.3, 1, .5, .35), K("33aece54438932a2", .7, 1.2, 1, .05, .06)], count=(5, 8), small=[K("1024828f5809d2f8", .3, .6, 2, .6, .3)], plants=(6, 11)),
}


def dune(x, y, e, high, seed):
    """A sand dune: a long side the wind climbs, a crest that winds across, a short steep side behind it."""
    u = x / e
    crest = .09 * e + .17 * e * np.sin(u * 2.3 + seed * 1.9) + .06 * e * np.sin(u * 5.1 + seed)
    top = high * np.cos(np.pi / 2 * np.clip(u, -1, 1)) ** 1.2 * (1 + .12 * np.sin(u * 3.7 + seed * 2.7))
    front = np.clip((y + e * .96) / (crest + e * .96), 0, 1)
    up = top * (front ** 1.5 * .55 + smooth(0, 1, front) * .45)
    down = top - (y - crest) * .66
    soft = 1.4                                  # where the slip side runs out onto level ground
    down = np.where(down < soft, soft * .25 * np.clip((down + soft) / soft, 0, 2) ** 2, down)
    return np.where(y < crest, up, np.minimum(top, down))


def hill(x, y, e, high, seed):
    d = np.hypot(x, y) / e
    a = np.arctan2(y, x)
    d = d * (1 + .13 * np.sin(a * 2 + seed) + .08 * np.sin(a * 3 - seed * 1.7)) + .10 * noise(x / 9 + seed * 2.1, y / 9, seed + 3)
    return high * (.5 + .5 * np.cos(np.pi * np.clip(d, 0, 1)))


def crater(x, y, e, high, seed):
    d = np.hypot(x, y) / e
    a = np.arctan2(y, x)
    d = d * (1 + .07 * np.sin(a * 2 + seed) + .05 * np.sin(a * 5 - seed)) + .05 * noise(x / 6, y / 6 + seed, seed + 3)
    rim = volcano.RIM
    outside = np.clip((1 - d) / (1 - rim), 0, 1) ** 1.15
    inside = 1 - .50 * (1 - np.clip(d / rim, 0, 1) ** 2)
    return high * np.where(d > rim, outside, inside)


FORM = {"desert": dune, "snow": hill, "forest": hill, "lava": crater}
HIGH = {"desert": (5.8, 13.5, 21.0), "snow": (4.0, 8.5, 13.0), "forest": (4.0, 8.5, 13.0), "lava": (4.6, 11.5, 18.5)}  # metres, by width


FINE = .75                                      # metres between the points a form is worked out on


@functools.lru_cache(None)
def lava(wide, seed):
    """The molten rock in a crater (volcano.pools)."""
    return volcano.pools(wide, seed, _over(natural("lava", wide, seed), wide)) if wide > 1 else ()


def step(biome, wide):
    """Metres between the points of the mesh: closer where a stream runs down."""
    return FINE if biome == "lava" and wide == 3 else STEP


def _grid(wide):
    e = wide * HALF
    g = np.linspace(-e, e, int(round(2 * e / FINE)) + 1)
    X, Y = np.meshgrid(g, g, indexing="ij")
    return X, Y, np.maximum(e - (np.abs(X) ** 5 + np.abs(Y) ** 5) ** .2, 0)     # and how far in: a square with round corners


def _rest(X, Y, z):
    """The highest ground under z that is nowhere steeper than STEEPEST: what is slides down until it rests, as sand does."""
    x, y, h = X.ravel(), Y.ravel(), z.ravel()
    out = np.empty_like(h)
    for k in range(0, len(h), 500):
        d = np.hypot(x[k:k + 500, None] - x, y[k:k + 500, None] - y)
        out[k:k + 500] = (h + STEEPEST * d).min(1)
    return out.reshape(z.shape)


@functools.lru_cache(None)
def natural(biome, wide, seed):
    """The heights of a whole swell every FINE metres, from its form, before they are smoothed."""
    X, Y, rim = _grid(wide)
    high = HIGH[biome][wide - 1] * (.88 + .12 * ((seed * 7) % 5) / 4)
    z = np.maximum(FORM[biome](X, Y, wide * HALF * .985, high, seed + len(biome) * 7) + .22 * wide * fbm(X / (4.0 + 3 * wide) + seed * 3.3, Y / (4.0 + 3 * wide), seed + 11 + len(biome), 2), 0)
    return _rest(X, Y, np.minimum(z, .05 * rim ** 2))       # level where it meets the ground round it


@functools.lru_cache(None)
def field(biome, wide, seed, shores=True):
    """The heights of a whole swell every FINE metres. shores: with the low steep shores of a stream of lava."""
    z, (X, Y, rim) = natural(biome, wide, seed), _grid(wide)
    of = lava(wide, seed) if biome == "lava" else ()
    if of:
        z = _rest(X, Y, volcano.carve(of, X, Y, z))
        if shores:                              # they slid too
            z = volcano.carve(of, X, Y, z)
    for _ in range(1 if of else 2):
        q = np.pad(z, 1, mode="edge")
        z = np.where(rim < .1, 0, (4 * z + q[2:, 1:-1] + q[:-2, 1:-1] + q[1:-1, 2:] + q[1:-1, :-2]) / 8)
    return z


def _over(z, wide):
    """height(x, y) over a grid of heights."""
    e, n = wide * HALF, z.shape[0] - 1

    def at(x, y):
        u, v = [np.clip((np.asarray(a, float) + e) / FINE, 0, n - 1e-6) for a in (x, y)]
        i, j = u.astype(int), v.astype(int)
        u, v = u - i, v - j
        return (z[i, j] * (1 - v) + z[i, j + 1] * v) * (1 - u) + (z[i + 1, j] * (1 - v) + z[i + 1, j + 1] * v) * u
    return at


def surface(biome, wide, seed):
    """height(x, y) about the middle of the whole swell, in metres."""
    return _over(field(biome, wide, seed), wide)


STRETCH = .45                                   # of the ground's texture on a swell, at most


def _push(wide, seed, x, y):
    e, size = wide * HALF, {1: 11.0, 2: 23.0, 3: 31.0}[wide]
    inside = smooth(0, .45 * e, np.minimum(e - np.abs(x), e - np.abs(y)))
    return [inside * noise(x / size + seed * 3.7 + k * 9.1, y / size - seed * 1.9, seed + 71 + k) for k in (0, 1)]


@functools.lru_cache(None)
def _reach(wide, seed):
    """How many metres _push may stand for."""
    g = np.linspace(-wide * HALF, wide * HALF, 32 * wide + 1)
    X, Y = np.meshgrid(g, g, indexing="ij")
    return STRETCH / max(np.abs(np.diff(d, axis=k) / (g[1] - g[0])).max() for d in _push(wide, seed, X, Y) for k in (0, 1))


def drift(wide, seed, x, y):
    """How far the ground's texture is pushed aside at a place of a swell, in metres (x, y): it repeats every cell, and
    nothing on a swell may be seen to. Nothing at the outer borders, where the game's ground goes on."""
    return [_reach(wide, seed) * d for d in _push(wide, seed, x, y)]


def place(wide, number):
    """The column and the row of a cell of a square, and its middle from the middle of the square."""
    i, j = number % wide, number // wide
    return i, j, (i - (wide - 1) / 2) * CELL, (j - (wide - 1) / 2) * CELL


def cell(biome, wide, seed, number):
    """One cell of a swell: its part (tiles.Part), and its heights on the grid of src/landdata.lua."""
    f = surface(biome, wide, seed)
    _, _, ox, oy = place(wide, number)
    n = int(round(CELL / step(biome, wide)))
    g = np.linspace(-HALF, HALF, n + 1)
    X, Y = np.meshgrid(g, g, indexing="ij")
    Z = f(X + ox, Y + oy)
    d = FINE
    gx, gy = (f(X + ox + d, Y + oy) - f(X + ox - d, Y + oy)) / (2 * d), (f(X + ox, Y + oy + d) - f(X + ox, Y + oy - d)) / (2 * d)
    e = wide * HALF
    edge = (np.abs(X + ox) > e - .01) | (np.abs(Y + oy) > e - .01)
    Z, gx, gy = np.where(edge, 0, Z), np.where(edge, 0, gx), np.where(edge, 0, gy)
    N = np.stack([-gx.ravel(), -gy.ravel(), np.ones(X.size)], 1)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    i, j = [a.ravel() for a in np.meshgrid(np.arange(n), np.arange(n), indexing="ij")]
    a, b, c, q = i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1
    # Each square is cut along the diagonal that bends least: a crest stays a line.
    z = Z.ravel()
    one = (np.abs(z[a] - z[c]) <= np.abs(z[b] - z[q]))[:, None]
    I = np.concatenate([np.where(one, np.stack([a, b, c], 1), np.stack([a, b, q], 1)), np.where(one, np.stack([a, c, q], 1), np.stack([b, c, q], 1))])
    # The other layers of the ground: in patches, and where it is steep.
    x, y = X + ox, Y + oy
    rim = smooth(0, 4, np.minimum(e - np.abs(x), e - np.abs(y)))
    steep = smooth(.40, .66, np.hypot(gx, gy))
    soft = smooth(.10, .40, fbm(x / 7.5 + 1.7 * seed, y / 7.5 + .6 * seed, seed + 61, 2))
    grit = np.clip(fbm(x / 3.2 + seed, y / 3.2, seed + 9, 3) * 1.7 + .45, 0, 1)
    red = soft * rim * (.35 if biome == "desert" else .9)
    green = np.maximum(steep * grit * {"desert": .15, "snow": .55, "forest": .8, "lava": .9}[biome], .7 * soft * smooth(.6, 1, grit)) * rim
    if biome == "lava" and lava(wide, seed):    # burnt ground along it
        green = np.maximum(green, smooth(4.5, 1.0, volcano.reach(lava(wide, seed), x, y)[0] + 2.0 * grit) * rim)
    C = np.stack([red.ravel(), green.ravel(), 0 * red.ravel(), np.ones(X.size)], 1)
    dx, dy = [d.ravel() for d in drift(wide, seed, x, y)]
    UV = np.stack([(P[:, 0] + dx + HALF) / CELL, 1 - (P[:, 1] + dy + HALF) / CELL], 1)
    part = tiles.Part(P, N, UV, C, I, (P, I))
    if step(biome, wide) == STEP:
        return part, tiles.heights([part])
    g = np.linspace(-HALF, HALF, 13)            # what walks there takes no notice of the shores
    X, Y = np.meshgrid(g, g, indexing="ij")
    return part, _over(field(biome, wide, seed, False), wide)(X + ox, Y + oy)


def dress(biome, wide, seed):
    """What stands on a swell: { number of the cell: [placed units about its middle] }."""
    f, e = surface(biome, wide, seed), wide * HALF
    r = np.random.default_rng(seed * 401 + wide * 7 + sum(map(ord, biome)))
    site, on = Site(r, lambda x, y: float(f(x, y))), ON[biome]
    kit = formations.KIT[biome]

    of = lava(wide, seed) if biome == "lava" else ()

    def spots(room):
        for _ in range(60):
            x, y = r.uniform(-e + 2.5, e - 2.5, 2)
            if (not of or np.hypot(x, y) > .42 * e and volcano.reach(of, x, y)[0] > room + 1.5) and all((x - a) ** 2 + (y - b) ** 2 > (room + c) ** 2 for a, b, c in site.taken):
                return x, y
        return None
    share = {1: .4, 2: 1.0, 3: 2.0}[wide]
    for kinds, count, room in ((on["big"], r.integers(on["count"][0], on["count"][1] + 1), 2.6), (on["small"], r.integers(2, 6), .8), (kit["plants"], r.integers(on["plants"][0], on["plants"][1] + 1), .4)):
        for _ in range(int(round(count * share))):
            at = spots(room)
            if at:
                site.put(site.pick(kinds), *at)
    if of:
        volcano.dress(site, of, e, seed)
    out = {}
    for u in site.units:
        x, y, z = u["pos"]
        i, j = [min(max(int((v + e) / CELL), 0), wide - 1) for v in (x, y)]
        _, _, ox, oy = place(wide, j * wide + i)
        out.setdefault(j * wide + i, []).append(dict(u, pos=(x - ox, y - oy, z)))
    return out


def catalogue(biome):
    """(name, width, seed, number of the cell) of every cell to build."""
    if biome not in FORM:
        return []
    return [(f"swell{w}_{v}_{q + 1}", w, v, q) for w, n in COUNT.items() for v in range(1, n + 1) for q in range(w * w)]
