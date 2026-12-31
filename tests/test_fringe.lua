-- The ground of one biome that runs out over that of its neighbour (src/fringe.lua).
local rng = obsidian.module("src/rng")
local grid = obsidian.module("src/grid")
local fringe = obsidian.module("src/fringe")

local T = {}
local function test(name, fn) T[#T + 1] = { name, fn } end
local key = grid.key
local DATA = { strips = 6, patches = { 3.4, 1.7, 0.9 }, variants = 3, rise = { 0, 0, 0.18, 0.63, 1.26, 1.9, 2.8, 4.1, 5.7 } }

-- A map of 6 by 6 cells, one biome on each side of x = 72.
local function halves(a, b)
	local out = {}
	for x = 0, 5 do for y = 0, 5 do out[key(x, y)] = x < 3 and a or b end end
	return out
end

local function plan(cells, height, seed, walls)
	return fringe.plan({ cells = cells, walls = walls, height = height or function() return 0 end, data = DATA, rng = rng.new(seed or 1, "fringe") })
end

-- A point of a piece's own space on the map.
local function at(p, x, y, z)
	local q = p.quat
	local tx, ty, tz = 2 * (q.y * z - q.z * y), 2 * (q.z * x - q.x * z), 2 * (q.x * y - q.y * x)
	return p.x + x + q.w * tx + q.y * tz - q.z * ty, p.y + y + q.w * ty + q.z * tx - q.x * tz, p.z + z + q.w * tz + q.x * ty - q.y * tx
end

test("fringe: a level border gets one strip a cell, from the ground that drifts out over the other", function()
	for _, case in ipairs({ { "snow", "city", "snow", 1 }, { "city", "snow", "snow", -1 }, { "forest", "desert", "desert", -1 }, { "lava", "forest", "lava", 1 }, { "snow", "lava", "lava", -1 } }) do
		local list = plan(halves(case[1], case[2]))
		eq(#list, 6, "pieces")
		local rows = {}
		for _, p in ipairs(list) do
			yes(p.piece:find("^" .. case[3] .. "/strip_[1-6]$"), p.piece)
			near(p.x, 72, 1e-6, "on the border")
			near(p.z, 0, 1e-6)
			rows[math.floor(p.y / 24)] = true
			local x, y = at(p, 0, 3, 0)
			near(x, 72 + 3 * case[4], 1e-6, "it runs out over the other side")
			near(y, p.y, 1e-6)
		end
		for y = 0, 5 do yes(rows[y], "row " .. y) end
	end
end)

test("fringe: one biome has no borders, and the same seed lays the same pieces", function()
	eq(#plan(halves("snow", "snow")), 0)
	local a, b, c = plan(halves("snow", "lava"), nil, 5), plan(halves("snow", "lava"), nil, 5), plan(halves("snow", "lava"), nil, 6)
	local same, kinds = true, {}
	for i = 1, #a do
		eq(a[i].piece, b[i].piece)
		same = same and a[i].piece == c[i].piece
		kinds[a[i].piece] = true
	end
	yes(not same, "another seed, another border")
	yes(next(kinds, next(kinds)), "the strips differ along a border")
end)

test("fringe: patches lie on the slope of a ramp and hide the border on it", function()
	-- Up along the border, 10 metres a cell, over the third row.
	local function height(_, y) return math.max(0, math.min(10, (y - 48) * 10 / 24)) end
	local cells, list = halves("desert", "forest"), nil
	list = plan(cells, height)
	local strips, patches = 0, {}
	for _, p in ipairs(list) do
		if p.piece:find("strip") then
			strips = strips + 1
			near(p.z, height(p.x, p.y), 1e-6)
		else
			yes(p.piece:find("^desert/patch[1-3]_[1-3]$"), p.piece)
			patches[#patches + 1] = p
			local size = tonumber(p.piece:match("patch(%d)"))
			local r = DATA.patches[size]
			for a = 0, 7 do
				local x, y, z = at(p, r * math.cos(a * math.pi / 4), r * math.sin(a * math.pi / 4), 0)
				yes(z - height(x, y) < 0.16, "the rim hangs " .. (z - height(x, y)) .. " over the ground")
			end
		end
	end
	yes(strips >= 3 and strips <= 5, "strips " .. strips)
	-- Every place of the border on the ramp lies under the middle of a patch.
	for y = 50, 70 do
		local covered = false
		for _, p in ipairs(patches) do
			local r = DATA.patches[tonumber(p.piece:match("patch(%d)"))]
			covered = covered or (p.x - 72) ^ 2 + (p.y - y) ^ 2 < (0.75 * r) ^ 2
		end
		yes(covered, "the border shows at " .. y)
	end
end)

test("fringe: nothing hangs over the edge of a cliff", function()
	local function height(_, y) return y < 60 and 0 or 20 end
	for _, p in ipairs(plan(halves("desert", "snow"), height)) do
		local reach = p.piece:find("strip") and 13 or DATA.patches[tonumber(p.piece:match("patch(%d)"))] * 0.8
		yes(math.abs(p.y - 60) > reach or p.z < 1, p.piece .. " at " .. p.y)
	end
end)

test("fringe: the ground of a wall runs out over the ground of the map, up a ramp too", function()
	-- The three columns in the west are walls. The ground beside them climbs 10 metres over the third row.
	local walls = {}
	for x = 0, 2 do for y = 0, 5 do walls[key(x, y)] = true end end
	local function ramp(y) return math.max(0, math.min(10, (y - 48) * 10 / 24)) end
	for _, case in ipairs({ { "snow", "city" }, { "desert", "forest" }, { "city", "snow" } }) do
		local flat = plan(halves(case[1], case[2]), nil, 3, walls)
		eq(#flat, 6)
		for _, p in ipairs(flat) do yes(p.piece:find("^" .. case[1] .. "/strip_"), p.piece) end
		-- The height data knows nothing of the ground in a wall: it answers the foot of the ramp there.
		local list, patches = plan(halves(case[1], case[2]), function(x, y) return x < 72 and 0 or ramp(y) end, 3, walls), 0
		for _, p in ipairs(list) do
			yes(p.piece:find("^" .. case[1] .. "/"), p.piece)
			near(p.z, ramp(p.y), 0.35, p.piece .. " at " .. p.y)
			if p.piece:find("patch") then patches = patches + 1 end
		end
		yes(patches > 8, "patches " .. patches)
		for y = 50, 70 do
			local covered = false
			for _, p in ipairs(list) do
				local r = DATA.patches[tonumber(p.piece:match("patch(%d)")) or 0] or 0
				covered = covered or (p.x - 72) ^ 2 + (p.y - y) ^ 2 < (0.75 * r) ^ 2
			end
			yes(covered, "the border shows at " .. y)
		end
	end
end)

test("fringe: the border between two walls is hidden from the ground up to the rocks", function()
	-- Walls in the two rows in the south, ground in the north.
	local walls = {}
	for x = 0, 5 do for y = 0, 1 do walls[key(x, y)] = true end end
	local list = plan(halves("snow", "desert"), nil, 3, walls)
	local lowest = 48
	for d = 0, 5 do
		local covered = false
		for _, p in ipairs(list) do
			local r = DATA.patches[tonumber(p.piece:match("patch(%d)")) or 0]
			if r then
				covered = covered or (p.x - 72) ^ 2 + (p.y - (48 - d)) ^ 2 < (0.8 * r) ^ 2
			else
				covered = covered or p.y - 13 < 48 - d
			end
		end
		yes(covered, "the border shows " .. d .. " metres into the wall")
	end
	for _, p in ipairs(list) do
		yes(p.piece:find("^snow/"), p.piece)
		if p.y < 48 then
			lowest = math.min(lowest, p.y)
			local d = 48 - p.y
			local i = math.floor(d)
			near(p.z, DATA.rise[i + 1] + (DATA.rise[i + 2] - DATA.rise[i + 1]) * (d - i), 0.4, "it lies on the slope at the foot of the wall")
		end
	end
	yes(lowest > 40, "nothing inside the rocks: " .. lowest)
end)

return T
