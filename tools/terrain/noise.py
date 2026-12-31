"""Smooth noise on numpy arrays, the same on every machine for the same seed."""
import numpy as np

_M = np.uint64(0xFFFFFFFFFFFFFFFF)


def _rand(ix, iy, seed):
    """A number from 0 to 1 for each lattice point."""
    h = (ix.astype(np.int64).astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)) ^ (iy.astype(np.int64).astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)) ^ np.uint64(seed * 0x165667B19E3779F9 & 0xFFFFFFFFFFFFFFFF)
    h ^= h >> np.uint64(33)
    h *= np.uint64(0xFF51AFD7ED558CCD)
    h ^= h >> np.uint64(33)
    h *= np.uint64(0xC4CEB9FE1A85EC53)
    h ^= h >> np.uint64(33)
    return (h >> np.uint64(11)).astype(float) / float(1 << 53)


def noise(x, y, seed=0):
    """Gradient noise, about -1 to 1, with features one unit across."""
    with np.errstate(over="ignore"):
        x, y = np.asarray(x, float), np.asarray(y, float)
        ix, iy = np.floor(x), np.floor(y)
        fx, fy = x - ix, y - iy
        u, v = fx ** 3 * (fx * (fx * 6 - 15) + 10), fy ** 3 * (fy * (fy * 6 - 15) + 10)

        def corner(dx, dy):
            a = _rand(ix + dx, iy + dy, seed) * 2 * np.pi
            return np.cos(a) * (fx - dx) + np.sin(a) * (fy - dy)
        a, b = corner(0, 0) * (1 - u) + corner(1, 0) * u, corner(0, 1) * (1 - u) + corner(1, 1) * u
        return (a * (1 - v) + b * v) * 1.5


def fbm(x, y, seed=0, octaves=4, gain=0.5):
    """Noise over noise: hills with smaller hills on them."""
    out, amp, total = 0.0, 1.0, 0.0
    for k in range(octaves):
        out = out + amp * noise(np.asarray(x) * 2 ** k, np.asarray(y) * 2 ** k, seed + 101 * k)
        total += amp
        amp *= gain
    return out / total


def ridged(x, y, seed=0, octaves=4, gain=0.55):
    """0 to 1, with sharp crests: mountains."""
    out, amp, total, weight = 0.0, 1.0, 0.0, 1.0
    for k in range(octaves):
        n = 1 - np.abs(noise(np.asarray(x) * 2 ** k, np.asarray(y) * 2 ** k, seed + 101 * k))
        n = n * n * weight
        weight = np.clip(n * 1.6, 0, 1)
        out = out + amp * n
        total += amp
        amp *= gain
    return out / total


def smooth(a, b, v):
    t = np.clip((np.asarray(v, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)
