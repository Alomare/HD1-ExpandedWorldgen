-- Enemies on levels of ground (src/land.lua). The game sends each enemy straight at its target and turns it
-- aside where a ray at its feet meets something, which is enough on flat ground. Here an enemy under a cliff
-- is told the way to the ramp instead, and its rays follow the slope of a ramp, which they would take for a
-- wall. Only the machine that runs an enemy does this; the others are sent where it goes, as ever.
local M = {}

M.SAME = 0.92    -- the cosine under which an enemy isn't going to its target (it backs off, or charges past)
M.NEAR = 3       -- metres from the target where nothing needs telling
M.REACH = 4      -- metres over which the slope under a ray is taken
M.STEEPEST = 0.9 -- metres up or down a metre: more is a cliff, which the ray should meet

local function unit_vector(x, y)
	local l = math.sqrt(x * x + y * y)
	if l < 1e-6 then return 0, 0, 0 end
	return x / l, y / l, l
end

-- Where an enemy is going, of the places the game keeps for it: its target or the next point of its patrol.
local function goal_of(state, wx, wy)
	local g = state.wg_way
	for i, name in ipairs({ "target", "target_patrol" }) do
		local goal = state[name]
		if goal and (i == 2 or state.target_unit) then
			local dx, dy, d = unit_vector(goal.x - state.position.x, goal.y - state.position.y)
			if d > M.NEAR and (dx * wx + dy * wy > M.SAME or (g and g.on and g.name == name and math.abs(g.x - wx) + math.abs(g.y - wy) < 1e-3)) then
				return goal, name
			end
		end
	end
	return nil
end

-- Points an enemy's wish to move at the way over the ramps, where there is a cliff between it and its goal.
function M.steer(G, state)
	local w, p = state.wanted_movement, state.position
	if not (w and p) then return end
	local wx, wy, l = unit_vector(w.x, w.y)
	if l < 0.1 or (state.mover_state and state.mover_state.lock_direction) then
		if state.wg_way then state.wg_way.on = false end
		return
	end
	local goal, name = goal_of(state, wx, wy)
	if not goal then
		if state.wg_way then state.wg_way.on = false end
		return
	end
	local g = state.wg_way or { walk = {} }
	state.wg_way = g
	if g.name ~= name then g.name, g.walk = name, {} end
	local z = name == "target" and goal.z or G.height(goal.x, goal.y)
	local nx, ny = G.guide(g.walk, p.x, p.y, p.z, goal.x, goal.y, z)
	g.on = nx ~= nil
	if not nx then return end
	local dx, dy, d = unit_vector(nx - p.x, ny - p.y)
	if d < 0.05 then g.on = false return end
	g.x, g.y = dx, dy
	w.x, w.y = dx * l, dy * l
end

-- The direction of a ray along the ground, from (x, y) toward (dx, dy): up or down with a ramp, level at a
-- cliff. Answers its z for a direction whose level part is one metre long.
function M.tilt(G, x, y, dx, dy, length)
	local reach = math.min(length, M.REACH)
	local rise = (G.height(x + dx * reach, y + dy * reach) - G.height(x, y)) / reach
	if math.abs(rise) > M.STEEPEST then return 0 end
	return rise
end

-- The game's NavMeshMoverComponent.move_to_ground on levels of ground. It looks for ground a step ahead with
-- a ray from 3 m over the feet and works in heights near 0, so everything is told to it from the feet. Off
-- the ramp's own slope, what is ahead is what is under the feet: enemies stand on a ramp, neither sunk in it
-- nor over it, and walking down one isn't a fall.
M.SOFT = 0.6 -- rises are told smaller by this, so the 0.75 m that stop an enemy are 1.25 m
M.DEEP = 3   -- metres under the ground from which an enemy is put back on it
function M.to_ground(G, physics, original, self, pos, state, ...)
	local V = rawget(_G, "Vector3")
	local x, y, base = pos.x, pos.y, pos.z
	local here = G.height(x, y)
	if base < G.low(x, y) - M.DEEP then base = here end
	local cast = physics.immediate_raycast
	physics.immediate_raycast = function(world, from, ...)
		local hit, at, a, b, c = cast(world, V(from.x, from.y, from.z + base), ...)
		local ahead = G.height(from.x, from.y)
		-- A ray that starts inside a cliff meets nothing, or ground under it.
		if ahead - base > 0.75 / M.SOFT and not (hit and at and at.z > base - 0.375) then
			local step = math.max(0.3, math.sqrt((from.x - x) ^ 2 + (from.y - y) ^ 2))
			if ahead - here > M.STEEPEST * step then return true, V(from.x, from.y, ahead - base), a, b, c end
		end
		if hit and at then
			local slope = ahead - here
			local step = math.max(0.3, math.sqrt((from.x - x) ^ 2 + (from.y - y) ^ 2))
			if math.abs(slope) > M.STEEPEST * step then slope = 0 end
			local up = at.z - slope - base
			at = V(at.x, at.y, up > 0 and up * M.SOFT or up)
		end
		return hit, at, a, b, c
	end
	local ok, z = pcall(original, self, V(x, y, 0), state, ...)
	physics.immediate_raycast = cast
	if not ok then error(z, 0) end
	if type(z) ~= "number" then return z end
	return base + (z > 0 and z / M.SOFT or z)
end

-- ground() answers the ground of the mission being played, or nil when it has no levels.
function M.install(hook, ground, log)
	local failed = false
	local function safely(fn, ...)
		if failed then return nil end
		local ok, v = pcall(fn, ...)
		if not ok then
			failed = true
			log("enemies are left to find their own way: " .. tostring(v))
			return nil
		end
		return v
	end

	local by_helper = setmetatable({}, { __mode = "v" })
	hook("EnemyComponent", "update_target", function(original, self, unit, data, ...)
		local a, b = original(self, unit, data, ...)
		local G = ground()
		if G and data and data.state then
			safely(M.steer, G, data.state)
			if data.state.enemy_helper then by_helper[data.state.enemy_helper] = data.state end
		end
		return a, b
	end)

	-- Between those updates the game sets the wish straight at the target again.
	hook("EnemyHelper", "calculate_movement", function(original, helper, wanted, ...)
		local state = ground() and by_helper[helper]
		local g = state and state.wg_way
		if g and g.on and wanted then
			local wx, wy, l = unit_vector(wanted.x, wanted.y)
			if l > 0.1 and goal_of(state, wx, wy) then wanted = rawget(_G, "Vector3")(g.x * l, g.y * l, 0) end
		end
		return original(helper, wanted, ...)
	end)

	hook("PhysicsWorld", "make_raycast", function(original, world, callback, mode, kind, filter, ...)
		local ray = original(world, callback, mode, kind, filter, ...)
		if filter ~= "ai_feeler" and filter ~= "npc_ai_feeler" then return ray end
		local own = {}
		function own.cast(_, from, dir, length, ...)
			local G = ground()
			if G and length and length > 0 then
				local z = safely(M.tilt, G, from.x, from.y, dir.x, dir.y, length)
				if z and z ~= 0 then
					local l = math.sqrt(1 + z * z)
					dir = rawget(_G, "Vector3")(dir.x / l, dir.y / l, z / l)
				end
			end
			return ray:cast(from, dir, length, ...)
		end
		return own
	end)
end

return M
