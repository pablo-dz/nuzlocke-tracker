local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = assert(os.getenv("NUZLOCKE_MGBA_SCENARIO"))
local prepare = scenario == "prepare-wild-escape"
local midbattle = scenario == "wild-escape-midbattle"
local menu_frame = 940
local fixture = midbattle and "wild-escape.ss0" or "oldale.ss0"

if not emu:loadStateFile(fixture, C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load " .. fixture)
    return
end

local start_frame = emu:currentFrame()
local callback2_address = 0x030022C4
local overworld_callback = emu:read32(callback2_address)
local button = C.GBA_KEY
-- Walk from Oldale into grass, select RUN, then walk in the grass again.
local inputs = {
    {12, 71, button.RIGHT},
    {100, 192, button.DOWN},
    {225, 298, button.RIGHT},
    {960, 964, button.RIGHT},
    {980, 984, button.DOWN},
    {1000, 1004, button.A},
    {1350, 1440, button.RIGHT},
    {1470, 1540, button.LEFT},
    {1570, 1640, button.RIGHT},
}

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start_frame + (midbattle and menu_frame or 0)
    local keys = 0
    if (frame >= 390 and frame < menu_frame or frame >= 1130 and frame < 1180)
        and frame % 25 < 3 then
        keys = 1 << button.B
    end
    for _, input in ipairs(inputs) do
        if frame >= input[1] and frame < input[2] and (not midbattle or input[1] < 1350) then
            keys = 1 << input[3]
            break
        end
    end
    emu:setKeys(keys)
end)

local observations = {}
local last_frame, last_tag, last_active, last_flags, last_outcome
console = {log = function(_, message) print(message) end}
assert(loadfile(root .. "/integrations/mgba/game_state_probe.lua"))(
    function(frame, tag, active, flags, outcome)
        observations[#observations + 1] = string.format("%s %d %08X %d", tag, active and 1 or 0,
            flags, outcome)
        last_frame, last_tag, last_active, last_flags, last_outcome = frame, tag, active, flags, outcome
    end
)

local returned = false
if not prepare and not midbattle then
    callbacks:add("frame", function()
        if not returned and last_tag == "IN_BATTLE_FALL"
            and emu:read32(callback2_address) == overworld_callback then
            local frame = emu:currentFrame() - start_frame + 1
            assert(not last_active and last_flags == 4 and last_outcome == 4,
                "Expected the wild battle flags and escape outcome to remain on return")
            print(string.format("Frame %d: overworld callback restored, outcome %d still present (%d frames after fall)",
                frame, last_outcome, frame - last_frame))
            returned = true
        end
    end)
end

local entry = {
    "INITIAL 0 00000000 0",
    "IN_BATTLE_RISE 1 00000000 0",
    "CHANGE 1 00000004 0",
}
local midbattle_trace = {
    "INITIAL 1 00000004 0",
    "CHANGE 1 00000004 4",
    "IN_BATTLE_FALL 0 00000004 4",
}
local full_trace = {
    "INITIAL 0 00000000 0",
    "IN_BATTLE_RISE 1 00000000 0",
    "CHANGE 1 00000004 0",
    "CHANGE 1 00000004 4",
    "IN_BATTLE_FALL 0 00000004 4",
    "CHANGE 0 00000000 4",
    "IN_BATTLE_RISE 1 00000000 4",
    "CHANGE 1 00000004 4",
    "CHANGE 1 00000004 0",
}

callbacks:add("testFinished", function()
    local expected = prepare and entry or (midbattle and midbattle_trace or full_trace)
    local matched = table.concat(observations, "\n") == table.concat(expected, "\n")
    if prepare then
        if testFrameBudget ~= menu_frame or not matched then
            print("TEST_INCONCLUSIVE The reference replay did not reach the expected active battle checkpoint")
            return
        end
        -- Serialize to a buffer for raw savestates on this mGBA build.
        local state = assert(emu:saveStateBuffer(C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA))
        local file = assert(io.open("wild-escape.ss0", "wb"))
        assert(file:write(state))
        assert(file:close())
        print("TEST_OK Saved the first wild battle mid-cycle")
        return
    end

    assert(matched, "Unexpected battle lifecycle for the reference fixture")
    assert(midbattle or returned, "Overworld return was not observed after escaping")
    if midbattle then
        print("TEST_OK Initial active sample, escape and fall observed in the partial trace")
    else
        print("TEST_OK Escape, residual outcome and outcome reset in the next encounter")
    end
end)

if not prepare then
    dofile(root .. "/tests/mgba/check-battle-reader.lua")
end
