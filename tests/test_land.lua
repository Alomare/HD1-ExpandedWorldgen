-- Levels of ground (src/land.lua): terraces, cliffs and ramps over the cells of a map.
local rng = obsidian.module("src/rng")
local grid = obsidian.module("src/grid")
local land = obsidian.module("src/land")

local T = {}
local function test(name, fn) T[#T + 1] = { name, fn } end
local key, unkey = grid.key, grid.unkey

-- A map of w by h cells with some pieces of the game on it: some with steps cut out of a corner, some with holes.
local function map(w, h, seed)
	local cells, fixed, r = {}, {}, rng.new(seed, "testmap")
	for x = 0, w - 1 do for y = 0, h - 1 do
		local cut = seed % 3 == 1 and x + y < math.floor(w / 2) - 1
		local hole = seed % 3 == 2 and x >= 3 and y >= 3 and x <= 3 + seed % 2 and y <= 3 + math.floor(seed / 2) % 2
		cells[key(x, y)] = not cut and not hole or nil
	end end
	local taken = {}
	for _ = 1, math.floor(w * h / 14) do
		local sx, sy = r:int(1, 3), r:int(1, 2)
		local x, y = r:int(0, w - sx), r:int(0, h - sy)
		local group, free = {}, true
		for dx = 0, sx - 1 do for dy = 0, sy - 1 do
			local k = key(x + dx, y + dy)
			group[#group + 1] = k
			free = free and cells[k] and not taken[k]
		end end
		if free then
			for _, k in ipairs(group) do taken[k] = true end
			fixed[#fixed + 1] = group
		end
	end
	return cells, fixed
end

local function plan(w, h, seed, opts)
	local cells, fixed = map(w, h, seed)
	return land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = opts or { levels = 3, cover = 0.6, ramps = 0.5 } }), cells, fixed
end

local CORNER = { { 0, 0 }, { 1, 0 }, { 1, 1 }, { 0, 1 } }
local function corners(p, k)
	local x, y = unkey(k)
	local out = {}
	for i = 1, 4 do out[i] = p.level(x + CORNER[i][1], y + CORNER[i][2]) end
	return out
end
-- What each shape looks like before it is turned: which corners are high.
local HIGH = { side = { 0, 0, 1, 1 }, hill = { 1, 0, 0, 0 }, dip = { 0, 1, 1, 1 }, saddle = { 1, 0, 1, 0 }, flat = { 0, 0, 0, 0 } }

local function each(fn)
	for seed = 1, 60 do
		local w, h = 8 + seed % 9, 8 + (seed * 7) % 8
		fn(seed, plan(w, h, seed))
	end
end

test("land: every cell is one of the shapes there are pieces for, within the levels the walls cover", function()
	each(function(seed, p, cells)
		for _, k in ipairs(grid.sorted(cells)) do
			local c, t = corners(p, k), p.tiles[k]
			yes(t, "a tile for every cell")
			for i = 1, 4 do
				eq(c[i], t.base + t.rise * HIGH[t.shape][(i - 1 - t.turn) % 4 + 1], "seed " .. seed .. " " .. t.shape .. " corner " .. i)
			end
			yes(t.rise <= 3, "no cliff higher than there are pieces for")
			yes(t.shape ~= "saddle", "no saddle inside the map")
			if t.shape == "flat" then eq(t.rise, 0) else yes(t.rise > 0, "slopes rise") end
		end
		local lo, hi = math.huge, -math.huge
		for _, t in pairs(p.tiles) do lo, hi = math.min(lo, t.base), math.max(hi, t.base + t.rise) end
		eq(p.lowest, lo)
		yes(hi - lo <= land.SPAN, "no wider than the walls are high: " .. lo .. " to " .. hi)
	end)
end)

test("land: a piece of the game stands on one level", function()
	each(function(_, p, _, fixed)
		for _, group in ipairs(fixed) do
			local base = p.tiles[group[1]].base
			for _, k in ipairs(group) do
				eq(p.tiles[k].shape, "flat")
				eq(p.tiles[k].base, base)
			end
		end
	end)
end)

test("land: neighbours agree on what the border between them looks like", function()
	each(function(_, p, cells)
		for k in pairs(cells) do
			local x, y = unkey(k)
			local right, up = p.tiles[key(x + 1, y)], p.tiles[key(x, y + 1)]
			if right then eq(p.border(k, 1), p.border(key(x + 1, y), 3)) end
			if up then eq(p.border(k, 2), p.border(key(x, y + 1), 0)) end
		end
	end)
end)

test("land: only a single step can be a ramp", function()
	each(function(_, p, cells)
		for k in pairs(cells) do
			for s = 0, 3 do
				if p.border(k, s) == "ramp" then eq(p.tiles[k].rise, 1) end
			end
		end
	end)
end)

test("land: every piece of the game can be walked to from every other, never over a cliff", function()
	each(function(_, p, _, fixed)
		for i = 2, #fixed do
			local way = p.path(fixed[1][1], fixed[i][1])
			yes(way, "a way there")
			eq(way[1], fixed[1][1])
			eq(way[#way], fixed[i][1])
			for j = 2, #way do
				local ax, ay = unkey(way[j - 1])
				local bx, by = unkey(way[j])
				eq(math.abs(ax - bx) + math.abs(ay - by), 1, "one cell at a time")
			end
			for _, k in ipairs(way) do
				yes(not p.closed[k], "through open ground")
			end
		end
	end)
end)

test("land: a way over a slope uses a ramp", function()
	each(function(_, p, _, fixed)
		for i = 2, #fixed do
			local way = p.path(fixed[1][1], fixed[i][1])
			for j = 2, #way - 1 do
				local t = p.tiles[way[j]]
				if t.shape == "side" and p.tiles[way[j - 1]].shape == "flat" and p.tiles[way[j + 1]].shape == "flat"
					and p.tiles[way[j - 1]].base ~= p.tiles[way[j + 1]].base then
					yes(t.a == "ramp" or t.b == "ramp", "a ramp on one side at least")
				end
			end
		end
	end)
end)

test("land: the same seed gives the same ground, another seed another", function()
	local function text(p, cells)
		local out = {}
		for _, k in ipairs(grid.sorted(cells)) do
			local t = p.tiles[k]
			out[#out + 1] = t.shape .. t.turn .. t.base .. t.rise .. tostring(t.a) .. tostring(t.b)
		end
		return table.concat(out, " ")
	end
	local a, cells = plan(12, 12, 5)
	eq(text(a, cells), text(plan(12, 12, 5), cells))
	yes(text(a, cells) ~= text(plan(12, 12, 6), cells), "seeds differ")
end)

test("land: maps get real height, and most of it can be reached", function()
	local high, share, open = 0, 0, 0
	local n = 0
	for seed = 1, 40 do
		local p, cells = plan(14, 14, seed)
		local top, raised, count, shut = 0, 0, 0, 0
		for k in pairs(cells) do
			local t = p.tiles[k]
			count = count + 1
			if t.base ~= 0 or t.rise > 0 then raised = raised + 1 end
			if p.closed[k] then shut = shut + 1 else top = math.max(top, t.base) end
		end
		n = n + 1
		if top >= 2 then high = high + 1 end
		share = share + raised / count
		open = open + 1 - shut / count
	end
	yes(share / n > 0.5, "more than half the ground is raised or sloped: " .. share / n)
	yes(high / n > 0.6, "two steps up can be walked to on most maps: " .. high / n)
	yes(open / n > 0.8, "most ground can be reached: " .. open / n)
end)

test("land: no levels asked, flat ground", function()
	local p, cells = plan(10, 10, 3, { levels = 0, cover = 0.6, ramps = 0.5 })
	for k in pairs(cells) do eq(p.tiles[k].shape, "flat"); eq(p.tiles[k].base, 0) end
end)

test("land: walls stand all round the map, their rock wherever no ground is", function()
	each(function(_, p, cells)
		local function touched(cx, cy)
			return cells[key(cx, cy)] or cells[key(cx - 1, cy)] or cells[key(cx, cy - 1)] or cells[key(cx - 1, cy - 1)]
		end
		for _, k in ipairs(grid.sorted(cells)) do
			local x, y = unkey(k)
			for dx = -1, 1 do for dy = -1, 1 do
				local n = key(x + dx, y + dy)
				if not cells[n] then
					local t = p.rim[n]
					yes(t, "a wall beside every cell")
					for i = 1, 4 do
						local rock = not touched(x + dx + CORNER[i][1], y + dy + CORNER[i][2])
						if t.shape == "plug" then eq(rock, false) else eq(HIGH[t.shape][(i - 1 - t.turn) % 4 + 1] == 1, rock) end
					end
				end
			end end
		end
	end)
end)

test("land: rocks stand on level free ground, apart from each other, and leave every piece reachable", function()
	local small, big = 0, 0
	each(function(seed, p, cells, fixed)
		local free = {}
		for k in pairs(cells) do free[k] = true end
		for _, g in ipairs(fixed) do for _, k in ipairs(g) do free[k] = nil end end
		local rocks = land.rocks(p, free, rng.new(seed, "rocks"), { { 7, 20 }, { 9, 30 }, { 10, 45 }, { 23, 60 } }, 6)
		yes(#rocks <= 6)
		for i, r in ipairs(rocks) do
			if r.radius > 12 then big = big + 1 else small = small + 1 end
			for dx = -1, 0 do for dy = -1, 0 do
				local k = key(r.cx + dx, r.cy + dy)
				yes(free[k], "on free ground")
				eq(p.tiles[k].shape, "flat")
				eq(p.tiles[k].base * 10, r.z)
				eq(p.blocked[k] == true, r.radius > 12)
			end end
			for j = 1, i - 1 do yes(math.max(math.abs(rocks[j].cx - r.cx), math.abs(rocks[j].cy - r.cy)) >= 2, "apart") end
		end
		for i = 2, #fixed do yes(p.path(fixed[1][1], fixed[i][1]), "still a way") end
	end)
	yes(small > 50 and big > 15, "rocks: " .. small .. " and " .. big)
end)

test("land: dunes and hills take whole squares of level free ground of one biome", function()
	local wide = {}
	each(function(seed, p, cells, fixed)
		local free, was = {}, {}
		for k in pairs(cells) do free[k] = true end
		for _, g in ipairs(fixed) do for _, k in ipairs(g) do free[k] = nil end end
		for k in pairs(free) do was[k] = true end
		local function biome(k) return unkey(k) < 5 and "desert" or "city" end
		land.swells(p, free, rng.new(seed, "swells"), { desert = { 2, 3, 2 } }, 0.5, biome)
		local squares = {}
		for k in pairs(cells) do
			local w = p.tiles[k].swell
			if w then
				yes(was[k] and not free[k], "on free ground, which it takes")
				eq(p.tiles[k].shape, "flat")
				eq(biome(k), "desert", "only where there are pieces for it")
				yes(w.kind >= 1 and w.kind <= ({ 2, 3, 2 })[w.wide], "a kind that ships")
				local q = squares[w.square] or { n = 0, seen = {}, base = p.tiles[k].base, turn = w.turn }
				squares[w.square] = q
				q.n = q.n + 1
				eq(q.seen[w.number], nil, "each of its cells once")
				q.seen[w.number], q.wide = true, w.wide
				eq(q.base, p.tiles[k].base)
				eq(q.turn, w.turn)
			end
		end
		for _, q in pairs(squares) do
			eq(q.n, q.wide * q.wide, "a whole square")
			wide[q.wide] = (wide[q.wide] or 0) + 1
		end
	end)
	yes((wide[1] or 0) > 5 and (wide[2] or 0) > 20 and (wide[3] or 0) > 3, "of every width: " .. tostring(wide[1]) .. " " .. tostring(wide[2]) .. " " .. tostring(wide[3]))
end)

test("land: room is kept for the widest dunes, hills and craters before the ground is raised", function()
	local maps, wide = 0, 0
	for seed = 1, 60 do
		local w, h = 12 + seed % 5, 12 + (seed * 7) % 6
		local cells, fixed = map(w, h, seed)
		local free = {}
		for k in pairs(cells) do free[k] = true end
		for _, g in ipairs(fixed) do for _, k in ipairs(g) do free[k] = nil end end
		local function biome(k) return unkey(k) < 7 and "lava" or "city" end
		local kinds = { lava = { 2, 3, 2 } }
		local kept = land.landmarks(free, rng.new(seed, "landmarks"), kinds, biome)
		eq(#land.landmarks(free, rng.new(seed, "landmarks"), { lava = { 2, 0, 0 } }, biome), 0, "nothing without a piece for it")
		for _, g in ipairs(kept) do
			yes(#g == 9 or #g == 4)
			wide = wide + (#g == 9 and 1 or 0)
			for _, k in ipairs(g) do yes(free[k] and biome(k) == "lava", "on free ground of the biome") end
			fixed[#fixed + 1] = g
		end
		local p = land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6, ramps = 0.5 } })
		land.swells(p, free, rng.new(seed, "swells"), kinds, 0.1, biome, kept)
		for _, g in ipairs(kept) do
			local w0 = p.tiles[g[1]].swell
			for _, k in ipairs(g) do
				local w1 = p.tiles[k].swell
				yes(w1 and w1.wide * w1.wide == #g and w1.square == w0.square, "a wide one stands there")
				eq(free[k], nil)
			end
		end
		maps = maps + (#kept > 0 and 1 or 0)
	end
	yes(maps > 45 and wide > 25, "on many maps: " .. maps .. ", " .. wide)
end)

test("land: slim peaks stand in the middle of single cells", function()
	local n = 0
	each(function(seed, p, cells)
		for _, r in ipairs(land.rocks(p, cells, rng.new(seed, "single"), { { 7, 20 }, { 12, 45 }, { 23, 60 } }, 5, true)) do
			local k = key(math.floor(r.cx), math.floor(r.cy))
			n = n + 1
			eq(r.cx % 1, 0.5)
			eq(r.size, 1)
			eq(p.tiles[k].shape, "flat")
			eq(p.tiles[k].base * 10, r.z)
			eq(r.cells[1], k)
		end
	end)
	yes(n > 50)
end)

-- The ground laid out in metres (land.ground), with the heights of the pieces that ship.
local data = obsidian.module("src/landdata")
local BIOMES = { "desert", "snow", "lava", "forest", "city" }
local function ground(seed)
	local cells, fixed = map(8 + seed % 5, 9 + seed % 4, seed)
	local free = {}
	for k in pairs(cells) do free[k] = true end
	for _, g in ipairs(fixed) do for _, k in ipairs(g) do free[k] = nil end end
	local kept = land.landmarks(free, rng.new(seed, "landmarks"), data.swells, function() return BIOMES[seed % 5 + 1] end)
	for _, g in ipairs(kept) do fixed[#fixed + 1] = g end
	local p = land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6, ramps = 0.5 } })
	for k in pairs(free) do free[k] = p.tiles[k].shape == "flat" or nil end
	land.swells(p, free, rng.new(seed, "swells"), data.swells, 0.6, function() return BIOMES[seed % 5 + 1] end, kept)
	land.roads(p, free, rng.new(seed, "roads"), 0.5, function() return BIOMES[seed % 5 + 1] end)
	return land.ground(p, data, { biome = function() return BIOMES[seed % 5 + 1] end, rng = rng.new(seed, "ground") }), p, cells, fixed
end

local function ships(piece)
	local f = io.open("res/land/" .. piece:gsub("/", "_") .. ".level", "rb")
	if f then f:close() end
	return f ~= nil
end

test("ground: every slope has a piece that ships, and its corners stand at their levels", function()
	for seed = 1, 30 do
		local g, p, cells = ground(seed)
		for k, t in pairs(p.tiles) do
			local name = g.piece(k)
			if name then yes(ships(name), "a file for " .. name) end
			if t.swell then yes(name and data[name], "a piece for " .. tostring(name))
			elseif t.road and t.shape == "flat" then yes(name:find("^city/road_") or name:find("^city/cross_"), name)
			elseif t.shape == "flat" then eq(name, nil) else yes(name and data[name], "a piece for " .. t.shape .. t.a .. t.b .. t.rise) end
		end
		for k, t in pairs(p.rim) do
			local shape, rest = g.piece(k):match("/wall_(%a+)_(.+)$")
			eq(shape, t.parts[1].shape); eq(rest:match("^(%l%d%l)_"), t.parts[1].front, "the slope in front of it")
			yes(ships(g.piece(k)), "a file for " .. g.piece(k))
		end
		local more = 0
		for _, t in pairs(p.rim) do more = more + #t.parts - 1 end
		eq(#g.extras, more)
		for _, s in ipairs(g.extras) do yes(ships(s.piece), "a file for " .. s.piece) end
		for k in pairs(cells) do
			local x, y = unkey(k)
			for i = 1, p.tiles[k].swell and 0 or 4 do
				local cx, cy = x + CORNER[i][1], y + CORNER[i][2]
				near(g.height(x * 24 + (CORNER[i][1] == 1 and 23.99 or 0.01), y * 24 + (CORNER[i][2] == 1 and 23.99 or 0.01)), p.level(cx, cy) * 10, 0.1, "corner")
			end
		end
	end
end)

test("ground: neighbours meet at the same height all along their border", function()
	for seed = 1, 30 do
		local g, _, cells = ground(seed)
		for k in pairs(cells) do
			local x, y = unkey(k)
			for m = 0, 12 do
				local along = math.min(23.99, math.max(0.01, m * 2))
				if cells[key(x - 1, y)] then near(g.height(x * 24 - 0.001, y * 24 + along), g.height(x * 24 + 0.001, y * 24 + along), 0.1, "across x") end
				if cells[key(x, y - 1)] then near(g.height(x * 24 + along, y * 24 - 0.001), g.height(x * 24 + along, y * 24 + 0.001), 0.1, "across y") end
			end
		end
	end
end)

test("ground: moved with the map when the game puts its corner at 0", function()
	local g, p, cells = ground(4)
	local was = {}
	for k in pairs(cells) do local x, y = unkey(k); was[k] = g.height(x * 24 + 7, y * 24 + 9) end
	g.shift(-3, 5)
	for k, h in pairs(was) do
		local x, y = unkey(k)
		near(g.height((x + 3) * 24 + 7, (y - 5) * 24 + 9), h, 1e-9)
	end
end)

test("ground: an enemy told where to go next reaches its target from every open cell, without a cliff on the way", function()
	for seed = 1, 20 do
		local g, p, cells, fixed = ground(seed)
		local gx, gy = unkey(fixed[1][1])
		gx, gy = gx * 24 + 12, gy * 24 + 12
		for _, k in ipairs(grid.sorted(cells)) do
			if not p.closed[k] and (k % 3 == 0) then
				local x, y = unkey(k)
				x, y = x * 24 + 12, y * 24 + 12
				local z, steps, state = g.height(x, y), 0, {}
				if g.open(x, y, z) then
					while (x - gx) ^ 2 + (y - gy) ^ 2 > 9 do
						local nx, ny = g.guide(state, x, y, z, gx, gy, g.height(gx, gy))
						if not nx then nx, ny = gx, gy end
						local dx, dy = nx - x, ny - y
						local d = math.sqrt(dx * dx + dy * dy)
						yes(d > 0.01, "somewhere to go")
						x, y = x + dx / d, y + dy / d
						local h = g.height(x, y)
						yes(h - z < 1.9, "seed " .. seed .. ": no climbing a cliff, at " .. x .. "," .. y .. " from " .. z .. " to " .. h)
						z = h
						steps = steps + 1
						if steps > 3000 then error("seed " .. seed .. ": never arrives, at " .. x .. "," .. y) end
					end
				end
			end
		end
	end
end)

test("land: where a city meets other ground, the two stand at one level all along", function()
	local met, sloped = 0, 0
	for seed = 1, 60 do
		local cells, fixed = map(9, 10, seed)
		local function city(k) return (unkey(k)) >= 4 + seed % 3 end
		local p = land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6 }, city = city })
		for k, t in pairs(p.tiles) do
			local x, y = unkey(k)
			if t.shape ~= "flat" then sloped = sloped + 1 end
			for side = 1, 2 do
				local d = ({ { 1, 0 }, { 0, 1 } })[side]
				local n = key(x + d[1], y + d[2])
				if cells[n] and city(k) ~= city(n) then
					local a, b = CORNER[side + 1], CORNER[side + 2]
					met = met + 1
					eq(p.level(x + a[1], y + a[2]), p.level(x + b[1], y + b[2]), "seed " .. seed)
				end
			end
		end
	end
	yes(met > 300 and sloped > 500, "borders " .. met .. ", slopes " .. sloped)
end)

test("ground: a wall is made of what the ground before it is made of", function()
	for seed = 1, 20 do
		local cells, fixed = map(9, 10, seed)
		local function biome(k) return (unkey(k)) >= 4 and "city" or "snow" end
		local p = land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6 }, city = function(k) return biome(k) == "city" end })
		local g = land.ground(p, data, { biome = biome, rng = rng.new(seed, "ground") })
		for k, t in pairs(p.rim) do
			local q = t.parts[1]
			yes(cells[q.by], "ground beside it")
			eq(g.piece(k):match("^(%a+)/"), biome(q.by))
		end
	end
end)

test("ground: a wall between two biomes is made of the one that runs out over the other, both halves of it", function()
	local RANK = obsidian.module("src/fringe").RANK
	local mixed = 0
	for seed = 1, 40 do
		local cells, fixed = map(9, 10, seed)
		local function biome(k) local x, y = unkey(k); return (x + y) % 5 < 2 and "forest" or x % 2 == 0 and "snow" or "lava" end
		local p = land.plan({ cells = cells, fixed = fixed, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6 } })
		local g = land.ground(p, data, { biome = biome, rng = rng.new(seed, "ground") })
		local extra = {}
		for _, r in ipairs(g.extras) do extra[key(math.floor(r.x / 24), math.floor(r.y / 24))] = r.piece end
		for k, t in pairs(p.rim) do
			local x, y = unkey(k)
			local own, most, least = g.piece(k):match("^(%a+)/"), 0, 9
			for _, d in ipairs({ { 1, 0 }, { 0, 1 }, { -1, 0 }, { 0, -1 } }) do
				local n = key(x + d[1], y + d[2])
				if cells[n] then most, least = math.max(most, RANK[biome(n)]), math.min(least, RANK[biome(n)]) end
			end
			if most > 0 then
				eq(RANK[own], most, "seed " .. seed .. " " .. t.shape)
				eq(biome(g.beside(k)), own)
				if extra[k] and t.shape == "hill" then eq(extra[k]:match("^(%a+)/"), own, "the other half") end
				if most > least then mixed = mixed + 1 end
			end
		end
	end
	yes(mixed > 50, "walls between two: " .. mixed)
end)

test("land: the foot of a wall rises and falls with the ground along it, and walls meet at one level", function()
	local sloped, halves, notches = 0, 0, 0
	-- The ground corners of each part, unturned, from the first end of its front to the second.
	local FRONT = { side = { 1, 2 }, halfa = { 2, 3 }, halfb = { 4, 3 }, dip = { 1, 1 }, notch = { 1, 1 } }
	each(function(seed, p, cells)
		for _, k in ipairs(grid.sorted(p.rim)) do
			local x, y = unkey(k)
			local t = p.rim[k]
			local function level(i, turn) -- of corner i of a part before it is turned
				local c = CORNER[(i - 1 + turn) % 4 + 1]
				return p.level(x + c[1], y + c[2])
			end
			for _, q in ipairs(t.parts) do
				if FRONT[q.shape] then
					local a, b = level(FRONT[q.shape][1], q.turn), level(FRONT[q.shape][2], q.turn)
					eq(q.base, math.min(a, b), "seed " .. seed .. ": " .. q.shape .. " stands on the lower end")
					if a == b then eq(q.front, nil) else
						sloped = sloped + 1
						local side = ({ side = 0, halfa = 1, halfb = 2 })[q.shape]
						local d = ({ { 0, -1 }, { 1, 0 }, { 0, 1 }, { -1, 0 } })[(side + q.turn) % 4 + 1]
						local n = key(x + d[1], y + d[2])
						yes(cells[n], "ground in front")
						local kind = p.border(n, (side + q.turn + 2) % 4)
						eq(q.front, kind:sub(1, 1) .. math.abs(a - b) .. (a < b and "a" or "b"))
					end
				else -- one level all round
					for i = 1, 4 do
						if q.shape == "plug" or HIGH[q.shape][i] == 0 then eq(level(i, q.turn), q.base, "seed " .. seed .. ": " .. q.shape) end
					end
				end
				if q.shape == "halfa" then halves = halves + 1 elseif q.shape == "notch" then notches = notches + 1 end
			end
		end
	end)
	yes(sloped > 300 and halves > 20, "walls beside slopes: " .. sloped .. ", split ones: " .. halves)
end)

test("roads: straight runs of one kind through the free ground of a city, up its ramps, with a crossing where two meet", function()
	local climbs, crosses, kinds, total = 0, 0, {}, 0
	for seed = 1, 40 do
		local p, cells, fixed = plan(14, 13, seed)
		local free, n = {}, 0
		for k, t in pairs(p.tiles) do if t.shape == "flat" then free[k] = true end end
		for _, g in ipairs(fixed) do for _, k in ipairs(g) do free[k] = nil end end
		-- The three columns in the west are another biome's.
		local function biome(k) return (unkey(k)) < 3 and "desert" or "city" end
		for k in pairs(free) do if biome(k) == "city" then n = n + 1 end end
		local before = {}
		for k in pairs(free) do before[k] = true end
		local made = land.roads(p, free, rng.new(seed, "roads"), 0.4, biome)
		local used = 0
		local function road(x, y) local t = p.tiles[key(x, y)] return t and t.road end
		for _, k in ipairs(grid.sorted(p.tiles)) do
			local t, r = p.tiles[k], p.tiles[k].road
			local x, y = unkey(k)
			if r then
				total = total + 1
				eq(biome(k), "city", "in the city only"); yes(not free[k], "off the free ground")
				if r.kind == "climb" then
					climbs = climbs + 1
					eq(t.shape, "side"); eq(t.a, "ramp"); eq(t.b, "ramp"); eq(t.rise, 1); eq(r.turn, t.turn); yes(r.style ~= "mall", "no mall on a slope")
				else
					used = used + 1
					eq(t.shape, "flat"); yes(before[k], "on ground that was free")
				end
				if r.kind == "cross" then
					crosses = crosses + 1
					yes(road(x - 1, y) or road(x + 1, y), "a road beside it"); yes(road(x, y - 1) or road(x, y + 1), "and one ahead")
				else
					kinds[r.style] = true
					local dx, dy = r.turn % 2, 1 - r.turn % 2
					local on = 0
					for s = -1, 1, 2 do
						local o = road(x + s * dx, y + s * dy)
						if o then
							on = on + 1
							if o.kind ~= "cross" then eq(o.style, r.style, "one kind of road"); eq(o.turn % 2, r.turn % 2, "in one line") end
						end
						local side = road(x + s * dy, y + s * dx)
						yes(not side or side.kind == "cross" or side.turn % 2 ~= r.turn % 2, "no two side by side")
					end
					yes(on > 0, "never one piece alone")
				end
			elseif t.shape == "flat" and before[k] then
				yes(free[k], "what isn't road stays free")
			end
		end
		eq(made, used); yes(used <= 0.4 * n, "no more than its share")
	end
	yes(climbs > 5, "up ramps: " .. climbs); yes(crosses > 20, "crossings: " .. crosses); yes(total > 450, "many: " .. total)
	for _, s in ipairs({ "street", "avenue", "express", "mall" }) do yes(kinds[s], s) end
end)

test("lava: a crater's lake is where the map says, whichever way it is turned", function()
	local lakes, streams = 0, 0
	for seed = 2, 150, 5 do -- volcanic ones
		local g, p, cells = ground(seed)
		local mids = {}
		for k in pairs(cells) do
			local w = p.tiles[k].swell
			local x, y = unkey(k)
			if w then
				local q = mids[w.square] or { x = 0, y = 0, n = 0, wide = w.wide, turn = w.turn, kind = w.kind, z = p.tiles[k].base * 10 }
				mids[w.square], q.x, q.y, q.n = q, q.x + (x + 0.5) * 24, q.y + (y + 0.5) * 24, q.n + 1
			else
				eq(g.lava((x + 0.5) * 24, (y + 0.5) * 24), nil, "none on plain ground")
			end
		end
		for _, q in pairs(mids) do
			local x, y = q.x / q.n, q.y / q.n
			if q.wide == 1 then
				eq(g.lava(x + 1, y + 1), nil)
			else
				local pools = data.lava[q.wide][q.kind]
				lakes = lakes + 1
				near(g.lava(x + 0.5, y - 0.5), q.z + pools[4], 0.01, "the lake")
				for i = 1, #pools, 4 do -- all the way down
					local dx, dy = grid.rotate(pools[i], pools[i + 1], q.turn)
					near(g.lava(x + dx, y + dy), q.z + pools[i + 3], 0.8, "the stream")
					near(g.height(x + dx, y + dy), q.z + pools[i + 3], 1.6, "in its bed")
					streams = streams + (i > 1 and 1 or 0)
				end
			end
		end
	end
	yes(lakes > 10 and streams > 50, "enough of them: " .. lakes .. " " .. streams)
end)

local lava = obsidian.module("src/lava")
test("lava: sets on fire who stands in it, and nobody else", function()
	local asked, burning = {}, {}
	local saved = { rawget(_G, "EntityAux"), rawget(_G, "StatusComponent") }
	rawset(_G, "EntityAux", {
		has_component_master = function(unit, name) return name == "status" and unit ~= "someone else's" end,
		queue_command_master = function(unit, component, command, what) asked[#asked + 1] = unit .. " " .. component .. " " .. command .. " " .. what end,
	})
	rawset(_G, "StatusComponent", { is_status_enabled = function(unit, status) return status == "burn" and burning[unit] or false end })
	local function at(x) return x < 10 and 5 or nil end
	local function who(name, x, z) return { x, 0, z + lava.CHEST, name } end
	lava.burn({ who("in it", 0, 4.6), who("on a rock over it", 0, 6.5), who("beside it", 20, 4.6), who("someone else's", 0, 4.6) }, at)
	eq(#asked, 1); eq(asked[1], "in it status add_status regular_burn")
	burning["in it"] = true
	lava.burn({ who("in it", 0, 4.6) }, at)
	eq(#asked, 1, "not a second fire on top of the first")
	rawset(_G, "EntityAux", saved[1]); rawset(_G, "StatusComponent", saved[2])
end)

return T
