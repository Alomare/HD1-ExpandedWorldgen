"""Builds the land pieces: python tools/terrain/build.py [biome]...
Writes res/land/* (units and levels), src/landdata.lua (which pieces there are, and the
height of the ground over each) and the resources of obsidian.json."""
import json
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import buildings
import city
import formations
import fringe
import gamefiles
import levelw
import roads
import swells
import volcano
import tiles
import unitw
from hashing import murmur64

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "res/land"
OWN = "expandedworldgen/"
FACTIONS = ("bugs", "cyborgs", "illuminates")
# The game's ground library of each planet type, the slot its pieces take, and what its layers sound like.
GROUND = {
    "desert": ("587df678e2e644f2", "sand_dark_cliffs", ("sand", "gravel", "stone", "grass")),
    "snow": ("1379d7514fdbef32", "snow_dark_ice_icewalls", ("snow_deep", "snow_deep", "ice", "stone")),
    "lava": ("f7f2c3466fa2fe87", "m_grass_gravel_cliff", ("grass_green", "gravel", "stone", "stone")),
    "forest": ("a73f678e2726a779", "m_grasssmooth_grassrough_dirt", ("grass_green", "grass_green", "stone", "stone")),
    "city": ("eda100528c8e0681", "m_city_roads", ("concrete",) * 4),
}
# Props of the game that dress the slopes: (unit, room it needs, scales, how often, where: foot of a cliff,
# ramp, top or any).
DRESS = {
    "desert": [("59bd0fae707aeaba", 1.4, (.8, 1.6), 5, "foot"), ("b3f0df335d616d11", 3.2, (.5, .9), 2, "foot"),
               ("9d167b46de7be3e7", .8, (.8, 1.2), 3, "any"), ("49b8d39669ddb09c", .6, (.9, 1.3), 4, "any"), ("b89123f4e0583130", .6, (.9, 1.3), 4, "any")],
    "snow": [("56be379b33bac763", 1.4, (.8, 1.5), 4, "foot"), ("776305d508f8fe55", 1.4, (.8, 1.5), 3, "foot"), ("af71a201c9bf5a55", 1.4, (.8, 1.5), 3, "foot"),
             ("fa412fd849dfcf79", 1.6, (.9, 1.5), 3, "any"), ("bedab6a255b72f9b", 1.6, (.9, 1.5), 3, "any")],
    "lava": [("08a5e3f38d5504e6", 1.4, (.7, 1.4), 5, "foot"), ("8bfa4e071ed8e2e8", 1.6, (.7, 1.2), 3, "foot"),
             ("0e79f7a3c8ed78f4", .6, (.9, 1.3), 5, "any"), ("96e2eeaddde8e11c", .6, (.9, 1.3), 5, "any"), ("1ed9dfbe0e554ed7", 1.5, (.9, 1.5), 2, "top")],
    "forest": [("1024828f5809d2f8", 1.4, (.8, 1.5), 4, "foot"), ("fe6765a797c39ef4", 1.0, (.9, 1.4), 5, "any"), ("35e06b87f1cba585", 1.0, (.9, 1.4), 4, "any"),
               ("0506856d0dfb98db", 1.0, (.9, 1.4), 4, "any"), ("2568422dc764223a", .6, (.9, 1.3), 4, "any"), ("21eaf693322db7c6", 1.6, (.9, 1.6), 3, "top")],
}
SHORT = {"ramp": "r", "cliff": "c"}


class Out:
    def __init__(self):
        self.resources, self.bytes = [], 0

    def put(self, kind, biome, name, data):
        file = f"{biome}_{name}.{kind}"
        (OUT / file).write_bytes(data)
        self.bytes += len(data)
        for f in FACTIONS:
            self.resources.append({"type": kind, "name": f"{OWN}{biome}/{name}", "bundle": "%016x" % murmur64(f"env_{biome}/{f}"), "data": f"res/land/{file}"})


def unit(biome, part, shadow, node=unitw.GROUND):
    library, slot, names = GROUND[biome]
    return unitw.unit(part.P, part.N, part.UV, part.C, getattr(part, "batches", None) or [(slot, part.I)], int(library, 16), solid=part.solid, names=names, shadow=shadow, node=node)


def shell(part, library, like=None, node=unitw.ROCK):
    """A part of a building (city.py), drawn only. like: the part it is hidden together with (src/sight.lua)."""
    q = like or part
    return unitw.unit(part.P, part.N, part.UV, None, part.batches, library, solid=False, shadow=library == buildings.LIBRARY, node=node, extent=(q.P.min(0), q.P.max(0)))


def dress(biome, shape, a, b, rise, h, seed):
    """Props of the game on a piece: rubble at the foot of cliffs, plants and stones on ramps and tops."""
    r = np.random.default_rng(seed)
    kinds, out, taken = DRESS[biome], [], []
    n = h.shape[0] - 1
    step = tiles.CELL / n
    gx, gy = np.gradient(h, step)
    steep = np.degrees(np.arctan(np.hypot(gx, gy)))
    want = int(r.integers(5, 9))
    weights = np.array([k[3] for k in kinds], float)
    for _ in range(120):
        if len(out) >= want:
            break
        name, room, scale, _, where = kinds[r.choice(len(kinds), p=weights / weights.sum())]
        x, y = r.uniform(-11, 11, 2)
        i, j = int(round((x + 12) / step)), int(round((y + 12) / step))
        z, s = h[i, j], steep[i, j]
        i0, i1, j0, j1 = max(i - 2, 0), i + 3, max(j - 2, 0), j + 3
        beside = steep[i0:i1, j0:j1].max() > 50 and z < h[i0:i1, j0:j1].max() - 3
        if s > 34 or (where == "foot") != bool(beside) or (where == "top" and z < rise * tiles.STEP - 1):
            continue
        if any((x - q[0]) ** 2 + (y - q[1]) ** 2 < (room + q[2]) ** 2 for q in taken):
            continue
        taken.append((x, y, room))
        k, t = r.uniform(*scale), r.uniform(0, 2 * np.pi)
        fx, fy = (x + 12) / step - i, (y + 12) / step - j
        out.append(dict(unit="#" + name, pos=(x, y, float(z + fx * step * gx[i, j] + fy * step * gy[i, j]) - .12), rot=(0, 0, np.sin(t / 2), np.cos(t / 2)), scale=k))
    return out


def packed(h):
    """A height grid as text: two letters a height, in steps of 2 cm from -5 m."""
    v = np.clip(np.round((h.ravel() + 5) * 50), 0, 6399).astype(int)
    return "".join(chr(35 + n // 80) + chr(35 + n % 80) for n in v).replace("\\", "\x7f")


FRONTS = [f"{k}{n}{d}" for k, n in (("r", 1), ("c", 1), ("c", 2), ("c", 3)) for d in "ab"]    # formations.front_of


def metropolis(out, data):
    """The pieces of a city (city.py, buildings.py, roads.py)."""
    here = lambda name, pos=(0, 0, 0), **more: dict(unit=f"{OWN}city/{name}", pos=pos, **more)
    made = {}

    def building(name, body, signs, node=unitw.ROCK):
        """The unit of a building, and the signs of the game on its fronts."""
        made[name] = signs
        out.put("unit", "city", name + "w", shell(body, buildings.LIBRARY, node=node))

    def stand(name, x=0.0, y=0.0, z=0.0, turn=0, wide=1.0):
        a = turn * np.pi / 2
        c, s, about = float(np.cos(a)), float(np.sin(a)), lambda t: (0, 0, float(np.sin(t / 2)), float(np.cos(t / 2)))
        return [here(name + "w", (x, y, z), rot=about(a), scale=(wide, wide, 1.0))] + [
            dict(unit="#" + unit, pos=(x + wide * (c * p[0] - s * p[1]), y + wide * (s * p[0] + c * p[1]), z + p[2]), rot=about(a + t), scale=(wide * k, wide * k, k)) for unit, p, t, k in made[name]]
    for shape, a, b, rise, variants in tiles.catalogue():
        for v in range(1, variants + 1):
            name = f"{shape}_{SHORT[a]}{SHORT[b]}{rise}_{v}"
            q = city.slope(shape, a, b, rise, v)
            out.put("unit", "city", name + "a", unit("city", q["ground"], False))
            units = [here(name + "a")]
            if q["lawn"]:
                q["lawn"].solid = False
                out.put("unit", "city", name + "g", shell(q["lawn"], city.LAWN, node=unitw.GROUND))
                units.append(here(name + "g"))
            if q["top"]:
                q["top"].solid = False
                out.put("unit", "city", name + "b", unit("city", q["top"], True, unitw.TOP))
                building(name, q["front"], q["signs"], unitw.TOP)
                units += [here(name + "b")] + stand(name)
            out.put("level", "city", name, levelw.level(units + city.dress(shape, a, b, rise, v)))
            data.append(f'\t["city/{name}"] = "{packed(tiles.heights([q["ground"]]))}",')
    for name, style, v, up in roads.catalogue():
        part = roads.street(style, v, up) if style else roads.crossing(v)
        out.put("unit", "city", name + "u", unit("city", part, False))
        out.put("level", "city", name, levelw.level([here(name + "u")] + (roads.dress(style, v, up) if style else roads.corners(v))))
        if up:  # the road without its kerbs
            data.append(f'\t["city/{name}"] = "{packed(tiles.heights([city.slope("side", "ramp", "ramp", 1, 1)["ground"]]))}",')
    for k, (wide, deep, high) in enumerate(buildings.TOWERS):
        walls, signs = buildings.tower(k + 1, wide, deep, high, False)
        building(f"tower_{k}", walls.part(), signs)
    for shape, variants in tiles.WALLS:
        fronts = [None] + (FRONTS if shape in ("side", "halfa", "halfb") else [])
        for front in fronts:
            out.put("unit", "city", f"pavement_{shape}{'_' + front if front else ''}", unit("city", city.pavement(shape, front), False))
            if front and front[0] == "c":
                walls, signs = city.joint(shape, front)
                building(f"joint_{shape}_{front}", walls.part(), signs)
        for v in range(1, variants + 1):
            walls, signs, roofs = buildings.block(shape, v)
            building(f"block_{shape}_{v}", walls.part(), signs)
            over = buildings.skyline(shape, v, roofs)
            for front in fronts:
                if front and v > tiles.FRONTS:
                    continue
                up = int(front[1]) * tiles.STEP if front else 0
                units = [here(f"pavement_{shape}{'_' + front if front else ''}")] + stand(f"block_{shape}_{v}", z=up)
                if front and front[0] == "c":
                    units += stand(f"joint_{shape}_{front}")
                for n, x, y, z, turn, small in over:
                    units += stand(f"tower_{n}", x, y, z + up, turn, small)
                out.put("level", "city", f"wall_{shape}_{front + '_' if front else ''}{v}", levelw.level(units + (city.street(shape, v) if not front else [])))
    for k, (radius, high) in enumerate(tiles.PILLARS):
        out.put("unit", "city", f"pillar_{k + 1}u", unit("city", city.plinth(radius), False))
        units = [here(f"pillar_{k + 1}u")]
        for j, (x, y, wide, deep, share) in enumerate(city.plot(radius)):
            walls, signs = buildings.tower(20 + 7 * k + 3 * j, wide, deep, high * share)
            building(f"pillar_{k + 1}_{j}", walls.part(), signs)
            units += stand(f"pillar_{k + 1}_{j}", x, y, .1)
        out.put("level", "city", f"pillar_{k + 1}", levelw.level(units))


def make(biome):
    """Writes the pieces of a planet type: (resources, their bytes, lines of landdata)."""
    formations.points = gamefiles.points
    out, data = Out(), []

    def wall(biome, shape, front, v):
        name = f"wall_{shape}_{front + '_' if front else ''}{v}"
        out.put("unit", biome, name + "u", unit(biome, formations.foundation(shape, biome, v, front), False))
        out.put("level", biome, name, levelw.level([dict(unit=f"{OWN}{biome}/{name}u", pos=(0, 0, 0))] + formations.wall(shape, biome, v, front)))
    for f in OUT.glob(f"{biome}_*"):
        f.unlink()
    if biome == "city":
        metropolis(out, data)
    else:
        for shape, a, b, rise, variants in tiles.catalogue():
            name = f"{shape}_{SHORT[a]}{SHORT[b]}{rise}"
            for v in range(1, variants + 1):
                parts = tiles.tile(shape, a, b, rise, biome, v)
                h = tiles.heights(parts)
                units = []
                for k, p in enumerate(parts):
                    out.put("unit", biome, f"{name}_{v}{'ab'[k]}", unit(biome, p, k > 0, unitw.TOP if k else unitw.GROUND))
                    units.append(dict(unit=f"{OWN}{biome}/{name}_{v}{'ab'[k]}", pos=(0, 0, 0)))
                units += formations.face(shape, a, b, rise, biome, v, h)
                units += dress(biome, shape, a, b, rise, h, sum(map(ord, biome + name)) * 10 + v)
                out.put("level", biome, f"{name}_{v}", levelw.level(units))
                data.append(f'\t["{biome}/{name}_{v}"] = "{packed(h)}",')
        dressed = {}
        for name, wide, v, number in swells.catalogue(biome):
            part, h = swells.cell(biome, wide, v, number)
            if (wide, v) not in dressed:
                dressed[wide, v] = swells.dress(biome, wide, v)
            out.put("unit", biome, name + "u", unit(biome, part, False))
            units = [dict(unit=f"{OWN}{biome}/{name}u", pos=(0, 0, 0))]
            pools = swells.lava(wide, v) if biome == "lava" else ()
            melt = volcano.sheet(pools, *swells.place(wide, number)[2:]) if pools else None
            if melt:
                out.put("unit", biome, name + "l", unitw.unit(melt.P, melt.N, melt.UV, melt.C, [(volcano.SLOT, melt.I)], volcano.LIBRARY, solid=False))
                units.append(dict(unit=f"{OWN}{biome}/{name}l", pos=(0, 0, 0)))
            out.put("level", biome, name, levelw.level(units + dressed[wide, v].get(number, [])))
            data.append(f'\t["{biome}/{name}"] = "{packed(h)}",')
        for name, part in fringe.catalogue():
            out.put("unit", biome, name + "u", unit(biome, part, False))
            out.put("level", biome, name, levelw.level([dict(unit=f"{OWN}{biome}/{name}u", pos=(0, 0, 0))]))
        for shape, variants in tiles.WALLS:
            for v in range(1, variants + 1):
                wall(biome, shape, None, v)
        for front in FRONTS:
            for shape in ("side", "halfa", "halfb"):
                for v in range(1, tiles.FRONTS + 1):
                    wall(biome, shape, front, v)
        for k, (radius, high) in enumerate(tiles.PILLARS):
            out.put("unit", biome, f"pillar_{k + 1}u", unit(biome, formations.base(biome, k + 1, radius), False))
            out.put("level", biome, f"pillar_{k + 1}", levelw.level([dict(unit=f"{OWN}{biome}/pillar_{k + 1}u", pos=(0, 0, 0))] + formations.pillar(biome, k + 1, radius, high)))
    return out.resources, out.bytes, data


def main(biomes):
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(len(biomes)) as pool:
        made = list(pool.map(make, biomes))
    resources, data = [r for m in made for r in m[0]], [d for m in made for d in m[2]]
    data.append("\twalls = { " + ", ".join(f"{n} = {v}" for n, v in tiles.WALLS) + " },")
    data.append(f"\tfronts = {tiles.FRONTS},\n\troads = {roads.COUNT},")
    data.append("\tpillars = { " + ", ".join("{ %g, %g }" % q for q in tiles.PILLARS) + " },")
    data.append(f"\tfringe = {{ strips = {fringe.STRIPS}, patches = {{ " + ", ".join("%g" % r for r in fringe.PATCHES) + f" }}, variants = {fringe.VARIANTS}, rise = {{ " + ", ".join("%.2f" % formations.scree(w) for w in range(9)) + " } },")
    kinds = "{ " + ", ".join(str(n) for _, n in sorted(swells.COUNT.items())) + " }"
    data.append("\tswells = { " + ", ".join(f"{b} = {kinds}" for b in biomes if b in swells.FORM) + " },")
    if "lava" in biomes:        # { [cells wide] = { of each crater: { x, y, radius, height, ... } about its middle } }
        data.append("\tlava = { " + ", ".join(f"[{w}] = {{ " + ", ".join("{ " + ", ".join("%.4g" % q for pool in swells.lava(w, v) for q in pool) + " }" for v in range(1, n + 1)) + " }" for w, n in swells.COUNT.items() if w > 1) + " },")
    (ROOT / "src/landdata.lua").write_text("-- Made by tools/terrain/build.py: the ground's height over each land piece, on a grid of 2 m.\nreturn {\n" + "\n".join(data) + "\n}\n", encoding="utf-8", newline="\n")
    m = json.loads((ROOT / "obsidian.json").read_text(encoding="utf-8"))
    rest = [r for r in m.get("resources", []) if not r["data"].startswith("res/land/")]
    m["resources"] = rest + resources
    text = json.dumps({k: v for k, v in m.items() if k != "resources"}, indent=2, ensure_ascii=False)
    lines = ",\n".join("    " + json.dumps(r, ensure_ascii=False) for r in m["resources"])
    (ROOT / "obsidian.json").write_text(text[:-2] + ',\n  "resources": [\n' + lines + "\n  ]\n}\n", encoding="utf-8", newline="\n")
    print(len(m["resources"]), "resources,", sum(m[1] for m in made) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1:] or list(GROUND))
