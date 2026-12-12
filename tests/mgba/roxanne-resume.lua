-- Reopen the milestone produced by the continuous Oldale replay.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("stone-badge.ss0", C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA))

local badges = dofile(root .. "/tests/mgba/native-badges.lua")
local party = require("games.emerald.party")
local progress = require("games.emerald.progress").new(emu)
local team = assert(party.read_party())
assert(badges.mask() == 1 and badges.idle())
badges.verify_stone_story()
assert(#team == 2 and team[1].species == 281 and team[2].species == 286)
emu:setKeys(0)

console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if port then assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port) end

local observations = 0
callbacks:add("frame", function()
    local sample = progress.update(emu:currentFrame())
    if sample then
        assert(sample.badge_mask == 1 and not sample.league_cleared)
        observations = observations + 1
    end
end)

callbacks:add("testFinished", function()
    assert(observations == 1, "Expected one Stone Badge baseline after reopening")
    print("TEST_OK Stone Badge and original party observed after reopening mGBA")
end)
