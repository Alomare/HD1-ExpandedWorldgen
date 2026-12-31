-- Enemies on levels of ground (src/walkers.lua), on stand-ins for the game's classes that set the wish to
-- move as the game does: straight at the target, on every frame.
local rng = obsidian.module("src/rng")
local grid = obsidian.module("src/grid")
local land = obsidian.module("src/land")
local data = obsidian.module("src/landdata")
local walkers = obsidian.module("src/walkers")

local T = {}
local function test(name, fn) T[#T + 1] = { name, fn } end
local key, unkey = grid.key, grid.unkey

local G
local cast_with
local function game()
	local E = {}
	E.EnemyComponent = { update_target = function(_, _, d) d.state.target_unit = d.state.target and "player" end }
	E.EnemyHelper = { calculate_movement = function(_, wanted) return wanted end }
	E.PhysicsWorld = { make_raycast = function() return { cast = function(_, _, dir) cast_with = dir end } end }
	local saved = rawget(_G, "Vector3")
	_G.Vector3 = function(x, y, z) return { x = x, y = y, z = z } end
	walkers.install(function(target, method, fn)
		local original = E[target][method]
		E[target][method] = function(...) return fn(original, ...) end
	end, function() return G end, function(text) error(text) end)
	return E, function() _G.Vector3 = saved end
end

local function ground(seed)
	local cells = {}
	for x = 0, 11 do for y = 0, 10 do cells[key(x, y)] = true end end
	local p = land.plan({ cells = cells, fixed = { { key(3, 3) }, { key(9, 8) } }, rng = rng.new(seed, "land"), opts = { levels = 3, cover = 0.6, ramps = 0.5 } })
	return land.ground(p, data, { biome = function() return "desert" end, rng = rng.new(seed, "g") }), p, cells
end

test("walkers: an enemy behind a cliff comes to its target over the ramps, whatever the game wishes each frame", function()
	local E, done = game()
	local walked, straight = 0, 0
	for seed = 1, 12 do
		local p, cells
		G, p, cells = ground(seed)
		local tx, ty = 3 * 24 + 12, 3 * 24 + 12
		for _, k in ipairs(grid.sorted(cells)) do
			local x, y = unkey(k)
			x, y = x * 24 + 12, y * 24 + 12
			if k % 5 == 0 and G.open(x, y, G.height(x, y)) and not p.closed[k] then
				local s = { position = { x = x, y = y, z = G.height(x, y) }, target = { x = tx, y = ty, z = G.height(tx, ty) }, wanted_movement = { x = 0, y = 0, z = 0 },
					mover_state = {}, enemy_helper = {} }
				local frame, there = 0, false
				while frame < 6000 and not there do
					local dx, dy = tx - s.position.x, ty - s.position.y
					local d = math.sqrt(dx * dx + dy * dy)
					there = d < 3.5
					s.wanted_movement.x, s.wanted_movement.y = dx / d, dy / d -- the state's own update
					if frame % 5 == 0 then E.EnemyComponent.update_target({}, "enemy", { state = s }) end
					local v = E.EnemyHelper.calculate_movement(s.enemy_helper, { x = s.wanted_movement.x, y = s.wanted_movement.y, z = 0 })
					local nx, ny = s.position.x + v.x * 0.4, s.position.y + v.y * 0.4
					local h = G.height(nx, ny)
					yes(h - s.position.z < 0.9, "seed " .. seed .. ": never up a cliff: " .. s.position.z .. " to " .. h)
					s.position.x, s.position.y, s.position.z = nx, ny, h
					frame = frame + 1
				end
				yes(there, "seed " .. seed .. ": there")
				walked = walked + 1
				if not s.wg_way then straight = straight + 1 end
			end
		end
	end
	done()
	yes(walked > 100, "walks: " .. walked)
end)

test("walkers: one that backs off, charges or patrols flat ground is left alone", function()
	local E, done = game()
	G = ground(3)
	local z = G.height(84, 84)
	local function wish(x, y, more)
		local s = { position = { x = 84, y = 84, z = z }, target = { x = 200, y = 200, z = 0 }, wanted_movement = { x = x, y = y, z = 0 }, mover_state = {}, enemy_helper = {} }
		for k, v in pairs(more or {}) do s[k] = v end
		E.EnemyComponent.update_target({}, "enemy", { state = s })
		local v = E.EnemyHelper.calculate_movement(s.enemy_helper, { x = x, y = y, z = 0 })
		near(v.x, x, 1e-9) near(v.y, y, 1e-9)
	end
	wish(-0.7071, -0.7071)
	wish(1, 0)
	wish(0.7071, 0.7071, { mover_state = { lock_direction = true } })
	G = nil
	wish(0.7071, 0.7071)
	done()
end)

test("walkers: a ray at the feet climbs a ramp with the ground, and stays level at a cliff", function()
	local E, done = game()
	local ray = E.PhysicsWorld.make_raycast({}, nil, "closest", "collision_filter", "ai_feeler")
	G = { height = function(x) return x * 0.5 end }
	ray:cast({ x = 0, y = 0, z = 0.75 }, { x = 1, y = 0, z = 0 }, 6)
	near(cast_with.z / cast_with.x, 0.5, 1e-6)
	ray:cast({ x = 0, y = 0, z = 0.75 }, { x = -1, y = 0, z = 0 }, 6)
	near(cast_with.z / -cast_with.x, -0.5, 1e-6)
	G = { height = function(x) return x > 3 and 10 or 0 end }
	ray:cast({ x = 0, y = 0, z = 0.75 }, { x = 1, y = 0, z = 0 }, 6)
	eq(cast_with.z, 0)
	G = nil
	done()
end)

-- The game's own search for the ground under an enemy (NavMeshMoverComponent.move_to_ground): a ray from
-- 3 m over the feet, a step ahead; ground more than 0.75 m up stops it, more than 0.375 m down is a fall.
local function mover(world)
	return function(_, pos, state)
		local from = { x = pos.x + state.movement.x, y = pos.y + state.movement.y, z = pos.z + 3 }
		local hit, at = world.cast(nil, from)
		state.on_ground, state.can_move = true, true
		if not hit then state.on_ground = false return pos.z end
		local up = at.z - pos.z
		if up < -0.375 then state.on_ground = false return pos.z - 0.2 end
		if up >= 0.75 or at.z >= 2 then state.can_move = false return 0 end
		return at.z
	end
end

test("walkers: feet follow ramps up and down, stop under a cliff and drop off the top of one", function()
	local _, done = game()
	local height
	local world = { cast = function(_, from)
		local h = height(from.x)
		if from.z < h then return false end
		return true, { x = from.x, y = from.y, z = h }
	end }
	local function step(x, z, dx)
		local s = { movement = { x = dx, y = 0, z = 0 } }
		local physics = { immediate_raycast = world.cast }
		local own = mover({ cast = function(w, from) return physics.immediate_raycast(w, from) end })
		local out = walkers.to_ground(G, physics, own, nil, { x = x, y = 0, z = z }, s)
		return out, s
	end
	-- A ramp of 28 degrees.
	height = function(x) return 20 + math.max(0, math.min(10, x * 0.53)) end
	G = { height = function(x) return height(x) end, low = function(x) return height(x) end }
	for x = 1, 15 do
		for _, d in ipairs({ 1, -1 }) do
			local z, s = step(x, height(x), d)
			near(z, height(x), 0.05, "on the ground at " .. x)
			yes(s.on_ground and s.can_move, "walking")
		end
	end
	-- A cliff of 10 m, whose height grid lies between foot and top over two metres.
	height = function(x) return x > 5 and 30 or 20 end
	G = { height = function(x) return 20 + 10 * math.max(0, math.min(1, (x - 4) / 2)) end, low = function() return 20 end }
	local z, s = step(4.5, 20, 1)
	eq(s.can_move, false, "no climbing")
	near(z, 20, 0.01, "and no jump")
	z, s = step(3, 20, 0.4)
	near(z, 20, 0.05)
	yes(s.can_move and s.on_ground, "walking at the foot")
	z, s = step(5.5, 30, -1)
	eq(s.on_ground, false, "falling")
	yes(z < 30 and z > 29, "a little each frame: " .. z)
	-- Under the ground (put there at height 0): lifted onto it.
	height = function() return 30 end
	G = { height = height, low = height }
	z = step(5, 0, 0)
	near(z, 30, 0.05, "lifted")
	done()
end)

return T
