local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = assert(os.getenv("NUZLOCKE_MGBA_SCENARIO"))
local prepare = scenario == "prepare-wild-escape"
local later_capture = scenario == "wild-escape-then-capture"
local rules_progression = scenario == "rules-progression"
local natural_training = rules_progression or scenario == "natural-level-crossing"
local level_cap = rules_progression or natural_training
    or scenario == "level-cap-crossing" or scenario == "level-cap-review"
local midbattle = scenario == "wild-escape-midbattle"
local replay = scenario == "wild-escape" or later_capture
local menu_frame = 940
local fixture = midbattle and "wild-escape.ss0" or "oldale.ss0"

if not emu:loadStateFile(fixture, C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load " .. fixture)
    return
end

local start_frame = emu:currentFrame()
local stage_start
local badges = rules_progression and dofile(root .. "/tests/mgba/native-badges.lua")
local callback2_address = 0x030022C4
local overworld_callback = emu:read32(callback2_address)
local button = C.GBA_KEY
local captured
local battle_started, second_battle, return_frame, victory, read_party
local training_wins, finished_training, walk_left = 0, false, true
local starter
if rules_progression then
    assert(badges.mask() == 0, "Expected a checkpoint before the first badge")
    callbacks:add("testBeforeFrame", function()
        if not stage_start then return end
        local frame = emu:currentFrame() - start_frame
        if frame == stage_start + 16 then
            assert(victory and read_party()[1].level == 9, "Expected to win and reach level nine first")
            badges.start("stone")
        elseif frame == stage_start + 24 then
            assert(badges.mask() == 1, "Expected the Stone Badge")
            badges.verify_stone_story()
        elseif frame == stage_start + 1816 then
            badges.start("knuckle")
        end
    end)
end
if level_cap then
    package.path = root .. "/integrations/mgba/?.lua;" .. package.path
    read_party = require("games.emerald.party").read_party
    starter = assert(read_party())[1]
    assert(starter.level == 8 and starter.species == 280, "Expected the reference level-eight Torchic")
end
if level_cap and not natural_training then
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
local approach = {
    {12, 71, button.RIGHT},
    {100, 192, button.DOWN},
    {225, 298, button.RIGHT},
}
local run_inputs = {
    {20, 24, button.RIGHT},
    {40, 44, button.DOWN},
    {60, 64, button.A},
}
local fixed_inputs = {
    {960, 964, button.RIGHT},
    {980, 984, button.DOWN},
    {1000, 1004, button.A},
    {1350, 1440, button.RIGHT},
    {1470, 1540, button.LEFT},
    {1570, 1640, button.RIGHT},
}

local function scheduled_input(inputs, frame)
    for _, input in ipairs(inputs) do
        if frame >= input[1] and frame < input[2] then return input[3] end
    end
end

local function capture_input(elapsed)
    if elapsed < 4 or (elapsed >= 110 and elapsed < 116) then return button.RIGHT end
    if not captured and ((elapsed >= 28 and elapsed < 32)
        or (elapsed >= 170 and elapsed % 18 < 3)) then return button.A end
end

local function replay_input(frame)
    if second_battle then
        if not later_capture then return end
        local elapsed = frame - second_battle
        if elapsed >= 840 then return capture_input(elapsed - 840) end
        return elapsed >= 25 and frame % 25 < 3 and button.B or nil
    end
    if return_frame then
        -- Walk back and forth in the grass until the next encounter appears.
        local walking = frame - (return_frame + 80)
        if walking >= 0 and walking % 120 < 90 then
            return walking // 120 % 2 == 0 and button.RIGHT or button.LEFT
        end
        return
    end
    if battle_started then
        -- Keep the delay to the first action menu relative to the observed entry.
        local elapsed = frame - battle_started
        if elapsed < 574 then return elapsed >= 24 and frame % 25 < 3 and button.B or nil end
        if elapsed >= 764 and elapsed < 814 and frame % 25 < 3 then return button.B end
        return scheduled_input(run_inputs, elapsed - 574)
    end
    if frame < 940 then return scheduled_input(approach, frame) end
    -- A delayed encounter can require an additional step into the grass.
    return scheduled_input(fixed_inputs, frame)
end

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start_frame + (midbattle and menu_frame or 0)
    if stage_start and frame >= stage_start then
        emu:setKeys(not badges.idle() and frame % 16 < 3 and (1 << button.A) or 0)
        return
    end
    if natural_training and finished_training then
        emu:setKeys(0)
        return
    end
    if natural_training and victory and emu:read32(callback2_address) == overworld_callback then
        local team = read_party()
        if team and team[1].level >= 9 then
            finished_training = true
            if rules_progression then stage_start = frame + 60 end
            emu:setKeys(0)
        else
            local x = emu:read16(emu:read32(0x03005D8C))
            if x >= 16 then walk_left = true end
            if x <= 13 then walk_left = false end
            emu:setKeys(1 << (walk_left and button.LEFT or button.RIGHT))
        end
        return
    end
    if level_cap and battle_started then
        -- Start attacking only after the encounter begins; its entry frame can vary.
        emu:setKeys(not victory and frame % 16 < 3 and (1 << button.A) or 0)
        return
    end
    if replay then
        local key = replay_input(frame)
        emu:setKeys(key and 1 << key or 0)
        return
    end
    local key = scheduled_input(approach, frame)
    if not midbattle or frame < 1350 then
        key = key or scheduled_input(fixed_inputs, frame)
    end
    if not key and (frame >= 390 and frame < menu_frame or frame >= 1130 and frame < 1180)
        and frame % 25 < 3 then key = button.B end
    emu:setKeys(key and 1 << key or 0)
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
        if natural_training and tag == "IN_BATTLE_FALL" then
            assert(outcome == 1, "Expected to win each training battle")
            training_wins = training_wins + 1
        end
        if tag == "IN_BATTLE_RISE" then
            if natural_training then victory = false end
            local elapsed = emu:currentFrame() - start_frame
            if return_frame then
                second_battle = second_battle or elapsed
            else
                battle_started = battle_started or elapsed
            end
        end
    end
)

if not prepare and not midbattle and not level_cap then
    callbacks:add("frame", function()
        if not return_frame and last_tag == "IN_BATTLE_FALL"
            and emu:read32(callback2_address) == overworld_callback then
            local frame = emu:currentFrame() - start_frame + 1
            assert(not last_active and last_flags == 4 and last_outcome == 4,
                "Expected the wild battle flags and escape outcome to remain on return")
            print(string.format("Frame %d: overworld callback restored, outcome %d still present (%d frames after fall)",
                frame, last_outcome, frame - last_frame))
            return_frame = frame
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
    if rules_progression then
        assert(finished_training and read_party()[1].level == 9 and badges.mask() == 3 and badges.idle(),
            "Expected the level increase and both completed badge awards")
        print(string.format("TEST_OK Reached level nine through %d wins and observed both badges", training_wins))
        return
    end
    if natural_training then
        assert(finished_training and read_party()[1].level == 9 and training_wins > 1,
            "Expected to reach level nine through multiple native battles")
        print(string.format("TEST_OK Reached level nine after %d wins without seeding EXP", training_wins))
        return
    end
    if level_cap then
        assert(victory and read_party()[1].level == 9, "Expected to reach level nine by winning the battle")
        print("TEST_OK Won a wild battle and reached level nine")
        return
    elseif later_capture then
        assert(return_frame and captured, "Expected to flee, then capture the next opponent")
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
    assert(midbattle or return_frame, "Overworld return was not observed after escaping")
    if midbattle then
        print("TEST_OK Initial active sample, escape and fall observed in the partial trace")
    else
        print("TEST_OK Escape, residual outcome and outcome reset in the next encounter")
    end
end)

if not prepare and not later_capture and not level_cap then
    dofile(root .. "/tests/mgba/check-battle-reader.lua")
end
