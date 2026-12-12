-- Identify the native script interval that temporarily replaces the player's lead.
local SAVE_BLOCK_1_PTR = 0x03005D8C
local CITY_STATE = 0x139C + (0x4057 - 0x4000) * 2
local EWRAM_START, EWRAM_END = 0x02000000, 0x02040000
local TUTORIAL = 2
local RECOVERY_FRAMES = 3

local M = {}

function M.new(core)
    local suspended = false
    local recovery_base, recovery_state, recovery_frame, recovery_count
    local reader = {}

    function reader.update(frame)
        local base = core:read32(SAVE_BLOCK_1_PTR)
        local state
        if base >= EWRAM_START and base % 4 == 0 and base + CITY_STATE + 2 <= EWRAM_END then
            state = core:read16(base + CITY_STATE)
        end
        if state == TUTORIAL or suspended then
            if core:read32(SAVE_BLOCK_1_PTR) ~= base then state = nil end
            if state == TUTORIAL or state == nil then
                if state == TUTORIAL then suspended = true end
                recovery_base, recovery_state, recovery_frame, recovery_count = nil, nil, nil, nil
            elseif recovery_base ~= base or recovery_state ~= state
                or (frame ~= recovery_frame and frame ~= recovery_frame + 1) then
                -- A pointer relocation during the battle can briefly look like a different story state.
                recovery_base, recovery_state, recovery_frame, recovery_count = base, state, frame, 1
            elseif frame ~= recovery_frame then
                recovery_frame, recovery_count = frame, recovery_count + 1
                if recovery_count >= RECOVERY_FRAMES then suspended = false end
            end
        end
        return suspended
    end

    return reader
end

return M
