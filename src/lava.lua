-- The lava of volcanoes burns. The game keeps Helldivers away from its lava with walls nobody sees; here they can
-- wade through it, on fire. Each machine sees to the Helldivers played on it, as the game does with its burning ground.
local M = {}
M.CHEST = 1.2               -- metres over the feet of a Helldiver where main.lua says they are
M.OVER = 0.25               -- metres the feet may be over the lava and still be in it
M.STATUS = "regular_burn"   -- of the game: 5 seconds, or until a dive puts it out

-- who: { { x, y, z, unit }, ... }. lava(x, y): how high the lava stands there, nil where there is none.
function M.burn(who, lava)
	local aux, status = rawget(_G, "EntityAux"), rawget(_G, "StatusComponent")
	for _, p in ipairs(who) do
		local z = lava(p[1], p[2])
		if z and p[3] - M.CHEST < z + M.OVER and aux.has_component_master(p[4], "status") and not status.is_status_enabled(p[4], "burn") then
			aux.queue_command_master(p[4], "status", "add_status", M.STATUS)
		end
	end
end

return M
