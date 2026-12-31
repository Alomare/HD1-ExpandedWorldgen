"""Shapes of the land, as plain meshes: points, triangles, and how much rock shows at each point.

  field   ground with a height at every grid point (dunes, hills, peaks)
  tower   a stack of outlines with a flat or rough top (mesas, buttes, pillars)

Mesh joins any of them and splits points along creases and texture seams, the way the game's models are."""
import numpy as np
from noise import noise, fbm, ridged, smooth  # noqa: F401  (the forms' own callers use them from here)

TILE = 24.0


class Mesh:
    """Triangles with a rock share for each point. `add` joins another one."""

    def __init__(self, P=None, I=None, rock=None):
        self.P = np.zeros((0, 3)) if P is None else np.asarray(P, float)
        self.I = np.zeros((0, 3), int) if I is None else np.asarray(I, int)
        self.rock = np.zeros(len(self.P)) if rock is None else np.asarray(rock, float)

    def add(self, other, at=(0, 0, 0), turn=0.0, scale=1.0):
        P = other.P * scale
        c, s = np.cos(turn), np.sin(turn)
        P = np.stack([P[:, 0] * c - P[:, 1] * s, P[:, 0] * s + P[:, 1] * c, P[:, 2]], 1) + np.asarray(at, float)
        self.I = np.concatenate([self.I, other.I + len(self.P)])
        self.P = np.concatenate([self.P, P])
        self.rock = np.concatenate([self.rock, other.rock])
        return self

    def normals(self):
        a, b, c = self.P[self.I[:, 0]], self.P[self.I[:, 1]], self.P[self.I[:, 2]]
        n = np.cross(b - a, c - a)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    def cut(self, below=None, above=None):
        """The triangles whose middle lies under or over a height."""
        z = self.P[self.I].mean(1)[:, 2]
        keep = np.ones(len(z), bool)
        if below is not None:
            keep &= z < below
        if above is not None:
            keep &= z >= above
        return self.used(self.I[keep])

    def used(self, I):
        ids, back = np.unique(I, return_inverse=True)
        return Mesh(self.P[ids], back.reshape(-1, 3), self.rock[ids])

    def finish(self, crease=38.0, texel=TILE, box=True, turn=0.0):
        """Positions, normals, texture coordinates, rock shares and triangles, ready for a unit. Points are
        split where faces meet at more than `crease` degrees and where the side the texture is laid from
        changes (top, or one of four sides; only the top when box is False)."""
        n = self.normals()
        area = np.linalg.norm(np.cross(self.P[self.I[:, 1]] - self.P[self.I[:, 0]], self.P[self.I[:, 2]] - self.P[self.I[:, 0]]), axis=1)
        side = np.zeros(len(self.I), int)
        if box:
            steep = np.abs(n[:, 2]) < 0.57
            side = np.where(steep, np.where(np.abs(n[:, 0]) > np.abs(n[:, 1]), 1, 2), 0)
        # Faces round a point, joined into fans of like normals and the same side.
        limit = np.cos(np.radians(crease))
        corner_of = [[] for _ in range(len(self.P))]
        for t, tri in enumerate(self.I):
            for k in range(3):
                corner_of[tri[k]].append((t, k))
        P, N, R, S, out = [], [], [], [], np.zeros_like(self.I)
        for v, corners in enumerate(corner_of):
            groups = []
            for t, k in sorted(corners, key=lambda c: -area[c[0]]):
                for g in groups:
                    if g[1] == side[t] and float(g[0] / np.linalg.norm(g[0]) @ n[t]) > limit:
                        g[0] = g[0] + n[t] * area[t]
                        g[2].append((t, k))
                        break
                else:
                    groups.append([n[t] * max(area[t], 1e-9), side[t], [(t, k)]])
            for g in groups:
                for t, k in g[2]:
                    out[t, k] = len(P)
                P.append(self.P[v])
                N.append(g[0] / np.linalg.norm(g[0]))
                R.append(self.rock[v])
                S.append(g[1])
        P, N, R, S = np.array(P), np.array(N), np.array(R), np.array(S)
        # Lay the texture from the top, from the x side or from the y side.
        u = np.where(S == 1, P[:, 1], P[:, 0])
        w = np.where(S == 0, P[:, 1], P[:, 2])
        return P, N, np.stack([u / texel, 1 - w / texel], 1), R, out


def grid(w, d, step):
    """x and y of a field's points, the first axis along x."""
    nx, ny = int(round(w / step)) + 1, int(round(d / step)) + 1
    return np.meshgrid(np.linspace(0, w, nx), np.linspace(0, d, ny), indexing="ij")


def rim(x, y, w, d, reach):
    """0 on the border of a w by d field, 1 from `reach` metres inside."""
    return smooth(0, reach, np.minimum(np.minimum(x, w - x), np.minimum(y, d - y)))


def field(x, y, z, rock=None):
    """The mesh of a height field. Each square is cut along one diagonal, the same everywhere, so that the
    heights read back from the grid are those of the mesh (field_height)."""
    nx, ny = z.shape
    P = np.stack([x.ravel(), y.ravel(), z.ravel()], 1)
    i, j = np.meshgrid(np.arange(nx - 1), np.arange(ny - 1), indexing="ij")
    a = (i * ny + j).ravel()
    I = np.concatenate([np.stack([a, a + ny, a + ny + 1], 1), np.stack([a, a + ny + 1, a + 1], 1)])
    return Mesh(P, I, None if rock is None else rock.ravel())


def field_height(z, step, px, py):
    """The height of a field's mesh at a point inside it."""
    fx, fy = px / step, py / step
    i, j = min(int(fx), z.shape[0] - 2), min(int(fy), z.shape[1] - 2)
    u, v = fx - i, fy - j
    a, b, c, d = z[i, j], z[i + 1, j], z[i + 1, j + 1], z[i, j + 1]
    return a + u * (b - a) + v * (c - b) if u >= v else a + v * (d - a) + u * (c - d)


def slope(z, step):
    gx, gy = np.gradient(z, step)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def tower(radius, profile, seed=0, around=40, wobble=0.22, grain=0.06, square=0.0, top_rough=0.4):
    """A rock stack. profile: [(height, share of the radius)] from the ground up; two points at the same
    height make a ledge. The outline wobbles the same way at every height, with a little of its own."""
    a = np.linspace(0, 2 * np.pi, around, endpoint=False)
    base = 1 + wobble * fbm(np.cos(a) * 1.3 + 7, np.sin(a) * 1.3 + 3, seed, 3)
    if square:
        box = 1 / np.maximum(np.abs(np.cos(a)), np.abs(np.sin(a)))
        base = base * (1 + square * (np.minimum(box, 1.28) - 1))
    rings = []
    for k, (z, share) in enumerate(profile):
        r = radius * share * (base + grain * noise(np.cos(a) * 3.1 + 11, np.sin(a) * 3.1 + z * 0.13, seed + 7 + k // 2))
        rings.append(np.stack([np.cos(a) * r, np.sin(a) * r, np.full(around, float(z))], 1))
    last, z = rings[-1], profile[-1][0]
    for s in (0.62, 0.28):
        p = last * [s, s, 1]
        p[:, 2] = z + top_rough * noise(p[:, 0] * 0.2, p[:, 1] * 0.2, seed + 3)
        rings.append(p)
    P = np.concatenate(rings + [np.array([[0, 0, z + top_rough * 0.3]])])
    I = []
    for k in range(len(rings) - 1):
        for s in range(around):
            a0, a1 = k * around + s, k * around + (s + 1) % around
            b0, b1 = a0 + around, a1 + around
            I += [(a0, a1, b1), (a0, b1, b0)] if (s + k) % 2 else [(a0, a1, b0), (a1, b1, b0)]
    k = (len(rings) - 1) * around
    I += [(k + s, k + (s + 1) % around, len(P) - 1) for s in range(around)]
    return Mesh(P, I, np.ones(len(P)))
