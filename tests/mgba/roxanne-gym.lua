-- Prepare an isolated gym fixture, then fight Roxanne using controller inputs.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))

local badges = dofile(root .. "/tests/mgba/native-badges.lua")
local battle = require("games.emerald.battle")
local party = require("games.emerald.party")
assert(battle.supports(emu) and badges.mask() == 0)
local starter = assert(party.read_party())[1]
assert(starter.species == 280 and starter.level == 8, "Expected the reference level-eight Torchic")

local function prepare_team()
    local address = 0x020244EC
    local key = starter.pid ~ starter.ot_id
    local species = starter.species | (starter.held_item << 16)
    local first_moves = starter.moves[1] | (starter.moves[2] << 16)
    local species_offset, moves_offset
    for offset = 0x20, 0x4C, 4 do
        local word = emu:read32(address + offset) ~ key
        if word == species then
            assert(not species_offset)
            species_offset = offset
        end
        if word == first_moves then
            assert(not moves_offset)
            moves_offset = offset
        end
    end
    assert(species_offset and moves_offset and moves_offset <= 0x44)
    -- Seed a Swampert with Surf in the test fixture, keeping the original EXP.
    emu:write32(address + species_offset, (285 | (starter.held_item << 16)) ~ key)
    emu:write32(address + moves_offset, 57 ~ key)
    emu:write32(address + moves_offset + 4, key)
    emu:write32(address + moves_offset + 8, 15 ~ key)
    local checksum = 0
    for offset = 0x20, 0x4C, 4 do
        local word = emu:read32(address + offset) ~ key
        checksum = checksum + (word & 0xFFFF) + (word >> 16)
    end
    emu:write16(address + 0x1C, checksum & 0xFFFF)
    emu:write16(address + 0x56, 27)
    emu:write16(address + 0x62, 70)
    local mon = assert(party.read_party())[1]
    assert(mon.species == 285 and mon.moves[1] == 57 and mon.level == 8 and mon.experience == starter.experience)
end

local function save_block()
    return emu:read32(0x03005D8C)
end

local function warp_to_gym()
    local context, status = 0x03000E40, 0x03000E38
    assert(emu:read32(0x030022C4) == 0x08085E5D and badges.idle())
    assert(emu:read32(context + 0x5C) == 0x081DB67C)
    -- Use the fixture's unused RAM script buffer for "warp Rustboro Gym, 5, 3; end".
    local script = save_block() + 0x3730
    local bytes = {0x39, 11, 3, 0xFF, 5, 0, 3, 0, 2}
    for index, byte in ipairs(bytes) do
        local address = script + index - 1
        assert(emu:read8(address) == 0, "Expected unused RAM script storage")
        emu:write8(address, byte)
    end
    emu:write32(context + 8, script)
    emu:write8(context + 1, 1)
    emu:write8(status, 0)
end

local function flag_set(flag)
    return (emu:read8(save_block() + 0x1270 + (flag >> 3)) & (1 << (flag & 7))) ~= 0
end

local start = emu:currentFrame()
local ready, entered, won, received, finished
local button = C.GBA_KEY
console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))

callbacks:add("testBeforeFrame", function()
    local frame = emu:currentFrame() - start
    if frame == 16 then
        prepare_team()
        warp_to_gym()
    end
    if not ready and frame > 16 and emu:read32(0x030022C4) == 0x08085E5D then
        local base = save_block()
        if emu:read8(base + 4) == 11 and emu:read8(base + 5) == 3 then
            assert(emu:read16(base) == 5 and emu:read16(base + 2) == 3)
            assert(not flag_set(0x500 + 265) and not flag_set(0xA5) and badges.mask() == 0)
            ready = frame
            if port then assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port) end
        end
    end
end)

callbacks:add("keysRead", function()
    local elapsed = ready and emu:currentFrame() - start - ready
    local keys = 0
    if elapsed and elapsed >= 80 and elapsed < 90 then
        keys = 1 << button.UP
    elseif elapsed and not finished and elapsed >= 110 and elapsed % 16 < 3 then
        keys = 1 << button.A
    end
    emu:setKeys(keys)
end)

callbacks:add("frame", function()
    if not ready then return end
    local at = emu:currentFrame()
    local active, flags, outcome = battle.read_raw(emu)
    if active and not entered then
        assert((flags & 0x08) ~= 0 and badges.mask() == 0, "Expected a trainer battle without the badge")
        entered = at
    elseif entered and not active and not won then
        assert(outcome == 1 and badges.mask() == 0, "Expected a win before the badge reward")
        won = at
    end
    if not received and badges.mask() == 1 then
        assert(won, "Expected the badge after winning the trainer battle")
        received = at
    end
    if received and not finished and flag_set(0xA5) and badges.idle() then finished = at end
end)

callbacks:add("testFinished", function()
    assert(finished, string.format(
        "Incomplete gym replay: ready=%s entered=%s won=%s badge=%s idle=%s",
        tostring(ready), tostring(entered), tostring(won), tostring(received), tostring(badges.idle())))
    assert(flag_set(0x500 + 265) and flag_set(0xA5), "Expected Roxanne's defeat and TM reward flags")
    badges.verify_stone_story()
    local mon = assert(party.read_party())[1]
    assert(mon.level > 9 and mon.experience > starter.experience, "Expected EXP from the gym battle")
    print(string.format("TEST_OK Roxanne entered at %d, won at %d, Stone Badge at %d, script ended at %d, party level %d",
        entered, won, received, finished, mon.level))
end)
