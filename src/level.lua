-- The generator inside the game's level build. GeneratedLevel builds a map in steps (area, mission,
-- unique, extract, rare, special, edge, common, spawn), called one by one from three places: the
-- mission itself, the briefing's map and the planet screen's map. Each step is wrapped here and
-- does the game's own work on tables this mod prepared, so a profile shapes the map while the
-- placing of pieces, the edge and the objectives stay the game's code:
--
--   area      the game's area is measured, then replaced by the profile's shape and size
--   mission   the game's step, with the profile's budget and filter
--   unique, rare, special
--             the game's step once per biome, on that biome's part of the ground with its pieces
--             (before the special step, with `land`: the levels of the ground, src/land.lua; slopes take
--             their cells, and the pieces left to place fall on level ground)
--   edge      the game's step; each edge piece then takes the biome of the ground beside it
--   common    other biomes' ground is filled first; the game's step fills the rest and re-bases
--   after     backdrop rings, relief (heights and tilts), props are planned from the finished list
--   spawn     the game's step, with each piece loaded from its own biome, lifted and tilted
--
-- Every machine runs the same steps on the same seed, so every machine gets the same map.
local grid = obsidian.module("src/grid")
local rng_lib = obsidian.module("src/rng")
local shapes = obsidian.module("src/shapes")
local regions = obsidian.module("src/regions")
local relief_lib = obsidian.module("src/relief")
local land_lib = obsidian.module("src/land")
local sight_lib = obsidian.module("src/sight")
local fringe_lib = obsidian.module("src/fringe")
local walkers = obsidian.module("src/walkers")
local profiles = obsidian.module("src/profile")
local props_lib = obsidian.module("src/props")
local view_lib = obsidian.module("src/view")

local M = { rules = {}, active = nil, log = function() end }
M.NO_BACKDROP_SHEAR = false -- experiment
function M.dbg(k) local t = rawget(_G, "WG_DEBUG") return type(t) == "table" and t[k] end
-- The engine holds at most 65536 units in a world: a Vast map with four rings of backdrop reached
-- about 64600 once loaded, and the game hung or crashed as the player's gear spawned (seen in game,
-- 2026-11-23). The pieces of the map always load; the backdrop stops where the world would pass
-- the budget, which leaves room for what a mission spawns. UNIT_STEP: the most units one backdrop
-- piece was seen to hold, so the next one never takes the world past the budget.
M.UNIT_BUDGET = 45000
M.UNIT_STEP = 150
-- The map's own pieces can't be left out, so a map is planned no larger than OWN_UNITS would hold,
-- from the most units a cell of the map (edge included) brought in each biome: measured in game
-- (tests/data/units.lua) and worked out over the largest maps by tools/unit_stats.lua.
M.OWN_UNITS = 38000
M.UNITS_PER_CELL = { desert = 50, forest = 40, snow = 41, lava = 75, city = 40, other = 75 }
M.BRIDGE_PIECE = "common_1x1_genericdesert_01"
M.BRIDGE_UNITS = 52000 -- bridges stop where the world would pass this many units
M.SLIT = 0.5-- metres from a cell border where a ground ray may fall through a slit between tilted pieces
M.NUDGE = { { 0.6, 0 }, { -0.6, 0 }, { 0, 0.6 }, { 0, -0.6 } } -- where such a ray is cast again

local key, unkey = grid.key, grid.unkey
local LISTS = { "mission", "unique", "rare", "children", "special", "common", "extract", "droppoint",
	"edge_straight", "edge_fill", "edge_concave", "edge_convex" }
local NAMED = { "mission", "unique", "rare", "children", "special", "common" } -- what all_modules holds
local NEEDED = { "common", "extract", "edge_fill", "edge_concave", "edge_convex" } -- an empty one stops the game

local function G(name)
	return rawget(_G, name)
end

local function clone(v)
	if type(v) ~= "table" then return v end
	local out = {}
	for k, x in pairs(v) do out[k] = clone(x) end
	return out
end

local function index_of(list, value)
	for i = 1, #(list or {}) do
		if list[i] == value then return i end
	end
	return nil
end

-- The game drops pieces that don't go with the mission's faction (races[n] == false).
local function for_faction(list, faction)
	local out = {}
	for i = 1, #list do
		local m = list[i]
		if not (faction and m.races and m.races[faction] == false) then out[#out + 1] = m end
	end
	return out
end

local function same_piece(a, b)
	if a.size[1] ~= b.size[1] or a.size[2] ~= b.size[2] then return false end
	if (a.blocked == nil) ~= (b.blocked == nil) then return false end
	for i = 1, #(a.blocked or {}) do
		if a.blocked[i] ~= b.blocked[i] then return false end
	end
	local oa, ob = a.objectives or {}, b.objectives or {}
	if #oa ~= #ob then return false end
	for i = 1, #oa do
		local pa, pb = oa[i].position or {}, ob[i].position or {}
		if oa[i].name ~= ob[i].name or pa[1] ~= pb[1] or pa[2] ~= pb[2] then return false end
	end
	return true
end

local function find_named(list, name)
	for i = 1, #(list or {}) do
		if list[i].name == name then return list[i] end
	end
	return nil
end

-- Which rule speaks for this mission: the first that answers a profile.
local function ask_rules(ctx)
	for i = 1, #M.rules do
		local ok, p = true, nil
		if M.rules[i].on ~= false then ok, p = pcall(M.rules[i].fn, ctx) end
		if not ok then
			M.log("rule of " .. tostring(M.rules[i].owner) .. " failed: " .. tostring(p))
		elseif type(p) == "table" then
			return p, M.rules[i].owner
		end
	end
	return nil
end

-- Tags the pieces a step added: which step, which biome. A piece from the planet's own lists that
-- landed on another biome's ground becomes that biome's piece when it has the same one.
local function tag(self, wg, from, cat, biome, by_ground)
	local list = self.spawn_list
	for i = from + 1, #list do
		local e = list[i]
		if e.wg_cat == nil then
			e.wg_cat, e.wg_biome = cat, biome or 1
			if by_ground and wg.layout then
				local b = wg.layout.at(e.x, e.y)
				local other = b ~= 1 and wg.biomes[b] and find_named(wg.biomes[b].env[by_ground], e.level_name)
				local own = find_named(wg.biomes[1].env[by_ground], e.level_name)
				if other and own and same_piece(own, other) then e.wg_biome = b end
			end
		end
	end
end

-- A piece put on the map by this mod, the way the game's own placing does it (its fn_29 and fn_30):
-- the entry, the cells it takes out of the free ground, and the cells it claims.
local function place(self, module, x, y, rot, is_edge, claim)
	local e = {
		level_name = module.name, x = x, y = y, rot = rot,
		size_x = module.size[1], size_y = module.size[2],
		children = module.children, objectives = module.objectives, is_edge = is_edge,
		objective_hidden_data = module.objective_hidden_data,
		allow_children_outside = module.allow_children_outside, child_generation = module.child_generation,
		no_strat_zone = module.no_strat_zone, no_strat_zone_sphere = module.no_strat_zone_sphere,
		hide_on_map = module.hide_on_map, drop_position = module.drop_position,
	}
	if claim then
		local cells = grid.cells(x, y, rot, e.size_x, e.size_y, module.blocked)
		for i = 1, #cells do
			local k = key(cells[i][1], cells[i][2])
			self.collision_map[k] = e
			if self.area_map[k] then
				self.area_map[k] = nil
				local at = index_of(self.area_map_lookup, k)
				if at then table.remove(self.area_map_lookup, at) end
			end
		end
	end
	self.spawn_list[#self.spawn_list + 1] = e
	return e
end

----------------------------------------------------------------------------------------------------
-- initialize: is there a profile for this mission, and what does it settle on.

local function setup(self, world, seed)
	if self.mission_type_name ~= "mission" or #M.rules == 0 then return end
	local settings = G("EnvironmentSettings")
	local difficulty = G("DifficultySettings")
	if not settings or not settings.mission or not difficulty then return end
	local ctx = {
		seed = seed, layout = math.floor(seed / 10000000),
		environment = self.environment_name, enemy = self.enemy, difficulty = self.difficulty,
		time_of_day = self.time_of_day, mission_type = self.mission_type_name, preview = world == nil,
	}
	local asked, owner = ask_rules(ctx)
	if not asked then return end
	local stream = rng_lib.new(seed, "worldgen")
	local p = profiles.resolve(asked, ctx, stream)
	if profiles.is_plain(p) then return end

	local faction = index_of(difficulty.enemy_lookup, self.enemy)
	local wg = { profile = p, ctx = ctx, rng = stream, owner = owner, biomes = {}, extra = {} }
	wg.biomes[1] = { env = self.environment, name = self.environment_name, path = self.environment.path }
	for i = 2, #p.biomes do
		local source = settings.mission[p.biomes[i].env]
		if source and source.path and source.path ~= "" then
			local env = clone(source)
			for _, name in ipairs(LISTS) do env[name] = for_faction(env[name] or {}, faction) end
			wg.biomes[#wg.biomes + 1] = { env = env, name = p.biomes[i].env, path = env.path, weight = p.biomes[i].weight }
		end
	end
	wg.biomes[1].weight = p.biomes[1].weight

	-- The profile's own edits to the lists, on this level's copies only.
	if p.remix then
		for i = 1, #wg.biomes do
			local before = {}
			for _, name in ipairs(NEEDED) do before[name] = wg.biomes[i].env[name] end
			local ok, err = pcall(p.remix, wg.biomes[i].env, wg.biomes[i].name, ctx)
			if not ok then M.log("remix failed: " .. tostring(err)) end
			for _, name in ipairs(LISTS) do
				if type(wg.biomes[i].env[name]) ~= "table" then wg.biomes[i].env[name] = {} end
			end
			for _, name in ipairs(NEEDED) do
				if #wg.biomes[i].env[name] == 0 then wg.biomes[i].env[name] = before[name] end
			end
		end
	end
	if p.objectives.filter then
		local kept = {}
		for _, m in ipairs(self.environment.mission) do
			local ok, keep = pcall(p.objectives.filter, m, ctx)
			if ok and keep then kept[#kept + 1] = m end
		end
		-- The game draws from this list without looking: an empty one stops it.
		if #kept > 0 then self.environment.mission = kept end
	end

	-- Names to pieces, for the children step: every biome's, the planet's own first.
	local all = {}
	wg.piece_biome = {}
	for i = 1, #wg.biomes do
		for _, name in ipairs(NAMED) do
			for _, m in ipairs(wg.biomes[i].env[name] or {}) do
				if all[m.name] == nil then
					all[m.name] = m
					wg.piece_biome[m] = i
				end
			end
		end
	end
	self.all_modules = all

	-- Packages besides the game's own two: the other biomes', and the profile's.
	for i = 2, #wg.biomes do
		wg.extra[#wg.extra + 1] = wg.biomes[i].path .. self.enemy
	end
	for _, name in ipairs(p.packages) do
		if not index_of(wg.extra, name) then wg.extra[#wg.extra + 1] = name end
	end
	-- Relief closes the gaps between tilted pieces with hidden slabs (relief.bridges), loaded from
	-- the plainest piece of the game, a desert ground of two units.
	local desert = settings.mission.desert
	if p.relief and desert and desert.path and find_named(for_faction(desert.common or {}, faction), M.BRIDGE_PIECE) then
		wg.bridge = desert.path .. M.BRIDGE_PIECE
		local package = desert.path .. self.enemy
		if self.environment_name ~= "desert" and not index_of(wg.extra, package) then wg.extra[#wg.extra + 1] = package end
	end
	self.wg = wg
	M.log(("map %s: profile %s (%s), shape %s x%.2f, biomes %d, relief %s"):format(tostring(seed), p.id, tostring(owner),
		p.shape, p.size, #wg.biomes, p.relief and tostring(p.relief.height) or "off"))
end

----------------------------------------------------------------------------------------------------
-- area

local function reshape(self, wg)
	local p = wg.profile
	local own = shapes.from_area(self.area_map)
	local n0 = own and shapes.count(own)
	if not own then
		-- A web of paths (forest): the size counts its cells. The one cell of a Retaliatory Strike is left
		-- alone, and so is a web that keeps its shape and size.
		if #self.area_map_lookup < 4 or (p.shape == "vanilla" and p.size <= 1) then return end
		own = shapes.unpinch(shapes.from_area(self.area_map, true), wg.rng:fork("web"), math.floor(p.across / 2))
		n0 = math.max(1, math.floor(#self.area_map_lookup / 4 + 0.5))
	end
	local n = math.max(4, math.min(p.max_blocks, shapes.blocks_for(n0, p.size)))
	-- The units the map's own pieces would hold stay within M.OWN_UNITS (they always load, see
	-- M.UNIT_BUDGET): the heaviest biome of the map sets how many units a cell may bring.
	local per = 0
	for i = 1, #wg.biomes do per = math.max(per, M.UNITS_PER_CELL[wg.biomes[i].name] or M.UNITS_PER_CELL.other) end
	local most = shapes.most_blocks(M.OWN_UNITS / per)
	if n > most and n > n0 then
		n = math.max(n0, most)
		wg.capped = true
	end
	if p.shape == "vanilla" and n <= n0 then
		wg.blocks = n0
		return
	end
	local function build(blocks, tries)
		local stream = wg.rng:fork(tries == 0 and "area" or ("area" .. tries))
		if p.shape ~= "vanilla" then
			local opts = clone(p.shape_opts)
			opts.across = p.across
			return shapes.build(p.shape, blocks, stream, opts)
		end
		local half = math.floor(p.across / 2)
		-- The game's shape, grown from its border. Its blocks may already sit outside the limit
		-- the growing keeps to; they stay.
		return shapes.connected(shapes.unpinch(shapes.grow(own, blocks, stream, half, 0.5), stream, half))
	end
	-- Outlines with much edge for their ground (maze, islands) cover more cells than the fit
	-- assumes: the outline built is measured, and built again smaller while it would hold too many.
	local set, tries = build(n, 0), 0
	while shapes.footprint_cells(set) * per > M.OWN_UNITS and n > n0 and tries < 8 do
		tries = tries + 1
		n = math.max(n0, math.floor(n * 0.85))
		set = build(n, tries)
		wg.capped = true
	end
	for k in pairs(self.area_map) do self.area_map[k] = nil end
	for i = #self.area_map_lookup, 1, -1 do self.area_map_lookup[i] = nil end
	local x0, x1, y0, y1 = shapes.to_area(set, self.area_map, self.area_map_lookup)
	self.min_x, self.max_x, self.min_y, self.max_y = x0, x1, y0, y1
	self.width = (self.max_x - self.min_x) + 2
	self.height = (self.max_y - self.min_y) + 2
	wg.blocks = shapes.count(set)
end

local function lay_out(self, wg)
	if #wg.biomes < 2 then return end
	local x0, y0, x1, y1 = grid.bounds(self.area_map)
	if not x0 then return end
	local weights = {}
	for i = 1, #wg.biomes do weights[i] = wg.biomes[i].weight end
	wg.layout = regions.build(wg.profile.layout, #wg.biomes, weights, { x0, y0, x1, y1 }, wg.rng:fork("regions"))
end

----------------------------------------------------------------------------------------------------
-- The game's step once per biome, each on its own part of the free ground with its own pieces.

-- strips (optional): { x = { [border] = true }, y = ... }, lines no piece of this step may cross; the
-- step then runs once per biome and strip, with the map's width and height those of the part, which
-- is what sets how many tries the game's special step makes.
local function per_biome(self, wg, original, cat, strips, ...)
	if not wg.layout and not strips then
		local from = #self.spawn_list
		original(self, ...)
		tag(self, wg, from, cat, 1)
		return
	end
	local function index(set, v)
		local n = 0
		for border in pairs(set) do if border <= v then n = n + 1 end end
		return n
	end
	local env0, area0, lookup0 = self.environment, self.area_map, self.area_map_lookup
	local w0, h0 = self.width, self.height
	-- The parts: biome, then strip across, then strip along, in that order on every machine.
	local parts, order = {}, {}
	for i = 1, #lookup0 do
		local k = lookup0[i]
		if area0[k] then
			local x, y = unkey(k)
			local b = wg.layout and wg.layout.at(x, y) or 1
			local id = strips and string.format("%d/%04d/%04d", b, index(strips.x, x), index(strips.y, y)) or tostring(b)
			if not parts[id] then
				parts[id] = { b = b, area = {}, lookup = {}, x0 = x, y0 = y, x1 = x, y1 = y }
				order[#order + 1] = id
			end
			local p = parts[id]
			p.area[k] = true
			p.lookup[#p.lookup + 1] = k
			p.x0, p.y0, p.x1, p.y1 = math.min(p.x0, x), math.min(p.y0, y), math.max(p.x1, x), math.max(p.y1, y)
		end
	end
	table.sort(order)
	for _, id in ipairs(order) do
		local part = parts[id]
		local b, area, lookup = part.b, part.area, part.lookup
		if #lookup > 0 then
			local mine = {}
			for i = 1, #lookup do mine[i] = lookup[i] end
			local from = #self.spawn_list
			self.environment, self.area_map, self.area_map_lookup = wg.biomes[b].env, area, lookup
			if strips then self.width, self.height = part.x1 - part.x0 + 1, part.y1 - part.y0 + 1 end
			local ok, err = pcall(original, self, ...)
			self.environment, self.area_map, self.area_map_lookup = env0, area0, lookup0
			self.width, self.height = w0, h0
			if not ok then M.log(cat .. " step failed for " .. wg.biomes[b].name .. ": " .. tostring(err)) end
			-- What the step used is gone from its part; take it out of the whole.
			local used = false
			for i = 1, #mine do
				if not area[mine[i]] then
					area0[mine[i]] = nil
					used = true
				end
			end
			if used then
				local kept = {}
				for i = 1, #lookup0 do
					if area0[lookup0[i]] then kept[#kept + 1] = lookup0[i] end
				end
				for i = #lookup0, 1, -1 do lookup0[i] = nil end
				for i = 1, #kept do lookup0[i] = kept[i] end
			end
			tag(self, wg, from, cat, b)
		end
	end
end

----------------------------------------------------------------------------------------------------
-- mission: the game's budget is the difficulty; a profile scales it and may lift the caps.

local function with_budget(self, wg, original, ...)
	local o = wg.profile.objectives
	local difficulty, level_settings = G("DifficultySettings"), G("GeneratedLevelSettings")
	local points = difficulty and difficulty.calculate_mission_points
	local info = level_settings and level_settings.mission and level_settings.mission.objective_info
	local max0, unique0 = info and info.max_objectives, info and info.max_unique_objectives
	if points and o.scale ~= 1 then
		difficulty.calculate_mission_points = function(...)
			return math.max(1, math.floor(points(...) * o.scale + 0.5))
		end
	end
	if info and o.max then info.max_objectives = o.max end
	if info and o.max_unique then info.max_unique_objectives = o.max_unique end
	local ok, err = pcall(original, self, ...)
	if points then difficulty.calculate_mission_points = points end
	if info then info.max_objectives, info.max_unique_objectives = max0, unique0 end
	if not ok then error(err, 0) end
end

----------------------------------------------------------------------------------------------------
-- land: levels, cliffs and ramps over the cells, once everything a mission needs has its place.

M.LAND = "expandedworldgen/"

-- The plainest piece of a biome: what a slope is drawn as on the map.
local function plain_piece(biome)
	for _, m in ipairs(biome.env.common) do
		if m.size[1] == 1 and m.size[2] == 1 then return m end
	end
	return biome.env.common[1]
end

M.SMALL = 45 -- free cells under which the extraction's place is held for it
M.PEAKS = 0.14 -- peaks to every cell of a map, at the most rocks

local function raise_land(self, wg)
	local cells, groups, by_entry = {}, {}, {}
	for k in pairs(self.area_map) do cells[k] = true end
	for _, k in ipairs(grid.sorted(self.collision_map)) do
		cells[k] = true
		local e = self.collision_map[k]
		if not by_entry[e] then
			by_entry[e] = {}
			groups[#groups + 1] = by_entry[e]
		end
		table.insert(by_entry[e], k)
	end
	-- A piece in the hole of another one stands on its level.
	for _, e in ipairs(self.spawn_list) do
		local x0, y0, x1, y1 = grid.span(e.x, e.y, e.rot or 0, e.size_x or 1, e.size_y or 1)
		local mine = by_entry[e]
		if mine and (x1 > x0 or y1 > y0) then
			for x = x0, x1 do
				for y = y0, y1 do
					if cells[key(x, y)] then mine[#mine + 1] = key(x, y) end
				end
			end
		end
	end
	local function biome_at(k)
		local x, y = unkey(k)
		return wg.layout and wg.layout.at(x, y) or 1
	end
	local function biome_name(k) return wg.biomes[biome_at(k)].name end
	local data = obsidian.module("src/landdata")
	-- Room for the widest dunes, hills and craters is kept level.
	local kept = {}
	if not wg.profile.open and wg.profile.land.swells > 0 then
		local room = {}
		for k in pairs(cells) do room[k] = self.area_map[k] and not self.collision_map[k] or nil end
		kept = land_lib.landmarks(room, wg.rng:fork("landmarks"), data.swells, biome_name)
		for _, g in ipairs(kept) do groups[#groups + 1] = g end
	end
	local plan = land_lib.plan({ cells = cells, fixed = groups, rng = wg.rng:fork("land"), opts = wg.profile.land, city = function(k) return biome_name(k) == "city" end })
	-- What rolls or stands on the free ground takes its cells now: the steps that follow fill nearly every one.
	local free, n = {}, 0
	for k, t in pairs(plan.tiles) do
		n = n + 1
		free[k] = t.shape == "flat" and self.area_map[k] and not self.collision_map[k] or nil
	end
	if not wg.profile.open then
		land_lib.swells(plan, free, wg.rng:fork("swells"), data.swells, wg.profile.land.swells, biome_name, kept)
		land_lib.roads(plan, free, wg.rng:fork("roads"), wg.profile.land.roads, biome_name)
	end
	local G = land_lib.ground(plan, data, { biome = biome_name, rng = wg.rng:fork("ground") })
	for _, k in ipairs(grid.sorted(plan.tiles)) do
		if (plan.tiles[k].shape ~= "flat" or plan.tiles[k].swell or plan.tiles[k].road) and not self.collision_map[k] then
			local x, y = unkey(k)
			local b = biome_at(k)
			local e = place(self, { name = plain_piece(wg.biomes[b]).name, size = { 1, 1 } }, x, y, plan.tiles[k].turn, nil, true)
			e.wg_cat, e.wg_biome, e.wg_land = "land", b, M.LAND .. G.piece(k)
		end
	end
	wg.relief, wg.land_biome = G, biome_at
	wg.kept = {}
	if wg.profile.open then return end
	local rocks = land_lib.rocks(plan, free, wg.rng:fork("peaks"), data.pillars, math.floor(n * wg.profile.land.rocks * M.PEAKS + 0.5))
	for _, r in ipairs(rocks) do
		for _, k in ipairs(r.cells) do wg.kept[k] = true end
	end
	G.add_rocks(rocks)
end

-- Ground nobody can walk to is kept from the special step (enemy nests), and the ground of the peaks from
-- every step but the common one; fn runs without it.
-- Takes cells out of the free ground; the function it answers puts them back.
local function shut(self, cells)
	local out = {}
	for _, k in ipairs(cells) do
		if self.area_map[k] then
			self.area_map[k] = nil
			local at = index_of(self.area_map_lookup, k)
			if at then table.remove(self.area_map_lookup, at) end
			out[#out + 1] = k
		end
	end
	return function()
		for _, k in ipairs(out) do
			self.area_map[k] = true
			self.area_map_lookup[#self.area_map_lookup + 1] = k
		end
	end
end

local function on_open_land(self, wg, step, fn)
	local cells = {}
	for _, k in ipairs(grid.sorted(self.area_map)) do
		if wg.kept[k] or (step == "special" and wg.relief.plan.closed[k]) then cells[#cells + 1] = k end
	end
	local open = shut(self, cells)
	local ok, err = pcall(fn)
	open()
	if not ok then error(err, 0) end
end

-- A small map can fill up before its extraction is placed, and the game stops there. The room for it (and for the
-- drop point some missions add) is held back from the pieces before it.
local function hold_extraction(self, wg)
	if #self.area_map_lookup > M.SMALL then return end
	local held, taken = {}, {}
	for _, list in ipairs({ self.environment.extract or {}, self.environment.droppoint or {} }) do
		local w, h = 0, 0
		for _, m in ipairs(list) do w, h = math.max(w, m.size[1], m.size[2]), math.max(h, m.size[1], m.size[2]) end
		local spots = {}
		for _, k in ipairs(grid.sorted(self.area_map)) do
			local x, y = unkey(k)
			local cells = {}
			for i = 0, w - 1 do
				for j = 0, h - 1 do
					local at = key(x + i, y + j)
					if self.area_map[at] and not taken[at] then cells[#cells + 1] = at end
				end
			end
			if w > 0 and #cells == w * h then spots[#spots + 1] = cells end
		end
		if #spots > 0 then
			for _, k in ipairs(spots[wg.rng:fork("extraction"):int(1, #spots)]) do held[#held + 1], taken[k] = k, true end
		end
	end
	wg.open_extraction = shut(self, held)
end

-- The walls round the map, in place of the pieces of the game's edge step (from + 1 on).
local function wall_land(self, wg, from)
	for i = #self.spawn_list, from + 1, -1 do table.remove(self.spawn_list, i) end
	for _, k in ipairs(grid.sorted(self.collision_map)) do
		if self.collision_map[k].is_edge then self.collision_map[k] = nil end
	end
	for k in pairs(self.edge_map) do self.edge_map[k] = nil end
	local rim = wg.relief.plan.rim
	for _, k in ipairs(grid.sorted(rim)) do
		if not self.collision_map[k] then
			local x, y = unkey(k)
			local b = wg.land_biome(wg.relief.beside(k))
			local e = place(self, { name = plain_piece(wg.biomes[b]).name, size = { 1, 1 } }, x, y, rim[k].turn, true, true)
			e.wg_cat, e.wg_biome, e.hide_on_map = "edge", b, true
			e.wg_land = M.LAND .. wg.relief.piece(k)
			self.edge_map[k] = true
		end
	end
	-- Slim peaks on the ground that is still free: the game fills it with its plainest pieces next.
	local free, n = {}, 0
	for k in pairs(self.area_map) do
		if not self.collision_map[k] and not wg.kept[k] then free[k], n = true, n + 1 end
	end
	wg.relief.add_rocks(land_lib.rocks(wg.relief.plan, free, wg.rng:fork("rocks"), obsidian.module("src/landdata").pillars, math.floor(n * wg.profile.land.rocks + 0.5), true))
end

----------------------------------------------------------------------------------------------------
-- edge: each piece of the game's edge takes the biome of the ground it stands beside.

local EDGE_LISTS = { "edge_fill", "edge_straight", "edge_concave", "edge_convex" }

local function rebiome_edge(self, wg, from)
	local stream = wg.rng:fork("edge")
	for i = from + 1, #self.spawn_list do
		local e = self.spawn_list[i]
		e.wg_cat, e.wg_biome = "edge", 1
		local b = wg.layout and wg.layout.at(e.x, e.y) or 1
		if b ~= 1 then
			local list_name
			for _, name in ipairs(EDGE_LISTS) do
				if find_named(wg.biomes[1].env[name], e.level_name) then
					list_name = name
					break
				end
			end
			local fits = {}
			for _, m in ipairs(list_name and wg.biomes[b].env[list_name] or {}) do
				if m.size[1] == e.size_x and m.size[2] == e.size_y and not m.blocked then fits[#fits + 1] = m end
			end
			-- One draw for every piece on other ground, a fit or not, so the stream never depends on
			-- what a biome happens to have.
			local pick = stream:int(1, math.max(1, #fits))
			if #fits > 0 then
				e.level_name, e.wg_biome = fits[pick].name, b
			end
		end
	end
end

----------------------------------------------------------------------------------------------------
-- After the game re-based the finished map: backdrop, relief, props.

local function finish(self, wg, dx, dy)
	local p = wg.profile
	if wg.layout then wg.layout = regions.shifted(wg.layout, dx, dy) end
	if wg.strips then
		local moved = { x = {}, y = {} }
		for k in pairs(wg.strips.x) do moved.x[k - dx] = true end
		for k in pairs(wg.strips.y) do moved.y[k - dy] = true end
		wg.strips = moved
	end
	local x0, y0, x1, y1 = grid.bounds(self.collision_map)
	if not x0 then return end

	if wg.relief and wg.relief.land then
		wg.relief.shift(dx, dy)
		for _, e in ipairs(self.spawn_list) do e.wg_pos, e.wg_quat = wg.relief.place(e) end
	end

	if p.backdrop and not p.land then
		-- Rings of plain cliff outside the edge, so a low camera sees land where the map stops.
		local rings, stream = p.backdrop.rings, wg.rng:fork("backdrop")
		local near = {}
		for k in pairs(self.collision_map) do
			local cx, cy = unkey(k)
			for ax = -rings, rings do
				for ay = -rings, rings do
					local nk = key(cx + ax, cy + ay)
					if not self.collision_map[nk] then near[nk] = true end
				end
			end
		end
		for _, k in ipairs(grid.sorted(near)) do
			local cx, cy = unkey(k)
			local b = wg.layout and wg.layout.at(cx, cy) or 1
			local plain = {}
			for _, m in ipairs(wg.biomes[b].env.edge_fill or {}) do
				if m.size[1] == 1 and m.size[2] == 1 and not m.races and not m.objectives then plain[#plain + 1] = m end
			end
			local pick, rot = stream:int(1, math.max(1, #plain)), stream:int(0, 3)
			if #plain > 0 then
				local e = place(self, plain[pick], cx, cy, rot, true, false)
				e.wg_cat, e.wg_biome, e.wg_backdrop, e.hide_on_map = "backdrop", b, true, true
			end
		end
		x0, y0, x1, y1 = x0 - rings, y0 - rings, x1 + rings, y1 + rings
	end

	if p.relief then
		wg.relief = relief_lib.build(self.spawn_list, { x0, y0, x1, y1 }, wg.rng:fork("relief"), p.relief)
		if wg.relief then
			for _, e in ipairs(self.spawn_list) do
				if not (M.dbg("flat_backdrop") and e.wg_backdrop) and not M.dbg("flat_all") then e.wg_pos, e.wg_quat, e.wg_shear = wg.relief.place(e) end
			end
		end
	end

	if #p.props > 0 then
		wg.props = props_lib.plan(self.spawn_list, p.props, p.biomes, wg.rng:fork("props"))
	end
	wg.done = true
end

----------------------------------------------------------------------------------------------------
-- spawn: the game's step, with each piece's level taken from its own biome and put where the
-- relief says. The game asks for a level's object sets, then loads it, one piece after another.

local function path_of(wg, e)
	if e.wg_land then return e.wg_land end
	return (wg.biomes[e.wg_biome or 1] or wg.biomes[1]).path .. e.level_name
end

-- What a drawn unit of the land may hide: "top", the ground on top of a cliff; "rock", what stands on the ground;
-- nil for all other ground and for small stones, which never hide anybody. The mod's ground units carry a node of
-- that name (tools/terrain/unitw.py). rx, ry, rz: half its size.
function M.in_the_way(unit, rx, ry, rz)
	local Unit = G("Unit")
	if Unit.has_node(unit, "wg_top") then return "top" end
	if Unit.has_node(unit, "wg_ground") or rz < 1.3 or rx + ry < 1.6 then return nil end
	return "rock"
end

local function spawn(self, wg, original, spawner, register, ...)
	local list, at = self.spawn_list, 0
	local resource, proxy = G("LevelResource"), self.world_proxy
	local Vector3, Quaternion, Level = G("Vector3"), G("Quaternion"), G("Level")
	local names0 = resource.object_set_names
	local load0 = proxy.load_level_with_object_sets
	local had = rawget(proxy, "load_level_with_object_sets")
	-- Units in the world before the pieces load.
	local units = 0
	do
		local World = G("World")
		local got, n = pcall(function() return #World.units(proxy:get_world()) end)
		if got and n then units = n end
	end
	wg.cut = 0

	resource.object_set_names = function(path, ...)
		at = at + 1
		local e = list[at]
		return names0(e and path_of(wg, e) or path, ...)
	end
	proxy.load_level_with_object_sets = function(this, name, path, flag, sets, extra, pos, rot, ...)
		local e = list[at]
		if e then
			path = path_of(wg, e)
			if e.wg_pos then
				pos = Vector3(e.wg_pos.x, e.wg_pos.y, e.wg_pos.z)
				rot = Quaternion.from_elements(e.wg_quat.x, e.wg_quat.y, e.wg_quat.z, e.wg_quat.w)
			end
		end
		local level = load0(this, name, path, flag, sets, extra, pos, rot, ...)
		if e then e.wg_path = path end
		-- The unit budget: the backdrop, which only looks, is cut short where the world would get too
		-- close to the engine's limit (see M.UNIT_BUDGET). The game walks the list with ipairs, so
		-- what is cut is never loaded.
		local got, n = pcall(function() return #Level.units(level) end)
		units = units + (got and n or 0)
		local nxt = list[at + 1]
		if nxt and nxt.wg_backdrop and units + M.UNIT_STEP > M.UNIT_BUDGET then
			for k = #list, at + 1, -1 do
				if list[k].wg_backdrop then
					table.remove(list, k)
					wg.cut = (wg.cut or 0) + 1
				end
			end
		end
		return level
	end
	local ok, err = pcall(original, self, spawner, register, ...)
	resource.object_set_names = names0
	proxy.load_level_with_object_sets = had
	if not ok then error(err, 0) end

	-- What the game wrote on each level from its own flat spot.
	for _, e in ipairs(list) do
		if e.level and e.wg_path then
			Level.set_data(e.level, "level_path", e.wg_path)
			if e.wg_pos then
				Level.set_data(e.level, "pos", Vector3(e.wg_pos.x, e.wg_pos.y, e.wg_pos.z))
				Level.set_data(e.level, "rot", Quaternion.from_elements(e.wg_quat.x, e.wg_quat.y, e.wg_quat.z, e.wg_quat.w))
			end
		end
	end

	-- A tilted piece is drawn sheared onto its plane (relief.place): every unit's pose is that of the
	-- flat piece, lifted by the slope. The collision keeps the tilted load.
	local Unit, M4 = G("Unit"), G("Matrix4x4")
	if wg.relief and Unit and Unit.set_local_pose and M4 and Level.units then
		local sheared = 0
		local ok, err = pcall(function()
			for _, e in ipairs(list) do
				local sh = e.wg_shear
				if e.level and sh and not (M.NO_BACKDROP_SHEAR and e.wg_backdrop) then
					for _, u in ipairs(Level.units(e.level)) do
						local m = Unit.local_pose(u, 0)
						local t = M4.translation(m)
						local tx, ty, tz = relief_lib.sheared(sh, t)
						local function axis(v) return Vector3(relief_lib.sheared_axis(sh, v)) end
						Unit.set_local_pose(u, 0, M4.from_axes(axis(M4.x(m)), axis(M4.y(m)), axis(M4.z(m)), Vector3(tx, ty, tz)))
						sheared = sheared + 1
					end
				end
			end
		end)
		if not ok then M.log("shearing the ground failed: " .. tostring(err)) end
		wg.sheared = sheared
	end

	wg.units = {}
	if wg.props and #wg.props > 0 then
		local World = G("World")
		local world = proxy:get_world()
		for _, q in ipairs(wg.props) do
			local z = (wg.relief and wg.relief.height(q.x, q.y) or 0) + (q.lift or 0)
			local unit = World.spawn_unit(world, q.unit, Vector3(q.x, q.y, z), Quaternion(Vector3(0, 0, 1), q.yaw))
			wg.units[#wg.units + 1] = { unit = unit, x = q.x, y = q.y }
		end
	end
	-- Peaks on the free ground (land.rocks), each a level of its own.
	wg.peaks = {}
	if wg.relief and wg.relief.land then
		local ok, err = pcall(function()
			for i, r in ipairs(wg.relief.stones) do
				local path = ("%s%s/pillar_%d"):format(M.LAND, r.biome, r.size)
				local level = proxy:load_level_with_object_sets(("wg_peak_%d"):format(i), path, false, {}, nil,
					Vector3(r.x, r.y, r.z), Quaternion(Vector3(0, 0, 1), r.yaw))
				units = units + #Level.units(level)
				wg.peaks[i] = { level = level, x = r.x, y = r.y, radius = r.radius }
			end
		end)
		if not ok then M.log("peaks failed: " .. tostring(err)) end
	end
	-- The second halves of walls (land.ground).
	wg.extras = {}
	if wg.relief and wg.relief.land then
		local ok, err = pcall(function()
			for i, r in ipairs(wg.relief.extras) do
				local a = r.turn * math.pi / 4
				local level = proxy:load_level_with_object_sets(("wg_extra_%d"):format(i), M.LAND .. r.piece, false, {}, nil,
					Vector3(r.x, r.y, r.z), Quaternion.from_elements(0, 0, math.sin(a), math.cos(a)))
				units = units + #Level.units(level)
				wg.extras[i] = { level = level, x = r.x, y = r.y }
			end
		end)
		if not ok then M.log("extras failed: " .. tostring(err)) end
	end
	-- Bridges under the gaps between tilted pieces (relief.bridges): loaded hidden, collision only.
	wg.bridges = 0
	if wg.relief and wg.bridge and not M.dbg("no_bridges") then
		local ok, err = pcall(function()
			local cells = {}
			for i, e in ipairs(list) do
				if e.level and not e.wg_backdrop then
					local x0, y0, x1, y1 = grid.span(e.x, e.y, e.rot or 0, e.size_x or 1, e.size_y or 1)
					for cx = x0, x1 do
						for cy = y0, y1 do cells[key(cx, cy)] = i end
					end
				end
			end
			for i, b in ipairs(wg.relief.bridges(cells)) do
				if units + 8 > M.BRIDGE_UNITS then break end
				local level = proxy:load_level_with_object_sets(("wg_bridge_%d"):format(i), wg.bridge, false, {}, nil,
					Vector3(b.pos.x, b.pos.y, b.pos.z), Quaternion.from_elements(b.quat.x, b.quat.y, b.quat.z, b.quat.w))
				local own = Level.units(level)
				for _, u in ipairs(own) do Unit.set_unit_visibility(u, false) end
				units = units + #own
				wg.bridges = wg.bridges + 1
				wg.bridge_units = (wg.bridge_units or 0) + #own
			end
		end)
		if not ok then M.log("bridges failed: " .. tostring(err)) end
	end

	-- Which biome each cell's ground is, for its borders and for the light (M.light). Not all cells a piece
	-- spans are its own: the corner some leave out belongs to the piece that stands there.
	wg.cell_biome = {}
	for k, e in pairs(self.collision_map) do
		if e.level and not e.wg_backdrop then wg.cell_biome[k] = e.wg_biome or 1 end
	end
	-- The ground of one biome drifts out over that of the next (src/fringe.lua).
	wg.fringes = {}
	if #wg.biomes > 1 then
		local ok, err = pcall(function()
			local cells, walls = {}, {}
			for k, b in pairs(wg.cell_biome) do
				local name = wg.biomes[b].name
				cells[k] = fringe_lib.RANK[name] and name
				walls[k] = self.collision_map[k].wg_land and self.collision_map[k].is_edge or nil
			end
			local height = wg.relief and wg.relief.height or function() return 0 end
			for i, p in ipairs(fringe_lib.plan({ cells = cells, walls = walls, height = height, data = obsidian.module("src/landdata").fringe, rng = wg.rng:fork("fringe") })) do
				if units + 1 > M.BRIDGE_UNITS then break end
				local level = proxy:load_level_with_object_sets(("wg_fringe_%d"):format(i), M.LAND .. p.piece, false, {}, nil,
					Vector3(p.x, p.y, p.z), Quaternion.from_elements(p.quat.x, p.quat.y, p.quat.z, p.quat.w))
				units = units + #Level.units(level)
				wg.fringes[i] = { level = level, piece = p.piece, x = p.x, y = p.y }
			end
		end)
		if not ok then M.log("borders of biomes failed: " .. tostring(err)) end
	end

	-- Draw distances (src/view.lua): every piece's units the game doesn't track, with their size.
	do
		local ok, err = pcall(function()
			local EntityAux = G("EntityAux")
			local pieces, n = {}, 0
			wg.sight = sight_lib.new(M.draw_entry)
			local M4 = G("Matrix4x4")
			-- Rocks, cliffs and towers of the land, for the line of sight (src/sight.lua).
			local function in_sight(entry, pose, ext, x0, y0, x1, y1)
				local c = M4.translation(pose)
				-- The box is turned with its unit: how far it reaches along the world's axes.
				local rx, ry, rz = 0, 0, 0
				for axis, e in pairs({ x = ext.x, y = ext.y, z = ext.z }) do
					local d = M4[axis](pose)
					rx, ry, rz = rx + math.abs(d.x) * e, ry + math.abs(d.y) * e, rz + math.abs(d.z) * e
				end
				local what = M.in_the_way(entry.unit, rx, ry, rz)
				if not what then return end
				local cells = {}
				for cx = x0, x1 do for cy = y0, y1 do cells[#cells + 1] = key(cx, cy) end end
				wg.sight.add(entry, { x = c.x, y = c.y, r = (rx + ry) / 2 * sight_lib.SLACK, z0 = c.z - rz, z1 = c.z + rz }, what == "top", cells)
			end
			-- land: a piece made for this mod. far: how much farther than others it is drawn.
			local function add(level, x0, y0, x1, y1, land, far)
				local units, radii = {}, {}
				for _, u in ipairs(Level.units(level)) do
					-- Only the meshes drawn when the level loaded: levels hold units and meshes that are
					-- hidden on purpose (volumes, markers), and showing one again draws it (seen in game:
					-- red sheets over the map).
					local shown = {}
					if Unit.alive(u) and not (EntityAux and EntityAux.is_entity(u)) then
						for m = 0, Unit.num_meshes(u) - 1 do
							if Unit.mesh_visibility(u, m) then shown[#shown + 1] = m end
						end
					end
					if #shown > 0 then
						local got, pose, ext = pcall(Unit.box, u)
						local entry = { unit = u, meshes = shown, name = tostring(u), count = Unit.num_meshes(u) }
						units[#units + 1] = entry
						radii[#radii + 1] = ((got and ext) and math.sqrt(ext.x * ext.x + ext.y * ext.y + ext.z * ext.z) or 1) * (far or 1)
						if land and got and ext then in_sight(entry, pose, ext, x0, y0, x1, y1) end
					end
				end
				pieces[#pieces + 1] = view_lib.piece(x0, y0, x1, y1, units, radii)
				n = n + #units
			end
			for _, e in ipairs(list) do
				if e.level then
					local x0, y0, x1, y1 = grid.span(e.x, e.y, e.rot or 0, e.size_x or 1, e.size_y or 1)
					add(e.level, x0, y0, x1, y1, e.wg_land ~= nil, e.wg_land and e.wg_cat == "edge" and M.WALLS_FAR)
				end
			end
			for _, q in ipairs(wg.peaks) do
				local cx, cy = math.floor(q.x / grid.TILE + 0.5), math.floor(q.y / grid.TILE + 0.5)
				add(q.level, cx - 1, cy - 1, cx, cy, true, M.WALLS_FAR)
			end
			for _, q in ipairs(wg.extras) do
				local cx, cy = math.floor(q.x / grid.TILE), math.floor(q.y / grid.TILE)
				add(q.level, cx, cy, cx, cy, true, M.WALLS_FAR)
			end
			for _, q in ipairs(wg.fringes) do
				local cx, cy = math.floor(q.x / grid.TILE), math.floor(q.y / grid.TILE)
				add(q.level, cx, cy, cx, cy)
			end
			wg.view = { pieces = pieces, units = n, next = 1 }
		end)
		if not ok then M.log("draw distances failed: " .. tostring(err)) end
	end
	M.active = self
	wg.world_units = units
	M.log(("map spawned: %d pieces, %d props, %s level entities, highest ground %.1f m, %d units sheared, %d units in the world, %d backdrop pieces left out, %d bridges of %d units, steepest %.1f degrees, %d peaks, %d drifts between biomes"):format(#list, #wg.units,
		tostring(spawner and spawner.num_level_entities), wg.relief and wg.relief.top or 0, wg.sheared or 0, units, wg.cut or 0, wg.bridges or 0, wg.bridge_units or 0, wg.relief and wg.relief.steepest or 0, #wg.peaks, #wg.fringes))
end

----------------------------------------------------------------------------------------------------
-- The briefing and HUD map. The game draws every piece into one texture at a fixed number of
-- pixels a cell, which holds 26 cells; a wider map is drawn smaller, and the HUD stretches the part
-- of the texture it is told to (map_uv) back over map_size cells. Each piece is drawn with the map
-- material of its biome.

local function draw_map(self, wg)
	local World, Gui, Vector2, Vector3 = G("World"), G("Gui"), G("Vector2"), G("Vector3")
	local Vector2Aux, Rotation2D, Application = G("Vector2Aux"), G("Rotation2D"), G("Application")
	World.update(self.map_world)
	local side, cell = 1872, 72
	if G("IS_PSVITA") or not (G("IS_PS4") or G("IS_PC")) then side, cell = 1248, 48 end
	local most = math.max(self.width, self.height) + 2
	if most * cell > side then cell = math.floor(side / most) end
	self.map_size = Vector2Aux.box({}, Vector2(self.width + 2, self.height + 2))
	local u, v = (self.map_size.x * cell) / side, (self.map_size.y * cell) / side
	self.map_uv = { Vector2Aux.box({}, Vector2(0, 1 - v)), Vector2Aux.box({}, Vector2(u, 1)) }
	for _, e in ipairs(self.spawn_list) do
		if not e.wg_backdrop then
			local gui = (wg.guis and wg.guis[e.wg_biome or 1]) or self.map_gui
			local x, y = e.x - self.min_x, (e.y + 1) - self.min_y
			if e.rot == 1 then
				x = x + 1
			elseif e.rot == 2 then
				x, y = x + 1, y + 1
			elseif e.rot == 3 then
				y = y + 1
			end
			local size = Vector2(e.size_x * cell, e.size_y * cell)
			local pos = Vector3((1 + x) * cell, y * cell, 2)
			local turn = Rotation2D(pos, e.rot * math.pi * -0.5, pos)
			Gui.bitmap_3d(gui, e.level_name, turn, Vector3.zero(), 1, size)
		end
	end
	Application.render_world(self.map_world, self.map_camera, self.map_viewport, self.map_shading_environment)
end

----------------------------------------------------------------------------------------------------

local function packages()
	local boot = G("Boot")
	return boot and boot.package_manager
end

-- Hides or shows what the mod added for looks alone, by distance from a point: backdrop pieces
-- and props. Nothing the game placed is touched, so nothing it tracks changes.
function M.cull(x, y)
	local self = M.active
	local wg = self and self.wg
	if not (wg and wg.profile.cull and wg.done) then return end
	local Unit, Level = G("Unit"), G("Level")
	local far = wg.profile.cull * wg.profile.cull
	local function set(shown, units)
		for i = 1, #units do Unit.set_unit_visibility(units[i], shown) end
	end
	for _, e in ipairs(self.spawn_list) do
		if e.wg_backdrop and e.level then
			local dx, dy = (e.x + 0.5) * grid.TILE - x, (e.y + 0.5) * grid.TILE - y
			local shown = dx * dx + dy * dy <= far
			if e.wg_shown ~= shown then
				e.wg_shown = shown
				set(shown, Level.units(e.level))
			end
		end
	end
	for _, q in ipairs(wg.units or {}) do
		local dx, dy = q.x - x, q.y - y
		local shown = dx * dx + dy * dy <= far
		if q.shown ~= shown then
			q.shown = shown
			set(shown, { q.unit })
		end
	end
end

-- Draw distances (src/view.lua), for this player's camera at (x, y). M.view_scale: nil draws
-- everything; a number scales the distances. Pieces are gone through a share at a time, so a frame
-- never walks a whole map.
M.view_scale = 1
M.WALLS_FAR = 2 -- the rocks of walls and peaks are drawn this much farther than others: they are the skyline
M.VIEW_SHARE = 0.5 -- of the pieces each call
M.VIEW_CHANGES = 300 -- units shown or hidden in one frame at most; the rest wait for the next frames

-- A unit of the map is drawn while the camera is near enough and it isn't in the way (src/sight.lua).
local function draw(entry)
	-- Level units can be gone (destroyed by the level's flow or the game), and the handle of one
	-- can come back as another unit (seen in game: the game ended a few seconds into a city map).
	-- Touching either ends the game, so a unit is touched only while it is still the one recorded.
	if entry.dead then return end
	local Unit = G("Unit")
	if not Unit.alive(entry.unit) or tostring(entry.unit) ~= entry.name or Unit.num_meshes(entry.unit) ~= entry.count then
		entry.dead = true
		M.stale = (M.stale or 0) + 1
		if M.stale <= 3 then M.log("draw distances: a unit of the map is gone or replaced, left alone (" .. M.stale .. ")") end
		return
	end
	for _, m in ipairs(entry.meshes) do Unit.set_mesh_visibility(entry.unit, m, not entry.away and not entry.hidden) end
end

function M.draw_entry(entry, hidden)
	entry.hidden = hidden or nil
	draw(entry)
end

local function show(entry, on)
	entry.away = not on or nil
	draw(entry)
end

function M.view(x, y)
	local self = M.active
	local wg = self and self.wg
	local v = wg and wg.view
	if not v then return 0 end
	local scale, changed = M.view_scale, 0
	if not scale then
		if v.scaled then
			for _, p in ipairs(v.pieces) do view_lib.reset(p, show) end
			v.scaled = false
		end
		return 0
	end
	v.scaled = true
	local count = #v.pieces
	local step = math.max(1, math.ceil(count * M.VIEW_SHARE))
	for _ = 1, math.min(step, count) do
		if changed >= M.VIEW_CHANGES then break end
		local p = v.pieces[v.next]
		v.next = v.next % count + 1
		changed = changed + view_lib.update(p, x, y, scale, show)
	end
	return changed
end

-- What stands between the camera at (x, y, z) and this machine's Helldivers is hidden. who: their places,
-- { { x, y, z }, ... }. M.see_through false leaves everything drawn.
M.see_through = true
function M.sight(x, y, z, who)
	local self = M.active
	local wg = self and self.wg
	local S = wg and wg.sight
	if not S or S.count == 0 then return end
	local lines = {}
	if M.see_through then
		for i, p in ipairs(who) do lines[i] = { p[1], p[2], p[3], x, y, z } end
	end
	S.update(lines, wg.relief.height)
end

-- Light of other biomes. A viewport has one shading environment, the planet's, and the props of
-- another biome read values of their own biome's from it that no script can set (seen in game: city
-- vehicles drawn plain white on a desert planet, right again under the city's environment). While
-- the camera is over another biome's ground for LIGHT_DWELL seconds the viewport takes that biome's
-- environment, and the colours below ease from the old light to the new over LIGHT_EASE seconds.
-- Only this player's picture changes. M.biome_light false keeps the planet's light everywhere.
M.biome_light = true
M.LIGHT_DWELL = 1.5
M.LIGHT_EASE = 2
M.EASED = { { "exposure", "scalar" }, { "sun_color", "vector3" }, { "ambient_top_color", "vector3" },
	{ "ambient_bottom_color", "vector3" }, { "fog_color", "vector3" } }

-- The shading environment of a biome for a mission whose planet uses `name` (shading_environment_01
-- to 03, or a faction's). Every planet type has 01 and 02; city has no 03 and only some have the
-- faction ones, so those fall back to 01.
function M.light_name(path, name, env_name)
	if name == "shading_environment_01" or name == "shading_environment_02" then return path .. name end
	if name == "shading_environment_03" and env_name ~= "city" then return path .. name end
	return path .. "shading_environment_01"
end

-- Forests have lights that no other planet has: those of swamps ("swamp_day") and the flash of a storm
-- ("lightning"). Asked of another environment, the engine reads past its table and the game ends (seen in game: a
-- Helldiver in a swamp under the light of a city, lightning while the light was that of snow).
local HELD = { default = true, dawn = true, day = true, dusk = true, night = true } -- by every planet's environment
local function has_setting(path, name)
	local planet = type(path) == "string" and path:match("^env_(%a+)/")
	return not planet or planet == "forest" or HELD[name] or false
end

-- The settings, { name, weight, name, weight, ... }, that an environment holds.
function M.light_settings(path, settings)
	local out = {}
	for i = 1, #settings - 1, 2 do
		if has_setting(path, settings[i]) then out[#out + 1], out[#out + 2] = settings[i], settings[i + 1] end
	end
	return out
end

local function read_shading(SE, env, name, kind)
	local ok, v = pcall(SE[kind], env, name)
	if not ok or v == nil then return nil end
	if kind == "scalar" then return tonumber(v) end
	return { v.x or v[1], v.y or v[2], v.z or v[3] }
end

local function lerp(a, b, t)
	if type(a) == "number" then return a + (b - a) * t end
	return { a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t }
end

function M.light(x, y, dt)
	local self = M.active
	local wg = self and self.wg
	if not (wg and wg.cell_biome and #wg.biomes > 1) then return end
	local L = wg.light
	if not L then
		L = { current = 1, want = 1, wait = 0 }
		wg.light = L
	end
	local target = M.biome_light and (wg.cell_biome[key(math.floor(x / grid.TILE), math.floor(y / grid.TILE))] or L.want) or 1
	if target ~= L.want then L.want, L.wait = target, 0 end
	local v = self.world_proxy and self.world_proxy:viewport("game_viewport")
	if not v then return end
	if L.want ~= L.current then
		L.wait = L.wait + dt
		if L.wait >= M.LIGHT_DWELL or not M.biome_light then
			local SE = G("ShadingEnvironment")
			local env = v:get_shading_environment()
			local b = wg.biomes[L.want]
			local path = L.want == 1 and (self.environment.path .. self.shading_environment)
				or M.light_name(b.path, self.shading_environment, b.name)
			-- What is drawn now, then the new environment with the same settings blended in.
			local from, owned = {}, {}
			for _, e in ipairs(M.EASED) do
				local held = v.variable_values and v.variable_values[e[1]]
				if L.easing and L.easing.from[e[1]] then
					from[e[1]] = lerp(L.easing.from[e[1]], L.easing.to[e[1]], math.min(1, L.easing.t / M.LIGHT_EASE))
					owned[e[1]] = true
				elseif held == nil then
					from[e[1]] = read_shading(SE, env, e[1], e[2])
					owned[e[1]] = true
				end
			end
			local settings = M.light_settings(path, v.shading_environment_settings or {})
			v:set_shading_environment(path)
			if #settings >= 2 then v:set_shading_environment_settings(unpack(settings)) end
			SE.blend(env, v.shading_environment_settings)
			local to = {}
			for _, e in ipairs(M.EASED) do
				if owned[e[1]] then
					-- Out of the way while the new value is read.
					v:remove_shading_environment_variable(e[1])
					to[e[1]] = read_shading(SE, env, e[1], e[2])
					if not (from[e[1]] and to[e[1]]) then from[e[1]], to[e[1]] = nil, nil end
				end
			end
			L.easing = { from = from, to = to, t = 0 }
			L.current, L.wait = L.want, 0
		end
	end
	local E = L.easing
	if E then
		E.t = E.t + dt
		local t = math.min(1, E.t / M.LIGHT_EASE)
		t = t * t * (3 - 2 * t)
		for _, e in ipairs(M.EASED) do
			local a, b = E.from[e[1]], E.to[e[1]]
			if a and b then
				if E.t >= M.LIGHT_EASE then
					v:remove_shading_environment_variable(e[1])
				else
					v:set_shading_environment_variable(e[1], e[2], lerp(a, b, t))
				end
			end
		end
		if E.t >= M.LIGHT_EASE then L.easing = nil end
	end
end

-- The height of the ground at a world position in the mission being played: 0 on a flat map.
function M.height(x, y)
	local wg = not M.dbg("no_hooks") and M.active and M.active.wg
	if wg and wg.relief then return wg.relief.height(x, y) end
	return 0
end

-- How high the lava of a volcano stands at a position of the mission, nil where there is none.
function M.lava(x, y)
	local wg = not M.dbg("no_hooks") and M.active and M.active.wg
	if wg and wg.relief and wg.relief.lava then return wg.relief.lava(x, y) end
	return nil
end

function M.install(hook)
	-- A step of this mod that fails is logged and marks the level broken: the planning steps after it
	-- are then the game's own. The steps that load and draw (`always`) still run, because pieces
	-- already planned from another biome have to be loaded from that biome whatever happened since.
	local function guarded(name, fn, always)
		hook("GeneratedLevel", name, function(original, self, ...)
			local wg = self.wg
			if not wg or (wg.broken and not always) then return original(self, ...) end
			return fn(original, self, wg, ...)
		end)
	end
	local function try(wg, what, fn, ...)
		local ok, err = pcall(fn, ...)
		if not ok then
			wg.broken = true
			M.log(what .. " failed, the rest of this map is the game's own: " .. tostring(err))
		end
		return ok
	end

	hook("GeneratedLevel", "initialize", function(original, self, world, seed, ...)
		original(self, world, seed, ...)
		self.wg = nil
		local ok, err = pcall(setup, self, world, seed)
		if not ok then
			self.wg = nil
			M.log("setup failed: " .. tostring(err))
		end
	end)

	guarded("generate_area", function(original, self, wg)
		original(self)
		if try(wg, "area", reshape, self, wg) then try(wg, "biome layout", lay_out, self, wg) end
	end)

	guarded("generate_mission", function(original, self, wg, ...)
		local from = #self.spawn_list
		with_budget(self, wg, original, ...)
		tag(self, wg, from, "mission", 1, "mission")
		try(wg, "extraction", hold_extraction, self, wg)
	end)

	guarded("generate_extract", function(original, self, wg, ...)
		local from = #self.spawn_list
		if wg.open_extraction then wg.open_extraction() wg.open_extraction = nil end
		original(self, ...)
		tag(self, wg, from, "extract", 1, "extract")
	end)

	for _, step in ipairs({ "unique", "rare", "special" }) do
		guarded("generate_" .. step, function(original, self, wg, ...)
			if step == "special" and wg.profile.land then try(wg, "land", raise_land, self, wg) end
			if wg.broken then return original(self, ...) end
			if wg.profile.open then return end
			if wg.kept and wg.relief then
				local args, n = { ... }, select("#", ...)
				on_open_land(self, wg, step, function() per_biome(self, wg, original, step, nil, unpack(args, 1, n)) end)
				return
			end
			-- With relief, the special pieces (most of the wide ones) stay between the lines where the
			-- ground may change slope (relief.strips); unique and rare ones are placed one by one
			-- and keep the whole ground.
			local strips = nil
			if step == "special" and wg.profile.relief and not M.dbg("no_strips") then
				local ok, got = pcall(relief_lib.strips, self.spawn_list, self.area_map, wg.rng:fork("strips"))
				if ok then strips = got else M.log("relief strips failed: " .. tostring(got)) end
				wg.strips = strips
			end
			per_biome(self, wg, original, step, strips, ...)
		end)
	end

	guarded("generate_children", function(original, self, wg, ...)
		local from = #self.spawn_list
		original(self, ...)
		for i = from + 1, #self.spawn_list do
			local e = self.spawn_list[i]
			if e.wg_cat == nil then
				e.wg_cat = "children"
				e.wg_biome = wg.piece_biome[self.all_modules and self.all_modules[e.level_name]] or 1
			end
		end
	end)

	guarded("generate_edge", function(original, self, wg, ...)
		local from = #self.spawn_list
		local straight = self.environment.edge_straight
		-- Long edge pieces would tie the relief's profiles down all round the map.
		if wg.profile.relief and not M.dbg("keep_straight") then self.environment.edge_straight = {} end
		local ok, err = pcall(original, self, ...)
		self.environment.edge_straight = straight
		if not ok then error(err, 0) end
		if wg.relief and wg.relief.land then
			try(wg, "walls", wall_land, self, wg, from)
			return
		end
		try(wg, "edge biomes", rebiome_edge, self, wg, from)
	end)

	guarded("generate_common", function(original, self, wg, ...)
		if wg.layout then
			try(wg, "common ground", function()
				local stream = wg.rng:fork("common")
				for _, k in ipairs(grid.sorted(self.area_map)) do
					local x, y = unkey(k)
					local b = wg.layout.at(x, y)
					local list = wg.biomes[b].env.common
					local pick, rot = stream:int(1, math.max(1, #list)), stream:int(0, 3)
					if b ~= 1 and #list > 0 and not self.collision_map[k] and list[pick].size[1] == 1 and list[pick].size[2] == 1 then
						local e = place(self, list[pick], x, y, rot, nil, true)
						e.wg_cat, e.wg_biome = "common", b
					end
				end
			end)
		end
		local from, dx, dy = #self.spawn_list, self.min_x, self.min_y
		original(self, ...)
		tag(self, wg, from, "common", 1)
		try(wg, "finish", finish, self, wg, dx, dy)
	end)

	guarded("spawn_levels", function(original, self, wg, spawner, register, ...)
		spawn(self, wg, original, spawner, register, ...)
	end, true)

	-- The map of the briefing and the HUD.
	guarded("load_map", function(original, self, wg, ...)
		original(self, ...)
		try(wg, "map materials", function()
			local World, manager = G("World"), packages()
			wg.guis = { self.map_gui }
			for b = 2, #wg.biomes do
				manager:load_package(wg.biomes[b].path .. "map", true)
				wg.guis[b] = World.create_screen_gui(self.map_world, "immediate", "material", wg.biomes[b].path .. "map")
			end
		end)
	end, true)
	guarded("update_map", function(original, self, wg, ...)
		draw_map(self, wg)
	end, true)
	guarded("release_world", function(original, self, wg, ...)
		if wg.guis then
			local World = G("World")
			for b = 2, #wg.guis do pcall(World.destroy_gui, self.map_world, wg.guis[b]) end
			wg.guis = nil
		end
		if M.active == self then M.active = nil end
		return original(self, ...)
	end, true)

	-- Packages: the other biomes' and the profile's go with the game's own two.
	guarded("load_resources", function(original, self, wg, sync, ...)
		original(self, sync, ...)
		local manager = packages()
		for _, name in ipairs(wg.extra) do manager:load_package(name, sync) end
	end, true)
	guarded("load_map_package", function(original, self, wg, sync, ...)
		original(self, sync, ...)
		local manager = packages()
		for b = 2, #wg.biomes do manager:load_package(wg.biomes[b].path .. "map", sync) end
	end, true)
	guarded("unload_map_package", function(original, self, wg, ...)
		original(self, ...)
		local manager = packages()
		for b = 2, #wg.biomes do manager:unload_package(wg.biomes[b].path .. "map") end
	end, true)
	guarded("has_loaded_map_package", function(original, self, wg, ...)
		if not original(self, ...) then return false end
		local manager = packages()
		for b = 2, #wg.biomes do
			if not manager:is_package_online(wg.biomes[b].path .. "map") then return false end
		end
		return true
	end, true)
	guarded("has_loaded_resources", function(original, self, wg, ...)
		local manager = packages()
		for _, name in ipairs(wg.extra) do
			if not manager:is_package_online(name) then return false end
		end
		return original(self, ...)
	end, true)
	guarded("release_enemy_package", function(original, self, wg, ...)
		original(self, ...)
		local manager = packages()
		for _, name in ipairs(wg.extra) do manager:unload_package(name) end
		if M.active == self then M.active = nil end
	end, true)
	guarded("get_package_size_in_bytes", function(original, self, wg, ...)
		local total, manager = original(self, ...), packages()
		for _, name in ipairs(wg.extra) do total = total + (manager:get_size_in_bytes(name) or 0) end
		return total
	end, true)
	guarded("get_package_loaded_bytes", function(original, self, wg, ...)
		local total, manager = original(self, ...), packages()
		for _, name in ipairs(wg.extra) do total = total + (manager:get_loaded_bytes(name) or 0) end
		return total
	end, true)

	-- The game keeps found paths under a key that two pairs of cells can share once a map is wider
	-- than ten cells. With a profile the path is found again each time.
	-- On levels of ground, patrols are led over the ramps: the flat cells of the way, and the last one.
	guarded("get_waypoints", function(original, self, wg, from, to, ...)
		self.waypoints_cache = {}
		local G = wg.relief
		if G and G.land and wg.done then
			local target = self:get_closest_position_on_level(to)
			local way = G.way(from.x, from.y, target.x, target.y)
			if way then
				local out = {}
				for i, p in ipairs(way) do out[i] = { x = p[1], y = p[2], z = 0 } end
				return out
			end
		end
		return original(self, from, to, ...)
	end)

	-- Relief: SpawnManager casts a ray down from 100 m and takes the hit only between -0.5 and 1 m (a
	-- group spawn point between -0.2 and 1 m), the height of flat ground. On raised ground every try
	-- fails, and the players never drop. While a spawn's ray reports, the hit is given from the
	-- terrain's height, and what the game boxes in that moment (the spawn position) is put back up.
	local function on_ground(original, self, ...)
		local wg = not M.dbg("no_hooks") and M.active and M.active.wg
		local physics = G("PhysicsWorld")
		if not (wg and wg.relief and physics and physics.make_raycast) then return original(self, ...) end
		local make = physics.make_raycast
		physics.make_raycast = function(world, callback, ...)
			local function report(hit, pos, ...)
				local h = hit and pos and wg.relief and wg.relief.height(pos.x, pos.y) or 0
				-- Nothing comes down on a high rock, over the edge of a cliff or where nobody can go: told as
				-- ground out of reach, the game looks for another place.
				if hit and pos and wg.relief and wg.relief.land and not wg.relief.fit(pos.x, pos.y) then
					return callback(hit, G("Vector3")(pos.x, pos.y, 50), ...)
				end
				if h == 0 then return callback(hit, pos, ...) end
				local aux = G("Vector3Aux")
				local box = aux.box
				aux.box = function(t, v, ...)
					local r = box(t, v, ...)
					if type(r) == "table" and r.z then r.z = r.z + h end
					return r
				end
				local res = { pcall(callback, hit, G("Vector3")(pos.x, pos.y, pos.z - h), ...) }
				aux.box = box
				if not res[1] then error(res[2], 0) end
				return unpack(res, 2)
			end
			return make(world, report, ...)
		end
		local res = { pcall(original, self, ...) }
		physics.make_raycast = make
		if not res[1] then error(res[2], 0) end
		return unpack(res, 2)
	end
	hook("SpawnManager", "queue_spawn", on_ground)
	hook("SpawnManager", "queue_group_spawn", on_ground)

	-- Relief: an enemy's mover finds its height with a ray from 3 m above it, and takes ground only
	-- below 2 m and at most 0.75 m above its feet; on anything higher it may not move and its height
	-- becomes 0, under raised ground (seen in game: enemies 2 to 3 m under it). While it looks, the
	-- ray starts from the raised ground and everything is told from the terrain's height, which is
	-- added back to the height it answers.
	hook("NavMeshMoverComponent", "move_to_ground", function(original, self, pos, ...)
		local wg = not M.dbg("no_hooks") and M.active and M.active.wg
		local physics = G("PhysicsWorld")
		local Vector3 = G("Vector3")
		if not (wg and wg.relief and pos and physics and physics.immediate_raycast and Vector3) then return original(self, pos, ...) end
		local h = wg.relief.height(pos.x, pos.y)
		if h == 0 then return original(self, pos, ...) end
		local cast = physics.immediate_raycast
		local function pack(...) return { n = select("#", ...), ... } end
		local level = M.active
		physics.immediate_raycast = function(world, from, ...)
			local lift = wg.relief.height(from.x, from.y)
			local r = pack(cast(world, Vector3(from.x, from.y, from.z + lift), ...))
			-- A tilted piece's collision keeps the cosine of its tilt (only what is drawn is
			-- stretched), so a ray right on a border can fall through a slit of a few centimetres
			-- (seen in game, up to 30 cm on the steepest relief). Such a miss inside the map is
			-- cast again a little to each side.
			if not r[1] and relief_lib.on_border(from.x, from.y, M.SLIT) and level.collision_map
				and level.collision_map[key(math.floor(from.x / grid.TILE), math.floor(from.y / grid.TILE))] then
				for _, d in ipairs(M.NUDGE) do
					local again = pack(cast(world, Vector3(from.x + d[1], from.y + d[2], from.z + lift), ...))
					if again[1] and again[2] then
						again[2] = Vector3(from.x, from.y, again[2].z)
						r = again
						break
					end
				end
			end
			if r[1] and r[2] then r[2] = Vector3(r[2].x, r[2].y, r[2].z - lift) end
			return unpack(r, 1, r.n)
		end
		local res = { pcall(original, self, Vector3(pos.x, pos.y, pos.z - h), ...) }
		physics.immediate_raycast = cast
		if not res[1] then error(res[2], 0) end
		local z = res[2]
		if type(z) == "number" then z = z + h end
		return z, unpack(res, 3)
	end)

	-- Relief: what the game spawns below the ground is lifted to it. `get_closest_position_on_level`
	-- stays the game's: the camera calls it each frame from a point at z 0 and moves by the
	-- difference, so a lifted answer makes the camera climb without end.
	hook("EntitySpawner", "spawn_entity", function(original, self, path, pos, ...)
		local wg = not M.dbg("no_hooks") and M.active and M.active.wg
		if wg and wg.relief and pos then
			local ground = wg.relief.height(pos.x, pos.y)
			if pos.z < ground then pos = G("Vector3")(pos.x, pos.y, ground) end
		end
		return original(self, path, pos, ...)
	end)

	hook("ViewportProxy", "set_shading_environment_setting", function(original, self, name, ...)
		if type(name) == "string" and not has_setting(self.shading_environment_path, name) then return end
		return original(self, name, ...)
	end)

	walkers.install(hook, function()
		local wg = not M.dbg("no_walkers") and M.active and M.active.wg
		local G = wg and wg.relief
		return G and G.land and G or nil
	end, function(text) M.log(text) end)
end

return M
