package.path = "integrations/mgba/?.lua;" .. package.path

local party = require("games.emerald.party")
local count_address, slot_address = 0x020244E9, 0x020244EC
local pid, ot = 24, 0x12345678
local key = pid ~ ot
local words = {252, 125, 0, 33, 0, 10, 0, 0, 0, 0, 0, 0}
local memory = {
    [count_address] = 1,
    [slot_address] = pid,
    [slot_address + 4] = ot,
    [slot_address + 0x1C] = 420,
    [slot_address + 0x54] = 5,
    [slot_address + 0x56] = 17,
    [slot_address + 0x58] = 20
}
local core = {}
function core:read32(address) return memory[address] or 0 end
core.read16, core.read8 = core.read32, core.read32
local reader = party.new(core)

local function write_slot(encrypted_words)
    for i, word in ipairs(words) do
        memory[slot_address + 0x20 + (i - 1) * 4] = i <= encrypted_words and (word ~ key) or word
    end
end

write_slot(0)
assert(reader.read_party() == nil, "Plaintext needs a validated predecessor")
write_slot(12)
local original = assert(reader.read_party())[1]
assert(original.species == 252 and original.hp == 17)

write_slot(0)
memory[slot_address + 0x56] = 0
local recovered = assert(reader.read_party())[1]
assert(recovered.species == original.species and recovered.moves[1] == original.moves[1])
assert(recovered.hp == 0, "HP must come from the current frame")

write_slot(6)
local sample, err = reader.read_party()
assert(sample == nil and err == "Invalid party slot 1: checksum mismatch")
write_slot(0)
assert(reader.read_party() == nil, "An invalid reading clears the predecessor")

write_slot(12)
assert(reader.read_party())
write_slot(0)
memory[slot_address + 4] = ot + 1
assert(reader.read_party() == nil, "Plaintext cannot be reused for another identity")
memory[slot_address + 4] = ot

write_slot(12)
assert(reader.read_party())
write_slot(0)
memory[slot_address + 0x24] = 126
memory[slot_address + 0x34] = 9
assert(reader.read_party() == nil, "A matching checksum does not prove that the plaintext is unchanged")

write_slot(12)
assert(reader.read_party())
reader.reset()
write_slot(0)
assert(reader.read_party() == nil, "A discontinuity invalidates the predecessor")

write_slot(12)
assert(reader.read_party())
memory[count_address] = 0
assert(#assert(reader.read_party()) == 0)
memory[count_address] = 1
write_slot(0)
assert(reader.read_party() == nil, "Removed slots invalidate their predecessors")

local second_slot = slot_address + 100
write_slot(12)
for offset = 0, 99 do memory[second_slot + offset] = memory[slot_address + offset] end
memory[second_slot + 0x13] = 2
memory[0x030022C4] = 0x080C7D55
memory[count_address] = 2
local stored_party = assert(reader.read_party())
assert(#stored_party == 1 and stored_party[1].slot == 2, "Use occupied slots while the PC is open")
memory[count_address] = 0
assert(#assert(reader.read_party()) == 1, "A count awaiting update must not hide an occupied slot")
memory[second_slot + 0x13] = 3
assert(reader.read_party() == nil, "An invalid occupied slot in the PC remains invalid")
memory[second_slot + 0x13] = 2
memory[0x030022C4] = 0
assert(#assert(reader.read_party()) == 0, "Outside the PC the reader uses the declared count")

print("Emerald party reader tests: OK")
