-- Pokemon Emerald (BPEE): current map observation.
local M = {}
local SAVE_BLOCK_1_PTR = 0x03005D8C
local EWRAM_START = 0x02000000
local EWRAM_END = 0x02040000
local MAP_GROUP_OFFSET = 0x04
local REQUIRED_FRAMES = 3

-- Call once per emulated frame. A valid range is not proof of a loaded save.
local function read_raw(core)
    local base = core:read32(SAVE_BLOCK_1_PTR)
    if base < EWRAM_START or base % 4 ~= 0
        or base + MAP_GROUP_OFFSET + 2 > EWRAM_END then
        return nil, nil, "invalid_pointer"
    end

    -- GBA is little-endian: low byte = group, high byte = number.
    local raw = core:read16(base + MAP_GROUP_OFFSET)
    if core:read32(SAVE_BLOCK_1_PTR) ~= base then
        return nil, nil, "pointer_changed"
    end

    local group = raw & 0xFF
    local number = (raw >> 8) & 0xFF
    if group == 0xFF or number == 0xFF then
        return nil, nil, "undefined_map"
    end

    return (group << 8) | number, base
end

function M.new(core)
    local candidate_id, candidate_base
    local count = 0
    local reader = {}

    function reader.reset()
        candidate_id, candidate_base = nil, nil
        count = 0
    end

    -- Returns map_id, status, raw_map_id, pointer.
    -- Never return a stale map as a current observation.
    function reader.update()
        local map_id, base, err = read_raw(core or emu)
        if map_id == nil then
            reader.reset()
            return nil, err
        end

        if candidate_id ~= map_id or candidate_base ~= base then
            candidate_id, candidate_base = map_id, base
            count = 1
        elseif count < REQUIRED_FRAMES then
            count = count + 1
        end

        if count < REQUIRED_FRAMES then
            return nil, "pending", map_id, base
        end

        return map_id, "stable", map_id, base
    end

    return reader
end

return M
