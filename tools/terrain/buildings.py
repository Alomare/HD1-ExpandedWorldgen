"""The buildings of a city, in the shapes of the game's own: plans with their corners cut off, light bands of metal over
strips of glass, dark ledges round terraces, a ground floor that stands back under the first, dark shafts clamped to
the fronts, leaning walls at the top, plant on the roofs. What a strip looks like and how its texture lies was measured
on the game's buildings (77d5d332bc184fa0, eff9de40fde15f98, 4fe6c8b3b9f4d1c2, b8f95f6a2464984b); the materials are
theirs, and so are the signs on the fronts.

Fronts are drawn along a line on the plan, the building on the left-hand side of its way."""
import numpy as np
import tiles

CELL, HALF, STEP = tiles.CELL, tiles.HALF, tiles.STEP
LIBRARY = 0xeff9de40fde15f98                    # material library of the game's buildings
DARK, BRIGHT, GLASS, PLATE = "m_darkmetal", "m_brightmetal", "m_glass", "m_pavement"
ROAD, SMOOTH, PAINT = "m_city_roads", "m_city_roads_no_cracks", "m_lines_01"   # of the ground's library
SCALE = {DARK: .36, BRIGHT: .43, PLATE: .506, GLASS: .45, ROAD: 1 / CELL, SMOOTH: 1 / CELL, PAINT: 0}  # on a metre, where nothing else is said

# A strip of a front: material, whether its texture stands on its side, metres of front a texture, the place in the
# texture at its foot, and at its top (or how much of it a metre goes up, for walls of any height).
TRIM = {
    "band": (BRIGHT, False, 1.65, -.004, .209, None),
    "wall": (BRIGHT, False, 1.67, .994, None, -.60),
    "lean": (BRIGHT, False, 2.77, .994, None, -.43),
    "dark": (DARK, False, 2.40, .993, None, -.36),
    "glass": (GLASS, False, 2.40, 1.0, 0.0, None),
    "plinth": (DARK, True, 1.67, .790, 1.152, None),
    "ledge": (DARK, True, 1.67, .848, .983, None),
    "lip": (DARK, True, 1.67, .149, .261, None),
    "deck": (PLATE, False, 1.98, 0.0, None, .506),
    "core": (DARK, False, 8.0, .50, .52, None),
}
BAND, LEDGE, LOBBY = .58, .86, 2.57             # heights of a band, of a ledge, of the ground floor under its band
GROUND = LOBBY + .59 + .68 + LEDGE              # of all of a ground floor, up to the top of its ledge
OVER = .90                                      # metres the first floor stands out over the ground floor
SILL = .22                                      # metres a terrace lies under the top of its ledge


class Shell:
    """Flat faces by material. Corners go round counterclockwise, seen from outside."""

    def __init__(self):
        self.P, self.N, self.UV, self.C, self.slot = [], [], [], [], []

    def quads(self, slot, Q, UV, color=(0, 0, 0, 1), N=None):
        """Q: (n, 4, 3); UV: (n, 4, 2); N: normals at the corners, for a round surface. Faces without an area are left
        out."""
        Q, UV = np.asarray(Q, float).reshape(-1, 4, 3), np.asarray(UV, float).reshape(-1, 4, 2)
        n = np.cross(Q[:, 2] - Q[:, 0], Q[:, 3] - Q[:, 1])
        size = np.linalg.norm(n, axis=1)
        ok = size > 1e-6
        if not ok.any():
            return
        Q, UV, n = Q[ok], UV[ok], n[ok] / size[ok, None]
        self.P.append(Q.reshape(-1, 3))
        self.N.append(np.repeat(n, 4, 0) if N is None else np.asarray(N, float).reshape(-1, 4, 3)[ok].reshape(-1, 3))
        self.UV.append(UV.reshape(-1, 2))
        color = np.asarray(color, float)
        self.C.append((np.broadcast_to(color, (len(ok), 4, 4)) if color.ndim < 3 else color)[ok].reshape(-1, 4))
        self.slot += [slot] * len(Q)

    def wall(self, slot, a, b, z0, z1, at=0.0, color=(0, 0, 0, 1)):
        """An upright face from a to b on the plan, seen from the right of that way."""
        k, L = SCALE[slot], float(np.hypot(b[0] - a[0], b[1] - a[1]))
        self.quads(slot, [[(*a, z0), (*b, z0), (*b, z1), (*a, z1)]], [[(at * k, -z0 * k), ((at + L) * k, -z0 * k), ((at + L) * k, -z1 * k), (at * k, -z1 * k)]], color)

    def wall_between(self, a, b, a0, b0, a1, b1, color, slot=SMOOTH):
        """An upright face of the ground's stone whose lower and upper edges rise from a to b."""
        k, L = SCALE[slot], float(np.hypot(b[0] - a[0], b[1] - a[1]))
        self.quads(slot, [[(*a, a0), (*b, b0), (*b, b1), (*a, a1)]], [[(0, -a0 * k), (L * k, -b0 * k), (L * k, -b1 * k), (0, -a1 * k)]], color)

    def floor(self, slot, poly, z, color=(0, 0, 0, 1), up=True):
        """A level face over a polygon (any shape without holes)."""
        poly = np.asarray(poly, float)
        for t in ears(poly):
            q = poly[list(t) + [t[2]]] if up else poly[[t[0], t[2], t[1], t[1]]]
            self.flat(slot, np.column_stack([q, np.full(4, z)]), color)

    def flat(self, slot, q, color=(0, 0, 0, 1)):
        """A face whose texture lies on the plan."""
        q, k = np.asarray(q, float), SCALE[slot]
        if slot in (ROAD, SMOOTH):
            uv = np.stack([(q[:, 0] + HALF) * k, 1 - (q[:, 1] + HALF) * k], 1)
        else:
            uv = np.stack([q[:, 0] * k, -q[:, 1] * k], 1)
        self.quads(slot, [q], [uv], color)

    def part(self, solid=False):
        if not self.P:
            return None
        P, N, UV, C = (np.vstack(a) for a in (self.P, self.N, self.UV, self.C))
        q = np.arange(len(P)).reshape(-1, 4)
        T, slots = np.stack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]], 1), np.array(self.slot)
        batches = []
        for s in dict.fromkeys(self.slot):
            t = T[slots == s].reshape(-1, 3)
            size = np.linalg.norm(np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]]), axis=1)
            batches.append((s, t[size > 1e-7]))
        p = tiles.Part(P, N, UV, C, np.vstack([t for _, t in batches]), solid)
        p.batches = batches
        return p


def ears(poly):
    """The triangles of a polygon that goes round counterclockwise."""
    left, out = list(range(len(poly))), []
    area = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(left) > 3:
        for k in range(len(left)):
            i, j, m = left[k - 1], left[k], left[(k + 1) % len(left)]
            a, b, c = poly[i], poly[j], poly[m]
            if area(a, b, c) <= 1e-9 or any(n not in (i, j, m) and area(a, b, poly[n]) > 1e-9 and area(b, c, poly[n]) > 1e-9 and area(c, a, poly[n]) > 1e-9 for n in left):
                continue
            out.append((i, j, m))
            break
        else:           # nothing but points on a line
            k = min(range(len(left)), key=lambda k: abs(area(poly[left[k - 1]], poly[left[k]], poly[left[(k + 1) % len(left)]])))
        left.pop(k)
    return out + [tuple(left)]


def outward(path, closed, ends=None):
    """The way each point of a line moves when the line is pushed one metre out. ends: the ways its two ends move,
    where they have to stay on a border."""
    p = np.asarray(path, float)
    d = np.roll(p, -1, 0) - p if closed else np.diff(p, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    n = np.stack([d[:, 1], -d[:, 0]], 1)
    one, two = (np.roll(n, 1, 0), n) if closed else (np.vstack([n[:1], n]), np.vstack([n, n[-1:]]))
    m = (one + two) / (1 + (one * two).sum(1, keepdims=True))
    if ends is not None:
        for k, e in zip((0, -1), ends):
            if e is not None:
                e = np.asarray(e, float)
                m[k] = e / (e @ n[k])
    return m


def push(path, closed, by, ends=None):
    return np.asarray(path, float) + outward(path, closed, ends) * by


def strip(name, L, h, at):
    """The texture of a strip L metres long, `at` metres along its front, h high: its four corners from the lower
    left one round."""
    _, side, every, foot, top, rate = TRIM[name]
    t0, t1 = foot, foot + rate * h if top is None else top
    if side:            # it runs on along the front
        a, b = at / every, (at + L) / every
        return [(t0, a), (t0, b), (t1, b), (t1, a)]
    n = max(1, int(round(L / every)))   # whole panels
    return [(0, t0), (n, t0), (n, t1), (0, t1)]


def sweep(s, path, closed, profile, ends=None):
    """A profile drawn along a line. profile: [(metres out, height, what the strip that starts here is)], from below."""
    p, m = np.asarray(path, float), outward(path, closed, ends)
    if closed:
        p, m = np.vstack([p, p[:1]]), np.vstack([m, m[:1]])
    L = np.linalg.norm(np.diff(p, axis=0), axis=1)
    at = np.concatenate([[0], np.cumsum(L)])
    for (o0, z0, name), (o1, z1, _) in zip(profile, profile[1:]):
        h = float(np.hypot(o1 - o0, z1 - z0))
        if not name or h < 1e-6:
            continue
        low, high, k = p + m * o0, p + m * o1, len(L)
        Q = np.stack([np.column_stack([q, np.full(k, z)]) for q, z in ((low[:-1], z0), (low[1:], z0), (high[1:], z1), (high[:-1], z1))], 1)
        s.quads(TRIM[name][0], Q, [strip(name, L[i], h, at[i]) for i in range(k)])


def sides(path, closed):
    """The straight pieces of a line: (start, way along, way out, length)."""
    p = np.asarray(path, float)
    for k in range(len(p) if closed else len(p) - 1):
        a, b = p[k], p[(k + 1) % len(p)]
        L = float(np.linalg.norm(b - a))
        d = (b - a) / L
        yield a, d, np.array([d[1], -d[0]]), L


def shaft(s, a, d, n, u0, u1, o0, o1, z0, z1, slot=DARK):
    """A dark box clamped to a front, from u0 to u1 along it and o0 to o1 out of it, its texture in tiles of about
    three metres."""
    w, tall = u1 - u0, max(1, round((z1 - z0) / 2.9))
    c = [a + d * u0 + n * o1, a + d * u1 + n * o1, a + d * u1 + n * o0, a + d * u0 + n * o0]
    for p, q, across in ((c[0], c[1], w), (c[1], c[2], o1 - o0), (c[3], c[0], o1 - o0), (c[2], c[3], w)):
        x0, x1 = (.067, .664) if across < 2.1 else (-.02, 1.02)
        s.quads(slot, [[(*p, z0), (*q, z0), (*q, z1), (*p, z1)]], [[(x0, tall), (x1, tall), (x1, 0), (x0, 0)]])
    s.quads(slot, [[(*c[0], z1), (*c[1], z1), (*c[2], z1), (*c[3], z1)]], [[(.067, .96), (.664, .96), (.664, -.17), (.067, -.17)]])


def panel(s, slot, a, d, n, points, o0, o1, uv):
    """An upright plate on a front: points (metres along, height) round it, from o0 to o1 out. uv(u, z): its texture."""
    P = np.asarray(points, float)
    at = lambda q, o: np.array([*(a + d * q[0] + n * o), q[1]])
    for t in ears(P):
        q = [P[i] for i in t] + [P[t[2]]]
        s.quads(slot, [[at(k, o1) for k in q]], [[uv(*k) for k in q]])
    for p, q in zip(P, np.roll(P, -1, 0)):
        s.quads(slot, [[at(p, o0), at(q, o0), at(q, o1), at(p, o1)]], [[(0, 0), (.3, 0), (.3, .1), (0, .1)]])


def arch(u0, u1, z0, z1, c=.28):
    """A plate with its upper corners cut off."""
    return [(u0, z0), (u1, z0), (u1, z1 - c), (u1 - c, z1), (u0 + c, z1), (u0, z1 - c)]


def door(s, a, d, n, u, z, wide=1.15, high=2.0):
    """A door: a light leaf in a dark frame."""
    f = .16
    panel(s, DARK, a, d, n, arch(u - wide / 2 - f, u + wide / 2 + f, z, z + high + f, .36), 0, .16, lambda x, y: (.1 + .3 * (x - u), .4 - .3 * (y - z)))
    panel(s, BRIGHT, a, d, n, arch(u - wide / 2, u + wide / 2, z + .02, z + high), .16, .20, lambda x, y: (.51 + .51 * (x - u) / wide, .409 - .42 * (y - z)))


# ---- signs of the game, on the fronts -----------------------------------------------------------------------------

SIGNS = {"poster": ("f53ce2d534c0af34", 3.5, 6.2), "banner": ("d54ccdf8a8c6569a", 2.1, 4.2), "line": ("0db515db4a9c3f39", 6.2, 1.3), "square": ("004a0fae4887141c", 3.5, 3.3), "small": ("aa5ffea282e23ed4", .92, 1.8)}
MIDDLE = {"poster": 1.93, "banner": 1.2, "line": 3.1, "square": 1.94, "small": .46}    # where along itself its middle is


def sign(kind, a, d, n, u, z, out, scale=1.0):
    """A sign with its middle u metres along a front and its foot at z: (unit, place, turn, scale)."""
    p = a + d * (u - MIDDLE[kind] * scale) + n * (out - .12 * scale)
    return SIGNS[kind][0], (float(p[0]), float(p[1]), float(z)), float(np.arctan2(d[1], d[0])), float(scale)


# ---- the parts of a building ----------------------------------------------------------------------------------------

def lobby(z, o=0.0, dark=True):
    """The profile of a ground floor whose wall stands at o: its foot, its wall, and the floor that stands out over it."""
    f = o + OVER
    return [(o + .13, z - .4, "plinth"), (o + .13, z + .85, "lip"), (o, z + .89, "wall"), (o, z + LOBBY, "lip"), (f, z + LOBBY, "band"), (f, z + LOBBY + .59, "lip"),
            (f - .30, z + LOBBY + .63, "glass"), (f - .30, z + LOBBY + 1.27, "lip")] + ledge(z + GROUND - LEDGE, f, dark)


def ledge(z, o, dark=True):
    """The edge of a terrace or a roof, which lies SILL under its top."""
    face = [(o, z, "ledge"), (o + .02, z + LEDGE, "lip")] if dark else [(o, z, "band"), (o, z + BAND, "lip"), (o - .03, z + LEDGE, "lip")]
    return face + [(o - .30, z + LEDGE, "lip"), (o - .34, z + LEDGE - SILL, None)]


def storeys(z0, z1, o, look):
    """Floors from z0 to z1, each a band of light metal with a dark lip and over it glass (g), a narrow strip of glass
    under a light wall (n), a light wall (w) or a dark one (d), in the order of the building."""
    n = max(1, int(round((z1 - z0) / look["storey"])))
    h, out = (z1 - z0) / n, []
    for k in range(n):
        z, kind = z0 + k * h, look["order"][k % len(look["order"])]
        a = z + BAND + look["lip"]
        out += [(o, z, "band"), (o, z + BAND, "lip"), (o - .04, a, "lip")]
        if kind == "n" and h > 2.2:
            out += [(o - .34, a + .02, "glass"), (o - .34, a + .72, "lip"), (o - .06, a + .74, "wall"), (o - .06, z + h, "lip")]
        elif kind == "w":
            out += [(o - .06, a + .02, "wall"), (o - .06, z + h, "lip")]
        else:
            out += [(o - .34, a + .02, "dark" if kind == "d" else "glass"), (o - .34, z + h, "lip")]
    return out


def plain(z0, z1, look):
    """The storeys of a side without windows, all in one plane."""
    n = max(1, int(round((z1 - z0) / look["storey"])))
    h, out = (z1 - z0) / n, []
    for k in range(n):
        out += [(0, z0 + k * h, "band"), (0, z0 + k * h + BAND, "wall" if look["order"][k % len(look["order"])] in "wn" else "dark")]
    return out + [(0, z1, None)]


def leaning(z, o, by, high):
    """A wall of light metal that leans back, under the roof."""
    return [(o, z, "lean"), (o - by, z + high, "lip"), (o - by + .14, z + high + .02, "ledge"), (o - by + .14, z + high + .42, "lip"), (o - by - .16, z + high + .42, "lip"), (o - by - .2, z + high + .25, None)]


ORDERS = ("gn", "ggn", "gd", "ng", "gwg", "nng", "gng")


def looks(r):
    """How a building looks, all of it alike."""
    return dict(storey=r.uniform(2.4, 3.0), lip=r.choice((.10, .28)), order=ORDERS[int(r.integers(len(ORDERS)))], dark=bool(r.random() < .7))


def capsule(s, x, y, wide, deep, high, z):
    """The light housing with dark ends that stands on the game's roofs."""
    c = min(.55, .3 * wide)
    cut = [(-wide / 2, 0), (-wide / 2, high - c), (-wide / 2 + c, high), (wide / 2 - c, high), (wide / 2, high - c), (wide / 2, 0)][::-1]
    for (a, za), (b, zb) in zip(cut, cut[1:]):
        L = float(np.hypot(b - a, zb - za))
        s.quads(BRIGHT, [[(x + a, y + deep / 2, z + za), (x + a, y - deep / 2, z + za), (x + b, y - deep / 2, z + zb), (x + b, y + deep / 2, z + zb)][::-1]], [[(0, L * .43), (1, L * .43), (1, 0), (0, 0)]])
    for way in (-1, 1):
        d, n = np.array([-way, 0.0]), np.array([0.0, way])
        a = np.array([x, y + way * deep / 2])
        ring = [(-u, h) for u, h in cut][::-1]
        area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1]))
        panel(s, BRIGHT, a, d, n, ring if area > 0 else ring[::-1], 0, .001, lambda u, h: (.5 + u / wide * .98, .03 + .2 * h))
        panel(s, DARK, a, d, n, arch(-wide * .36, wide * .36, 0, high * .78, c * .7), 0, .16, lambda u, h: (.36 + u / wide * .5, .3 - .3 * h))


def vent(s, x, y, z, r=.55, high=.45):
    """A round vent with eight sides."""
    k = np.arange(8) * np.pi / 4 + np.pi / 8
    ring = np.stack([x + r * np.cos(k), y + r * np.sin(k)], 1)
    sweep(s, ring, True, [(0, z, "lip"), (0, z + high * .5, "lip"), (.06, z + high * .55, "lip"), (.06, z + high, None)])
    s.floor(DARK, push(ring, True, .06), z + high)


def box(s, x0, x1, y0, y1, z0, z1):
    for a, d, n, L in sides([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True):
        tall = max(1, round((z1 - z0) / 2.9))
        x = (.067, .664) if L < 2.1 else (-.02, 1.02)
        s.quads(DARK, [[(*a, z0), (*(a + d * L), z0), (*(a + d * L), z1), (*a, z1)]], [[(x[0], tall), (x[1], tall), (x[1], 0), (x[0], 0)]])
    s.quads(DARK, [[(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]], [[(.067, .96), (.664, .96), (.664, -.17), (.067, -.17)]])


def plant(s, r, lo, hi, z, fits=lambda x, y, room: True, mast=0.0):
    """What stands on a roof between two corners of its plan. fits(x, y, metres round it): whether there is roof."""
    size, taken = np.subtract(hi, lo), []

    def spot(a, b):
        for _ in range(30):
            x, y = r.uniform(lo[0] + a / 2, max(lo[0] + a / 2 + .01, hi[0] - a / 2)), r.uniform(lo[1] + b / 2, max(lo[1] + b / 2 + .01, hi[1] - b / 2))
            if fits(x, y, max(a, b) / 2) and all(abs(x - q[0]) > (a + q[2]) / 2 + .2 or abs(y - q[1]) > (b + q[3]) / 2 + .2 for q in taken):
                taken.append((x, y, a, b))
                return x, y
        return None
    w, d, h = r.uniform(1.8, min(3.0, max(1.9, .5 * size[0]))), r.uniform(2.0, min(4.0, max(2.1, .6 * size[1]))), r.uniform(1.0, 1.7)
    at = spot(w, d)
    if at:
        capsule(s, *at, w, d, h, z)
    for _ in range(int(r.integers(1, 3))):
        a, b, h = r.uniform(.9, 1.8), r.uniform(1.0, 2.4), r.uniform(1.2, 2.6)
        at = spot(a, b)
        if at:
            box(s, at[0] - a / 2, at[0] + a / 2, at[1] - b / 2, at[1] + b / 2, z, z + h)
            if mast:
                m = .11 + .05 * r.random()
                box(s, at[0] - .35, at[0] + .35, at[1] - .35, at[1] + .35, z + h, z + h + .5 * mast * .4)
                box(s, at[0] - m, at[0] + m, at[1] - m, at[1] + m, z + h + .5 * mast * .4, z + h + mast)
                mast = 0
    for _ in range(int(r.integers(1, 4))):
        at = spot(1.3, 1.3)
        if at:
            vent(s, *at, z, r.uniform(.45, .62), r.uniform(.35, .6))


def outline(wide, deep, cut):
    """The plan of a tower about 0, 0, its corners cut off."""
    a, b, c = wide / 2, deep / 2, cut
    return np.array([(-a + c, -b), (a - c, -b), (a, -b + c), (a, b - c), (a - c, b), (-a + c, b), (-a, b - c), (-a, -b + c)])


def spine(s, r, foot, closed, z0, z1, o, look, most=2):
    """Dark shafts on the longer sides of a storey block, as wide and as far out as the game has them, and dark boards
    before parts of the glass."""
    long = [q for q in sides(foot, closed) if q[3] > 3.4]
    for k in r.permutation(len(long)):
        a, d, n, L = long[k]
        if r.random() < .75:
            w = L * r.uniform(.24, .42)
            u = r.choice((.5 * w + .25, L - .5 * w - .25, r.uniform(.3, .7) * L))
            shaft(s, a, d, n, max(.1, u - w / 2), min(L - .1, u + w / 2), -.5, -.10, z0, z1)
    out = []
    for k in r.permutation(len(long))[:most]:
        a, d, n, L = long[k]
        w = min(r.uniform(1.6, 2.9), .42 * L)
        u = r.uniform(.6 + w / 2, L - .6 - w / 2)
        top = z1 + r.uniform(.5, 1.6)
        if z1 - z0 > 5 and r.random() < .6:     # a wide foot, and the shaft on it
            half = z0 + (z1 - z0) * r.uniform(.35, .7)
            shaft(s, a, d, n, max(.2, u - w * .72), min(L - .2, u + w * .72), -.6, o + .75, z0, half)
        shaft(s, a, d, n, u - w / 2, u + w / 2, -.6, o + .45, z0, top)
        if r.random() < .4 and z1 - z0 < 14:    # a light plate on it, under a dark hood
            shaft_top = top - .9
            panel(s, BRIGHT, a, d, n, arch(u - w / 2 + .22, u + w / 2 - .22, z0 + .1, shaft_top, .3), o + .45, o + .56, lambda x, y: (.5 + .9 * (x - u) / w, -.43 * (y - z0)))
        out.append((a, d, n, u, w))
    return out


def tower(seed, wide, deep, high, base=True):
    """A tower about 0, 0 from 0 up: (its shell, the signs on it). base: with a ground floor to stand on the ground."""
    r = np.random.default_rng(seed * 7919 + int(high * 10))
    s, signs, look = Shell(), [], looks(r)
    cut = float(r.uniform(1.0, 1.9))
    w, d, z = wide - 1.0, deep - 1.0, 0.0
    if base:
        foot = outline(w - 2 * OVER, d - 2 * OVER, cut * .8)
        sweep(s, foot, True, lobby(0, 0, look["dark"]))
        sweep(s, foot, True, [(-.7, -.4, "core"), (-.7, GROUND - SILL, None)])
        s.floor(PLATE, push(foot, True, OVER - .34), GROUND - SILL)
        for a, way, n, L in sides(foot, True):
            if L > 3:
                door(s, a, way, n, L * r.uniform(.3, .7), .05)
        z = GROUND - SILL
        w, d = w - 1.3, d - 1.3
    crown = r.uniform(2.2, 3.2) if min(w, d) > 7 and r.random() < .65 else 0.0
    top = high - (5.5 if high > 30 else 2.5) - crown
    levels = 1 if high < 24 else 2 if high < 44 else 3 if high < 75 else 4
    share = np.cumsum(r.dirichlet([7] * levels)[::-1])
    for k, part in enumerate(share):
        last = k == levels - 1
        foot, up = outline(w, d, min(cut, .3 * min(w, d))), top if last else z + max(5.2, (top - z) * (part if k == 0 else (part - share[k - 1]) / (1 - share[k - 1])))
        body = up - LEDGE + SILL if not (last and crown) else up
        o = r.uniform(.12, .4)
        profile = storeys(z, body, 0, look)
        if last and crown:
            profile += [(.1, body, "ledge"), (.12, body + .55, "lip"), (0, body + .57, None)]
            sweep(s, foot, True, profile)
            sweep(s, foot, True, leaning(body + .57, 0, .42 * crown, crown))
            roof, at = push(foot, True, -.42 * crown - .1), body + .57 + crown + .25
        else:
            sweep(s, foot, True, profile + ledge(body, o, look["dark"]))
            roof, at = push(foot, True, o - .34), up
        s.floor(PLATE, roof, at)
        sweep(s, foot, True, [(-.9, z, "core"), (-.9, body, None)])
        spines = spine(s, r, foot, True, z, up, o, look, 3 if k == 0 else 2)
        if k == 0 and high > 20:    # a sign where no shaft is
            free = [q for q in sides(foot, True) if q[3] > 3.4 and not any(np.allclose(q[0], t[0]) for t in spines)]
            if free and r.random() < .5:
                a, way, n, L = free[int(r.integers(len(free)))]
                kind = r.choice(("poster", "square", "banner")) if L > 4.6 else r.choice(("banner", "small"))
                scale = min(1.2, .8 * L / SIGNS[kind][1])
                signs.append(sign(kind, a, way, n, L / 2, min(z + 3.5, up - 7 * scale), .30, scale))
        z = at if not last else z
        if not last:
            w, d = w - r.uniform(1.2, .16 * wide), d - r.uniform(1.2, .16 * deep)
            cut = min(cut, .28 * min(w, d))
    lo, hi = roof.min(0) + .5, roof.max(0) - .5
    plant(s, r, lo, hi, at, lambda x, y, room: inside(roof, (x, y), min(room, .9)), mast=.13 * high if high > 30 else 0)
    return s, signs


def inside(ring, c, room=0.0):
    """Whether a point lies in a polygon (that goes round counterclockwise), `room` metres from its sides."""
    ring, c = np.asarray(ring, float), np.asarray(c, float)
    hit, near = False, 1e9
    for a, b in zip(ring, np.roll(ring, -1, 0)):
        if (a[1] > c[1]) != (b[1] > c[1]) and c[0] < a[0] + (c[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]):
            hit = not hit
        t = np.clip((c - a) @ (b - a) / max((b - a) @ (b - a), 1e-9), 0, 1)
        near = min(near, np.linalg.norm(a + t * (b - a) - c))
    return hit and near >= room


def facade(s, r, path, ends, high):
    """The front of the buildings under the edge of higher ground, bare without r. Answers the signs on it."""
    look = dict(storey=2.6, lip=.10, order="gn", dark=True)       # alike everywhere: such fronts go on from piece to piece
    path = np.asarray(path, float)
    floor = GROUND - SILL
    profile = lobby(0, -.55)[:-1] + [(OVER - .55 - .34, floor, "deck"), (-.25, floor, None)]
    sweep(s, path, False, profile, ends)
    sweep(s, path, False, storeys(floor, high - LEDGE + SILL, -.25, look) + ledge(high - LEDGE + SILL, .12), ends)
    sweep(s, path, False, [(-1.3, -.4, "core"), (-1.3, high - .1, None)], ends)
    signs = []
    for a, d, n, L in sides(path, False):
        if r is None:
            break
        if L > 4 and r.random() < .7:           # dark boards before parts of the glass
            for k in range(1 + int(L > 12)):
                w = min(r.uniform(2.0, 4.6), .5 * L)
                u = np.clip(r.uniform(k, k + 1) / (1 + int(L > 12)) * L, w / 2 + .1, L - w / 2 - .1)
                shaft(s, a, d, n, u - w / 2, u + w / 2, -.7, -.35, floor, high - .2)
        if L > 9:       # what makes one house out of the row: shafts, doors, signs
            count = 2 if L > 16 else 1
            for k in range(count):
                w, u = r.uniform(1.6, 2.6), L * (k + r.uniform(.3, .7)) / count
                shaft(s, a, d, n, u - w / 2, u + w / 2, -1.0, .62, -.3, min(high + .6, r.choice((GROUND + 1.0, high + .6))))
                x = u + r.choice((-1, 1)) * (w / 2 + r.uniform(1.6, 2.4))
                if 1 < x < L - 1:
                    door(s, a - n * .55, d, n, x, .05)
                if high > 9 and r.random() < .6:
                    kind = r.choice(("line", "banner", "small")) if high < 15 else r.choice(("line", "banner", "poster"))
                    x = u + r.choice((-1, 1)) * (w / 2 + SIGNS[kind][1] / 2 + .4)
                    if SIGNS[kind][1] / 2 < x < L - SIGNS[kind][1] / 2:
                        signs.append(sign(kind, a, d, n, x, floor + .7, 0))
        elif L > 2.6 and r.random() < .35:
            shaft(s, a, d, n, .22 * L, .78 * L, -1.0, .55, -.3, high + .5)
        elif L > 2.6 and r.random() < .5:
            door(s, a - n * .55, d, n, L / 2, .05)
    return signs


# ---- what closes the map --------------------------------------------------------------------------------------------

DEEP = 31.0     # metres the blocks round a map go on under their ground floor: it may stand at the top of a cliff
F = 9.0         # metres from the middle of a wall's cell to its fronts: a pavement of 3 m is left before them
V = 1.2         # metres the corner of a house is cut off where it meets the next one, on a border too


def lots(shape, seed):
    """The houses of a wall piece: [(its line on the street, the points that close it behind, the ways the two ends
    of the line go out)]. The city lies on the right of the line."""
    r = np.random.default_rng(seed * 71 + sum(map(ord, shape)))
    if shape == "side":
        cut = (-12, r.uniform(-4, 4), 12) if seed % 3 else (-12, 12)
        south = (0, -1)
        return [([(a, -F + V), (a + V, -F), (b - V, -F), (b, -F + V)], [(b, 12), (a, 12)], (south, south)) for a, b in zip(cut, cut[1:])]
    if shape in ("dip", "notch"):
        return [([(-12, -F + V), (-12 + V, -F), (-F, -12 + V), (-F + V, -12)], [(12, -12), (-12, 12)] if shape == "notch" else [(12, -12), (12, 12), (-12, 12)], ((0, -1), (-1, 0)))]
    if shape == "hill":
        c = 2.6
        return [([(F - V, -12), (F, -12 + V), (F, F - c), (F - c, F), (-12 + V, F), (-12, F - V)], [(-12, -12)], ((1, 0), (0, 1)))]
    if shape == "halfa":
        return [([(F - V, -12), (F, -12 + V), (F, F - 2), (F - 1, F - 1)], [(-12, -12)], ((1, 0), None))]
    if shape == "halfb":
        return [([(F - 1, F - 1), (F - 2, F), (-12 + V, F), (-12, F - V)], [(-12, -12)], (None, (0, 1)))]
    if shape == "saddle":
        turn = lambda p, k: [[(x, y), (-y, x), (-x, -y), (y, -x)][k] for x, y in p]
        line, _, ends = lots("dip", seed)[0]
        return [(turn(line, k), turn([(12, -12), (-12, 12)], k), tuple(turn(ends, k))) for k in (1, 3)]
    c = 2.2     # plug: ground all round
    return [([(-F + c, -F), (F - c, -F), (F, -F + c), (F, F - c), (F - c, F), (-F + c, F), (-F, F - c), (-F, -F + c)], None, None)]


def block(shape, seed):
    """The houses of a wall piece about their ground floor at 0: (shell, signs, roofs [(points, height)])."""
    s, signs, roofs = Shell(), [], []
    r = np.random.default_rng(seed * 577 + sum(map(ord, shape)))
    for line, back, ends in lots(shape, seed):
        closed, look, line = back is None, looks(r), np.array(line, float)

        def tier(inset, z0, z1, below=False):
            """The other sides of the house, `inset` metres in, seen over lower neighbours: plain."""
            if not closed:
                front = push(line, closed, -inset, ends)
                sweep(s, np.vstack([front[-1:], back, front[:1]]), False, [(0, z0, "dark"), (0, z1, None)] if below else plain(z0, z1, look))
        # Street fronts under it too, one for each level the ground beside it may fall away to.
        for z in np.arange(-DEEP + 1, 0, STEP):
            sweep(s, line, closed, lobby(z, 0, look["dark"])[:-1] + [(OVER - .34, z + GROUND - SILL, "deck"), (.2, z + GROUND - SILL, None)], ends)
            sweep(s, line, closed, storeys(z + GROUND - SILL, z + STEP - .2, .2, look) + [(.2, z + STEP - .2, None)], ends)
        sweep(s, line, closed, lobby(0, 0, look["dark"]), ends)
        sweep(s, line, closed, [(-1.0, -DEEP + .6, "core"), (-1.0, GROUND, None)], ends)
        s.floor(PLATE, np.vstack([push(line, closed, OVER - .34, ends)] + ([] if closed else [back])), GROUND - SILL)
        tier(0, -DEEP, GROUND, True)
        z, inset = GROUND - SILL, r.uniform(-.35, .1)
        for a, d, n, L in sides(line, closed):
            for base in (-DEEP + 1 + STEP * np.arange(3)).tolist() + [0.0]:
                if L > 5:
                    count = int(L // 7) or 1
                    for k in range(count):
                        u, w = L * (k + r.uniform(.3, .7)) / count, r.uniform(1.5, 2.6)
                        what = r.random()
                        if what < .5:   # a shaft up to the terrace, or on to the next street
                            shaft(s, a, d, n, u - w / 2, u + w / 2, -.4, OVER + .4, base - .3, base + r.choice((GROUND + .5, 7.4)))
                        else:
                            door(s, a, d, n, u, base + .05)
                            if what > .8:
                                door(s, a, d, n, min(u + 2.0, L - .9), base + .05)
        heights = [r.uniform(5.0, 8.5), r.uniform(5.0, 8.5)] if r.random() < .75 else [r.uniform(9, 13)]
        for k, tall in enumerate(heights):
            last = k == len(heights) - 1
            crown = r.uniform(1.8, 2.6) if last and r.random() < .6 else 0.0
            front = push(line, closed, -inset, ends)
            up = z + tall
            body = up - LEDGE + SILL
            o = r.uniform(.1, .35)
            if crown:
                sweep(s, front, closed, storeys(z, body - crown - .3, 0, look) + [(.1, body - crown - .3, "ledge"), (.12, body - crown + .25, "lip"), (0, body - crown + .27, None)], ends)
                sweep(s, front, closed, leaning(body - crown + .27, 0, .42 * crown, crown), ends)
                off, up = -.42 * crown - .1, body + .52
            else:
                sweep(s, front, closed, storeys(z, body, 0, look) + ledge(body, o, look["dark"]), ends)
                off = o - .34
            sweep(s, front, closed, [(-.8, z - .3, "core"), (-.8, body - crown, None)], ends)
            tier(inset + (.42 * crown if crown else 0), z - .3, up)
            ring = push(front, closed, off, ends)
            ring = ring if closed else np.vstack([ring, back])
            s.floor(PLATE, ring, up)
            for a, d, n, u, w in spine(s, r, front, closed, z, body - crown, o, look, 1 if last else 2):
                if r.random() < .5:
                    kind = r.choice(("line", "banner", "poster", "square")) if tall > 7 else r.choice(("line", "banner", "square"))
                    half = SIGNS[kind][1] / 2
                    L = max(q[3] for q in sides(front, closed) if np.allclose(q[0], a))
                    x = u + (1 if u < L / 2 else -1) * (w / 2 + half + .4)
                    if half + .2 < x < L - half - .2 and SIGNS[kind][2] + .8 < tall - crown:
                        signs.append(sign(kind, a, d, n, x, z + .6, .18))
            z, inset = up, inset + r.uniform(1.0, 1.8)
        roofs.append((ring, up))
        plant(s, r, ring.min(0) + 1.2, ring.max(0) - 1.2, up, lambda x, y, room: inside(ring, (x, y), room + .6))
    return s, signs, roofs


# Towers for the roofs of the blocks: (width, depth, height).
TOWERS = [(11, 11, 34), (10, 13, 46), (12, 9, 40), (13, 13, 58), (11, 11, 72), (9, 12, 30), (13, 11, 84), (10, 10, 52), (12, 12, 64), (9, 9, 26), (12, 13, 96), (11, 9, 44)]
SPOTS = {"side": [(-5.6, 2.5), (5.8, 4.5), (0, 5)], "dip": [(4.5, 4.5), (5.5, -4.5), (-4.5, 5.5)], "hill": [(-4.8, -4.8)], "halfa": [(-3.0, -5.6)], "halfb": [(-5.6, -3.0)],
         "notch": [(-2.6, -2.6)], "saddle": [(-4.5, -4.5), (4.5, 4.5)], "plug": [(0, 0)]}


def skyline(shape, seed, roofs):
    """The towers over a block: [(number in TOWERS, x, y, z, quarter turns, width as a share)]."""
    r = np.random.default_rng(seed * 919 + sum(map(ord, shape)))
    out = []
    spots = SPOTS[shape]
    pick = [spots[k] for k in r.permutation(len(spots))[:2 if shape in ("side", "dip", "saddle") and seed % 3 != 2 else 1]]
    if shape == "side" and len(pick) == 1:
        pick = [(r.uniform(-3, 3), 3.5)]
    for x, y in pick:
        n = int(r.integers(len(TOWERS)))
        small = {"halfa": .62, "halfb": .62, "notch": .5}.get(shape, .95 if len(pick) == 1 else .84)
        under = [z for ring, z in roofs if inside(ring, (x, y))] or [min(z for _, z in roofs)]
        w = max(TOWERS[n][:2]) * small / 2
        x, y = np.clip(x, -12 + w, 12 - w), np.clip(y, -12 + w, 12 - w) if shape != "side" else np.clip(y, -F + w + 1.8, 12 - w)
        out.append((n, float(x), float(y), min(under) - .3, int(r.integers(4)), small))
    return out
