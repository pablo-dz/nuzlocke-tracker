-- Run from repository root: lua tests/lua/test_location.lua
package.path = "integrations/mgba/?.lua;" .. package.path
local base = 0x02025A48
local raw = 0x1000
local pointer_reads = 0
local unstable = false
emu = {
    read32 = function(_, address)
        assert(address == 0x03005D8C)
        pointer_reads = pointer_reads + 1
        if unstable and pointer_reads % 2 == 0 then return base + 4 end
        return base
    end,
    read16 = function(_, address)
        assert(address == base + 4)
        return raw
    end
}
local location = require("games.emerald.location")
local reader = location.new()
local function expect(id, state)
    local actual, status = reader.update()
    assert(actual == id and status == state,
        string.format("expected %s/%s got %s/%s", tostring(id), state, tostring(actual), status))
end
local function confirm(id)
    expect(nil, "pending")
    expect(nil, "pending")
    expect(id, "stable")
    expect(id, "stable")
end
confirm(0x0010)
for _, transient in ipairs({0x000F, 0x0A00, 0x0000}) do
    base = base + 4
    raw = transient
    expect(nil, "pending")
    raw = 0x1000
    confirm(0x0010)
end
raw = 0x0A00; confirm(0x000A)
raw = 0x0202; confirm(0x0202)
raw = 0x0302; confirm(0x0203)
raw = 0x0000; confirm(0x0000) -- Petalburg is valid if stable.
base = base + 4; confirm(0x0000)
raw = 0x1000; expect(nil, "pending")
raw = 0xFFFF; expect(nil, "undefined_map")
raw = 0x1000; confirm(0x0010)
local saved = base
base = 0; expect(nil, "invalid_pointer")
base = 0x0203FFFC; expect(nil, "invalid_pointer")
base = saved; confirm(0x0010)
unstable = true; pointer_reads = 0
expect(nil, "pointer_changed")
unstable = false; confirm(0x0010)
reader.reset(); confirm(0x0010)
local other = location.new()
local id, state = other.update()
assert(id == nil and state == "pending")
print("Location reader tests: OK")
