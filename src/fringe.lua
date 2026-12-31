-- Where two biomes meet. The ground of one drifts out over that of the other, or the border would be a line as
-- straight as the lattice of the cells. A level border gets a strip along it (tools/terrain/fringe.py); on ramps and
-- dunes small patches lie on the slope. They are drawn only: nothing collides with them.
local grid = obsidian.module("src/grid")
local M = {}

local key, unkey, TILE = grid.key, grid.unkey, grid.TILE

-- Which of two runs out over the other. The lava pits of the game lie deep: a sheet over one would hang in the air.
M.RANK = { lava = 5, snow = 4, desert = 3, forest = 2, city = 1 }
M.EVEN = 0.06     -- metres the ground may rise or fall under a strip
M.HANG = 0.15     -- metres the rim of a patch may stand over the ground
M.STEEP = 0.85    -- metres up a metre of way: rocks hide the border on what is steeper
M.MOST = 900      -- pieces on a map at the most

local floor, sqrt = math.floor, math.sqrt

-- The quaternion of a turn about the vertical, then a tilt to the slope (gx, gy).
local function pose(yaw, gx, gy)
	local n = sqrt(gx * gx + gy * gy + 1)
	local nx, ny, nz = -gx / n, -gy / n, 1 / n
	local l = sqrt(nx * nx + ny * ny + (1 + nz) ^ 2)
	local ax, ay, aw = -ny / l, nx / l, (1 + nz) / l
	local bz, bw = math.sin(yaw / 2), math.cos(yaw / 2)
	return { x = ax * bw + ay * bz, y = ay * bw - ax * bz, z = aw * bz, w = aw * bw }
end

-- How a round patch lies at a place: its height and the slope, or nil where it would hang in the air.
local function rest(height, x, y, r)
	local gx, gy, z, ring = 0, 0, 2 * height(x, y), {}
	for i = 0, 7 do
		local c, s = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
		local h = height(x + r * c, y + r * s)
		ring[i] = { c * r, s * r, h }
		gx, gy = gx + h * c / (4 * r), gy + h * s / (4 * r)
		z = z + height(x + r / 2 * c, y + r / 2 * s)
	end
	z = z / 10
	if gx * gx + gy * gy > M.STEEP * M.STEEP then return nil end
	for i = 0, 7 do
		local q = ring[i]
		if z + gx * q[1] + gy * q[2] - q[3] > M.HANG then return nil end
	end
	return z, gx, gy
end

-- How high the ground at the foot of a wall stands, by the metres into it (tools/terrain/formations.py, scree).
local function foot(rise, d)
	d = math.max(0, math.min(#rise - 1.001, d))
	local i = floor(d)
	return rise[i + 1] + (rise[i + 2] - rise[i + 1]) * (d - i)
end

-- opts: cells ({ [cell] = name of its biome }, one of M.RANK), walls ({ [cell] = true } for those of them that are walls),
-- height(x, y) in metres (in a wall it need not know the ground), data (fringe of src/landdata.lua), rng. Answers
-- { piece, x, y, z, quat }, the strips first.
function M.plan(opts)
	local cells, walls, ground, data = opts.cells, opts.walls or {}, opts.height, opts.data
	local strips, patches = {}, {}
	local function open(x, y)
		local k = key(floor(x / TILE), floor(y / TILE))
		return cells[k] and not walls[k]
	end
	for _, k in ipairs(grid.sorted(cells)) do
		local cx, cy = unkey(k)
		for side = 0, 1 do
			local o = key(cx + 1 - side, cy + side)
			local a, b = cells[k], cells[o]
			if b and a ~= b then
				local rng = opts.rng:fork(k .. "/" .. side)
				local x, y = (cx + 1 - side / 2) * TILE, (cy + 0.5 + side / 2) * TILE
				local sign = M.RANK[a] > M.RANK[b] and 1 or -1
				if walls[k] ~= walls[o] then sign = walls[k] and 1 or -1 end
				local own = sign == 1 and a or b
				-- (ox, oy): one metre out over the other side; along the border lies one to the right of that.
				local ox, oy = (1 - side) * sign, side * sign
				local lx, ly = oy, -ox
				local height = ground
				if walls[k] ~= walls[o] then
					-- The foot of a wall meets the ground at one height all along: that of the ground.
					function height(px, py)
						local d = math.max(0, 0.05 - (px - x) * ox - (py - y) * oy)
						return ground(px + d * ox, py + d * oy)
					end
				end
				local z = height(x, y)
				local even = true
				for i = -7, 7 do
					for j = -1, 4 do
						local d = height(x + lx * i * 2 + ox * j, y + ly * i * 2 + oy * j) - z
						-- Past its ends a strip may run into rising ground, never out over falling ground.
						if d < -M.EVEN or (d > M.EVEN and math.abs(i) < 7) then even = false end
					end
				end
				local pick = rng:int(1, data.strips)
				local function lay(size, along, out)
					local v, yaw = rng:int(1, data.variants), rng:range(0, 2 * math.pi)
					local px, py = x + lx * along + ox * out, y + ly * along + oy * out
					local h, gx, gy = rest(height, px, py, data.patches[size])
					if not h then return false end
					patches[#patches + 1] = { piece = own .. "/patch" .. size .. "_" .. v, x = px, y = py, z = h, quat = pose(yaw, gx, gy) }
					return true
				end
				if walls[k] and walls[o] then
					-- Two walls: from each end of the border that touches ground up the slope, until the rocks begin.
					for e = -1, 1, 2 do
						local ex, ey = x + lx * e * TILE / 2, y + ly * e * TILE / 2
						local gx, gy
						for i = 0, 3 do
							local qx, qy = ex + (i % 2 - 0.5) * 0.1, ey + (floor(i / 2) - 0.5) * 0.1
							if not gx and open(qx, qy) then gx, gy = qx, qy end
						end
						if gx then
							local base = ground(gx, gy)
							function height(px, py)
								if open(px, py) then return ground(px, py) end
								return base + foot(data.rise, ((ex - px) * lx + (ey - py) * ly) * e)
							end
							for _, s in ipairs({ 0.6, 2.4, 4.2 }) do
								if not lay(1, e * (TILE / 2 - s), rng:range(0.2, 0.8)) then
									for j = -1, 1, 2 do lay(2, e * (TILE / 2 - s) + j * 0.8, rng:range(0, 0.5)) end
								end
							end
						end
					end
				elseif even then
					strips[#strips + 1] = { piece = own .. "/strip_" .. pick, x = x, y = y, z = z, quat = pose(math.atan2(ly, lx), 0, 0) }
				else
					for i = -4, 4 do
						local along, out = i * 3 + rng:range(-0.4, 0.4), rng:range(0.2, 1.3)
						if not lay(1, along, out) then
							for j = -1, 1, 2 do lay(2, along + j * 0.9, rng:range(0, 0.6)) end
						end
					end
					for _ = 1, 4 do lay(rng:int(2, 3), rng:range(-11, 11), rng:range(3, 6)) end
				end
			end
		end
	end
	for _, p in ipairs(patches) do strips[#strips + 1] = p end
	for i = #strips, M.MOST + 1, -1 do strips[i] = nil end
	return strips
end

return M
