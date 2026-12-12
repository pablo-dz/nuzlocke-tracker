-- Project Emerald observations onto the independently sequenced context stream.
local encounter = require("games.emerald.encounter")
local capture = require("games.emerald.capture")
local progress = require("games.emerald.progress")
local wally = require("games.emerald.wally")

local SAVE_BLOCK_2_PTR = 0x03005D90
local TRAINER_ID = 0x0A
local EWRAM_START, EWRAM_END = 0x02000000, 0x02040000

local function read_player_ot(core)
    local base = core:read32(SAVE_BLOCK_2_PTR)
    if base < EWRAM_START or base % 4 ~= 0 or base + TRAINER_ID + 4 > EWRAM_END then return end
    local id = core:readRange(base + TRAINER_ID, 4)
    if id and #id == 4 and core:read32(SAVE_BLOCK_2_PTR) == base then
        return string.unpack("<I4", id)
    end
end

local M = {}

function M.new(core, send, release_evidence)
    local reader = encounter.new(core)
    local progress_reader = progress.new(core)
    local tutorial = wally.new(core)
    local release_reader = release_evidence and require("games.emerald.release").new(core)
    local reconciler, player_ot = capture.new(nil), nil
    local sequence = 0
    local last_state
    local bridge = {}

    local function emit(kind, data)
        if send({schema_version = 3, type = "game_context", game_code = "BPEE",
                sequence = sequence + 1, kind = kind, data = data}) then
            sequence = sequence + 1
        end
    end

    local function signal_loss(event)
        last_state = nil
        progress_reader.reset()
        if release_reader then release_reader.interrupt() end
        emit("observation_interrupted", event)
    end

    local function publish_state(sample, at, progress_update)
        if not sample then return end
        local current = sample.encounter
        local previous = last_state and last_state.encounter
        if progress_update == nil and last_state and sample.active == last_state.active
            and (not current or (current.status == previous.status and current.map_id == previous.map_id)) then
            return
        end
        last_state = {frame = at, active = sample.active, first_frame = sample.first_frame,
                      partial = sample.partial, encounter = current, progress = progress_update}
        emit("context_state", last_state)
    end

    function bridge.interrupt(reason)
        local event = reader.interrupt(reason)
        local result = reconciler.update(core:currentFrame(), nil, nil, event)
        if result then emit("encounter_result", result) end
        reconciler, player_ot = capture.new(nil), nil
        signal_loss(event)
    end

    function bridge.update(sample_inventory)
        local at = core:currentFrame()
        local first, second = reader.update()
        local gap = first and first.kind == "observation_interrupted"
        if gap then
            local result = reconciler.update(at, nil, nil, first)
            if result then emit("encounter_result", result) end
            reconciler, player_ot = capture.new(nil), nil
            signal_loss(first)
            first, second = second, nil
        end

        local sample = reader.current()
        if sample and sample.active and sample.encounter.battle_type == "wild" and player_ot == nil then
            player_ot = read_player_ot(core)
            if player_ot ~= nil then reconciler = capture.new(player_ot) end
        end

        local progress_update
        if sample and not sample.active then progress_update = progress_reader.update(at) end
        -- Establish or invalidate the stage before observing a level in this frame.
        if progress_update ~= nil then publish_state(sample, at, progress_update) end
        local inventory = sample_inventory(gap, type(progress_update) == "table", tutorial.update(at))
        local result = reconciler.update(at, sample, inventory, first, second)
        if result then emit("encounter_result", result) end
        if release_reader then
            local release = release_reader.update()
            if release then emit("pokemon_released", release) end
        end
        if progress_update == nil then publish_state(sample, at) end
    end

    function bridge.inventory_invalid(reason)
        -- Battle observation continues; only the physical inventory stream lost continuity.
        if release_reader then release_reader.interrupt() end
        emit("inventory_invalid", {frame = core:currentFrame(), reason = reason})
    end

    return bridge
end

return M
