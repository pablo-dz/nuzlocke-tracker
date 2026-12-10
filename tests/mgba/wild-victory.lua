local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
-- Branch from the same first action menu used by the escape replay.
if not emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load the first wild battle checkpoint")
    return
end

local start_frame = emu:currentFrame()
local callback2_address = 0x030022C4
local overworld_callback = 0x08085E5D -- Observed at the Oldale checkpoint in BPEE rev 0.
local button = C.GBA_KEY
local active, outcome, fall_frame, return_frame, next_encounter
local observations = {}

console = {log = function(_, message) print(message) end}
assert(loadfile(root .. "/integrations/mgba/game_state_probe.lua"))(
    function(frame, tag, is_active, flags, result)
        active, outcome = is_active, result
        observations[#observations + 1] = string.format(
            "%s %d %08X %d", tag, active and 1 or 0, flags, outcome
        )
        if tag == "IN_BATTLE_FALL" and not fall_frame then
            fall_frame = frame
        elseif tag == "IN_BATTLE_RISE" and fall_frame then
            next_encounter = true
        end
    end
)

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start_frame
    local keys = 0
    if not fall_frame and active and outcome == 0 and frame % 16 < 3 then
        -- Accept FIGHT and the first move, and advance the battle text.
        keys = 1 << button.A
    elseif return_frame and not next_encounter then
        local walking_frame = frame - (fall_frame + 90)
        if walking_frame >= 0 and walking_frame % 120 < 88 then
            local direction = walking_frame // 120 % 2 == 0 and button.RIGHT or button.LEFT
            keys = 1 << direction
        end
    end
    emu:setKeys(keys)
end)

callbacks:add("frame", function()
    if fall_frame and not return_frame and emu:read32(callback2_address) == overworld_callback then
        return_frame = emu:currentFrame() - start_frame + 1
        assert(not active and outcome == 1, "Expected the victory outcome on return to the map")
        print(string.format("Frame %d: overworld callback restored, outcome %d still present (%d frames after fall)",
            return_frame, outcome, return_frame - fall_frame))
    end
end)

local expected = {
    "INITIAL 1 00000004 0",
    "CHANGE 1 00000004 1",
    "IN_BATTLE_FALL 0 00000004 1",
    "CHANGE 0 00000000 1",
    "IN_BATTLE_RISE 1 00000000 1",
    "CHANGE 1 00000004 1",
    "CHANGE 1 00000004 0",
}

callbacks:add("testFinished", function()
    for index, change in ipairs(expected) do
        assert(observations[index] == change, string.format(
            "Change %d: expected %s, observed %s", index, change, observations[index] or "<missing>"
        ))
    end
    assert(#observations == #expected, "Unexpected changes after the second encounter initialized")
    assert(return_frame, "Overworld return was not observed after victory")
    print("TEST_OK Victory, residual outcome and outcome reset in the next encounter")
end)

dofile(root .. "/tests/mgba/check-battle-reader.lua")
