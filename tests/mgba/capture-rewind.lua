-- Replay the capture after restoring the original mid-battle checkpoint.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local distinct_duplicate = os.getenv("NUZLOCKE_MGBA_SCENARIO") == "wild-duplicate-capture"
assert(emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path

console = {log = function(_, message) print(message) end}
local bridge_port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if bridge_port then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(bridge_port)
end

local capture_key = dofile(root .. "/tests/mgba/capture-inputs.lua")
local read_battle = require("games.emerald.battle").read_raw
local start = emu:currentFrame()
local finished, reloaded = false, false
local captures = 0

callbacks:add("keysRead", function()
    local key = capture_key(emu:currentFrame() - start, false, finished, C.GBA_KEY)
    emu:setKeys(key and 1 << key or 0)
end)

callbacks:add("frame", function()
    local active, _, outcome = read_battle(emu)
    if not finished and not active and outcome == 7 then
        finished = true
        captures = captures + 1
    end
end)

callbacks:add("testBeforeFrame", function()
    if finished and not reloaded then
        assert(emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC))
        if distinct_duplicate then
            -- Prepare a distinct identity of the same species and retain the original record layout.
            local address = 0x02024744
            local original = emu:read32(address)
            local replacement = original + 600
            emu:write32(address, replacement)
            for offset = 0x20, 0x4C, 4 do
                emu:write32(address + offset, emu:read32(address + offset) ~ original ~ replacement)
            end
        end
        start = emu:currentFrame()
        finished, reloaded = false, true
    end
end)

callbacks:add("testFinished", function()
    assert(captures == 2, "Expected a capture on both sides of the rewind")
    print(distinct_duplicate and "TEST_OK Captured a second specimen of the same species"
        or "TEST_OK Repeated a capture after rewinding")
end)
