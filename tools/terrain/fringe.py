"""The border between two planet types: the ground of one runs out over that of the other as a thin sheet with a torn edge
and loose patches before it. src/fringe.lua lays strips along level borders and small patches along the others."""
import numpy as np
from noise import fbm, noise, smooth
import tiles

CELL, HALF = tiles.CELL, tiles.HALF
STRIPS = 6                                      # how many there are
PATCHES = (3.4, 1.7, .9)                        # metres from the middle of a patch to its edge, by size
VARIANTS = 3                                    # of each size
FAR = 8.0                                       # metres a strip and what lies loose before it reach at most
LIP = .35                                       # of the slope of its edge that the light shows: sheets of one ground lie over each other
OVER = 13.6                                     # metres from its middle to its ends: it runs past the cell, over the next one


def _sheet(seed, x, y, inside, high, low, wide, cut):
    """A drawn part over a grid of places. inside(x, y): metres from the edge, inward. It stands `high` over the ground
    where it is whole and falls to `low` under it over `wide` metres, through the ground at the edge; what lies deeper than
    `cut` is left out."""
    X, Y = np.meshgrid(x, y, indexing="ij")
    t = np.linspace(0, 1, 101)
    at = np.interp(low / (high + low), smooth(0, 1, t), t)

    def f(X, Y):
        d = inside(X, Y)
        z = -low + (high + low) * smooth(0, 1, d / wide + at)
        return z + .035 * fbm(X / 2.6 + seed * 3.1, Y / 2.6, seed + 5, 2) * smooth(0, 1.5, d)
    Z = f(X, Y)
    n, m = len(x) - 1, len(y) - 1
    i, j = [a.ravel() for a in np.meshgrid(np.arange(n), np.arange(m), indexing="ij")]
    a, b, c, q = i * (m + 1) + j, (i + 1) * (m + 1) + j, (i + 1) * (m + 1) + j + 1, i * (m + 1) + j + 1
    odd = ((i + j) % 2 == 1)[:, None]
    I = np.concatenate([np.where(odd, np.stack([a, b, c], 1), np.stack([a, b, q], 1)), np.where(odd, np.stack([a, c, q], 1), np.stack([b, c, q], 1))])
    I = I[(Z.ravel()[I] > -cut).any(1)]
    keep = np.unique(I)
    back = np.zeros(Z.size, int)
    back[keep] = np.arange(len(keep))
    e = .3
    gx, gy = (f(X + e, Y) - f(X - e, Y)) / (2 * e), (f(X, Y + e) - f(X, Y - e)) / (2 * e)
    N = np.stack([-LIP * gx.ravel(), -LIP * gy.ravel(), np.ones(Z.size)], 1)[keep]
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)[keep]
    # The texture is pushed about, or the same stones and streaks would lie in every strip.
    push = [1.6 * noise(X / 9 + seed * 2.3 + k * 7.7, Y / 9 - seed, seed + 31 + k).ravel()[keep] for k in (0, 1)]
    UV = np.stack([(P[:, 0] + push[0] + HALF) / CELL + .37 * seed, 1 - (P[:, 1] + push[1] + HALF) / CELL + .21 * seed], 1)
    layer = (smooth(.12, .45, fbm(X / 5 + 1.7 * seed, Y / 5, seed + 61, 2)) * smooth(.4, 2.0, inside(X, Y))).ravel()[keep]
    C = np.stack([.7 * layer, 0 * layer, 0 * layer, np.ones(len(P))], 1)
    return tiles.Part(P, N, UV, C, back[I], False)


def strip(v):
    """Along x over a whole border of a cell, from its own side (y under 0) out over the other."""
    r = np.random.default_rng(v * 977 + 5)
    s = v * 13 + 1
    loose = [(r.uniform(-OVER + 1.5, OVER - 1.5), r.uniform(3.4, FAR - 2.0), r.uniform(.45, 1.35)) for _ in range(7)]

    def inside(x, y):
        # Every place is pushed about, so that the edge folds back on itself here and there.
        u, w = x + 1.1 * noise(x / 2.7 + s, y / 2.7, s + 1), y + .8 * noise(x / 2.3, y / 2.3 + s, s + 2)
        out = 2.9 + 2.3 * noise(u / 6.3 + s * 1.7, u * 0 + .5, s) + 1.1 * noise(u / 2.4 - s, u * 0 + .5, s + 3) + .45 * noise(u / .95, u * 0 + s, s + 4)
        d = np.minimum(np.clip(out, 1.5, 5.6) - w, w + 1.7 + .8 * noise(u / 2.9 + s, u * 0 + 3.5, s + 5))
        d = np.minimum(d, OVER - np.abs(u))
        for a, b, size in loose:
            d = np.maximum(d, size * (1 + .3 * noise(x / .9 + a, y / .9, s + 6)) - np.hypot((u - a) * .75, w - b))
        return d
    return _sheet(v, np.linspace(-16.5, 16.5, 67), np.linspace(-5, FAR + 1.5, 30), inside, .11, .26, 2.6, .17)


def patch(size, v):
    """A round patch with a torn edge, about its middle, for ground that is not level."""
    s, e = v * 17 + size * 5, PATCHES[size - 1]

    def inside(x, y):
        a = np.arctan2(y, x)
        k = 1 + .20 * np.sin(2 * a + s) + .11 * np.sin(3 * a + s * 1.7) + .05 * np.sin(7 * a - s)
        return e * k - np.hypot(x, y) + .22 * e * noise(x / (.5 * e) + s, y / (.5 * e), s + 1)
    g = np.linspace(-1.75 * e, 1.75 * e, 23 if size == 1 else 15)
    return _sheet(s, g, g, inside, .16, .22, .66 * e, .11)


def catalogue():
    """(name, drawn part) of all there are."""
    return [(f"strip_{v}", strip(v)) for v in range(1, STRIPS + 1)] + [(f"patch{k}_{v}", patch(k, v)) for k in range(1, len(PATCHES) + 1) for v in range(1, VARIANTS + 1)]
