# Changelog

New, changed, fixed or removed features, one line each, brief and direct. The section for a release becomes the release notes.

## 0.5.0

- New: `land` in a profile raises the ground in levels of 10 metres, with cliffs up to 30 metres high and ramps between them. Every objective stays within reach on foot, and enemies find the ramps.
- New: dunes, wooded hills, snow banks and volcanoes on level ground, up to 72 metres wide and 21 metres high. Larger maps keep room for the widest ones before the ground is raised.
- New: volcanoes hold lakes of lava, and streams of lava run down from the widest ones. Lava sets Helldivers on fire.
- New: rock pillars, icy horns, great trees and towers up to 90 metres high stand on the map.
- New: walls of cliffs, peaks, wooded ridges or skyscrapers close the map, their foot following the ground beside them.
- New: city levels are joined by wide stairs and by building fronts in the style of the city blocks of the game, with shops and signs.
- New: streets, avenues, expressways and malls run through cities, with crossings and roundabouts.
- New: where two biomes meet, the ground of one now runs out over the other with a torn edge and loose patches. The border was a straight line before.
- New: rocks and walls between the camera of the game and a Helldiver are hidden while they are in the way. Only the picture of each player changes.
- Fixed: forest maps kept their standard size and outline whatever the profile asked.
- Fixed: on maps of several biomes with a forest, the game crashed when Helldivers walked into swamps or when lightning struck while the light was that of another biome.
- Changed: draw distances change at most 300 units a frame, and leave alone any unit of the map that is gone or replaced.

## 0.4.0

- New: units far from the camera are hidden by their size, small ones first, so the largest maps keep their frame rate with a long view. Only the picture of each player changes.
- Changed: terrain height reaches 80 metres, with steps up to 10 metres a tile (slopes up to 30 degrees).
- Fixed: props of another biome, such as city vehicles on a desert planet, were drawn plain white. The light now follows the biome under the camera, easing from one to the next. Only the picture of each player changes.
- New: hidden ground under the borders of sloped tiles closes the gaps their tilt leaves, so players, enemies and items stay on steep ground.
- New: `view(scale)` and `biome_light(on)` calls, for the draw distance and the light of each player.

## 0.3.0

- Fixed: the largest maps with land beyond the edge hung, went black or crashed the game as the mission started, past the 65536 units the game holds in a world.
- Changed: a map is planned no larger than the game can load, so the largest maps of lava and desert planets come out somewhat smaller than the size asked.
- Changed: rows of land beyond the edge stop where the map would load too much.

## 0.2.0

- Changed: terrain height makes hills and valleys a few hundred metres apart across the whole map, where most maps had one long, gentle tilt.
- Changed: special set pieces keep to strips between the lines where the ground bends, so a map keeps room for slopes.

## 0.1.0

- New: rules that give each planet mission a map profile, the same on every machine.
- New: map size up to eight times the standard ground, to a limit of 40 tiles across.
- New: nine map outlines besides the standard one.
- New: up to four biomes on one map, each with ground, set pieces, cliffs and map art of that biome.
- New: terrain height, with pieces lifted and tilted into slopes and plateaus.
- New: objective budget, caps and filter per profile.
- New: scattered props, extra packages, and rows of cliffs beyond the map edge.
- New: the briefing and HUD map fits maps wider than 26 tiles.
