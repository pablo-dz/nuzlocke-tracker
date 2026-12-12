package.path = "integrations/mgba/?.lua;" .. package.path

local storage = require("games.emerald.storage")
local inventory = require("games.emerald.inventory")
local pointer = 0x03005D94
local base, other_base = 0x02001000, 0x02011000
local pid, ot = 24, 0x12345678
local key = pid ~ ot
local core = {base = base, boxes = {}, decoded_reads = 0, current_box = 0}
local empty = string.rep("\0", 80)

local function record(flags)
    local words = {252, 125, 0, 33, 0, 10, 0, 0, 0, 0, 0, 0}
    for index, word in ipairs(words) do words[index] = string.pack("<I4", word ~ key) end
    return string.pack("<I4I4", pid, ot) .. string.rep("\0", 11) .. string.char(flags)
        .. string.rep("\0", 8) .. string.pack("<I2I2", 420, 0) .. table.concat(words)
end

local function set_boxes(first, second)
    core.boxes[core.base] = first .. second .. empty:rep(418)
end

function core:readRange(address, size)
    local bytes = assert(self.boxes[address - 4])
    assert(size == #bytes)
    if self.move_during_read then self.base = other_base end
    return self.truncate and bytes:sub(2) or bytes
end
function core:read8(address)
    if address == self.base then return self.current_box end
    return self.boxes[self.base]:byte(address - self.base - 3)
end
function core:read16(address)
    return (string.unpack("<I2", self.boxes[self.base], address - self.base - 3))
end
function core:read32(address)
    if address == pointer then return self.base end
    self.decoded_reads = self.decoded_reads + 1
    return (string.unpack("<I4", self.boxes[self.base], address - self.base - 3))
end

set_boxes(record(2), empty)
local pc = storage.new(core)
local first = assert(pc.read_storage())
local reads = core.decoded_reads
assert(#first == 1 and first[1].species == 252 and first[1].slot == 1)
assert(pc.read_storage() == first and core.decoded_reads == reads)

set_boxes(empty, record(2))
local moved = assert(pc.read_storage())
assert(moved ~= first and moved[1].slot == 2 and core.decoded_reads > reads)
set_boxes(empty, record(3))
local invalid, err = pc.read_storage()
assert(invalid == nil and err == "Bad Egg at box 1, slot 2")
set_boxes(empty, record(2))
assert(pc.read_storage() ~= moved, "An invalid sample clears the previous records")

local before_relocation = assert(pc.read_storage())
core.base = other_base
set_boxes(empty, record(2))
assert(pc.read_storage() ~= before_relocation, "An identical relocated PC is decoded again")
core.truncate = true
assert(pc.read_storage() == nil, "A short frame sample is invalid")
core.truncate = false
core.base = base
core.move_during_read = true
assert(pc.read_storage() == nil, "Check the pointer again after copying the bytes")
core.move_during_read = false
core.current_box = 14
assert(pc.read_storage() == nil, "The current box must stay valid even with equal records")
core.current_box = 0

local reader = inventory.new(core)
local clean = assert(reader.read_with_party({}, "empty"))
assert(reader.read_with_party({}, "empty") == clean)
local duplicate = {{species = 252, pid = pid, ot_id = ot}}
invalid, err = reader.read_with_party(duplicate, "changed party")
assert(invalid == nil and err:find("Duplicate Pokemon identity", 1, true))
local recovered = assert(reader.read_with_party({}, "empty"))
assert(recovered ~= clean and recovered.storage ~= clean.storage)
reader.reset()
assert(reader.read_with_party({}, "empty") ~= recovered)

print("Emerald storage cache tests: OK")
