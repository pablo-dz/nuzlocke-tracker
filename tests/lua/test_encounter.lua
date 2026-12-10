package.path = "integrations/mgba/?.lua;" .. package.path
local encounter = require("games.emerald.encounter")

local enemy_start = 0x02024744
local map_start = 0x02026000
local main_loop = 0x08038421
local overworld = 0x08085E5D
local core = {bytes = {}, words = {}, halves = {}, roster_reads = 0}
function core:readRange(address, length)
    assert(address == 0x080000AC and length == 4)
    return "BPEE"
end
function core:checksum() return string.pack(">I4", 0x1F1C08FB) end
function core:currentFrame() return self.frame end
function core:read8(address)
    if address >= enemy_start and address < enemy_start + 600 then
        self.roster_reads = self.roster_reads + 1
    end
    return self.bytes[address] or 0
end
function core:read16(address) return self.halves[address] or 0 end
function core:read32(address)
    if address >= enemy_start and address < enemy_start + 600 then
        self.roster_reads = self.roster_reads + 1
    end
    return self.words[address] or 0
end

local function seed(slot, species, ot_id, level, valid)
    local address = enemy_start + (slot - 1) * 100
    local pid = 24 -- GAEM substructure order, including equal IDs in two trainer slots.
    local key = pid ~ ot_id
    core.bytes[address + 0x13], core.bytes[address + 0x54] = 2, level
    core.words[address], core.words[address + 4] = pid, ot_id
    for offset = 0x20, 0x4C, 4 do core.words[address + offset] = key end
    core.words[address + 0x20] = species ~ key
    core.halves[address + 0x1C] = valid and species or species + 1
end

local function sample(reader, frame, active, flags, outcome, callback2)
    core.frame = frame
    core.bytes[0x030026F9], core.bytes[0x0202433A] = active and 2 or 0, outcome
    core.words[0x02022FEC], core.words[0x030022C4] = flags, callback2
    return reader.update()
end

local reader = encounter.new(core)
core.words[0x03005D8C] = map_start
core.halves[map_start + 4] = 0x0A00
seed(1, 288, 123, 3, false)
assert(sample(reader, 10, false, 4, 4, overworld) == nil)
assert(reader.current().encounter == nil)
assert(sample(reader, 11, true, 0, 4, overworld).kind == "battle_started")
assert(reader.current().encounter.status == "pending")
assert(sample(reader, 12, true, 4, 4, main_loop) == nil)
assert(core.roster_reads == 0)

core.halves[map_start + 4] = 0x1000
sample(reader, 13, true, 4, 0, main_loop)
assert(reader.current().encounter.status == "invalid_opponents")
seed(1, 288, 123, 3, true)
sample(reader, 14, true, 4, 0, main_loop)
local observed = reader.current().encounter
assert(observed.status == "observed" and observed.battle_type == "wild"
    and observed.opponents_frame == 14 and observed.map_id == nil)
assert(#observed.opponents == 1 and observed.opponents[1].ot_id == 123)
observed.opponents[1].ot_id = 99
assert(reader.current().encounter.opponents[1].ot_id == 123)
seed(1, 288, 999, 3, true) -- The first sample must survive the capture's OT rewrite.
local reads = core.roster_reads
reader.update()
reader.update()
sample(reader, 15, true, 4, 0, main_loop)
assert(reader.current().encounter.map_id == nil)
sample(reader, 16, true, 4, 0, main_loop)
assert(reader.current().encounter.map_id == 0x0010 and reader.current().encounter.map_frame == 16)
assert(core.roster_reads == reads)
sample(reader, 17, true, 4, 7, main_loop)
local exit = sample(reader, 18, false, 0, 7, overworld)
assert(exit.outcome == 7 and exit.encounter.opponents[1].ot_id == 123)
assert(reader.current().encounter == nil)

seed(4, 288, 999, 5, true)
sample(reader, 19, true, 0x0C, 0, main_loop)
local trainer = reader.current().encounter
assert(trainer.battle_type == "trainer" and #trainer.opponents == 2)
assert(trainer.opponents[1].slot == 1 and trainer.opponents[2].slot == 4
    and trainer.opponents[2].level == 5)
local gap, partial = sample(reader, 21, true, 0x0D, 0, main_loop)
assert(gap.kind == "observation_interrupted" and gap.encounter.battle_type == "trainer")
assert(partial.kind == "battle_observed" and partial.partial)
assert(reader.current().encounter.status == "unsupported" and reader.current().encounter.opponents == nil)
local end_gap = reader.interrupt("savestate_loaded")
assert(end_gap.encounter.status == "unsupported" and reader.current() == nil)

print("Encounter context tests: OK")
