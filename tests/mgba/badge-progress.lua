-- Exercise the original Roxanne award script from an isolated overworld checkpoint.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = os.getenv("NUZLOCKE_MGBA_SCENARIO")
local progression = scenario == "badge-progression"
local resume = scenario == "badge-progression-resume"
local checkpoint = resume and "progress.ss0" or "oldale.ss0"
assert(emu:loadStateFile(checkpoint, C.SAVESTATE.RTC))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path

local badges = dofile(root .. "/tests/mgba/native-badges.lua")
assert(badges.mask() == (resume and 3 or 0), "Unexpected starting badge flags")

console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if port then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port)
end

local ticks, observations = 0, {}
local reader = require("games.emerald.progress").new(emu)
callbacks:add("frame", function()
    local sample = reader.update(emu:currentFrame())
    if sample then
        observations[#observations + 1] = sample.badge_mask
        assert(not sample.league_cleared, "Expected no Hall of Fame flag")
    end
end)

callbacks:add("testBeforeFrame", function()
    ticks = ticks + 1
    if resume then return end
    if ticks == 16 then
        badges.start("stone")
    elseif ticks == 24 then
        assert(badges.mask() == 1, "The game script did not award the Stone Badge")
        badges.verify_stone_story()
        print("Roxanne's ROM script awarded the Stone Badge")
    elseif ticks == 40 and not progression then
        assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))
        reader.reset()
        assert(badges.mask() == 0, "Checkpoint did not restore the original flags")
    elseif progression then
        if ticks == 1800 then
            badges.start("knuckle")
        elseif ticks == 1808 then
            assert(badges.mask() == 3, "The game script did not award the Knuckle Badge")
            print("Brawly's ROM script awarded the Knuckle Badge")
        end
        emu:setKeys(not badges.idle() and ticks % 16 < 3 and 1 << C.GBA_KEY.A or 0)
    end
end)

callbacks:add("testFinished", function()
    if progression then
        assert(table.concat(observations, ",") == "0,1,3", "Unexpected badge progression")
        assert(badges.idle(), "Expected the Knuckle Badge script to finish before saving")
        emu:setKeys(0)
        local state = assert(emu:saveStateBuffer(C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA))
        local file = assert(io.open("progress.ss0", "wb"))
        assert(file:write(state))
        assert(file:close())
        print("TEST_OK Baseline, Stone and Knuckle Badges observed")
        return
    end
    if resume then
        assert(table.concat(observations, ",") == "3", "Expected the two badges from the checkpoint")
        print("TEST_OK Both badges observed after reopening mGBA")
        return
    end
    assert(table.concat(observations, ",") == "0,1,0", "Unexpected stable badge observations")
    print("TEST_OK Baseline, Stone Badge and restored baseline observed")
end)
