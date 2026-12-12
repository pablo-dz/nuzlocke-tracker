-- Test the inventory pause independently of the battle flag.
package.path = "integrations/mgba/?.lua;" .. package.path

local wally = require("games.emerald.wally")
local POINTER, CITY_STATE = 0x03005D8C, 0x144A
local original, relocated = 0x02004000, 0x02010000
local core = {base = original, states = {[original] = 0, [relocated] = 3}}

function core:read32(address)
    assert(address == POINTER)
    return self.base
end

function core:read16(address)
    assert(address == self.base + CITY_STATE)
    local previous = self.base
    self.base = self.next_base or self.base
    self.next_base = nil
    return self.states[previous]
end

local reader = wally.new(core)
assert(not reader.update(1))
core.states[original] = 2
assert(reader.update(2), "The party pause starts before the battle")
core.states[original] = 0
assert(reader.update(3), "One false story sample cannot resume inventory")
core.states[original] = 2
assert(reader.update(4))

core.states[original] = 3
assert(reader.update(5))
assert(reader.update(5), "A duplicate frame cannot advance recovery")
assert(reader.update(7), "A gap restarts the stable sample count")
core.base = relocated
assert(reader.update(8), "Changing the save block restarts the stable sample count")
assert(reader.update(9))
assert(not reader.update(10), "Three stable frames restore inventory observation")

core.base, core.next_base, core.states[original] = original, relocated, 2
assert(not reader.update(11), "A changed pointer cannot establish tutorial state")
core.base = original
assert(reader.update(12))
core.base = 0x0203FFF0
assert(reader.update(13), "An invalid save block cannot end the inventory pause")
core.base = relocated
assert(reader.update(4), "A rewind can establish a fresh recovery sequence")
assert(reader.update(5))
assert(not reader.update(6))

local attached_during_tutorial = wally.new(core)
core.base = original
assert(attached_during_tutorial.update(100), "Attaching mid-tutorial must pause inventory immediately")

print("Wally tutorial inventory gate tests: OK")
