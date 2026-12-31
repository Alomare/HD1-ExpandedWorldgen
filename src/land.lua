-- Levels of ground. Every corner between the cells of a map has a level, a whole number of STEP
-- metres. A cell whose four corners are level carries a piece of the game, standing at that height; a
-- cell between two levels carries a slope piece made for this mod (tools/terrain): one side high, one
-- corner high or one corner low, one to three steps up, each crossed border a ramp or a cliff.
--
-- The plan grows from raises and digs, one after another. Each keeps what the pieces need: a piece of the
-- game on one level, no cell with three different heights and no cell high at two opposite corners. Then
-- ramps are cut until every piece can be walked to. Walls of peaks (or towers) close the map: their foot
-- rises and falls with the ground along them.
local grid = obsidian.module("src/grid")

local M = {}
M.STEP = 10    -- metres a level
M.SPAN = 6     -- levels between the lowest and the highest ground at most: what the walls cover
M.HIGHEST = 3  -- levels one cell may rise: the highest cliff there are pieces for
M.LOWEST = -2  -- how many levels a dig may go down
M.TRIES = 90

local key, unkey = grid.key, grid.unkey
local CORNER = { { 0, 0 }, { 1, 0 }, { 1, 1 }, { 0, 1 } }
local AROUND = { { 0, -1 }, { 1, 0 }, { 0, 1 }, { -1, 0 } } -- the cell across side 0 to 3

-- Smooth noise from 0 to 1 over the corners, the same on every machine.
local function noise(rng, scale)
	local salt = rng:next()
	local function at(i, j)
		local h = (i * 73856093 + j * 19349663 + salt) % 2147483647
		h = (h * 48271) % 2147483647
		h = (h * 48271) % 2147483647
		return h / 2147483647
	end
	return function(x, y)
		x, y = x / scale, y / scale
		local i, j = math.floor(x), math.floor(y)
		local u, v = x - i, y - j
		u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
		local a, b = at(i, j) + (at(i + 1, j) - at(i, j)) * u, at(i, j + 1) + (at(i + 1, j + 1) - at(i, j + 1)) * u
		return a + (b - a) * v
	end
end

-- The shape of a cell from its four corner levels, or nil and why when there is no piece for it.
local function shape(a, b, c, d)
	local low, high = math.min(a, b, c, d), math.max(a, b, c, d)
	if low == high then return { shape = "flat", turn = 0, base = low, rise = 0 } end
	local v = { a, b, c, d }
	local up, first = 0, nil
	for i = 1, 4 do
		if v[i] ~= low and v[i] ~= high then return nil, "three heights" end
		if v[i] == high then up = up + 1 end
	end
	local t = { base = low, rise = high - low }
	local function is(pattern)
		for turn = 0, 3 do
			local ok = true
			for i = 1, 4 do ok = ok and (v[i] == high) == (pattern[(i - 1 - turn) % 4 + 1] == 1) end
			if ok then first = turn return true end
		end
		return false
	end
	if up == 1 then t.shape = is({ 1, 0, 0, 0 }) and "hill"
	elseif up == 3 then t.shape = is({ 0, 1, 1, 1 }) and "dip"
	elseif is({ 0, 0, 1, 1 }) then t.shape = "side"
	elseif is({ 1, 0, 1, 0 }) then t.shape = "saddle" end
	t.turn = first
	return t
end
M.shape = shape

-- The sides of each unturned shape that go from low to high: a, then b.
local CROSSED = { side = { 3, 1 }, hill = { 0, 3 }, dip = { 0, 3 }, saddle = { 0, 3, 1, 2 } }

-- The border under side s of a cell, one number for the two cells that share it.
local function border_id(x, y, s)
	if s == 0 then return key(x, y) * 2 end
	if s == 1 then return key(x + 1, y) * 2 + 1 end
	if s == 2 then return key(x, y + 1) * 2 end
	return key(x, y) * 2 + 1
end

-- One level of one cell, as a number.
local function part(k, level) return k * 32 + level + 16 end
M.part = part

-- spec: cells { [key] = true }, fixed { { key, ... } } (the cells of each piece already placed), rng,
-- opts { levels = steps up at most, cover = share of the ground to raise, ramps = share of ramps }, city(k) = whether
-- a cell is of a city (left out: none is).
function M.plan(spec)
	local cells, fixed, rng, opts = spec.cells, spec.fixed, spec.rng, spec.opts
	local order = grid.sorted(cells)
	local level = {}          -- by corner key; a missing one is 0
	local corners, seen = {}, {}
	for _, k in ipairs(order) do
		local x, y = unkey(k)
		for _, c in ipairs(CORNER) do
			local ck = key(x + c[1], y + c[2])
			if not seen[ck] then
				seen[ck] = true
				corners[#corners + 1] = ck
			end
		end
	end
	table.sort(corners)
	local function at(i, j) return level[key(i, j)] or 0 end
	local function cell_shape(k)
		local x, y = unkey(k)
		return shape(at(x, y), at(x + 1, y), at(x + 1, y + 1), at(x, y + 1))
	end

	-- The corners of each fixed piece: they move together.
	local groups = {}
	for _, g in ipairs(fixed) do
		local set, list = {}, {}
		for _, k in ipairs(g) do
			local x, y = unkey(k)
			for _, c in ipairs(CORNER) do
				local ck = key(x + c[1], y + c[2])
				if not set[ck] then
					set[ck] = true
					list[#list + 1] = ck
				end
			end
		end
		groups[#groups + 1] = { corners = list }
	end
	-- The fronts and stairs of a city look nothing like the slopes of other ground: where they meet, all is level.
	if spec.city then
		for _, k in ipairs(order) do
			local x, y = unkey(k)
			for s = 1, 2 do
				local n = key(x + AROUND[s + 1][1], y + AROUND[s + 1][2])
				if cells[n] and spec.city(k) ~= spec.city(n) then
					local a, b = CORNER[s + 1], CORNER[s + 2]
					groups[#groups + 1] = { corners = { key(x + a[1], y + a[2]), key(x + b[1], y + b[2]) } }
				end
			end
		end
	end
	-- Where walls meet along ground on both sides, and round a single cell without ground, all is one level.
	local empty = {}
	for _, k in ipairs(order) do
		local x, y = unkey(k)
		for side = 0, 3 do
			local nx, ny = x + AROUND[side + 1][1], y + AROUND[side + 1][2]
			local n = key(nx, ny)
			if not cells[n] and not empty[n] then
				empty[n] = true
				local list = {}
				for i, c in ipairs(CORNER) do list[i] = key(nx + c[1], ny + c[2]) end
				if seen[list[1]] and seen[list[2]] and seen[list[3]] and seen[list[4]] then groups[#groups + 1] = { corners = list } end
				for s = 0, 3 do
					local a, b = list[s + 1], list[(s + 1) % 4 + 1]
					if not cells[key(nx + AROUND[s + 1][1], ny + AROUND[s + 1][2])] and seen[a] and seen[b] then groups[#groups + 1] = { corners = { a, b } } end
				end
			end
		end
	end

	local mix = noise(rng:fork("ramps"), 3.1)
	local spread = opts.ramps or 0.5
	local shuffled = rng:fork("cuts"):shuffle(grid.sorted(cells))

	-- Tiles, ramps and what can be walked to, for the levels as they are.
	local function settle()
		local tiles, ramps, up = {}, {}, {}
		for _, k in ipairs(order) do tiles[k] = cell_shape(k) end
		local function find(p)
			while up[p] do p = up[p] end
			return p
		end
		local function join(p, q)
			p, q = find(p), find(q)
			if p ~= q then up[p] = q end
		end
		local function crossed(k, fn)
			local t = tiles[k]
			local x, y = unkey(k)
			for _, s in ipairs(CROSSED[t.shape] or {}) do
				s = (s + t.turn) % 4
				fn(border_id(x, y, s), x, y, s)
			end
		end
		for _, k in ipairs(order) do
			local t = tiles[k]
			if t.rise == 1 then
				crossed(k, function(id, x, y, s)
					local mx, my = x + (s == 1 and 1 or s == 3 and 0 or 0.5), y + (s == 2 and 1 or s == 0 and 0 or 0.5)
					if mix(mx, my) < 0.25 + spread * 0.5 then ramps[id] = true end
				end)
			end
		end
		local function climb(k)
			local t = tiles[k]
			if t.rise ~= 1 then return end
			local open = false
			crossed(k, function(id) open = open or ramps[id] end)
			if open then join(part(k, t.base), part(k, t.base + 1)) end
		end
		for _, k in ipairs(order) do
			local x, y = unkey(k)
			local c = { at(x, y), at(x + 1, y), at(x + 1, y + 1), at(x, y + 1) }
			for s = 1, 2 do
				local n = key(x + AROUND[s + 1][1], y + AROUND[s + 1][2])
				if cells[n] then
					local a, b = c[s + 1], c[(s + 1) % 4 + 1]
					join(part(k, a), part(n, a))
					if b ~= a then join(part(k, b), part(n, b)) end
				end
			end
			climb(k)
		end
		local home = fixed[1] and fixed[1][1] or order[1]
		local function start() return find(part(home, tiles[home].base)) end
		-- Ramps are cut where the ground that can be reached meets ground that can't.
		local cut = true
		while cut do
			cut = false
			for _, k in ipairs(shuffled) do
				local t = tiles[k]
				if t.rise == 1 then
					local lo, hi, main = find(part(k, t.base)), find(part(k, t.base + 1)), start()
					if lo ~= hi and (lo == main or hi == main) then
						crossed(k, function(id, x, y, s)
							ramps[id] = true
							local n = key(x + AROUND[s + 1][1], y + AROUND[s + 1][2])
							if cells[n] then climb(n) end
						end)
						climb(k)
						cut = true
					end
				end
			end
		end
		local main = start()
		local closed, all = {}, true
		for _, k in ipairs(order) do
			local t = tiles[k]
			if find(part(k, t.base)) ~= main and find(part(k, t.base + t.rise)) ~= main then closed[k] = true end
		end
		for _, g in ipairs(fixed) do
			for _, k in ipairs(g) do all = all and not closed[k] end
		end
		return all, tiles, ramps, closed, function(k, l) return find(part(k, l)) == main end
	end

	-- One raise (or dig) of the corners in `set` by `by` steps: the set is trimmed until every cell and
	-- every fixed piece allows it. Answers the corners left.
	local function trim(set, by)
		for _, g in ipairs(groups) do
			local n = 0
			for _, c in ipairs(g.corners) do if set[c] then n = n + 1 end end
			if n > 0 and n < #g.corners then
				local whole = n * 2 >= #g.corners or nil
				for _, c in ipairs(g.corners) do set[c] = whole end
			end
		end
		local again = true
		while again do
			again = false
			for _, g in ipairs(groups) do
				local n = 0
				for _, c in ipairs(g.corners) do if set[c] then n = n + 1 end end
				if n > 0 and n < #g.corners then
					for _, c in ipairs(g.corners) do set[c] = nil end
					again = true
				end
			end
			for _, k in ipairs(order) do
				local x, y = unkey(k)
				local ids, v, n = {}, {}, 0
				for i, c in ipairs(CORNER) do
					ids[i] = key(x + c[1], y + c[2])
					if set[ids[i]] then n = n + 1 end
					v[i] = (level[ids[i]] or 0) + (set[ids[i]] and by or 0)
				end
				if n > 0 and n < 4 then
					local t = shape(v[1], v[2], v[3], v[4])
					if not t or t.shape == "saddle" or t.rise > M.HIGHEST then
						for i = 1, 4 do set[ids[i]] = nil end
						again = true
					end
				end
			end
		end
		local n = 0
		for _ in pairs(set) do n = n + 1 end
		return n
	end

	local top = opts.levels or 0
	local good, tiles, ramps, closed, open = settle()
	if top > 0 and #corners > 0 then
		local grow, edge = rng:fork("raise"), noise(rng:fork("outline"), 1.7)
		local reach = math.sqrt(#order)
		local bottom, peak = 0, 0
		for try = 1, M.TRIES do
			local raised, shut = 0, 0
			for _, k in ipairs(order) do
				if tiles[k].rise > 0 or tiles[k].base ~= 0 then raised = raised + 1 end
				if closed[k] then shut = shut + 1 end
			end
			-- The first tries make broad hills, each on top of what stands; the later ones cut mesas and digs.
			local stack = try > 3 and grow:chance(0.6)
			if raised / #order >= (opts.cover or 0.5) and not stack and try > 20 then break end
			local c = grow:pick(corners)
			if stack then
				for _ = 1, 25 do
					if (level[c] or 0) > 0 then break end
					c = grow:pick(corners)
				end
			end
			local kind = try > 12 and grow:float() or 0
			local by = kind < 0.62 and 1 or kind < 0.78 and 2 or kind < 0.86 and 3 or -1
			local wide = by == 1 and grow:range(1.5, math.max(2.4, reach * (stack and 0.3 or 0.42))) or grow:range(0.8, 2.4)
			local long = wide * grow:range(0.6, 1.4)
			if by > 1 and shut / #order > 0.12 then by = 1 end
			local cx, cy = unkey(c)
			local lean = grow:range(-0.5, 0.5)
			local set = {}
			for _, k in ipairs(corners) do
				local x, y = unkey(k)
				local dx, dy = x - cx, y - cy
				dx = dx + dy * lean
				local d = (dx * dx) / (wide * wide) + (dy * dy) / (long * long)
				local now = (level[k] or 0) + by
				if d < 0.55 + 0.9 * edge(x + try * 17, y) and now <= top and now >= M.LOWEST and math.max(peak, now) - math.min(bottom, now) <= M.SPAN then set[k] = true end
			end
			if trim(set, by) >= (by > 1 and 1 or 2) then
				for k in pairs(set) do level[k] = (level[k] or 0) + by end
				local ok, t2, r2, c2, o2 = settle()
				if ok then
					tiles, ramps, closed, open = t2, r2, c2, o2
					for k in pairs(set) do bottom, peak = math.min(bottom, level[k]), math.max(peak, level[k]) end
				else
					for k in pairs(set) do level[k] = level[k] - by end
				end
			end
		end
	end

	-- What each slope's two crossed borders look like, as the pieces are named.
	for _, k in ipairs(order) do
		local t = tiles[k]
		local x, y = unkey(k)
		local names = {}
		for i, s in ipairs(CROSSED[t.shape] or {}) do
			names[i] = ramps[border_id(x, y, (s + t.turn) % 4)] and "ramp" or "cliff"
		end
		t.a, t.b = names[1], names[2]
	end

	-- The walls: every cell beside the ground, rock in each corner that touches none of it.
	local rim, lowest = {}, math.huge
	for _, k in ipairs(order) do
		local x, y = unkey(k)
		lowest = math.min(lowest, tiles[k].base)
		for dx = -1, 1 do
			for dy = -1, 1 do
				local n = key(x + dx, y + dy)
				if not cells[n] and not rim[n] then
					local v, floor = {}, math.huge
					for i, c in ipairs(CORNER) do
						local i0, j0 = x + dx + c[1], y + dy + c[2]
						v[i] = seen[key(i0, j0)] and 0 or 1
						if v[i] == 0 then floor = math.min(floor, at(i0, j0)) end
					end
					local t = shape(v[1], v[2], v[3], v[4])
					rim[n] = { shape = t.shape == "flat" and "plug" or t.shape, turn = t.turn, floor = floor }
				end
			end
		end
	end

	local blocked = {} -- cells under a rock that fills them (M.rocks)
	local plan = { tiles = tiles, closed = closed, rim = rim, level = at, lowest = lowest, blocked = blocked }

	-- What the border under side 0 to 3 of a cell looks like: flat, ramp or cliff.
	function plan.border(k, s)
		local x, y = unkey(k)
		local t = tiles[k]
		for _, c in ipairs(CROSSED[t.shape] or {}) do
			if (c + t.turn) % 4 == s then return ramps[border_id(x, y, s)] and "ramp" or "cliff" end
		end
		return "flat"
	end

	-- The parts of each wall: { shape, turn, base, front, by (the cell of ground it stands beside) }. front: what the ground along it does from its first
	-- corner to its second, as "r1a" (a ramp or cliff, how many levels, a up or b down), nil where it is level.
	-- A wall round a corner of rock is two halves where the ground beside it is not level, a wall between two
	-- corners of ground two notches where they stand at two levels.
	for _, k in ipairs(grid.sorted(rim)) do
		local x, y = unkey(k)
		local t = rim[k]
		local function corner(i)
			local c = CORNER[(i - 1 + t.turn) % 4 + 1]
			return at(x + c[1], y + c[2])
		end
		local function front(shape, side, first, second)
			local a, b = corner(first), corner(second)
			local q = { shape = shape, turn = t.turn, base = math.min(a, b) }
			if a ~= b then
				side = (side + t.turn) % 4
				local kind = plan.border(key(x + AROUND[side + 1][1], y + AROUND[side + 1][2]), (side + 2) % 4)
				q.front = kind:sub(1, 1) .. math.abs(a - b) .. (a < b and "a" or "b")
			end
			return q
		end
		if t.shape == "side" then
			t.parts = { front("side", 0, 1, 2) }
		elseif t.shape == "hill" and (corner(2) ~= corner(3) or corner(3) ~= corner(4)) then
			t.parts = { front("halfa", 1, 2, 3), front("halfb", 2, 4, 3) }
		elseif t.shape == "saddle" and corner(2) ~= corner(4) then
			t.parts = { { shape = "notch", turn = (t.turn + 1) % 4, base = corner(2) }, { shape = "notch", turn = (t.turn + 3) % 4, base = corner(4) } }
		else
			t.parts = { { shape = t.shape, turn = t.turn, base = t.floor } }
		end
		for _, q in ipairs(t.parts) do
			-- Unturned: the ground below a side, right of a corner of rock (over its second half), at a corner of ground.
			local d = q.shape == "side" and { 0, -1 } or (q.shape == "hill" or q.shape == "halfa") and { 1, 0 } or q.shape == "halfb" and { 0, 1 }
				or q.shape == "saddle" and { 1, -1 } or q.shape == "plug" and { 0, -1 } or { -1, -1 }
			local dx, dy = grid.rotate(d[1], d[2], q.turn)
			q.by = key(x + dx, y + dy)
			for i = 0, 8 do -- (that one may be empty too, between two others)
				if not cells[q.by] then q.by = key(x + i % 3 - 1, y + math.floor(i / 3) - 1) end
			end
		end
	end

	-- What can be reached in one step from level l of cell k: fn(cell, level) for each.
	function plan.near(k, l, fn)
		local x, y = unkey(k)
		local t = tiles[k]
		if t.rise == 1 and (t.a == "ramp" or t.b == "ramp") then fn(k, l == t.base and t.base + 1 or t.base) end
		for side = 0, 3 do
			local a, b = CORNER[side + 1], CORNER[(side + 1) % 4 + 1]
			local n = key(x + AROUND[side + 1][1], y + AROUND[side + 1][2])
			if tiles[n] and not blocked[n] and (at(x + a[1], y + a[2]) == l or at(x + b[1], y + b[2]) == l) then fn(n, l) end
		end
	end

	-- The way to level l of cell k from everywhere: for each part of the ground (M.part) the next one, and
	-- how many steps are left.
	function plan.flow(k, l)
		local from = part(k, l)
		local next_part, left, queue, i = { [from] = from }, { [from] = 0 }, { { k, l } }, 0
		while i < #queue do
			i = i + 1
			local c, m = queue[i][1], queue[i][2]
			local me = part(c, m)
			plan.near(c, m, function(n, o)
				local q = part(n, o)
				if not next_part[q] then
					next_part[q], left[q] = me, left[me] + 1
					queue[#queue + 1] = { n, o }
				end
			end)
		end
		return next_part, left
	end

	plan.reached = open

	-- Whether every fixed piece, and the ground beside each rock, can still be walked to.
	function plan.whole()
		if not fixed[1] then return true end
		local k0 = fixed[1][1]
		local _, left = plan.flow(k0, plan.open(k0))
		for _, k in ipairs(order) do
			if not blocked[k] and not closed[k] then
				local t = tiles[k]
				local lo, hi = left[part(k, t.base)], left[part(k, t.base + t.rise)]
				if not (lo or hi) then return false end
			end
		end
		return true
	end

	-- The level of a cell that can be walked to from the first piece of the game, or nil.
	function plan.open(k)
		local t = tiles[k]
		if not t then return nil end
		return open(k, t.base) and t.base or (open(k, t.base + t.rise) and t.base + t.rise) or nil
	end

	-- The cells from one to another over ground that can be walked, or nil.
	function plan.path(from, to)
		local a, b = plan.open(from), plan.open(to)
		if not (a and b) then return nil end
		local next_part = plan.flow(to, b)
		local p, out = part(from, a), {}
		if not next_part[p] then return nil end
		while true do
			local k = math.floor(p / 32)
			if out[#out] ~= k then out[#out + 1] = k end
			if next_part[p] == p then return out end
			p = next_part[p]
		end
	end

	return plan
end

-- Whether a square of cells is free, of one biome and, once there is a plan, level ground.
local function whole(x, y, wide, free, biome, plan)
	local b, base = biome(key(x, y)), nil
	for dx = 0, wide - 1 do
		for dy = 0, wide - 1 do
			local n = key(x + dx, y + dy)
			if not free[n] or biome(n) ~= b then return false end
			if plan then
				local o = plan.tiles[n]
				base = base or (o and o.base)
				if not o or o.shape ~= "flat" or o.base ~= base then return false end
			end
		end
	end
	return true
end

M.WIDEST = 3
M.LANDMARK = 60 -- free cells to a square kept for one of the wide pieces; a smaller map keeps one with that chance
M.LANDMARKS_APART = 5 -- cells from one to the next
-- Room for wide dunes, hills and craters, found before the ground is raised (raised ground rarely leaves any):
-- lists of cells, 3 by 3 or, where nothing that wide is free, 2 by 2. M.plan keeps them level, M.swells fills them.
function M.landmarks(free, rng, kinds, biome)
	local order, out, at = grid.sorted(free), {}, {}
	local most = math.floor(#order / M.LANDMARK + rng:float())
	for wide = M.WIDEST, 2, -1 do
		for _, k in ipairs(rng:shuffle(grid.sorted(free))) do
			if #out >= most then break end
			local x, y = unkey(k)
			local ok = kinds[biome(k)] and (kinds[biome(k)][wide] or 0) > 0 and whole(x, y, wide, free, biome)
			for _, o in ipairs(at) do ok = ok and math.max(math.abs(o[1] - x), math.abs(o[2] - y)) >= M.LANDMARKS_APART end
			if ok then
				local cells = {}
				for dx = 0, wide - 1 do
					for dy = 0, wide - 1 do cells[#cells + 1] = key(x + dx, y + dy) end
				end
				out[#out + 1], at[#at + 1] = cells, { x, y }
			end
		end
	end
	return out
end

-- Dunes and hills on level free ground: squares of 1 to 3 cells of one biome, taken out of `free`. kinds:
-- how many pieces there are, { [biome] = { of one cell, of 2 by 2, of 3 by 3 } }. share: of the free ground,
-- at most. biome(k): the name of a cell's biome. kept: the squares of M.landmarks, filled first. Marks each
-- cell's tile: swell = { wide, kind, number (which cell of the unturned square, from 0), turn, square }.
M.WIDE_SHARE = 0.45 -- of what is asked for, at most in squares of one width, so that smaller ones have room
function M.swells(plan, free, rng, kinds, share, biome, kept)
	local order = grid.sorted(free)
	local left, square = share * #order, 0
	local function fill(k, wide)
		local x, y = unkey(k)
		local count = kinds[biome(k)] and kinds[biome(k)][wide] or 0
		if count == 0 or not whole(x, y, wide, free, biome, plan) then return false end
		local kind, turn, mid = rng:int(1, count), rng:int(0, 3), (wide - 1) / 2
		square = square + 1
		for number = 0, wide * wide - 1 do
			local dx, dy = grid.rotate(number % wide - mid, math.floor(number / wide) - mid, turn)
			local n = key(math.floor(x + mid + dx + 0.5), math.floor(y + mid + dy + 0.5))
			plan.tiles[n].swell = { wide = wide, kind = kind, number = number, turn = turn, square = square }
			free[n] = nil
		end
		left = left - wide * wide
		return true
	end
	for _, cells in ipairs(kept or {}) do fill(cells[1], #cells == 4 and 2 or M.WIDEST) end
	for wide = M.WIDEST, 1, -1 do
		local quota = wide == 1 and left or math.min(left, share * #order * M.WIDE_SHARE)
		for _, k in ipairs(rng:shuffle(grid.sorted(free))) do
			if quota < wide * wide then break end
			if fill(k, wide) then quota = quota - wide * wide end
		end
	end
	return square
end

-- Roads through the free ground of the cities: straight runs along the rows and columns of cells, one kind each,
-- over level ground and up ramps, never two side by side, with a crossing where two meet. share: of the free
-- ground of the cities, at most. Marks each cell's tile: road = { kind = "road", "climb" (up a ramp) or "cross",
-- style, turn (the piece runs along y, a climb toward +y) } and takes the cells out of `free`. Answers how many
-- of those it took.
M.ROAD = 3 -- cells a road is long at least
M.STYLES = { { "street", 3 }, { "avenue", 3 }, { "express", 2 }, { "mall", 2 } } -- and how often each
function M.roads(plan, free, rng, share, biome)
	local city, lines, seen = {}, {}, {}
	for _, k in ipairs(grid.sorted(plan.tiles)) do
		if biome(k) == "city" then
			local x, y = unkey(k)
			if free[k] then city[#city + 1] = k end
			for axis, at in pairs({ [0] = x, [1] = y }) do
				local id = axis .. ":" .. at
				if not seen[id] then
					seen[id] = true
					lines[#lines + 1] = { axis = axis, at = at }
				end
			end
		end
	end
	table.sort(lines, function(a, b) return a.axis * 10000 + a.at < b.axis * 10000 + b.at end)
	local left, runs = math.floor(share * #city), {} -- runs: [cell][axis] = style
	local function on(k, axis) return runs[k] and runs[k][axis] end
	local function open(x, y, axis)
		local k = key(x, y)
		local t = plan.tiles[k]
		if not t or biome(k) ~= "city" then return false end
		if t.shape == "flat" then
			if not free[k] then return false end
		elseif t.shape ~= "side" or t.a ~= "ramp" or t.b ~= "ramp" or t.turn % 2 ~= axis then
			return false
		end
		return not on(key(x + 1 - axis, y + axis), axis) and not on(key(x - 1 + axis, y - axis), axis)
	end
	local reach = 0
	for _, k in ipairs(city) do
		local x, y = unkey(k)
		reach = math.max(reach, math.abs(x), math.abs(y))
	end
	for _, line in ipairs(rng:shuffle(lines)) do
		local run = {}
		for i = -reach - 1, reach + 2 do
			local x, y = line.axis == 0 and line.at or i, line.axis == 0 and i or line.at
			if open(x, y, line.axis) then
				run[#run + 1] = key(x, y)
			elseif #run > 0 then
				local cost, climbs = 0, 0
				for n, k in ipairs(run) do
					local flat = plan.tiles[k].shape == "flat"
					if flat and not runs[k] then cost = cost + 1 end
					if cost > left then
						for m = #run, n, -1 do run[m] = nil end
						cost = cost - 1
						break
					end
					if not flat then climbs = climbs + 1 end
				end
				if #run >= M.ROAD and cost > 0 then
					local all, pick, style = 0, rng:float(), nil
					for _, s in ipairs(M.STYLES) do all = all + ((s[1] ~= "mall" or climbs == 0) and s[2] or 0) end
					for _, s in ipairs(M.STYLES) do
						if not style and (s[1] ~= "mall" or climbs == 0) then
							pick = pick - s[2] / all
							if pick <= 0 then style = s[1] end
						end
					end
					for _, k in ipairs(run) do
						runs[k] = runs[k] or {}
						runs[k][line.axis] = style or M.STYLES[1][1]
					end
					left = left - cost
				end
				run = {}
			end
		end
	end
	-- Where a run ends at the side of another road, the two meet in a crossing.
	local marked, joined, taken = grid.sorted(runs), {}, 0
	for _, k in ipairs(marked) do
		local x, y = unkey(k)
		for axis = 0, 1 do
			for s = -1, 1, 2 do
				local n = key(x + s * axis, y + s * (1 - axis))
				if on(k, axis) and runs[n] and not on(n, axis) then joined[n] = true end
			end
		end
	end
	for _, k in ipairs(marked) do
		local t, r = plan.tiles[k], runs[k]
		if t.shape ~= "flat" then
			t.road = { kind = "climb", style = r[t.turn % 2], turn = t.turn }
		else
			if joined[k] or r[0] and r[1] then
				t.road = { kind = "cross", turn = rng:int(0, 3) }
			else
				t.road = { kind = "road", style = r[0] or r[1], turn = (r[1] and 1 or 0) + 2 * rng:int(0, 1) }
			end
			free[k] = nil
			taken = taken + 1
		end
	end
	return taken
end

-- Peaks on level free ground, each about a corner between four free cells. free: { [key] = true }. sizes:
-- { { radius, height }, ... }: one up to M.SLIM metres leaves the way round it open, a wider one fills its
-- four cells and stands only where every fixed piece can still be reached. most: how many at most. single:
-- each about the middle of one free cell instead, those up to M.THIN metres only. Answers
-- { { cx, cy (in cells), z, radius, high, size (its number), yaw, cells (their keys) }, ... }.
M.SLIM, M.THIN = 12, 9
function M.rocks(plan, free, rng, sizes, most, single)
	local out, taken, places = {}, {}, {}
	local around = single and { { 0, 0 } } or { { 0, 0 }, { -1, 0 }, { 0, -1 }, { -1, -1 } }
	for _, k in ipairs(grid.sorted(free)) do
		local x, y = unkey(k)
		local t = plan.tiles[k]
		local ok = t ~= nil
		for _, d in ipairs(around) do
			local n = key(x + d[1], y + d[2])
			local o = plan.tiles[n]
			ok = ok and free[n] and o and o.shape == "flat" and o.base == t.base
		end
		if ok then places[#places + 1] = k end
	end
	local slim, wide = {}, {}
	for i, s in ipairs(sizes) do
		if s[1] <= (single and M.THIN or M.SLIM) then slim[#slim + 1] = i elseif not single then wide[#wide + 1] = i end
	end
	for _, k in ipairs(rng:shuffle(places)) do
		if #out >= most then break end
		local x, y = unkey(k)
		local big, pick, yaw = rng:chance(0.4), rng:float(), rng:range(0, 2 * math.pi)
		local keep, four = true, {}
		for i, d in ipairs(around) do four[i] = key(x + d[1], y + d[2]) end
		if not single then
			for dx = -1, 1 do for dy = -1, 1 do keep = keep and not taken[key(x + dx, y + dy)] end end
		end
		if keep then
			local list = big and #wide > 0 and wide or slim
			if list == wide then
				for _, c in ipairs(four) do plan.blocked[c] = true end
				if not plan.whole() then
					for _, c in ipairs(four) do plan.blocked[c] = nil end
					list = slim
				end
			end
			if #list > 0 then
				local size, off = list[1 + math.floor(pick * #list)], single and 0.5 or 0
				taken[k] = true
				out[#out + 1] = { cx = x + off, cy = y + off, z = plan.tiles[k].base * M.STEP, radius = sizes[size][1], high = sizes[size][2], size = size, yaw = yaw, cells = four }
			end
		end
	end
	return out
end

----------------------------------------------------------------------------------------------------
-- The ground in metres.

local TILE = grid.TILE
local SHORT = { ramp = "r", cliff = "c" }
M.GRID = 12         -- the height data of a piece: a grid of 13 by 13 points over its cell
M.CLIMB = 0.8       -- metres up or down a metre of way: more is a cliff
M.LEAN = 1.7        -- metres up from the lowest ground within a step: more is beside a cliff
M.LOOK = 1.5        -- metres between the points where a straight way is looked at
M.AHEAD = 9         -- how many points of a way ahead are tried for a straight line
M.PATIENCE = 60     -- times a walker is told the same point before the way is looked for again
M.KEEP = 12         -- ways kept, the latest ones

local function decode(text)
	local out = {}
	for i = 1, #text / 2 do
		local a, b = text:byte(i * 2 - 1, i * 2)
		if a == 127 then a = 92 end
		if b == 127 then b = 92 end
		out[i - 1] = ((a - 35) * 80 + (b - 35)) / 50 - 5
	end
	return out
end

-- plan: from M.plan. data: src/landdata.lua, the heights over each piece. opts: biome(k) -> the name of
-- the biome of a cell, rng. Answers the ground, with what the relief of src/relief.lua has: height, place,
-- bridges, top, steepest.
function M.ground(plan, data, opts)
	local G = { land = true, plan = plan, top = 0, steepest = 28 }
	local sx, sy = 0, 0 -- cells the game moved the map by
	local cells, grids = {}, {}
	local stream = opts.rng:fork("pieces")
	for _, k in ipairs(grid.sorted(plan.tiles)) do
		local t = plan.tiles[k]
		local c = { z = t.base * M.STEP, turn = t.turn, rise = t.rise * M.STEP }
		local pick = stream:float()
		if t.road and t.shape == "flat" then
			c.turn = t.road.turn
			c.piece = opts.biome(k) .. "/" .. (t.road.kind == "cross" and "cross" or "road_" .. t.road.style) .. "_" .. (1 + math.floor(pick * data.roads))
		elseif t.shape ~= "flat" then
			local name = opts.biome(k) .. "/" .. (t.road and "climb_" .. t.road.style or t.shape .. "_" .. SHORT[t.a] .. SHORT[t.b] .. t.rise) .. "_"
			local n = 1
			while data[name .. (n + 1)] do n = n + 1 end
			c.piece = name .. (math.floor(pick * n) + 1)
			local text = data[c.piece]
			if not text then error("no land piece " .. c.piece, 0) end
			grids[c.piece] = grids[c.piece] or decode(text)
			c.grid = grids[c.piece]
		elseif t.swell then
			local w = t.swell
			c.turn = w.turn
			c.piece = opts.biome(k) .. "/swell" .. w.wide .. "_" .. w.kind .. "_" .. (w.number + 1)
			if not data[c.piece] then error("no land piece " .. c.piece, 0) end
			grids[c.piece] = grids[c.piece] or decode(data[c.piece])
			c.grid = grids[c.piece]
			for i = 0, (M.GRID + 1) ^ 2 - 1 do c.rise = math.max(c.rise, c.grid[i]) end
		end
		cells[k] = c
		G.top = math.max(G.top, c.z + c.rise)
	end
	-- A wall with ground of several biomes along it is made of the one that runs out over the others: the foot of
	-- a wall rises, and would swallow a sheet laid over it (src/fringe.lua). Both halves of a wall are the same.
	local beside = {}
	local rank = obsidian.module("src/fringe").RANK
	for _, k in ipairs(grid.sorted(plan.rim)) do
		local x, y = unkey(k)
		beside[k] = plan.rim[k].parts[1].by
		local most = 0
		for _, d in ipairs(AROUND) do
			local n = key(x + d[1], y + d[2])
			local r = plan.tiles[n] and rank[opts.biome(n)] or 0
			if r > most then beside[k], most = n, r end
		end
		if most > 0 then
			for _, q in ipairs(plan.rim[k].parts) do q.by = beside[k] end
		end
	end
	-- The cell of ground a wall takes the biome of.
	function G.beside(k) return beside[k] end

	-- The second halves of walls, in metres: { x, y, z, turn, piece }.
	G.extras = {}
	local function one(count) return "_" .. (1 + math.floor(stream:float() * count)) end
	for _, k in ipairs(grid.sorted(plan.rim)) do
		for i, q in ipairs(plan.rim[k].parts) do
			local piece = opts.biome(q.by) .. "/wall_" .. q.shape .. (q.front and "_" .. q.front .. one(data.fronts) or one(data.walls[q.shape]))
			if i == 1 then
				cells[k] = { z = q.base * M.STEP, turn = q.turn, rise = 0, wall = true, piece = piece }
			else
				local x, y = unkey(k)
				G.extras[#G.extras + 1] = { x = (x + 0.5) * TILE, y = (y + 0.5) * TILE, z = q.base * M.STEP, turn = q.turn, piece = piece }
			end
		end
	end

	function G.shift(dx, dy)
		sx, sy = sx + dx, sy + dy
		for _, list in ipairs({ G.stones, G.extras }) do
			for _, r in ipairs(list) do r.x, r.y = r.x - dx * TILE, r.y - dy * TILE end
		end
	end

	-- The land piece of a cell of the plan, or nil where a piece of the game stands.
	function G.piece(k) return cells[k] and cells[k].piece end

	local function cell_at(x, y)
		local cx, cy = math.floor(x / TILE), math.floor(y / TILE)
		return key(cx + sx, cy + sy), x - (cx + 0.5) * TILE, y - (cy + 0.5) * TILE
	end

	-- The four heights round a point and where between them it lies.
	local function around(c, dx, dy)
		dx, dy = grid.rotate(dx, dy, (4 - c.turn) % 4)
		local n = M.GRID
		local u, v = (dx / TILE + 0.5) * n, (dy / TILE + 0.5) * n
		local i, j = math.max(0, math.min(n - 1, math.floor(u))), math.max(0, math.min(n - 1, math.floor(v)))
		local g, at = c.grid, i * (n + 1) + j
		return g[at], g[at + 1], g[at + n + 1], g[at + n + 2], u - i, v - j
	end

	function G.height(x, y)
		local k, dx, dy = cell_at(x, y)
		local c = cells[k]
		if not c then return 0 end
		if not c.grid then return c.z end
		local h00, h01, h10, h11, u, v = around(c, dx, dy)
		local a, b = h00 + (h01 - h00) * v, h10 + (h11 - h10) * v
		return c.z + a + (b - a) * u
	end

	-- How high the lava of a volcano stands at a point (tools/terrain/volcano.py), nil where there is none.
	function G.lava(x, y)
		local k, dx, dy = cell_at(x, y)
		local t = plan.tiles[k]
		local w = t and t.swell
		local kinds = w and data.lava and opts.biome(k) == "lava" and data.lava[w.wide]
		if not kinds then return nil end
		dx, dy = grid.rotate(dx, dy, (4 - w.turn) % 4)
		dx, dy = dx + (w.number % w.wide - (w.wide - 1) / 2) * TILE, dy + (math.floor(w.number / w.wide) - (w.wide - 1) / 2) * TILE
		local pools, near, high = kinds[w.kind], 0.25, nil
		for i = 1, #pools, 4 do
			local d = math.sqrt((dx - pools[i]) ^ 2 + (dy - pools[i + 1]) ^ 2) - pools[i + 2]
			if d < near then near, high = d, pools[i + 3] end
		end
		return high and cells[k].z + high
	end

	-- The lowest ground within a step of a point: beside a cliff, height() lies between foot and top.
	function G.low(x, y)
		local k, dx, dy = cell_at(x, y)
		local c = cells[k]
		if not c then return 0 end
		if not c.grid then return c.z end
		local h00, h01, h10, h11 = around(c, dx, dy)
		return c.z + math.min(h00, h01, h10, h11)
	end

	-- Where a piece goes: a land piece about the middle of its cell, a piece of the game at its level.
	function G.place(e)
		local x0, y0, x1, y1 = grid.span(e.x, e.y, e.rot or 0, e.size_x or 1, e.size_y or 1)
		local cx, cy = (x0 + x1 + 1) * TILE / 2, (y0 + y1 + 1) * TILE / 2
		local c = cells[key(e.x + sx, e.y + sy)]
		local turn = e.wg_land and c.turn or e.rot or 0
		local a = turn * math.pi / 4
		local quat = { x = 0, y = 0, z = math.sin(a), w = math.cos(a) }
		if e.wg_land then return { x = cx, y = cy, z = c.z }, quat end
		local ox, oy = grid.rotate((e.size_x or 1) * TILE / 2, (e.size_y or 1) * TILE / 2, turn)
		return { x = cx - ox, y = cy - oy, z = c and c.z or 0 }, quat
	end

	function G.bridges() return {} end

	-- Peaks (M.rocks), in metres: { x, y, z, radius, size, yaw }.
	G.stones = {}
	function G.add_rocks(rocks)
		for _, r in ipairs(rocks) do
			local biome, yaw = opts.biome(key(math.floor(r.cx), math.floor(r.cy))), r.yaw
			if biome == "city" then yaw = math.floor(yaw / (math.pi / 2)) * math.pi / 2 end -- square with the streets
			G.stones[#G.stones + 1] = { x = (r.cx - sx) * TILE, y = (r.cy - sy) * TILE, z = r.z, radius = r.radius, high = r.high, size = r.size, yaw = yaw, biome = biome }
		end
	end

	-- The rock a point is in (or within `room` metres of), or nil.
	function G.stone(x, y, room)
		for i = 1, #G.stones do
			local r = G.stones[i]
			local d = r.radius + (room or 0)
			if (x - r.x) ^ 2 + (y - r.y) ^ 2 < d * d then return r end
		end
		return nil
	end

	-- Which part of the ground something at (x, y, z) stands on; `left` (from plan.flow) settles it on a
	-- ramp, which belongs to both its levels.
	local function part_at(x, y, z, left)
		local k = cell_at(x, y)
		local t = plan.tiles[k]
		if not t then return nil end
		if t.rise == 0 then return part(k, t.base) end
		local share = (z - t.base * M.STEP) / (t.rise * M.STEP)
		local lo, hi = part(k, t.base), part(k, t.base + t.rise)
		if left and t.rise == 1 and (t.a == "ramp" or t.b == "ramp") and share > 0.12 and share < 0.88 then
			return (left[hi] or math.huge) < (left[lo] or math.huge) and hi or lo
		end
		return share > 0.5 and hi or lo
	end

	-- Whether something at (x, y, z) can walk to the rest of the map.
	function G.open(x, y, z)
		local p = part_at(x, y, z)
		if not p then return false end
		local k = math.floor(p / 32)
		return plan.reached(k, p - k * 32 - 16)
	end

	-- The way of a patrol: the middles of the level cells on it and of the last cell, or nil without one.
	function G.way(x, y, tx, ty)
		local cells_on = plan.path((cell_at(x, y)), (cell_at(tx, ty)))
		if not cells_on then return nil end
		local out = {}
		for i, k in ipairs(cells_on) do
			if i == #cells_on or plan.tiles[k].rise == 0 then
				local cx, cy = unkey(k)
				out[#out + 1] = { (cx - sx + 0.5) * TILE, (cy - sy + 0.5) * TILE }
			end
		end
		return out
	end

	-- Whether something may be put down at a point: ground that can be walked to, not beside a cliff nor in a rock.
	function G.fit(x, y)
		if G.stone(x, y, 2) then return false end
		local h = G.height(x, y)
		return h - G.low(x, y) < M.LEAN and G.open(x, y, h)
	end

	-- Whether the straight line between two points crosses no cliff.
	function G.clear(x, y, tx, ty)
		local dx, dy = tx - x, ty - y
		local d = math.sqrt(dx * dx + dy * dy)
		local n = math.ceil(d / M.LOOK)
		local h = G.height(x, y)
		for i = 1, n do
			local g = G.height(x + dx * i / n, y + dy * i / n)
			if math.abs(g - h) > M.CLIMB * d / n then return false end
			h = g
		end
		return true
	end

	-- The point where the way goes from level l of cell k to another part, for the plan's own cells.
	local INSET, BESIDE = 3, 1.8 -- metres from a corner along a border, and from the border of a ramp
	local function crossing(k, l, n)
		local x, y = unkey(k)
		local nx, ny = unkey(n)
		local s = nx > x and 1 or nx < x and 3 or ny > y and 2 or 0
		local a, b = CORNER[s + 1], CORNER[(s + 1) % 4 + 1]
		local la, lb = plan.level(x + a[1], y + a[2]), plan.level(x + b[1], y + b[2])
		local f = la == lb and 0.5 or la == l and INSET / TILE or 1 - INSET / TILE
		return (x + a[1] + (b[1] - a[1]) * f - sx) * TILE, (y + a[2] + (b[2] - a[2]) * f - sy) * TILE
	end

	-- The two ends of the ramp of cell k beside its border s, from level l to the other one.
	local function climb(k, l, from_x, from_y)
		local t = plan.tiles[k]
		local x, y = unkey(k)
		local best, ends
		for i, s in ipairs(CROSSED[t.shape]) do
			if (i == 1 and t.a or t.b) == "ramp" then
				s = (s + t.turn) % 4
				local a, b = CORNER[s + 1], CORNER[(s + 1) % 4 + 1]
				if plan.level(x + a[1], y + a[2]) ~= l then a, b = b, a end
				local function inside(c)
					return (x + 0.5 + (c[1] - 0.5) * (1 - 2 * BESIDE / TILE) - sx) * TILE, (y + 0.5 + (c[2] - 0.5) * (1 - 2 * BESIDE / TILE) - sy) * TILE
				end
				local ax, ay = inside(a)
				local bx, by = inside(b)
				local d = (ax - from_x) ^ 2 + (ay - from_y) ^ 2
				if not best or d < best then best, ends = d, { ax, ay, bx, by } end
			end
		end
		return ends[1], ends[2], ends[3], ends[4]
	end

	local ways, order = {}, {}
	local function way_to(p)
		local w = ways[p]
		if not w then
			local k = math.floor(p / 32)
			local next_part, left = plan.flow(k, p - k * 32 - 16)
			w = { next = next_part, left = left }
			ways[p] = w
			order[#order + 1] = p
			if #order > M.KEEP then ways[table.remove(order, 1)] = nil end
		end
		return w
	end

	-- Where something at (x, y, z) walks to next to reach (gx, gy, gz): nil when it can go straight there,
	-- or when there is no way.
	function G.toward(x, y, z, gx, gy, gz)
		if G.clear(x, y, gx, gy) then return nil end
		local goal = part_at(gx, gy, gz)
		if not goal then return nil end
		local w = way_to(goal)
		local p = part_at(x, y, z, w.left)
		if not p or not w.next[p] then return nil end
		local px, py, best_x, best_y = x, y, nil, nil
		local n = 0
		local function try(tx, ty)
			px, py = tx, ty
			if (tx - x) ^ 2 + (ty - y) ^ 2 < 1 then return end
			n = n + 1
			if not best_x or G.clear(x, y, tx, ty) then best_x, best_y = tx, ty end
		end
		do -- half way up a ramp: across to its border and to the end of it first
			local k = math.floor(p / 32)
			local t, l = plan.tiles[k], p - k * 32 - 16
			if t.rise == 1 and (t.a == "ramp" or t.b == "ramp") and math.abs(z - l * M.STEP) > 1.2 then
				local ax, ay, bx, by = climb(k, l, x, y)
				local ex, ey = bx - ax, by - ay
				local f = math.max(0, math.min(1, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)))
				try(ax + ex * f, ay + ey * f)
				try(ax, ay)
			end
		end
		while n < M.AHEAD and w.next[p] ~= p do
			local q = w.next[p]
			local k, m = math.floor(p / 32), math.floor(q / 32)
			local l = p - k * 32 - 16
			if k == m then
				local ax, ay, bx, by = climb(k, l, px, py)
				try(ax, ay)
				try(bx, by)
			else
				local t = plan.tiles[k]
				if (t.shape == "hill" and l == t.base) or (t.shape == "dip" and l ~= t.base) then
					-- Round the corner, not over it.
					local ox, oy = grid.rotate(4.5, 4.5, t.turn)
					local cx, cy = unkey(k)
					try((cx + 0.5 - sx) * TILE + ox, (cy + 0.5 - sy) * TILE + oy)
				end
				try(crossing(k, l, m))
			end
			p = q
		end
		if w.next[p] == p and n < M.AHEAD then try(gx, gy) end
		return best_x, best_y
	end

	-- The same for a walker, whose choice is kept in `state` until it gets there, so that it never wavers
	-- between two ways.
	function G.guide(state, x, y, z, gx, gy, gz)
		if state.x then
			local d = (state.x - x) ^ 2 + (state.y - y) ^ 2
			state.n = state.n + 1
			if d > 2.25 and state.n < M.PATIENCE and not (state.n % 4 == 0 and G.clear(x, y, gx, gy)) then return state.x, state.y end
		end
		state.x, state.y = G.toward(x, y, z, gx, gy, gz)
		state.n = 0
		return state.x, state.y
	end

	return G
end

return M
