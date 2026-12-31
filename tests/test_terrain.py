"""Tests of the terrain tools. From the root of the mod: python tests/test_terrain.py"""
import os, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "terrain"))
import numpy as np
import buildings
import city
import formations
import fringe
import roads
import swells
import volcano
import tiles
import unitw


def sheet(n):
    """n by n squares of uneven ground."""
    g = np.arange(n + 1.0)
    P = np.array([(x, y, np.sin(x * 1.7) + np.cos(y * 2.3)) for x in g for y in g])
    at = lambda i, j: i * (n + 1) + j
    I = [t for i in range(n) for j in range(n) for t in ((at(i, j), at(i + 1, j), at(i + 1, j + 1)), (at(i, j), at(i + 1, j + 1), at(i, j + 1)))]
    return P, np.array(I)


def look_up(tree, order, lo, hi):
    """Walks a tree the way the game does: a node out of reach sends it on to the node written there."""
    count, nodes = struct.unpack_from("<I", tree, 12)[0], tree[24:]
    k, found, steps = 0, [], 0
    while k < count:
        steps += 1
        assert steps <= count, "the look-up never ends"
        n = struct.unpack_from("<6f2i", nodes, 32 * k)
        if all(n[c] <= hi[c] and n[3 + c] >= lo[c] for c in range(3)):
            if n[6] >= 0: found += order[n[6]:n[7]]
            k += 1
        else:
            k = -n[6] if n[6] < 0 else k + 1
    return found


class Finder(unittest.TestCase):
    def test_a_look_up_ends_and_finds_the_triangle_everywhere(self):
        P, I = sheet(24)
        tree, order = unitw.finder(P, I)
        for k, t in enumerate(P[I]):
            self.assertIn(k, look_up(tree, order, t.min(0), t.max(0)))


class Units(unittest.TestCase):
    def test_a_unit_without_collision_leaves_out_what_belongs_to_it(self):
        """As in the 58 props of the game that have none: with those bytes left in, the game reads on past them and
        fills the memory until it ends."""
        P, I = sheet(3)
        N, UV = np.tile([0, 0, 1.0], (len(P), 1)), P[:, :2]
        d = unitw.unit(P, N, UV, None, [("a", I)], 1, solid=False)
        at = d.index(unitw.CLIP) + len(unitw.CLIP) + 4 + 60 + 64 + 8 + 4 + 20
        self.assertEqual(struct.unpack_from("<I", d, at)[0], 0, "no actors")
        self.assertEqual(d[at + 4:at + 4 + 33], bytes(33))
        self.assertEqual(d[at + 37:at + 49], bytes.fromhex("08000000ffffffff00000000"), "no script data")


class Swells(unittest.TestCase):
    def test_flat_at_the_outer_borders_whole_inside_and_never_too_steep(self):
        for biome in swells.FORM:
            for wide, count in swells.COUNT.items():
                for seed in range(1, count + 1):
                    h = {q: swells.cell(biome, wide, seed, q)[1] for q in range(wide * wide)}
                    whole = np.zeros((12 * wide + 1,) * 2)
                    for q, v in h.items():
                        i, j = q % wide, q // wide
                        here = whole[12 * i:12 * i + 13, 12 * j:12 * j + 13]
                        if i: np.testing.assert_allclose(here[0, 1:], v[0, 1:], atol=.02)       # the cells meet
                        if j: np.testing.assert_allclose(here[1:, 0], v[1:, 0], atol=.02)
                        here[:] = v
                    for side in (whole[0], whole[-1], whole[:, 0], whole[:, -1]):
                        self.assertLess(np.abs(side).max(), .02)
                    gx, gy = np.gradient(whole, 2.0)
                    self.assertLess(np.hypot(gx, gy).max(), .78, (biome, wide, seed))
                    self.assertGreater(whole.max(), ((0, 3.8, 10, 16) if biome == "desert" else (0, 2.4, 5.5, 9))[wide], (biome, wide, seed))

    def test_the_ground_texture_does_not_repeat_cell_by_cell(self):
        for biome in swells.FORM:
            for wide in swells.COUNT:
                n, whole = 16 * wide, {}
                for q in range(wide * wide):
                    i, j, ox, oy = swells.place(wide, q)
                    p = swells.cell(biome, wide, 1, q)[0]
                    plain = np.stack([(p.P[:, 0] + 12) / 24, 1 - (p.P[:, 1] + 12) / 24], 1)
                    on = (np.abs(p.P[:, :2] / 1.5 - np.rint(p.P[:, :2] / 1.5)) < 1e-6).all(1)          # some have more points
                    for x, y, off in zip(np.rint((p.P[on, 0] + ox) / 1.5).astype(int), np.rint((p.P[on, 1] + oy) / 1.5).astype(int), (p.UV - plain)[on] * 24):
                        np.testing.assert_allclose(whole.setdefault((x, y), off), off, atol=1e-6)      # the cells meet
                off = np.array([[whole[x, y] for y in range(-n // 2, n // 2 + 1)] for x in range(-n // 2, n // 2 + 1)])
                for side in (off[0], off[-1], off[:, 0], off[:, -1]):
                    self.assertLess(np.abs(side).max(), 1e-6)                  # the ground round it goes on as it was
                self.assertGreater(np.linalg.norm(off, axis=2).max(), (0, 1.0, 2.5, 4.0)[wide], (biome, wide))
                for axis in (0, 1):
                    self.assertLess(np.abs(np.diff(off, axis=axis) / 1.5).max(), .5, (biome, wide))    # hardly stretched


class Volcanoes(unittest.TestCase):
    def each(self):
        for wide in (2, 3):
            for seed in range(1, swells.COUNT[wide] + 1):
                yield wide, seed, swells.lava(wide, seed), swells.surface("lava", wide, seed)

    def test_a_crater_holds_a_lake_and_the_widest_lets_it_run_to_the_foot(self):
        self.assertEqual(len(swells.lava(1, 1)), 0)
        for wide, seed, pools, ground in self.each():
            x, y, r, z = pools[0]
            self.assertGreater(r, 3.5)
            self.assertLess(z + 1.0, max(ground(r * 1.9 * np.cos(a), r * 1.9 * np.sin(a)) for a in np.arange(12)), "no rim over the lake")
            if wide == 3:
                self.assertLess(pools[-1][3], 1.0)
                self.assertTrue(all(b[3] <= a[3] + 1e-9 for a, b in zip(pools, pools[1:])), "it runs uphill")

    def test_lava_lies_on_the_ground_and_never_ends_in_the_air(self):
        for wide, seed, pools, ground in self.each():
            for x, y, r, z in pools:
                deep = z - float(ground(x, y))
                self.assertTrue(.15 < deep < .9, (wide, seed, x, y, deep))
            for q in range(wide * wide):
                _, _, ox, oy = swells.place(wide, q)
                p = volcano.sheet(pools, ox, oy)
                if p is None: continue
                E = np.sort(np.concatenate([p.I[:, [0, 1]], p.I[:, [1, 2]], p.I[:, [2, 0]]]), 1)
                edge, n = np.unique(E, axis=0, return_counts=True)
                P = p.P[np.unique(edge[n == 1])]
                P = P[(np.abs(P[:, 0]) < 11.99) & (np.abs(P[:, 1]) < 11.99)]     # not where the sheet of the next cell goes on
                over = P[:, 2] - ground(P[:, 0] + ox, P[:, 1] + oy)
                self.assertLess(over.max(initial=-1), -.01, (wide, seed, q))

    def test_what_is_seen_of_it_is_what_burns(self):
        for wide, seed, pools, ground in self.each():
            for q in range(wide * wide):
                _, _, ox, oy = swells.place(wide, q)
                p = volcano.sheet(pools, ox, oy)
                if p is None: continue
                x, y = p.P[:, 0] + ox, p.P[:, 1] + oy
                seen = p.P[:, 2] > ground(x, y) + .05
                self.assertLess(volcano.reach(pools, x[seen], y[seen])[0].max(initial=0), .9)


class Fringes(unittest.TestCase):
    """The ground of one planet type that runs out over that of another."""

    def height(self, part, x, y):
        """The highest point of the sheet over each place, or -1 where there is none."""
        out = np.full(np.shape(x), -1.0)
        for a, b, c in part.P[part.I]:
            d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            u, v = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / d, ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / d
            hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
            out = np.where(hit, np.maximum(out, a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])), out)
        return out

    def rim(self, part):
        """The points at the outer border of a sheet."""
        e = np.sort(np.concatenate([part.I[:, [0, 1]], part.I[:, [1, 2]], part.I[:, [2, 0]]]), axis=1)
        e, n = np.unique(e, axis=0, return_counts=True)
        return part.P[np.unique(e[n == 1])]

    def test_a_strip_hides_the_border_and_ends_along_a_line_that_is_never_straight(self):
        x = np.arange(-12, 12.01, .5)
        ways = []
        for v in range(1, fringe.STRIPS + 1):
            p = fringe.strip(v)
            self.assertLess(self.rim(p)[:, 2].max(), -.15, "the sheet ends in the air where the ground of the game lies a little lower")
            self.assertLess(p.P[:, 2].max(), .25)
            for y in (-.1, 0, .2):
                self.assertGreater(self.height(p, x, x * 0 + y).min(), 0, f"strip {v} leaves the border open")
            y = np.arange(0, 7.01, .25)
            h = self.height(p, *np.meshgrid(x, y, indexing="ij"))
            far = np.array([y[np.argmax(~(q > 0))] for q in h])       # how far it runs out at each place, without a gap
            self.assertGreater(far.max() - far.min(), 2.0)
            self.assertGreater(np.std(np.diff(far)), .15)
            self.assertLess(np.abs(p.P[p.P[:, 2] > 0, 0]).max(), 15)
            self.assertLess(p.P[p.P[:, 2] > 0, 1].max(), fringe.FAR)
            ways.append(far)
        for i in range(len(ways)):
            for j in range(i):
                self.assertGreater(np.abs(ways[i] - ways[j]).mean(), .5, "two strips look the same")

    def test_a_patch_ends_in_the_ground_and_covers_its_middle(self):
        for size in range(1, len(fringe.PATCHES) + 1):
            p = fringe.patch(size, 1)
            r = fringe.PATCHES[size - 1]
            self.assertLess(self.rim(p)[:, 2].max(), -.1, "a patch on uneven ground needs its rim well under it")
            a = np.arange(24) * np.pi / 12
            self.assertGreater(self.height(p, .5 * r * np.cos(a), .5 * r * np.sin(a)).min(), .05)
            self.assertLess(np.hypot(*p.P[p.P[:, 2] > 0, :2].T).max(), 1.5 * r)


class Walls(unittest.TestCase):
    def test_the_ground_of_a_wall_meets_the_map_and_the_walls_beside_it(self):
        def along(p, axis, at):
            """The upper edge of a mesh over one border of its cell: places along it and heights."""
            q = p.P[np.abs(p.P[:, axis] - at) < .01]
            q = q[np.argsort(q[:, 1 - axis], kind="stable")]
            return q[:, 1 - axis], q[:, 2]
        g = np.linspace(-12, 12, 49)
        for biome in ("desert", "forest"):
            line = {None: 0 * g}
            for kind, rise in (("ramp", 1), ("cliff", 1), ("cliff", 2), ("cliff", 3)):
                pro = tiles.Profile(rise * 10)
                up = np.interp(g + 12, pro.rw if kind == "ramp" else pro.w, pro.rz if kind == "ramp" else pro.z)
                line[f"{kind[0]}{rise}a"], line[f"{kind[0]}{rise}b"] = up, up[::-1]
            into = formations.scree(g + 12)
            for front, want in line.items():
                ends = want[0], want[-1]
                p = formations.foundation("side", biome, 2, front)
                np.testing.assert_allclose(np.interp(g, *along(p, 1, -12)), want, atol=.3, err_msg=str(front))
                for x, up in ((-12, ends[0]), (12, ends[1])):
                    at, z = along(p, 0, x)
                    np.testing.assert_allclose(np.interp(g, at, z), into + up, atol=.4, err_msg=str((front, x)))
                for shape, axis in (("halfa", 0), ("halfb", 1)):
                    p = formations.foundation(shape, biome, 1, front)
                    np.testing.assert_allclose(np.interp(g, *along(p, axis, 12)), want, atol=.3, err_msg=str((shape, front)))
                    at, z = along(p, 1 - axis, -12)
                    np.testing.assert_allclose(np.interp(g, at, z), into[::-1] + ends[0], atol=.4, err_msg=str((shape, front)))
                    seam = lambda q: q.P[(np.abs(q.P[:, 0] - q.P[:, 1]) < .01) & (q.P[:, 0] > -11.9)]
                    d = seam(p)       # where the two halves meet
                    other = formations.foundation("halfb" if shape == "halfa" else "halfa", biome, 2, None)
                    e = seam(other)
                    np.testing.assert_allclose(d[np.argsort(d[:, 0]), 2] - ends[1], e[np.argsort(e[:, 0]), 2], atol=.05)
            for shape in ("dip", "hill", "notch", "saddle"):
                p = formations.foundation(shape, biome, 1)
                at, z = along(p, 0, -12)
                want = into if shape in ("dip", "notch") else into[::-1]
                np.testing.assert_allclose(np.interp(g, at, z), want, atol=.4, err_msg=shape)

    def test_the_collision_of_a_wall_covers_its_whole_cell(self):
        for shape in ("side", "hill", "dip", "saddle", "plug"):
            h = tiles.heights([formations.foundation(shape, "desert", 1)])      # asserts that there is no hole
            self.assertGreater(h.min(), -.5, shape)
        both = [formations.foundation(q, "desert", 1, f) for q, f in (("halfa", "r1a"), ("halfb", "c2a"))]
        self.assertGreater(tiles.heights(both).min(), -.5)

    def test_the_ground_of_a_wall_faces_up_and_is_not_stretched(self):
        for biome in ("desert", "forest"):
            for shape, front in [(s, None) for s in ("side", "hill", "dip", "notch", "saddle", "plug")] + [(s, f) for s in ("side", "halfa", "halfb") for f in ("r1a", "c1b", "c3a")]:
                p = formations.foundation(shape, biome, 1, front)
                a, b, c = (p.P[p.I[:, k]] for k in range(3))
                ua, ub, uc = (p.UV[p.I[:, k]] for k in range(3))
                f = np.cross(b - a, c - a)
                self.assertGreater((f[:, 2] > -1e-6).mean(), .97, (shape, front))
                self.assertTrue(np.isfinite(p.N).all() and np.isfinite(p.UV).all(), (shape, front))
                area = np.linalg.norm(f, axis=1) / 2
                d, e = ub - ua, uc - ua
                painted = np.abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]) / 2 * 24 * 24
                big = area > .4  # (the creases of a plug, with ground all round it, lie under its rocks)
                if shape in ("halfa", "halfb"):     # (and so does the corner of rock, where all of the slope comes together)
                    big &= np.hypot(a[:, 0] + 12, a[:, 1] + 12) > 11
                self.assertLess(np.quantile(area[big] / np.maximum(painted[big], 1e-6), .80 if shape in ("plug", "saddle", "notch") else .90), 1.7, (biome, shape, front))


class Cliffs(unittest.TestCase):
    def test_hardly_any_bare_ground_shows_between_the_rocks_of_a_cliff(self):
        r = np.random.default_rng(3)
        ball = r.normal(size=(300, 3))
        ball *= 4 / np.linalg.norm(ball, axis=1, keepdims=True)
        before, formations.points = formations.points, lambda unit: ball * (1, .8, 1.1)
        try:
            for biome, least in (("desert", .93), ("snow", .93), ("lava", .93)):
                for shape in ("side", "hill", "dip"):
                    for rise in (1, 2, 3):
                        h = tiles.heights(tiles.tile(shape, "cliff", "cliff", rise, biome, 1))
                        units = formations.face(shape, "cliff", "cliff", rise, biome, 1, h)
                        self.assertGreater(formations.Cover(shape, rise * tiles.STEP).add(units).share(), least, (biome, shape, rise))
                        self.assertLess(len(units), 26 + 14 * rise, (biome, shape, rise))
        finally:
            formations.points = before


class Trees(unittest.TestCase):
    def test_a_crown_has_a_side_to_be_seen_from_below(self):
        disc = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, .2], [-1, 1, .2]])
        formations.points = lambda unit: disc
        site = formations.Site(np.random.default_rng(1), lambda x, y: 0.0)
        site.put(formations.K("oak", 2, 2, 1, .1, 0), 0, 0)
        crowns = [u for u in site.units if u["unit"] == "#" + formations.LEAVES]
        up = [formations.turned(np.array([[0, 0, 1.0]]), u["rot"])[0, 2] for u in crowns]
        self.assertEqual(sum(z > .9 for z in up), sum(z < -.9 for z in up))
        self.assertGreater(len(crowns), 6)
        for u in crowns:
            self.assertGreater(min(u["scale"]), 0)


def slope(shape, a, b, rise, biome, v):
    return [city.slope(shape, a, b, rise, v)["ground"]] if biome == "city" else tiles.tile(shape, a, b, rise, biome, v)


class Slopes(unittest.TestCase):
    def test_borders_meet_and_ramps_can_be_walked_and_are_not_flat(self):
        for biome in list(tiles.STYLE) + ["city"]:
            line = {k: tiles.heights(slope("side", k, k, 1, biome, 1))[0] for k in ("ramp", "cliff")}
            for shape, a, b, rise, variants in tiles.catalogue():
                if rise > 1:
                    continue
                for v in range(1, variants + 1):
                    h = tiles.heights(slope(shape, a, b, rise, biome, v))
                    # The two crossed borders, from the low end to the high one, and the level ones.
                    first, last = {"side": (h[0], h[-1]), "hill": (h[::-1, 0], h[0, ::-1]), "dip": (h[:, 0], h[0])}[shape]
                    np.testing.assert_allclose(first, line[a], atol=.12, err_msg=str((biome, shape, a, b, v)))
                    np.testing.assert_allclose(last, line[b], atol=.12, err_msg=str((biome, shape, a, b, v)))
                    for level in {"side": (h[:, 0], h[:, -1]), "hill": (h[-1], h[:, -1]), "dip": (h[-1], h[:, -1])}[shape]:
                        self.assertLess(np.ptp(level), .05)
                    gx, gy = np.gradient(h, 2.0)
                    steep = np.hypot(gx, gy)
                    if a == b == "ramp":
                        self.assertLess(steep.max(), .80, (biome, shape, v))
                        if shape == "side" and biome != "city":
                            self.assertGreater(np.abs(h - h.mean(0)).max(), .6, "it rolls")
                    elif shape == "side" and a != b:  # the way up beside the ramp's border
                        self.assertLess((steep[:3] if a == "ramp" else steep[-3:]).max(), .80, (biome, shape, a, b))


def rays(p, start, way, culled=False):
    """Where rays first meet the faces of a mesh and how each lies to them: (metres, share it faces the ray).
    culled: go on through faces seen from behind, as the game draws them."""
    T = p.P[np.vstack([t for _, t in p.batches])]
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    n = np.cross(e1, e2)
    far, face = [], []
    for o, d in zip(start, way):
        det = -(n @ d)
        ok = det > 1e-9 if culled else np.abs(det) > 1e-9
        ao = o - T[:, 0]
        dao = np.cross(ao, d)
        with np.errstate(divide="ignore", invalid="ignore"):
            u, v, t = (e2 * dao).sum(1) / det, -(e1 * dao).sum(1) / det, (ao * n).sum(1) / det
            hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 1e-4)
        k = np.where(hit, t, np.inf).argmin()
        far.append(t[k] if hit.any() else np.inf)
        face.append(det[k] if hit.any() else 0)
    return np.array(far), np.array(face)


class City(unittest.TestCase):
    def closed(self, p, start, way, what):
        far, face = rays(p, np.array(start, float), np.array(way, float))
        self.assertTrue(np.isfinite(far).all(), f"{what}: a gap at {np.array(start)[~np.isfinite(far)][:3]}")
        self.assertGreater(face.min(), 0, f"{what}: seen from behind at {np.array(start)[face <= 0][:3]}")

    def test_towers_have_no_gaps_and_are_seen_from_outside(self):
        r = np.random.default_rng(1)
        for k, (w, d, h) in enumerate(buildings.TOWERS):
            for base in (True, False):
                p = buildings.tower(k + 1, w, d, h, base)[0].part()
                a, z = r.uniform(0, 2 * np.pi, 160), r.uniform(.3, h - 9, 160)
                out = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
                self.closed(p, out * 40 + np.stack([0 * a, 0 * a, z], 1), -out, (k, base))
                x, y = r.uniform(-.3, .3, (2, 60)) * [[w], [d]]
                self.closed(p, np.stack([x, y, 0 * x + 200], 1), [(0, 0, -1)] * 60, (k, "from above"))
                self.assertLess(np.abs(p.P[:, :2]).max(), max(w, d) / 2 + 1, "within its place")
                self.assertGreater(p.P[:, 2].max(), h - 9)

    def test_the_blocks_round_a_city_close_it_from_border_to_border(self):
        r = np.random.default_rng(2)
        ways = {"side": [((-12, -12), (12, -12), (0, 1))], "halfa": [((12, -12), (12, 12), (-1, 0))], "halfb": [((-12, 12), (12, 12), (0, -1))],
                "hill": [((12, -12), (12, 6), (-1, 0)), ((-12, 12), (6, 12), (0, -1))], "plug": [((-9, -12), (9, -12), (0, 1)), ((12, -9), (12, 9), (-1, 0))],
                "dip": [((-12, -12), (-12, -12), (1, .4)), ((-12, -12), (-12, -12), (.4, 1))], "notch": [((-12, -12), (-12, -12), (1, .6))], "saddle": [((12, -12), (12, -12), (-1, .7))]}
        for shape, count in tiles.WALLS:
            for v in range(1, count + 1):
                p = buildings.block(shape, v)[0].part()
                for a, b, d in ways[shape]:
                    t, z = r.uniform(.002, .998, 80), r.uniform(-30, 13, 80)
                    if shape in ("halfa", "halfb"):     # the other half is behind its first metres
                        t = r.uniform(.002, .82, 80)
                    at = np.array(a) + t[:, None] * (np.array(b) - np.array(a))
                    self.closed(p, np.column_stack([at, z]), [(*d, 0)] * 80, (shape, v))
                self.assertLess(np.abs(p.P[:, :2]).max(), 12.8, "only its trim reaches past its cell")

    def test_a_block_has_windows_on_every_level_the_ground_beside_it_can_have(self):
        for v in (1, 2, 3):
            shell, signs, _ = buildings.block("side", v)
            glass = np.vstack([k.P[t].mean(1) for k in (shell.part(),) for q, t in k.batches if q == buildings.GLASS])
            for low in (-30, -20, -10, 0):
                self.assertGreaterEqual(((glass[:, 2] > low) & (glass[:, 2] < low + 10)).sum(), 8, (v, low))

    def test_strips_of_a_front_lie_as_on_the_buildings_of_the_game(self):
        """A panel of a band is about 1.65 m long and shows the upper fifth of its texture, upside down."""
        s = buildings.Shell()
        buildings.sweep(s, [(0, 0), (10, 0)], False, [(0, 0, "band"), (0, .58, "wall"), (0, 2.25, None)])
        p = s.part()
        band, wall = p.UV[:4], p.UV[4:]
        np.testing.assert_allclose(band, [(0, -.004), (6, -.004), (6, .209), (0, .209)], atol=1e-6)
        np.testing.assert_allclose(wall, [(0, .994), (6, .994), (6, -.008), (0, -.008)], atol=1e-6)
        self.assertTrue((p.N[:, 1] < -.99).all(), "seen from the right of its way")

    def test_signs_hang_on_the_fronts(self):
        for v in range(1, 6):
            shell, signs, _ = buildings.block("side", v)
            for unit, pos, turn, scale in signs:
                self.assertIn(unit, [q[0] for q in buildings.SIGNS.values()])
                self.assertLess(pos[1], -5)
                self.assertAlmostEqual(abs(turn), 0, places=5)
                self.assertGreater(pos[2], 3)

    def test_the_pavement_meets_the_ground_beside_it_and_the_cell_is_solid(self):
        g = np.linspace(-11.99, 11.99, 13)
        for shape, count in tiles.WALLS:
            if shape not in ("halfa", "halfb"):
                self.assertGreater(tiles.heights([city.pavement(shape)]).min(), -.01, shape)
        for front in [f"{k}{n}{d}" for k, n in (("r", 1), ("c", 1), ("c", 2), ("c", 3)) for d in "ab"]:
            kind = {"r": "ramp", "c": "cliff"}[front[0]]
            want = tiles.heights([city.slope("side", kind, kind, int(front[1]), 1)["ground"]])[0]
            want = want if front[2] == "a" else want[::-1]
            h = tiles.heights([city.pavement("side", front)])
            np.testing.assert_allclose(h[:, 0], want, atol=.12, err_msg=front)
            both = tiles.heights([city.pavement("halfa", front), city.pavement("halfb", front)])
            np.testing.assert_allclose(both[-1], want, atol=.12, err_msg=front)
            np.testing.assert_allclose(both[:, -1], want, atol=.12, err_msg=front)
            self.assertGreater(h[:, 3:].min(), 20, "nobody walks into the buildings")

    def test_slopes_follow_the_ramp_that_is_walked_and_all_faces_show(self):
        for shape, a, b, rise, variants in tiles.catalogue():
            for v in range(1, variants + 1):
                q = city.slope(shape, a, b, rise, v)
                p = q["ground"]
                r = np.random.default_rng(3)
                x, y = r.uniform(-11.9, 11.9, (2, 200))
                parts = [q[k] for k in ("ground", "lawn", "top") if q[k]]
                seen = np.min([rays(k, np.stack([x, y, 0 * x + 60], 1), [(0, 0, -1)] * 200)[0] for k in parts], 0)
                self.assertTrue(np.isfinite(seen).all(), (shape, a, b, rise, "a gap in the ground"))
                solid = tiles.Part(p.solid[0], None, None, None, p.solid[1], None)
                solid.batches = [("", p.solid[1])]
                felt = rays(solid, np.stack([x, y, 0 * x + 60], 1), [(0, 0, -1)] * 200)[0]
                self.assertGreater((np.abs(seen - felt) < .5).mean(), .97, (shape, a, b, rise))
                for k in parts:
                    for _, t in k.batches:
                        n = np.cross(k.P[t[:, 1]] - k.P[t[:, 0]], k.P[t[:, 2]] - k.P[t[:, 0]])
                        self.assertGreater(n[:, 2].min(), -1e-6, (shape, a, b, rise))
                if q["front"]:
                    self.assertGreater(q["front"].P[:, 2].max(), 10 * rise)

    def test_who_stands_before_a_slope_sees_it(self):
        r = np.random.default_rng(4)
        for shape, a, b, rise, variants in tiles.catalogue():
            for half, kind in ((0, a), (1, b)):
                for v in range(1, variants + 1) if kind == "ramp" else ():
                    plan, q = city.Plan(shape), city.slope(shape, a, b, rise, v)
                    s, w = r.uniform(half / 2 + .02, half / 2 + .48, 200), r.uniform(1, 22, 200)
                    foot, up = plan.at(s, w), plan.at(s, w + .5) - plan.at(s, w)
                    up /= np.linalg.norm(up, axis=1, keepdims=True)
                    way = np.column_stack([up, np.full(200, -.1)])
                    start = np.column_stack([foot, tiles.ramp(w, tiles.STEP) + .4]) - way * .9
                    both = city.joined([q["ground"], q["lawn"]])
                    self.closed(both, start, way, (shape, a, b, rise, v, "slope"))

    def test_slopes_are_lawns_and_only_straight_ones_have_stairs(self):
        r = np.random.default_rng(5)
        for shape, a, b, rise, variants in tiles.catalogue():
            for v in range(1, variants + 1):
                q = city.slope(shape, a, b, rise, v)
                if "ramp" not in (a, b):
                    self.assertIsNone(q["lawn"])
                    continue
                s, w = r.uniform(.03, .47, 300) + (0 if a == "ramp" else .5), r.uniform(2, 22, 300)
                at = np.column_stack([city.Plan(shape).at(s, w), 0 * w + 60])
                down = [(0, 0, -1)] * 300
                grass = rays(q["lawn"], at, down)[0] < rays(q["ground"], at, down)[0]
                self.assertGreater(grass.mean(), .30 if shape == "side" and a == b else .85, (shape, a, b, v))
                if shape == "side" and a == b:
                    self.assertLess(grass.mean(), .85, (shape, v, "its stairs"))

    def test_lawns_meet_from_piece_to_piece(self):
        """Their picture is a painted park: only its plain middle is used, folded back at its ends."""
        line = None
        for shape, a, b, rise, variants in tiles.catalogue():
            for v in range(1, variants + 1):
                p = city.slope(shape, a, b, rise, v)["lawn"]
                if not p:
                    continue
                self.assertGreater(p.UV.min(), .30)
                self.assertLess(p.UV.max(), .70)
                for k, kind in ((0., a), (1., b)):
                    if kind != "ramp":
                        continue
                    w = np.linspace(2, 22, 41)
                    want = city.Plan(shape).at(k, w)
                    near = np.array([np.linalg.norm(p.P[:, :2] - q, axis=1).argsort()[:12] for q in want])
                    on = [n[np.abs(np.linalg.norm(p.P[n, :2] - q, axis=1)) < 1e-6] for n, q in zip(near, want)]
                    here = {round(float(x), 2): (p.P[n[0], 2], *p.UV[n[0]]) for x, n in zip(w, on) if len(n)}
                    self.assertGreater(len(here), 8, (shape, a, b, v))
                    line = line or here
                    for x, q in here.items():
                        np.testing.assert_allclose(q, line[x], atol=1e-3, err_msg=str((shape, a, b, v, x)))

    def test_no_light_comes_through_where_pieces_meet(self):
        """Under the first centimetres of its neighbours a piece goes on, a little lower."""
        t = np.linspace(-11.8, 11.8, 60)
        for shape, a, b, rise, variants in tiles.catalogue():
            q = city.slope(shape, a, b, rise, 1)
            p = city.joined([q[k] for k in ("ground", "top") if q[k]])
            h = tiles.heights([q["ground"]])
            for axis, end in ((0, -1), (0, 1), (1, -1), (1, 1)):
                at = np.zeros((60, 3))
                at[:, axis], at[:, 1 - axis], at[:, 2] = end * 12.12, t, 60
                line = h[0 if end < 0 else -1] if axis == 0 else h[:, 0 if end < 0 else -1]
                z = 60 - rays(p, at, [(0, 0, -1)] * 60)[0]
                under = np.interp(t, np.linspace(-12, 12, 13), line) - z
                ok = (under > .01) & (under < .35) if np.ptp(line) else (under > .01) & (under < .12)
                self.assertGreater(ok.mean(), .85 if np.ptp(line) else .99, (shape, a, b, rise, axis, end))

    def test_a_front_has_a_dark_wall_behind_it(self):
        """What the eye finds in the hairline between two faces is not the sky."""
        r = np.random.default_rng(6)
        for v in (1, 2, 3):
            p = buildings.block("side", v)[0].part()
            x, z = r.uniform(-11.99, 11.99, 120), r.uniform(-30, 8, 120)
            far, _ = rays(p, np.column_stack([x, 0 * x - 20, z]), np.array([(0, 1.0, 0)] * 120))
            behind = rays(p, np.column_stack([x, far - 20 + .4, z]), np.array([(0, 1.0, 0)] * 120), culled=True)[0]
            self.assertLess(behind.max(), 4, ("side", v))
        w, d, h = buildings.TOWERS[3]
        p, a, z = buildings.tower(4, w, d, h, False)[0].part(), r.uniform(0, 2 * np.pi, 120), r.uniform(1, h * .3, 120)
        out = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
        far, _ = rays(p, out * 40 + np.stack([0 * a, 0 * a, z], 1), -out)
        behind = rays(p, out * (40 - far - .4)[:, None] + np.stack([0 * a, 0 * a, z], 1), -out, culled=True)[0]
        self.assertLess(behind.max(), 4, "tower")

    def test_the_sides_of_a_block_go_down_as_far_as_its_front(self):
        r = np.random.default_rng(7)
        for shape in ("side", "dip", "hill", "saddle"):
            p = buildings.block(shape, 1)[0].part()
            y, z = (r.uniform(-7, 11.9, 80) if shape in ("side", "dip") else r.uniform(-11.9, 7, 80)), r.uniform(-30, 14, 80)
            if shape in ("side", "hill"):
                self.closed(p, np.column_stack([0 * y - 14, y, z]), [(1, 0, 0)] * 80, shape)
            if shape in ("side", "dip"):
                self.closed(p, np.column_stack([0 * y + 14, y, z]), [(-1, 0, 0)] * 80, shape)


class Roads(unittest.TestCase):
    def test_a_road_ends_level_with_the_ground_beside_it(self):
        for name, style, seed, up in roads.catalogue():
            p = roads.street(style, seed, up) if style else roads.crossing(seed)
            h = tiles.heights([p])
            want = tiles.heights(slope("side", "ramp", "ramp", 1, "city", 1)) if up else np.zeros((13, 13))
            np.testing.assert_allclose(h[0], want[0], atol=.05, err_msg=name)
            np.testing.assert_allclose(h[-1], want[-1], atol=.05, err_msg=name)
            self.assertLess(np.abs(h - want).max(), 1.0, name)
            self.assertEqual({k for k, _ in p.batches} - {roads.ROAD, roads.SMOOTH, roads.PAINT}, set())
            for k, t in p.batches:                      # all of it seen from above
                f = np.cross(p.P[t[:, 1]] - p.P[t[:, 0]], p.P[t[:, 2]] - p.P[t[:, 0]])
                self.assertGreater(f[:, 2].min(), -1e-6, (name, k))
            self.assertGreater((p.N[:, 2] > .5).mean(), .7, name)


if __name__ == "__main__":
    unittest.main()
