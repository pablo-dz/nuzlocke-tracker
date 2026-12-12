-- Exercise release evidence and discontinuities with synthetic Emerald memory.
package.path = "integrations/mgba/?.lua;" .. package.path

local release = require("games.emerald.release")
local CALLBACK2, SCREEN = 0x030022C4, 0x080C7D55
local STATE_PTR, STATE, TASKS, RELEASE_TASK = 0x02039D08, 0x02008000, 0x03005E00, 0x080C8EB5
local AREA, SLOT, HELD = 0x02039D78, 0x02039D79, 0x02039D7A
local PARTY, BOX_PTR, BOXES = 0x020244EC, 0x03005D94, 0x02010000
local MOVING_MON = STATE + 0x20A4
local TASK_ID = 3
local task = TASKS + TASK_ID * 40

local function fixture(source)
    local memory = {
        [CALLBACK2] = SCREEN, [STATE_PTR] = STATE, [STATE + 4] = TASK_ID,
        [task] = RELEASE_TASK, [task + 4] = 1, [BOX_PTR] = BOXES, [BOXES] = 1,
        [AREA] = source == "party" and 1 or 0, [SLOT] = 2, [HELD] = source == "cursor" and 1 or 0,
    }
    local core = {frame = 0, reads = 0, crc = string.pack(">I4", 0x1F1C08FB)}
    function core:read8(address)
        self.reads = self.reads + 1
        return memory[address] or 0
    end
    core.read16, core.read32 = core.read8, core.read8
    function core:readRange(address, size)
        assert(address == 0x080000AC and size == 4)
        return "BPEE"
    end
    function core:checksum() return self.crc end
    function core:currentFrame() return self.frame end

    local address = ({party = PARTY + 200, box = BOXES + 4 + (30 + 2) * 80, cursor = MOVING_MON})[source]
    -- PID zero uses GAEM order. Only the species contributes to the checksum.
    local ot_id, species = 17, 280
    memory[address + 4] = ot_id
    memory[address + 0x13] = 2
    memory[address + 0x1C] = species
    for offset = 0x20, 0x4C, 4 do memory[address + offset] = ot_id end
    memory[address + 0x20] = species ~ ot_id

    local reader = release.new(core)
    local function step(state)
        core.frame = core.frame + 1
        memory[STATE] = state
        return reader.update()
    end
    local function purge()
        if source == "cursor" then
            memory[HELD] = 0
        else
            memory[address + 4], memory[address + 0x13] = 0, 0
        end
    end
    return step, purge, core, memory, reader, address
end

for _, source in ipairs({"party", "box", "cursor"}) do
    local step, purge, _, memory, reader, address = fixture(source)
    assert(not step(0) and not step(1) and not step(1) and not step(2) and not step(3))
    purge()
    assert(not step(3), "A mid-task clear is not the success state")
    local event = assert(step(4))
    assert(event.pid == 0 and event.ot_id == 17 and event.species == 280)
    assert(event.source.type == source and event.prompt_frame == 2 and event.frame == 7)
    assert(event.source.slot == (source ~= "cursor" and 3 or nil))
    assert(event.source.box == (source == "box" and 2 or nil))
    if source == "cursor" then assert(memory[address + 4] == 17) end
    assert(not reader.update() and not step(4) and not step(5), "Repeat frames must not emit again")
end

do
    local step, purge = fixture("party")
    assert(not step(1) and not step(2) and not step(3))
    purge()
    assert(not step(4), "Attaching during the prompt has incomplete evidence")
end

for _, discontinuity in ipairs({"gap", "rewind", "interrupt", "task", "storage", "callback"}) do
    local step, purge, core, memory, reader = fixture("party")
    assert(not step(0) and not step(1) and not step(2) and not step(3))
    if discontinuity == "gap" then
        core.frame = core.frame + 2
    elseif discontinuity == "rewind" then
        core.frame = 0
    elseif discontinuity == "interrupt" then
        reader.interrupt()
    elseif discontinuity == "task" then
        memory[task] = 0
        assert(not step(3))
        memory[task] = RELEASE_TASK
    elseif discontinuity == "storage" then
        memory[STATE_PTR] = 0x0203FFF0
        assert(not step(3))
        memory[STATE_PTR] = STATE
    else
        memory[CALLBACK2] = 0
        assert(not step(3))
        memory[CALLBACK2] = SCREEN
    end
    purge()
    assert(not step(4), discontinuity)
end

do
    local step, purge, _, memory = fixture("cursor")
    assert(not step(0) and not step(1) and not step(2))
    assert(not step(9) and not step(12), "Forced return must not emit a release")
    assert(not step(0) and not step(1) and not step(2) and not step(3))
    assert(not step(4), "Success must clear the holding flag")
    assert(not step(0) and not step(1) and not step(2) and not step(3))
    purge()
    assert(step(4), "A new attempt after a failed attempt can still succeed")
    assert(memory[MOVING_MON + 4] == 17)
end

for _, invalid in ipairs({"checksum", "flags", "position", "box", "identity", "occupied"}) do
    local step, purge, _, memory, _, address = fixture("box")
    if invalid == "checksum" then memory[address + 0x1C] = 1 end
    if invalid == "flags" then memory[address + 0x13] = 3 end
    if invalid == "position" then memory[SLOT] = 30 end
    if invalid == "box" then memory[BOXES] = 14 end
    assert(not step(0) and not step(1) and not step(2))
    if invalid == "identity" then memory[address + 4] = 19 end
    assert(not step(3))
    if invalid ~= "occupied" then purge() end
    assert(not step(4), invalid)
end

do
    local step, _, core, memory = fixture("party")
    memory[CALLBACK2] = 0
    core.reads = 0
    assert(not step(0) and core.reads == 1)
    memory[CALLBACK2], memory[task] = SCREEN, 0
    core.reads = 0
    assert(not step(0) and core.reads == 4)
    core.crc = "bad"
    assert(not pcall(release.new, core))
end

print("Emerald release reader tests: OK")
