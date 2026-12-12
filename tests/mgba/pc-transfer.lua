-- Deposit and withdraw a party Pokémon through the native Oldale PC menus.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))

local inventory = require("games.emerald.inventory")
local starter = assert(inventory.read_inventory()).party[1]
assert(starter.species == 280 and starter.level == 8)
local party_base = 0x020244EC
-- Make a second valid fixture slot so the game will allow depositing the starter.
for offset = 0, 96, 4 do
    local word = emu:read32(party_base + offset)
    if offset == 4 or (offset >= 0x20 and offset < 0x50) then word = word ~ 1 end
    emu:write32(party_base + 100 + offset, word)
end
emu:write8(0x020244E9, 2)
local initial = assert(inventory.read_inventory())
assert(#initial.party == 2)

console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if port then assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port) end

local start = emu:currentFrame()
local buttons = C.GBA_KEY
local arrived, deposited

local function field_position()
    local save = emu:read32(0x03005D8C)
    return emu:read16(save), emu:read16(save + 2), (emu:read8(save + 4) << 8) | emu:read8(save + 5)
end

local function walk_to_pc(frame)
    local x, y, map = field_position()
    if map == 0x000A and frame >= 12 then return buttons.UP end
    if map ~= 0x0202 then return end
    if y > 5 then return buttons.UP end
    if x < 10 then return buttons.RIGHT end
    if y > 2 then return buttons.UP end
    assert(x == 10 and y == 2, "Expected to reach the PC terminal")
    arrived = frame
end

local function pc_input(frame)
    -- Open storage, choose Deposit, then leave the box and select Withdraw.
    if frame == 660 or frame == 1060 or frame == 1960 then return buttons.DOWN end
    if frame == 1000 or frame == 1900 or frame == 2190 or frame == 2270 then return buttons.B end
    if frame == 1320 then return buttons.UP end
    if frame == 1100 or frame == 2000 then return buttons.A end
    if frame % 20 == 0 and ((frame >= 25 and frame <= 500)
        or (frame >= 690 and frame <= 800) or (frame >= 1360 and frame <= 1620)) then
        return buttons.A
    end
end

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start
    local key
    if arrived then key = pc_input(frame - arrived) else key = walk_to_pc(frame) end
    emu:setKeys(key and (1 << key) or 0)
end)

local function find_starter(records)
    for _, mon in ipairs(records) do
        if mon.pid == starter.pid and mon.ot_id == starter.ot_id then
            assert(mon.species == starter.species and mon.experience == starter.experience)
            return mon
        end
    end
end

callbacks:add("frame", function()
    if not deposited and arrived and emu:currentFrame() - start - arrived == 1250 then
        local observed = assert(inventory.read_inventory())
        deposited = assert(find_starter(observed.storage), "Expected the original starter in the PC")
        assert(not find_starter(observed.party))
        assert(deposited.box == 1 and deposited.slot == 1 and #observed.storage == #initial.storage + 1)
        print("Starter deposited into box 1, slot 1")
    end
end)

callbacks:add("testFinished", function()
    assert(deposited, "Deposit was not observed")
    local final = assert(inventory.read_inventory())
    local returned = assert(find_starter(final.party), "Expected to withdraw the original starter")
    assert(returned.slot == 2 and returned.level == starter.level)
    assert(not find_starter(final.storage) and #final.storage == #initial.storage and #final.party == #initial.party)
    print("TEST_OK Emerald deposited and withdrew the same level-eight starter")
end)
