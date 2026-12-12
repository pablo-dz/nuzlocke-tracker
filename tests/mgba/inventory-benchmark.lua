-- Exercise the production bridge on a fixed overworld checkpoint.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local profile = assert(os.getenv("NUZLOCKE_BENCHMARK_PROFILE"))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))

local inventory = require("games.emerald.inventory")
local initial = assert(inventory.read_inventory())
assert(#initial.party == 1 and #initial.storage == 4, "Expected the reference inventory")

local function fill_pc()
    local base = emu:read32(0x03005D94) + 4
    local first = initial.storage[1]
    local template = base + ((first.box - 1) * 30 + first.slot - 1) * 80
    local words = {}
    for offset = 0, 76, 4 do words[offset] = emu:read32(template + offset) end
    for slot = 0, 419 do
        -- Distinct test OT IDs keep each cloned record valid and uniquely identifiable.
        local delta = 0x20000000 | slot
        for offset = 0, 76, 4 do
            local word = words[offset]
            if offset == 4 or offset >= 0x20 then word = word ~ delta end
            emu:write32(base + slot * 80 + offset, word)
        end
    end
    assert(#assert(inventory.read_inventory()).storage == 420, "Expected all PC slots to decode")
end

if profile ~= "small-idle" then fill_pc() end
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
console = {log = function(_, message) print(message) end}
if port then assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port) end

local first_frame = emu:currentFrame()
local hp_address = 0x020244EC + 0x56
local initial_hp = emu:read16(hp_address)
local changes = 0
callbacks:add("testBeforeFrame", function()
    local elapsed = emu:currentFrame() - first_frame
    if profile == "full-party-changes" and elapsed % 600 == 180 then
        assert(initial_hp > 1)
        changes = changes + 1
        -- Test only: trigger a changed party snapshot without moving the player.
        emu:write16(hp_address, initial_hp - (changes % 2))
    end
end)

callbacks:add("testFinished", function()
    local final = assert(inventory.read_inventory())
    assert(#final.party == 1 and #final.storage == (profile == "small-idle" and 4 or 420))
    print(string.format("TEST_OK %s pc=%d party_changes=%d", profile, #final.storage, changes))
end)
