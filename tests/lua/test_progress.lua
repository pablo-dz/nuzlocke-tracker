package.path = "integrations/mgba/?.lua;" .. package.path

local progress = require("games.emerald.progress")
local callback2 = 0x030022C4
local save_block = 0x03005D8C
local flags_offset = 0x137C
local overworld = 0x08085E5D
local base = 0x02001000
local callback, pointer, flags = overworld, base, 1
local reads, change_pointer = 0, false
local core = {}

function core:read32(address)
    if address == callback2 then return callback end
    assert(address == save_block)
    reads = reads + 1
    if change_pointer and reads % 2 == 0 then return pointer + 4 end
    return pointer
end

function core:read16(address)
    assert(address == pointer + flags_offset)
    return flags
end

local reader = progress.new(core)
assert(reader.update(1) == nil)
assert(reader.update(2) == nil)
assert(reader.update(2) == nil)
local observation = assert(reader.update(3))
assert(observation.badge_mask == 0 and not observation.league_cleared)
assert(reader.update(4) == nil)

-- A transient change suspends the stage until the original value is stable again.
flags = 1 | (1 << 7)
assert(reader.update(5) == false)
flags = 1
assert(reader.update(6) == nil)
assert(reader.update(7) == nil)
assert(reader.update(8).badge_mask == 0)

-- Read all eight bits independently, including across the system flag byte boundary.
local frame = 9
for badge = 0, 7 do
    flags = 1 | (1 << (badge + 7))
    assert(reader.update(frame) == false)
    assert(reader.update(frame + 1) == nil)
    observation = assert(reader.update(frame + 2))
    assert(observation.badge_mask == (1 << badge) and not observation.league_cleared)
    frame = frame + 3
end
flags = 1 | (0xA5 << 7) | (1 << 4) | (1 << 1) | (1 << 15)
assert(reader.update(frame) == false)
assert(reader.update(frame + 1) == nil)
observation = assert(reader.update(frame + 2))
assert(observation.badge_mask == 0xA5 and observation.league_cleared)

-- A menu does not produce a sample, and the read must settle again after a rewind.
callback = 0x08038421
assert(reader.update(40) == nil)
reader.reset()
callback = overworld
assert(reader.update(4) == nil)
assert(reader.update(5) == nil)
assert(reader.update(6).badge_mask == 0xA5)

-- Invalid pointers, movement during the read, and unloaded save data invalidate once.
pointer = 0x0203FFF0
assert(reader.update(7) == false)
assert(reader.update(8) == nil)
pointer = base
assert(reader.update(9) == nil)
assert(reader.update(10) == nil)
assert(reader.update(11).badge_mask == 0xA5)
change_pointer, reads = true, 0
assert(reader.update(12) == false)
change_pointer = false
assert(reader.update(13) == nil)
assert(reader.update(14) == nil)
assert(reader.update(15).badge_mask == 0xA5)
flags = 0
assert(reader.update(16) == false)

print("Emerald progress reader tests: OK")
