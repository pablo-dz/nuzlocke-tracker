-- Exercise the original Roxanne award script from an isolated overworld checkpoint.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path

local save_block = 0x03005D8C
local overworld = 0x08085E5D
local flags_offset = 0x1270 + (0x860 >> 3)
local award_script = 0x08212F79
local script_context = 0x03000E40
local script_status = 0x03000E38
local script_table = 0x081DB67C

local function badge_flags()
    local base = emu:read32(save_block)
    assert(base >= 0x02000000 and base + flags_offset + 2 <= 0x02040000)
    return emu:read16(base + flags_offset)
end

assert((badge_flags() & 0x7F80) == 0, "Expected a checkpoint before the first badge")
assert(emu:readRange(award_script, 11) == string.char(
    0x29, 0xF0, 0x04, 0x29, 0x67, 0x08, 0x16, 0x5A, 0x40, 0x01, 0x00),
    "Expected the reference badge award script")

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
    if ticks == 16 then
        assert(emu:read32(0x030022C4) == overworld)
        assert(emu:read32(script_context + 0x5C) == script_table)
        assert(emu:read8(script_status) == 2 and emu:read8(script_context + 1) == 0,
            "Expected the global script engine to be idle")
        -- Only the test harness supplies the entry point; the ROM executes the award.
        emu:write32(script_context + 8, award_script)
        emu:write8(script_context + 1, 1)
        emu:write8(script_status, 0)
    elseif ticks == 24 then
        assert((badge_flags() & 0x7F80) == 0x80, "The game script did not award the Stone Badge")
        local base = emu:read32(save_block)
        assert(emu:read16(base + 0x139C + (0x405A - 0x4000) * 2) == 1,
            "The game did not record the gym script's story state")
        print("Roxanne's ROM script awarded the Stone Badge")
    elseif ticks == 40 then
        assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))
        reader.reset()
        assert((badge_flags() & 0x7F80) == 0, "Checkpoint did not restore the original flags")
    end
end)

callbacks:add("testFinished", function()
    assert(table.concat(observations, ",") == "0,1,0", "Unexpected stable badge observations")
    print("TEST_OK Baseline, Stone Badge and restored baseline observed")
end)
