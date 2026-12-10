-- Seed only the test fixture's party. The game executes the capture and PC transfer.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
if not emu:loadStateFile("wild-escape.ss0", C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load the wild battle checkpoint")
    return
end

package.path = root .. "/integrations/mgba/?.lua;" .. package.path
local inventory = require("games.emerald.inventory")
local original = assert(inventory.read_inventory())
if #original.party ~= 1 then
    print("TEST_INCONCLUSIVE The full-party fixture requires the reference single-member party")
    return
end

local party_start = 0x020244EC
local party_count = 0x020244E9
local record_size = 100
local ot_id_offset = 4
local encrypted_start, encrypted_end = 0x20, 0x50
for slot = 1, 5 do
    local address = party_start + slot * record_size
    -- Set a distinct test OT ID and re-key the encrypted words without changing their contents.
    for offset = 0, record_size - 4, 4 do
        local word = emu:read32(party_start + offset)
        if offset == ot_id_offset or (offset >= encrypted_start and offset < encrypted_end) then
            word = word ~ slot
        end
        emu:write32(address + offset, word)
    end
end
emu:write8(party_count, 6)

local seeded = assert(inventory.read_inventory())
assert(#seeded.party == 6 and #seeded.storage == #original.storage)
local state = assert(emu:saveStateBuffer(C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA))
local file = assert(io.open("wild-full-party.ss0", "wb"))
assert(file:write(state))
assert(file:close())

callbacks:add("testFinished", function()
    print("TEST_OK Private full-party checkpoint seeded")
end)
