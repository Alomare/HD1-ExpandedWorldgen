"""The molten rock of a crater (swells.py): a lake inside its rim, and on the widest a stream that breaks through the rim
and runs down the side into a pool. It is a chain of round pools, each with its middle, its width and the height of
its surface: the ground is cut to it, a sheet of the game's own lava lies in it, and the game script burns who stands in one."""
import numpy as np
from formations import COLUMNS, K
from noise import noise
import tiles

CELL, HALF = tiles.CELL, tiles.HALF
LIBRARY, SLOT = 0xf7f2c3466fa2fe87, "m_lava"     # the material library of the lava lakes and rivers of the game
REPEAT = 8.0                                    # metres a repeat of its texture
RIM = .30                                       # of the radius of a crater: where its rim is
GROOVE, LAST = 1.7, .7                          # metres the bed of the stream lies in the slope, and its surface at the foot over the plain
DEEP, BANK, SHORE = .4, .45, 1.5                # metres the ground lies under the surface, stands over it at the shore, and how wide the shore is


def pools(wide, seed, cone):
    """[(x, y, radius, height of the surface)] from the lake down, about the middle of the whole crater. cone(x, y): the
    height of the mountain before there is lava in it."""
    if wide < 2:
        return ()
    e = wide * HALF * .985
    rim, lake = RIM * e, .52 * RIM * e
    turn = np.arange(48) * np.pi / 24
    top = float(np.min([cone(r * np.cos(turn), r * np.sin(turn)) for r in (rim, .93 * rim, 1.07 * rim)])) - 1.0 - .5 * (wide - 1)
    out = [(0.0, 0.0, lake, top)]
    if wide < 3:
        return tuple(out)
    way = np.pi / 4 + np.pi / 2 * seed           # toward a corner, where the foot has the most room
    end = 1.0 * e
    R = np.arange(lake, end + .01, .4)
    s = (R - lake) / (end - lake)
    A = way + .13 * np.sin(s * 8 + seed) * np.sin(np.pi * s) ** .5     # nearly straight down, or it would run over its lower bank
    X, Y = R * np.cos(A), R * np.sin(A)
    W = 1.35 + .35 * np.sin(R / 2.9 + seed * 2.0) + 1.6 * np.clip((R - end + 3) / 3, 0, 1)
    Z = np.minimum.accumulate(np.where(R < 1.05 * rim, top, np.clip(cone(X, Y) - GROOVE + DEEP, LAST, top)))
    out += [tuple(map(float, q)) for q in zip(X, Y, W, Z)]
    return tuple(out)


def reach(of, x, y):
    """How far a place is outside the nearest pool (less than 0: inside), and the height of the surface there."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    best, level = np.full(x.shape, np.inf), np.zeros(x.shape)
    for px, py, r, z in of:
        d = np.hypot(x - px, y - py) - r
        near = d < best
        best, level = np.where(near, d, best), np.where(near, z, level)
    return best, level


def carve(of, x, y, z):
    """The ground z with the pools cut into it: under their surface inside, over it all round."""
    d, level = reach(of, x, y)
    cut = level - DEEP + (DEEP + BANK) * np.clip(d / SHORE, 0, 1)
    down = level + BANK + .66 * np.maximum(d - SHORE, 0)        # what may stand over it, further out
    bank = level + BANK - .60 * np.maximum(d - SHORE - .5, 0)   # what has to
    return np.where(d < SHORE, cut, np.clip(z, bank, np.maximum(down, bank)))


def skin(of, x, y):
    """The height of the surface: thick, so that it bends down where it ends."""
    d, z = reach(of, x, y)
    return z + .06 * noise(x / 1.7, y / 1.7, 5) * np.clip(-d / .5, 0, 1) - .95 * np.maximum(d, 0)


def sheet(of, ox, oy, step=.75):
    """The surface over the cell whose middle is at ox, oy, as a drawn part, or None. Its edge lies in the shore."""
    n = int(round(CELL / step))
    g = np.linspace(-HALF, HALF, n + 1)
    X, Y = np.meshgrid(g, g, indexing="ij")
    d, z = reach(of, X + ox, Y + oy)[0], skin(of, X + ox, Y + oy)
    ok = d < .75
    i, j = [a.ravel() for a in np.meshgrid(np.arange(n), np.arange(n), indexing="ij")]
    a, b, c, q = i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1
    I = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, q], 1)])
    I = I[ok.ravel()[I].any(1)]                 # all its outer points lie under the bank
    if not len(I):
        return None
    keep = np.unique(I)
    back = np.zeros(X.size, int)
    back[keep] = np.arange(len(keep))
    h = .4
    f = lambda x, y: skin(of, x, y)
    gx, gy = (f(X + ox + h, Y + oy) - f(X + ox - h, Y + oy)) / (2 * h), (f(X + ox, Y + oy + h) - f(X + ox, Y + oy - h)) / (2 * h)
    N = np.stack([-gx.ravel(), -gy.ravel(), np.ones(X.size)], 1)[keep]
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    P = np.stack([X.ravel(), Y.ravel(), z.ravel()], 1)[keep]
    UV = np.stack([(P[:, 0] + ox) / REPEAT, -(P[:, 1] + oy) / REPEAT], 1)
    return tiles.Part(P, N, UV, np.ones((len(P), 4)), back[I], False)


CRUST = K("205bbdff2240bc89", .22, .55, 1, .6, .40)


def dress(site, of, e, seed):
    """Stones in the lake and along the shores, and columns of rock on the rim, away from the stream."""
    r, lake = site.r, of[0][2]
    a = r.uniform(0, 2 * np.pi)
    for d, turn in ((.46, 0), (.60, .5), (.34, 2.7)):
        site.put(CRUST, d * lake * np.cos(a + turn), d * lake * np.sin(a + turn))
    open_side = np.arctan2(of[-1][1], of[-1][0]) if len(of) > 1 else None
    rim = RIM * e * .985
    for b in np.arange(0, 2 * np.pi, 4.6 / rim) + r.uniform(0, 1):
        away = np.pi if open_side is None else abs((b - open_side + np.pi) % (2 * np.pi) - np.pi)
        if away * rim > 6.5 and noise(np.array(b * 1.3), np.array(seed * 5.7), 3) > -.12:
            d = rim * r.uniform(1.02, 1.16)
            site.column(COLUMNS["lava"], d * np.cos(b), d * np.sin(b), r.uniform(3.6, 6.4), r.uniform(1.6, 5.2) * (1 if len(of) > 1 else .6))
    along = 0.0
    for (x0, y0, r0, _), (x1, y1, r1, _) in zip(of[1:], of[2:]):
        along += np.hypot(x1 - x0, y1 - y0)
        if along > r.uniform(1.2, 3.4):
            along = 0.0
            side = r.choice((-1, 1)) * (r1 + r.uniform(.5, 1.3))
            n = np.array([y0 - y1, x1 - x0]) / max(np.hypot(x1 - x0, y1 - y0), 1e-9)
            site.put(CRUST, x1 + side * n[0], y1 + side * n[1])
    for b in np.arange(0, 2 * np.pi, 2.4 / lake) + r.uniform(0, 1):
        if open_side is None or abs((b - open_side + np.pi) % (2 * np.pi) - np.pi) * lake > 3:
            site.put(CRUST, (lake + r.uniform(.3, 1.1)) * np.cos(b), (lake + r.uniform(.3, 1.1)) * np.sin(b))
