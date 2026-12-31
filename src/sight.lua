-- Rocks, cliffs and towers between a camera and the Helldiver it looks at are hidden while they are in the
-- way, so that a camera from above still shows a Helldiver at the foot of a cliff. Only this player's
-- picture changes: what is hidden still stops bullets and feet.
local grid = obsidian.module("src/grid")

local M = {}
M.STEP = 2      -- metres between the points where the line of sight is held against the ground
M.CLOSE = 1.5   -- metres from the Helldiver where nothing counts
M.FAR = 60      -- metres of the line that are looked at
M.SLACK = 0.85  -- a rock counts as this much of its width

-- Whether the line from (ax, ay, az) to (bx, by, bz) goes through an upright drum { x, y, r, z0, z1 }.
function M.crossed(d, ax, ay, az, bx, by, bz)
	local dx, dy = bx - ax, by - ay
	local fx, fy = ax - d.x, ay - d.y
	local a, b, c = dx * dx + dy * dy, fx * dx + fy * dy, fx * fx + fy * fy - d.r * d.r
	local t0, t1 = 0, 1
	if a < 1e-9 then
		if c > 0 then return false end
	else
		local q = b * b - a * c
		if q <= 0 then return false end
		q = math.sqrt(q)
		t0, t1 = math.max(0, (-b - q) / a), math.min(1, (-b + q) / a)
		if t0 >= t1 then return false end
	end
	local z0, z1 = az + (bz - az) * t0, az + (bz - az) * t1
	return math.min(z0, z1) < d.z1 and math.max(z0, z1) > d.z0
end

-- A map's things that may be in the way, by cell. set(thing, hidden) does the drawing.
function M.new(set)
	local S = { cells = {}, hidden = {}, count = 0 }

	-- drum: { x, y, r, z0, z1 }; ground: true for the ground on top of a cliff, which is in the way where the
	-- line runs under it. cells: the keys of the cells it stands on.
	function S.add(thing, drum, ground, cells)
		local e = { thing = thing, drum = drum, ground = ground }
		S.count = S.count + 1
		for _, k in ipairs(cells) do
			S.cells[k] = S.cells[k] or {}
			table.insert(S.cells[k], e)
		end
	end

	-- lines: { { ax, ay, az, bx, by, bz }, ... }, each from a Helldiver to a camera. height(x, y): the ground.
	function S.update(lines, height)
		local now = {}
		for _, l in ipairs(lines) do
			local ax, ay, az = l[1], l[2], l[3]
			local dx, dy, dz = l[4] - ax, l[5] - ay, l[6] - az
			local d = math.sqrt(dx * dx + dy * dy + dz * dz)
			if d > M.CLOSE then
				local near, far = M.CLOSE / d, math.min(1, M.FAR / d)
				local n = math.max(1, math.ceil(d * (far - near) / M.STEP))
				local under, seen, last = {}, {}, nil
				for i = 0, n do
					local t = near + (far - near) * i / n
					local x, y, z = ax + dx * t, ay + dy * t, az + dz * t
					local cx, cy = math.floor(x / grid.TILE), math.floor(y / grid.TILE)
					local k = grid.key(cx, cy)
					if z < height(x, y) - 0.2 then under[k] = true end
					if k ~= last then
						last = k
						for ox = -1, 1 do for oy = -1, 1 do seen[grid.key(cx + ox, cy + oy)] = true end end
					end
				end
				local x0, y0, z0 = ax + dx * near, ay + dy * near, az + dz * near
				local x1, y1, z1 = ax + dx * far, ay + dy * far, az + dz * far
				for k in pairs(seen) do
					for _, e in ipairs(S.cells[k] or {}) do
						if not now[e] and (e.ground and under[k] or not e.ground and M.crossed(e.drum, x0, y0, z0, x1, y1, z1)) then now[e] = true end
					end
				end
			end
		end
		for e in pairs(S.hidden) do
			if not now[e] then
				S.hidden[e] = nil
				set(e.thing, false)
			end
		end
		for e in pairs(now) do
			if not S.hidden[e] then
				S.hidden[e] = true
				set(e.thing, true)
			end
		end
	end

	return S
end

return M
