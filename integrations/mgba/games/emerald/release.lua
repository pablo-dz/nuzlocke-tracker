-- Passive observations of the native release task in English Emerald revision 0.
local battle = require("games.emerald.battle")
local pokemon = require("games.emerald.pokemon")

local CALLBACK2, STORAGE_SCREEN = 0x030022C4, 0x080C7D55
local STORAGE_STATE, TASKS, RELEASE_TASK = 0x02039D08, 0x03005E00, 0x080C8EB5
local CURSOR_AREA, CURSOR_SLOT, CURSOR_HELD = 0x02039D78, 0x02039D79, 0x02039D7A
local CURSOR_MON_OFFSET = 0x20A4
local PARTY, BOX_STORAGE = 0x020244EC, 0x03005D94
local FLAGS_OFFSET = 0x13
local EWRAM_START, EWRAM_END = 0x02000000, 0x02040000
local ENTER, PROMPT, CHECK, COMMIT, SUCCESS = 0, 1, 2, 3, 4

local function in_ewram(address, size)
    return address >= EWRAM_START and address % 4 == 0 and address + size <= EWRAM_END
end

local function release_task(core)
    if core:read32(CALLBACK2) ~= STORAGE_SCREEN then return end
    local storage = core:read32(STORAGE_STATE)
    if not in_ewram(storage, CURSOR_MON_OFFSET + 100) then return end
    local task_id = core:read8(storage + 4)
    if task_id >= 16 then return end
    local task = TASKS + task_id * 40
    if core:read32(task) ~= RELEASE_TASK or core:read8(task + 4) ~= 1 then return end
    return storage, task, core:read8(storage)
end

local function selected_record(core, storage)
    local held = core:read8(CURSOR_HELD)
    if held == 1 then return storage + CURSOR_MON_OFFSET, "cursor" end
    if held ~= 0 then return end

    local area, slot = core:read8(CURSOR_AREA), core:read8(CURSOR_SLOT)
    if area == 1 and slot < 6 then
        return PARTY + slot * 100, "party", slot + 1
    end
    if area ~= 0 or slot >= 30 then return end

    local base = core:read32(BOX_STORAGE)
    if not in_ewram(base, 4 + 14 * 30 * 80) then return end
    local box = core:read8(base)
    if box >= 14 then return end
    return base + 4 + (box * 30 + slot) * 80, "box", slot + 1, box + 1
end

local function matches_source(core, storage, attempt)
    local address, kind, slot, box = selected_record(core, storage)
    local source = attempt.source
    return address == attempt.address and kind == source.type and slot == source.slot and box == source.box
end

local function start_attempt(core, storage, frame)
    local address, kind, slot, box = selected_record(core, storage)
    if not address or core:read8(address + FLAGS_OFFSET) & 7 ~= 2 then return end
    local mon = pokemon.read_box_pokemon(address, core)
    if not mon or mon.species == 0 or mon.is_egg then return end
    return {
        address = address,
        pid = mon.pid,
        ot_id = mon.ot_id,
        species = mon.species,
        source = {type = kind, slot = slot, box = box},
        prompt_frame = frame,
    }
end

local function release_applied(core, storage, attempt)
    if attempt.source.type == "cursor" then
        -- The moving record's bytes survive release; the holding flag does not.
        return core:read8(CURSOR_HELD) == 0
    end
    local address = attempt.address
    return matches_source(core, storage, attempt) and core:read8(address + FLAGS_OFFSET) == 0
        and core:read32(address) == 0 and core:read32(address + 4) == 0
end

local M = {}

function M.new(core)
    core = core or emu
    assert(battle.supports(core), "Expected reference English Emerald revision 0")

    local frame, previous_storage, previous_task, previous_state, pending
    local reader = {}

    -- Call on reset, savestate load or any other interruption known to the owner.
    function reader.interrupt()
        frame, previous_storage, previous_task, previous_state, pending = nil, nil, nil, nil, nil
    end

    -- Call once per emulated frame. An attempt already in progress is partial.
    function reader.update()
        local now = core:currentFrame()
        if now == frame then return end
        if frame and now ~= frame + 1 then reader.interrupt() end
        frame = now

        local storage, task, state = release_task(core)
        local prior = previous_state
        if not storage or storage ~= previous_storage or task ~= previous_task then
            pending, prior = nil, nil
        end
        previous_storage, previous_task, previous_state = storage, task, state

        if state == PROMPT and prior == ENTER then
            pending = start_attempt(core, storage, frame)
        elseif pending and state == COMMIT and prior == CHECK then
            -- Validate before execution. A later frame in state 3 can show the cleared record.
            if not matches_source(core, storage, pending)
                or core:read32(pending.address) ~= pending.pid
                or core:read32(pending.address + 4) ~= pending.ot_id then
                pending = nil
            end
        elseif pending and state == SUCCESS and prior == COMMIT then
            local evidence = pending
            pending = nil
            if release_applied(core, storage, evidence) then
                evidence.address = nil
                evidence.frame = frame
                return evidence
            end
        elseif not ((state == PROMPT and prior == PROMPT)
            or (state == CHECK and (prior == PROMPT or prior == CHECK))
            or (state == COMMIT and prior == COMMIT)) then
            pending = nil
        end
    end

    return reader
end

return M
