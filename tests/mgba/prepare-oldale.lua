-- Replay the reference save from Route 101 to the entrance of Oldale's Pokemon Center.
local button = C.GBA_KEY
local start_frame = emu:currentFrame()
local expected_map = 0x000A

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start_frame
    local keys = 0
    if frame < 850 and frame % 25 < 3 then
        keys = 1 << button.A
    elseif frame >= 950 and frame < 1010 then
        keys = 1 << button.LEFT
    elseif frame >= 1040 and frame < 1160 then
        keys = 1 << button.UP
    elseif frame >= 1200 and frame < 1218 then
        keys = 1 << button.DOWN
    elseif frame >= 1240 and frame < 1298 then
        keys = 1 << button.LEFT
    end
    emu:setKeys(keys)
end)

callbacks:add("testFinished", function()
    local base = emu:read32(0x03005D8C)
    if base >= 0x02000000 and base + 6 <= 0x02040000 and base % 4 == 0 then
        local map = (emu:read8(base + 4) << 8) | emu:read8(base + 5)
        if map == expected_map and emu:read16(base) == 6 and emu:read16(base + 2) == 17 then
            -- The file wrapper opens write-only, but mGBA maps raw states read/write.
            local flags = C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA
            local state = assert(emu:saveStateBuffer(flags), "Could not serialize state")
            local file = assert(io.open("oldale.ss0", "wb"))
            assert(file:write(state))
            assert(file:close())
            print("TEST_OK Saved state at the Oldale Pokemon Center entrance")
            return
        end
    end
    print("TEST_INCONCLUSIVE The save replay did not reach the Oldale Pokemon Center entrance")
end)
