"""The slope pieces of src/land.lua: one cell between a low level and a high one.

A piece is drawn before it is turned: `side` rises from its lower border to its upper one, `hill` has its
lower left corner high, `dip` has it low (`saddle` is two dips back to back, for the walls round the map).
Its two crossed borders, a and b, are each a ramp or a cliff, and look the same on every piece that has the
same kind there, so neighbours meet without a gap. Heights in metres over the low level."""
import numpy as np
from noise import fbm, noise, smooth

CELL, HALF, STEP = 24.0, 12.0, 10.0


def ramp(w, high, ease=0.22):
    """The height of a ramp `w` metres from its low border: straight, eased at both ends (28 degrees)."""
    t = np.clip(np.asarray(w, float) / CELL, 0, 1)
    k = 1 / (1 - ease)
    return high * np.where(t < ease, t * t * k / (2 * ease), np.where(t < 1 - ease, (t - ease / 2) * k, 1 - (1 - t) ** 2 * k / (2 * ease)))


def steps(seed, length, low, high):
    """A function along a line that jumps between values from -1 to 1 every `low` to `high` metres."""
    r = np.random.default_rng(seed)
    at, v = [0.0], []
    while at[-1] < length:
        at.append(at[-1] + r.uniform(low, high))
        v.append(r.uniform(-1, 1))
    v.append(r.uniform(-1, 1))
    at, v = np.array(at), np.array(v)

    def f(x):
        x = np.asarray(x, float)
        k = np.clip(np.searchsorted(at, x, side="right") - 1, 0, len(v) - 2)
        return v[k] + (v[k + 1] - v[k]) * smooth(at[k + 1] - 0.9, at[k + 1], x)
    return f


class Profile:
    """The rows of points from the low border to the high one: for each its place and height on a ramp and on
    a cliff, and the kind of the strip that starts there (0 ground, 1 rock face, 2 ground on top)."""

    def __init__(self, high):
        # A steep slope, eased at its foot and at its top; the game's rocks stand on it (formations.face).
        run = 4.6 + .16 * high
        foot, top = 13.6 - run, 13.6
        t = np.array([0, .10, .22, .36, .5, .64, .78, .9, 1.0])
        z = high * np.where(t < .22, 1.35 * t ** 1.4, np.where(t > .86, 1 - (1 - t) * .85, .162 + (t - .22) * 1.122))
        z[0], z[-1] = 0, high
        rows = [(w, 0.0, 0) for w in np.linspace(0, foot, 5)[:-1]]
        rows += [(foot + run * u, h, 1 if .1 < u < .9 else 0 if u < .5 else 2) for u, h in zip(t, z)]
        rows += [(w, high, 2) for w in (15.2, 17.5, 20.5, CELL)]
        self.high = high
        self.w, self.z, self.kind = (np.array(c, float) for c in zip(*rows))
        self.kind = self.kind.astype(int)[:-1]
        f = np.flatnonzero(self.kind == 1)
        self.first, self.last = int(f[0]), int(f[-1]) + 1  # the rows where the rock face begins and ends
        # On a ramp the same rows lie evenly.
        self.rw = self.w.copy()
        self.rw[self.first:self.last + 1] = np.linspace(self.w[self.first], self.w[self.last], self.last - self.first + 1)
        self.rz = ramp(self.rw, high)


STYLE = {  # the slopes of a city are in city.py
    "desert": dict(blocks=1.5, flute=.35, top=.35),
    "snow": dict(blocks=1.5, flute=.45, top=.45),
    "lava": dict(blocks=1.6, flute=.45, top=.35),
    "forest": dict(blocks=1.4, flute=.40, top=.45),
}


def split(P, I, group, crease):
    """Points split where faces of different groups meet, and in a group where they meet at more than `crease`
    degrees. Answers the point each new one comes from, its group, its normal, and the triangles."""
    a, b, c = P[I[:, 0]], P[I[:, 1]], P[I[:, 2]]
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1)
    n = n / np.maximum(area[:, None], 1e-12)
    limit = np.cos(np.radians(crease))
    faces = [[] for _ in range(len(P))]
    for t, tri in enumerate(I):
        for k in range(3):
            faces[tri[k]].append((t, k))
    src, grp, nor, out = [], [], [], np.zeros_like(I)
    for v, corners in enumerate(faces):
        fans = []
        for t, k in sorted(corners, key=lambda q: -area[q[0]]):
            for f in fans:
                if f[1] == group[t] and float(f[0] @ n[t]) > limit * np.linalg.norm(f[0]):
                    f[0] = f[0] + n[t] * area[t]
                    f[2].append((t, k))
                    break
            else:
                fans.append([n[t] * max(area[t], 1e-9), group[t], [(t, k)]])
        for f in fans:
            for t, k in f[2]:
                out[t, k] = len(src)
            src.append(v)
            grp.append(f[1])
            nor.append(f[0] / np.linalg.norm(f[0]))
    return np.array(src), np.array(grp), np.array(nor), out


def _strips(rows, cols, picked, flip):
    """The triangles between the rows r and next[r] for the picked strips: [(r, r2, group)]."""
    I, G = [], []
    for r, r2, g in picked:
        for s in range(cols - 1):
            a, b, c, d = r * cols + s, r * cols + s + 1, r2 * cols + s + 1, r2 * cols + s
            q = [(a, b, c), (a, c, d)] if (r + s) % 2 else [(a, b, d), (b, c, d)]
            for t in q:
                I.append(t[::-1] if flip else t)
                G.append(g)
    return np.array(I).reshape(-1, 3), np.array(G, int)


def _steepest(X, Y, Z):
    """The steepest triangle of a grid of points, in metres up a metre of way."""
    def slope(a, b, c):
        ux, uy, uz, vx, vy, vz = X[b] - X[a], Y[b] - Y[a], Z[b] - Z[a], X[c] - X[a], Y[c] - Y[a], Z[c] - Z[a]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ok = np.abs(nz) > 1e-3
        return (np.hypot(nx, ny)[ok] / np.abs(nz)[ok]).max(initial=0)
    lo, hi = slice(None, -1), slice(1, None)
    return max(slope((lo, lo), (lo, hi), (hi, lo)), slope((hi, hi), (lo, hi), (hi, lo)))


class Part:
    """A drawn mesh with its collision."""

    def __init__(self, P, N, UV, C, I, solid):
        self.P, self.N, self.UV, self.C, self.I, self.solid = P, N, UV, C, I, solid


def tile(shape, a, b, rise, biome, seed=0):
    """The parts of a slope piece: [ground, upper]. A piece without a cliff is one part; with one, the rock
    face and the ground on top are a part of their own, which can be hidden when it stands between a camera
    from above and the player: a floor of rock shows under it."""
    if shape == "saddle":
        one, two = tile("dip", a, b, rise, biome, seed), tile("dip", a, b, rise, biome, seed + 1)
        return [_join(_clip(p), _half_turn(_clip(q))) for p, q in zip(one, two)]
    style, high = STYLE[biome], rise * STEP
    pro = Profile(high)
    polar = shape != "side"
    cols = 21 if not polar else 19
    s = np.linspace(0, 1, cols)
    span = CELL if not polar else 18.85
    # How much of a cliff each column is.
    ends = (float(a == "cliff"), float(b == "cliff"))
    # Between a ramp and a cliff the flank wanders; it never reaches the borders.
    flank = .13 * noise(pro.w / 6.0 + seed * 1.3, np.full(len(pro.w), seed * 2.9 + rise), seed + 15)[:, None]
    q = ends[0] + (ends[1] - ends[0]) * smooth(.30, .70, s[None, :] + flank) * np.ones((len(pro.w), 1))
    win = smooth(0, .17, s) * smooth(0, .17, 1 - s)
    rows = len(pro.w)
    W = pro.rw[:, None] + (pro.w - pro.rw)[:, None] * q
    Z = pro.rz[:, None] + (pro.z - pro.rz)[:, None] * q
    # The line of the cliff wanders and stands in blocks, more so the higher it is.
    at = s * span
    wide = steps(seed * 31 + 5, span, 3.0, 7.0)(at) * style["blocks"] * (1 + .25 * (rise - 1))
    lean = 1.3 * noise(at / 9.0, np.full(cols, seed * 3.7 + .5), seed + 3)
    reach = smooth(0, 9.5, pro.w) * smooth(CELL, 15.5, pro.w)
    W = W + win * q * (wide + lean) * reach[:, None]
    for r in range(pro.first, pro.last + 1):
        up = pro.z[r] / high
        f = 1.5 * noise(at / 3.4, np.full(cols, up * 2.2 * rise + .5), seed + 7) + style["flute"] * noise(at / 1.5, np.full(cols, up * 4.0 * rise + .5), seed + 9)
        W[r] += win * q[r] * f * min(1, 4 * up * (1 - up) + .15)
    # Places on the cell.
    if not polar:
        X, Y = CELL * s[None, :].repeat(rows, 0) - HALF, W - HALF
    else:
        th = s * np.pi / 2
        far = CELL / np.maximum(np.cos(th), np.sin(th))
        R = W if shape == "dip" else CELL - W
        extra = np.array([[.5], [1.0]]) * (far - CELL) + CELL  # out to the square's far borders
        if shape == "dip":
            R, Z, q = np.vstack([R, extra]), np.vstack([Z, np.full((2, cols), high)]), np.vstack([q, q[-1:], q[-1:]])
            kind = np.concatenate([pro.kind, [2, 2]])
            shift = 0
        else:
            R, Z, q = np.vstack([extra[::-1], R]), np.vstack([np.zeros((2, cols)), Z]), np.vstack([q[:1], q[:1], q])
            kind = np.concatenate([[0, 0], pro.kind])
            shift = 2
        X, Y = R * np.cos(th) - HALF, R * np.sin(th) - HALF
        rows += 2
    if not polar:
        kind, shift = pro.kind, 0
    first, last = pro.first + shift, pro.last + shift
    # Small swells, none at the borders of the cell.
    inside = smooth(0, 5, np.minimum(np.minimum(X + HALF, HALF - X), np.minimum(Y + HALF, HALF - Y)))
    bumps = fbm(X / 7.0 + seed * 5.3, Y / 7.0 - seed * 2.1, seed + 23, 3)
    amount = np.where((np.arange(rows)[:, None] >= first) & (np.arange(rows)[:, None] <= last), 1 - q, 1.0)
    Z = Z + inside * bumps * amount * np.where(np.arange(rows)[:, None] > last, style["top"], .55)
    # Ramps roll from side to side, as far as they can still be walked: ribs and gullies that run down them.
    way = (Y + HALF) if not polar else np.hypot(X + HALF, Y + HALF)
    across = np.ones((rows, 1)) * at
    roll = inside * (1 - q) * fbm(across / 9.0 + seed * 3.7, way / 26.0 - seed * 1.9, seed + 33, 2)
    roll = roll / max(np.abs(roll).max(), .25)
    for most in np.arange(2.4, 0, -.2):
        if a != "ramp" or b != "ramp" or _steepest(X, Y, Z + most * roll) < .92:
            break
    Z = Z + most * roll
    P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    cliff = max(ends) > 0
    strips = [(r, r + 1, int(kind[r])) for r in range(rows - 1)]
    flip = shape == "dip"

    share = np.clip(q, 0, 1)
    r = np.arange(rows)[:, None]
    grit = np.clip(fbm(X / 4.0 + 3.1 * seed, Y / 4.0, seed + 41, 3) * 1.8 + .35, 0, 1)
    face = (r >= first) & (r <= last)
    foot = (r < first) & (r >= first - 4)
    near = (r > last) & (r <= last + 1)
    slope = smooth(.16, .50, share)
    # Away from the rock the ground has patches of its other layers, as large and as strong as on the game's tiles.
    soft = smooth(.10, .40, fbm(X / 7.5 + 1.7 * seed, Y / 7.5 + .6 * seed, seed + 61, 2))
    bare = smooth(.18, .45, fbm(X / 4.5 - 2.3 * seed, Y / 4.5 + 1.1 * seed, seed + 71, 2)) * smooth(.2, .8, soft) * .85
    rock = np.where(face, np.maximum(slope, bare * (1 - slope) * inside), np.where(near, .45 * slope * grit, np.where(r == first - 1, .5 * slope, bare * (1 - slope) * inside)))
    red = np.where(foot, slope * grit * (r - first + 5) / 4, np.where(near, .5 * slope * (1 - grit), np.maximum(.55 * np.clip(grit * 1.5 - .75, 0, 1), soft) * (1 - slope) * inside))
    flatuv = np.stack([(X.ravel() + HALF) / CELL, 1 - (Y.ravel() + HALF) / CELL], 1)
    # On a cliff the texture runs on with the length of the slope: no stretching and no seam at the foot.
    # The ground on top starts anew, but for a ramp, which hardly differs.
    dw, dz = np.diff(W, axis=0, prepend=W[:1]) if not polar else np.diff(np.hypot(X + HALF, Y + HALF), axis=0, prepend=np.hypot(X[:1] + HALF, Y[:1] + HALF)), np.diff(Z, axis=0, prepend=Z[:1])
    longer = np.cumsum(np.hypot(dw, dz) - np.abs(dw), axis=0) * np.clip(q, 0, 1)
    if shape == "side":
        dx, dy = 0 * X, 1 + 0 * Y
    else:
        dx, dy = (np.cos(th) + 0 * X, np.sin(th) + 0 * Y) if shape == "dip" else (-np.cos(th) * .7 + 0 * X, -np.sin(th) * .7 + 0 * Y)
    wall = np.stack([((X + dx * longer + HALF) / CELL).ravel(), (1 - (Y + dy * longer + HALF) / CELL).ravel()], 1)

    def build(picked, solid, floor=False):
        I, G = _strips(rows, cols, picked, flip)
        Q = P
        e = np.linalg.norm(np.cross(Q[I[:, 1]] - Q[I[:, 0]], Q[I[:, 2]] - Q[I[:, 0]]), axis=1)
        I, G = I[e > 1e-6], G[e > 1e-6]
        src, grp, N, J = split(Q, I, np.where(G == 1, 1, 0) if cliff else 0 * G, 42 if cliff else 80)
        # On a crossed border the normal lies in the border's own plane, as the neighbour's does.
        col = src % cols
        out = np.where(col == 0, 0, np.where(col == cols - 1, 1, -1))
        for k in (0, 1):
            t = np.array([1.0, 0, 0]) if not polar else (np.array([0, 1.0, 0]) if k == 0 else np.array([1.0, 0, 0]))
            m = out == k
            N[m] -= (N[m] @ t)[:, None] * t
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        UV = np.where((grp == 1)[:, None], wall[src], flatuv[src])
        g, d = rock.ravel()[src], red.ravel()[src]
        g = np.where((grp == 1), g, np.minimum(g, .5) if cliff else g)
        C = np.stack([d, g, 0 * g, np.ones_like(g)], 1)
        Pp = Q[src]
        if floor:
            Pp, N, UV, C, J = _floor(Pp, N, UV, C, J, shape, W[pro.first], Z[first].min() - .25, th if polar else s)
        S, _ = _strips(rows, cols, solid, flip)
        e = np.linalg.norm(np.cross(Q[S[:, 1]] - Q[S[:, 0]], Q[S[:, 2]] - Q[S[:, 0]]), axis=1)
        S = S[e > 1e-6]
        ids, back = np.unique(S, return_inverse=True)
        return Part(Pp, N, UV, C, J, (Q[ids], back.reshape(-1, 3)))
    if not cliff:
        return [build(strips, strips)]
    low, up = [t for t in strips if t[0] < first], [t for t in strips if t[0] >= first]
    return [build(low, low, floor=True), build(up, [(first, last, 1)] + [t for t in up if t[0] >= last])]


def _floor(P, N, UV, C, I, shape, front, z, s):
    """A flat floor of rock inside the cliff, under the ground on top."""
    n = len(s)
    k = np.linspace(0, 1, 3)[:, None]
    if shape == "side":
        w = front[None, :] * (1 - k) + CELL * k
        x, y = CELL * s[None, :].repeat(3, 0) - HALF, w - HALF
    else:
        far = CELL / np.maximum(np.cos(s), np.sin(s))
        r = front * (1 - k) + far * k if shape == "dip" else (CELL - front) * (1 - k) + 0 * k
        x, y = r * np.cos(s) - HALF, r * np.sin(s) - HALF
    Q = np.stack([x.ravel(), y.ravel(), np.full(3 * n, z)], 1)
    J, _ = _strips(3, n, [(0, 1, 0), (1, 2, 0)], shape == "dip")
    e = np.linalg.norm(np.cross(Q[J[:, 1]] - Q[J[:, 0]], Q[J[:, 2]] - Q[J[:, 0]]), axis=1)
    J = J[e > 1e-6]
    uv = np.stack([(Q[:, 0] + HALF) / CELL, 1 - (Q[:, 1] + HALF) / CELL], 1)
    c = np.tile([0, 1.0, 0, 1.0], (len(Q), 1))
    return (np.vstack([P, Q]), np.vstack([N, np.tile([0, 0, 1.0], (len(Q), 1))]), np.vstack([UV, uv]), np.vstack([C, c]), np.vstack([I, J + len(P)]))


def _clip(p):
    """Half a dip, up to the diagonal: points past it are pulled back onto it."""
    def pull(P):
        P = P.copy()
        u, v = P[:, 0] + HALF, P[:, 1] + HALF
        k = np.where(u + v > CELL, CELL / np.maximum(u + v, 1e-9), 1.0)
        P[:, 0], P[:, 1] = u * k - HALF, v * k - HALF
        return P

    def clean(P, I):
        e = np.linalg.norm(np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]]), axis=1)
        return I[e > 1e-6]
    P, S = pull(p.P), pull(p.solid[0])
    return Part(P, p.N, p.UV, p.C, clean(P, p.I), (S, clean(S, p.solid[1])))


def _half_turn(p):
    f = np.array([-1.0, -1.0, 1.0])
    return Part(p.P * f, p.N * f, p.UV, p.C, p.I, (p.solid[0] * f, p.solid[1]))


def quarter(p, turn):
    """A part turned by quarters of a turn."""
    c, k = [(1, 0), (0, 1), (-1, 0), (0, -1)][turn % 4]
    R = np.array([[c, -k, 0], [k, c, 0], [0, 0, 1.0]])
    return Part(p.P @ R.T, p.N @ R.T, p.UV, p.C, p.I, (p.solid[0] @ R.T, p.solid[1]))


def _join(p, q):
    n, m = len(p.P), len(p.solid[0])
    return Part(np.vstack([p.P, q.P]), np.vstack([p.N, q.N]), np.vstack([p.UV, q.UV]), np.vstack([p.C, q.C]), np.vstack([p.I, q.I + n]),
                (np.vstack([p.solid[0], q.solid[0]]), np.vstack([p.solid[1], q.solid[1] + m])))


def heights(parts, step=2.0):
    """The ground's height on a grid over the cell (the first axis along x), read down onto the collision."""
    n = int(round(CELL / step)) + 1
    g = np.linspace(-HALF, HALF, n)
    X, Y = np.meshgrid(np.clip(g, -HALF + 1e-3, HALF - 1e-3), np.clip(g, -HALF + 1e-3, HALF - 1e-3), indexing="ij")
    out = np.full(X.shape, -1e9)
    for p in parts:
        V, I = p.solid
        for t in V[I]:
            d = (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[2, 0] - t[0, 0]) * (t[1, 1] - t[0, 1])
            if abs(d) < 1e-9:
                continue
            u = ((X - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[2, 0] - t[0, 0]) * (Y - t[0, 1])) / d
            v = ((t[1, 0] - t[0, 0]) * (Y - t[0, 1]) - (X - t[0, 0]) * (t[1, 1] - t[0, 1])) / d
            hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
            out = np.where(hit, np.maximum(out, t[0, 2] + u * (t[1, 2] - t[0, 2]) + v * (t[2, 2] - t[0, 2])), out)
    assert out.min() > -1e8, "a hole in the ground"
    return out


def catalogue():
    """Every piece the planner can ask for: (shape, a, b, rise, variants)."""
    out = []
    for shape in ("side", "hill", "dip"):
        out.append((shape, "ramp", "ramp", 1, 2))
        out += [(shape, "ramp", "cliff", 1, 1), (shape, "cliff", "ramp", 1, 1)]
        out += [(shape, "cliff", "cliff", k, 2) for k in (1, 2, 3)]
    return out


WALLS = (("side", 5), ("hill", 3), ("dip", 3), ("saddle", 2), ("plug", 2), ("halfa", 2), ("halfb", 2), ("notch", 2))
FRONTS = 2  # of each wall beside ground that rises or falls
PILLARS = ((6.5, 18.0), (8.0, 26.0), (9.0, 34.0), (10.5, 44.0), (10.5, 58.0), (22.0, 50.0), (23.0, 66.0), (23.5, 90.0))  # radius at the foot, height


if __name__ == "__main__":
    n = 0
    for biome in STYLE:
        for shape, a, b, rise, variants in catalogue():
            for v in range(variants):
                parts = tile(shape, a, b, rise, biome, v + 1)
                h = heights(parts)
                n += sum(len(p.P) for p in parts)
                if biome == "desert":
                    print(shape, a, b, rise, v, [(len(p.P), len(p.I), len(p.solid[1])) for p in parts], "heights %.1f to %.1f" % (h.min(), h.max()))
    print(n, "points,", n * 72 // 1024, "KB")
