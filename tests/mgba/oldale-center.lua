local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local expected_map = assert(tonumber(os.getenv("NUZLOCKE_MGBA_EXPECT_MAP")))
local location = dofile(root .. "/integrations/mgba/games/emerald/location.lua")
local oldale = 0x000A

if not emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load the Oldale state")
    return
end

local start_frame = emu:currentFrame()
local reader = location.new()
local frames = 0
local visits = {}
local previous_raw, previous_pointer
local consecutive = 0

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start_frame
    local keys = frame >= 12 and frame < 32 and (1 << C.GBA_KEY.UP) or 0
    emu:setKeys(keys)
end)

callbacks:add("frame", function()
    frames = frames + 1
    local map, status, raw, pointer = reader.update()
    if raw == nil then
        consecutive = 0
        assert(map == nil, "Invalid sample was published")
    else
        if raw == previous_raw and pointer == previous_pointer then
            consecutive = consecutive + 1
        else
            consecutive = 1
        end
        if consecutive < 3 then
            assert(status == "pending" and map == nil, "Published map before three consecutive frames")
        else
            assert(status == "stable" and map == raw, "Stable map did not match the observation")
        end
    end
    previous_raw, previous_pointer = raw, pointer
    if map ~= nil and map ~= visits[#visits] then
        visits[#visits + 1] = map
        print(string.format("Frame %d: confirmed map 0x%04X (candidate since %d)",
            frames, map, frames - consecutive + 1))
    end
end)

callbacks:add("testFinished", function()
    assert(frames == testFrameBudget, "Unexpected number of frame callbacks")
    assert(visits[1] == oldale, "Expected Oldale Town as the initial map")
    assert(#visits == 2 and visits[2] == expected_map, string.format(
        "Expected one transition to 0x%04X; observed %d transition(s), ending at %s",
        expected_map, #visits - 1, string.format("0x%04X", visits[#visits])
    ))
    print(string.format("TEST_OK Map filter verified across %d emulated frames", frames))
end)
