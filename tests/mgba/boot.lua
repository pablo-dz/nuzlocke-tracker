local code = emu:readRange(0x080000AC, 4)
local revision = emu:read8(0x080000BC)
assert(code == "BPEE" and revision == 0, "Expected English Emerald revision 0")
assert(_VERSION == "Lua 5.4", "Expected Lua 5.4")

local start_frame = emu:currentFrame()
local frames, key_reads = 0, 0
local pressed, released = false, false
local a_button = 1 << C.GBA_KEY.A

callbacks:add("keysRead", function()
    key_reads = key_reads + 1
    local key_mask = key_reads == 1 and a_button or 0
    emu:setKeys(key_mask)
    assert(emu:getKeys() == key_mask, "Input was not applied")
    pressed = pressed or key_mask == a_button
    released = released or (pressed and key_mask == 0)
end)

callbacks:add("frame", function()
    assert(emu:currentFrame() == start_frame + frames, "Missing or duplicate frame callback")
    frames = frames + 1
end)

callbacks:add("testFinished", function()
    assert(frames == testFrameBudget, "Unexpected number of frame callbacks")
    assert(pressed and released, "Expected a button press and release")
    print(string.format("TEST_OK %s rev %d, %d frames, %d key reads", code, revision, frames, key_reads))
end)
