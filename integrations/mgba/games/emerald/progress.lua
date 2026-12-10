-- Read the badge bits and Hall of Fame flag on the verified BPEE profile.
local M = {}
local CALLBACK2 = 0x030022C4
local OVERWORLD = 0x08085E5D
local SAVE_BLOCK_1_PTR = 0x03005D8C
local EWRAM_START, EWRAM_END = 0x02000000, 0x02040000
local SYSTEM_FLAGS_OFFSET = 0x1270 + (0x860 >> 3)
local STARTER = 1
local GAME_CLEAR = 1 << 4
local REQUIRED_FRAMES = 3

function M.new(core)
    local candidate, candidate_base, count, frame, published
    local reader = {}

    local function discard_candidate()
        candidate, candidate_base, count, frame = nil, nil, 0, nil
    end

    function reader.reset()
        discard_candidate()
        published = nil
    end

    local function unavailable()
        discard_candidate()
        if published ~= nil then
            published = nil
            return false
        end
    end

    discard_candidate()

    -- Nil means no update; false invalidates a previously published observation.
    function reader.update(at)
        if core:read32(CALLBACK2) ~= OVERWORLD then
            discard_candidate()
            return
        end
        local base = core:read32(SAVE_BLOCK_1_PTR)
        if base < EWRAM_START or base % 4 ~= 0 or base + SYSTEM_FLAGS_OFFSET + 2 > EWRAM_END then
            return unavailable()
        end
        local flags = core:read16(base + SYSTEM_FLAGS_OFFSET)
        if core:read32(SAVE_BLOCK_1_PTR) ~= base or (flags & STARTER) == 0 then
            return unavailable()
        end
        local value = flags & ((0xFF << 7) | GAME_CLEAR)
        if at == frame then return end
        local invalidated = published ~= nil and value ~= published
        if invalidated then published = nil end
        if candidate ~= value or candidate_base ~= base or not frame or at ~= frame + 1 then
            candidate, candidate_base, count = value, base, 1
        elseif count < REQUIRED_FRAMES then
            count = count + 1
        end
        frame = at
        if invalidated then return false end
        if count == REQUIRED_FRAMES and value ~= published then
            published = value
            return {badge_mask = (value >> 7) & 0xFF, league_cleared = (value & GAME_CLEAR) ~= 0}
        end
    end

    return reader
end

return M
