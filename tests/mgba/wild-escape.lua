local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = assert(os.getenv("NUZLOCKE_MGBA_SCENARIO"))
local prepare = scenario == "prepare-wild-escape"
local later_capture = scenario == "wild-escape-then-capture"
local level_cap = scenario == "level-cap-crossing" or scenario == "level-cap-review"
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
local capture_from = 2550
local captured
local victory, read_party
if level_cap then
    package.path = root .. "/integrations/mgba/?.lua;" .. package.path
    read_party = require("games.emerald.party").read_party
    local starter = assert(read_party())[1]
    assert(starter.level == 8 and starter.species == 280, "Expected the reference level-eight Torchic")
    -- Seed the test starter one EXP short of level nine; the battle awards the remaining EXP.
    local address = 0x020244EC
    local key = starter.pid ~ starter.ot_id
    local experience_address
    for offset = 0x20, 0x4C, 4 do
        if (emu:read32(address + offset) ~ key) == starter.experience then
            assert(not experience_address, "Expected a unique EXP word in the test record")
            experience_address = address + offset
        end
    end
    assert(experience_address)
    local threshold = 419
    local checksum = emu:read16(address + 0x1C)
    checksum = checksum - (starter.experience & 0xFFFF) - (starter.experience >> 16) + threshold - 1
    emu:write16(address + 0x1C, checksum & 0xFFFF)
    emu:write32(experience_address, (threshold - 1) ~ key)
    assert(read_party()[1].experience == threshold - 1, "The test fixture did not retain the seeded EXP")
end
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
    if level_cap and frame >= menu_frame then
        emu:setKeys(not victory and frame % 16 < 3 and (1 << button.A) or 0)
        return
    end
    if later_capture and frame >= capture_from then
        -- Open the bag at the second battle menu and retry throws until a capture.
        local elapsed = frame - capture_from
        local key
        if elapsed < 4 or (elapsed >= 110 and elapsed < 116) then
            key = button.RIGHT
        elseif not captured and ((elapsed >= 28 and elapsed < 32)
            or (elapsed >= 170 and elapsed % 18 < 3)) then
            key = button.A
        end
        emu:setKeys(key and 1 << key or 0)
        return
    end
    local keys = 0
    if (frame >= 390 and frame < menu_frame or frame >= 1130 and frame < 1180
        or later_capture and frame >= 1735 and frame < capture_from)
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
local bridge_port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if bridge_port then
    package.path = root .. "/integrations/mgba/?.lua;" .. package.path
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(bridge_port)
end
assert(loadfile(root .. "/integrations/mgba/game_state_probe.lua"))(
    function(frame, tag, active, flags, outcome)
        observations[#observations + 1] = string.format("%s %d %08X %d", tag, active and 1 or 0,
            flags, outcome)
        last_frame, last_tag, last_active, last_flags, last_outcome = frame, tag, active, flags, outcome
        if later_capture and tag == "IN_BATTLE_FALL" and outcome == 7 and flags == 4 then
            captured = true
        end
        if level_cap and tag == "IN_BATTLE_FALL" and outcome == 1 then victory = true end
    end
)

local returned = false
if not prepare and not midbattle and not level_cap then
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
    if level_cap then
        assert(victory and read_party()[1].level == 9, "Expected to reach level nine by winning the battle")
        print("TEST_OK Won a wild battle and reached level nine")
        return
    elseif later_capture then
        assert(returned and captured, "Expected to flee, then capture the next opponent")
        print("TEST_OK Completed a failed encounter followed by a capture")
        return
    end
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

if not prepare and not later_capture and not level_cap then
    dofile(root .. "/tests/mgba/check-battle-reader.lua")
end
