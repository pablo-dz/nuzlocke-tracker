local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
if not emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load the battle checkpoint")
    return
end

-- Keep the same probe attached so the discontinuities are visible in its raw output.
local action, reset_events = "initial", 0
local outside, back_in, after_reset, before_soft_reset, after_soft_reset
local active, outcome
local location = dofile(root .. "/integrations/mgba/games/emerald/location.lua")
local boot_location = location.new()
local map_before_overworld, resumed

console = {log = function(_, message) print(message) end}
local bridge_port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if bridge_port then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(bridge_port)
end
assert(loadfile(root .. "/integrations/mgba/game_state_probe.lua"))(
    function(_, tag, is_active, _, result)
        active, outcome = is_active, result
        if tag == "INITIAL" then
            assert(active and outcome == 0, "Expected an unfinished battle")
        elseif action == "load overworld" and tag == "IN_BATTLE_FALL" then
            outside = not active and outcome == 0
        elseif action == "load battle" and tag == "IN_BATTLE_RISE" then
            back_in = active and outcome == 0
        elseif action == "reset" and tag == "IN_BATTLE_FALL" then
            after_reset = not active and outcome == 0
        elseif action == "load before soft reset" and tag == "IN_BATTLE_RISE" then
            before_soft_reset = active and outcome == 0
        elseif action == "soft reset" and tag == "IN_BATTLE_FALL" then
            after_soft_reset = not active and outcome == 0
        end
        assert(outcome == 0, "An interrupted observation acquired a battle result")
    end
)

local interrupt_reader = dofile(root .. "/tests/mgba/check-battle-reader.lua")
callbacks:add("reset", function()
    reset_events = reset_events + 1
    interrupt_reader("reset")
    print("Emulator reset callback")
end)

local tick = 0
callbacks:add("testBeforeFrame", function()
    if tick == 12 then
        action = "load overworld"
        assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))
        print("Loaded overworld checkpoint while the battle was active")
    elseif tick == 30 then
        assert(outside and reset_events == 0, "Expected a fall from loading state without a reset callback")
        action = "load battle"
        assert(emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC))
        print("Reloaded mid-battle checkpoint from the overworld")
    elseif tick == 48 then
        assert(back_in and reset_events == 0, "Expected a rise from loading state without a reset callback")
        action = "reset"
        emu:reset()
    elseif tick == 100 then
        assert(after_reset and reset_events == 1, "Expected a separate fall from the emulator reset")
        action = "load before soft reset"
        assert(emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC))
        interrupt_reader("savestate_loaded")
        if nuzlocke_inventory_interrupt then nuzlocke_inventory_interrupt() end
        print("Reloaded mid-battle checkpoint for the game's reset shortcut")
    elseif tick == 120 then
        assert(before_soft_reset, "Expected an active battle before the game's reset shortcut")
        action = "soft reset"
    end
    tick = tick + 1
end)

local button = C.GBA_KEY
local soft_reset_keys = (1 << button.A) | (1 << button.B) | (1 << button.START) | (1 << button.SELECT)
callbacks:add("keysRead", function()
    local keys = 0
    if tick > 120 and tick <= 126 then
        keys = soft_reset_keys
    elseif tick >= 220 and not resumed and tick % 25 < 3 then
        keys = 1 << button.A
    end
    emu:setKeys(keys)
end)

callbacks:add("frame", function()
    if not after_soft_reset or resumed then return end
    local map = boot_location.update()
    if emu:read32(0x030022C4) == 0x08085E5D then
        resumed = true
        print(string.format("Frame %d: continued to the overworld from the saved game", tick))
    elseif map ~= nil and not map_before_overworld then
        map_before_overworld = map
        print(string.format("Frame %d: stable map bytes 0x%04X before returning to the overworld", tick, map))
    end
end)

callbacks:add("testFinished", function()
    assert(outside and back_in and after_reset and after_soft_reset, "Expected all interruption boundaries")
    assert(reset_events == 1 and not active and outcome == 0,
        "Expected an inactive reboot without a result or another emulator reset callback")
    assert(map_before_overworld and resumed, "Expected map bytes before the overworld resumed")
    print("TEST_OK Raw battle edges across state loads, emulator reset and in-game soft reset")
end)
