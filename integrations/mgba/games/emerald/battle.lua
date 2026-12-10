-- Passive battle observations for the reference English Emerald ROM.
local M = {}

local GAME_CODE = 0x080000AC
local ROM_REVISION = 0x080000BC
local REFERENCE_CRC32 = string.pack(">I4", 0x1F1C08FB)
local IN_BATTLE = 0x030026F9
local TYPE_FLAGS = 0x02022FEC
local OUTCOME = 0x0202433A
local CALLBACK2 = 0x030022C4

function M.read_raw(core)
    return (core:read8(IN_BATTLE) & 0x02) ~= 0,
        core:read32(TYPE_FLAGS) & 0xFFFFFFFF,
        core:read8(OUTCOME)
end

function M.supports(core)
    return core and core:readRange(GAME_CODE, 4) == "BPEE"
        and core:read8(ROM_REVISION) == 0 and core:checksum() == REFERENCE_CRC32
end

function M.new(core)
    core = core or emu
    assert(M.supports(core),
        "Expected reference English Emerald revision 0")

    local frame, active, flags, outcome
    local first_frame, partial, saw_clear
    local candidate, candidate_frame
    local reader = {}

    -- Call when the owner knows continuity has been lost, even if the frame counter is unchanged.
    function reader.interrupt(reason)
        assert(type(reason) == "string" and reason ~= "", "Expected an interruption reason")
        local event = {
            kind = "observation_interrupted",
            reason = reason,
            last_frame = active ~= nil and frame or nil,
            first_frame = first_frame,
            partial = partial,
            candidate_outcome = candidate,
            candidate_frame = candidate_frame,
        }
        frame, active, flags, outcome = nil, nil, nil, nil
        first_frame, partial, saw_clear = nil, nil, nil
        candidate, candidate_frame = nil, nil
        return event
    end

    -- A fresh copy of the current raw sample. A cleared battle bit does not identify the game mode.
    function reader.current()
        if active == nil then return nil end
        return {
            frame = frame,
            active = active,
            flags = flags,
            raw_outcome = outcome,
            first_frame = first_frame,
            partial = partial,
        }
    end

    -- Call once per emulated frame. A gap and subsequent partial observation may both be returned.
    function reader.update()
        local next_frame = core:currentFrame()
        if next_frame == frame then return end

        local gap
        if active ~= nil and next_frame ~= frame + 1 then
            gap = reader.interrupt(next_frame < frame and "frame_rewind" or "frame_gap")
        end

        -- The game clears this callback during boot and the observed in-game soft reset.
        if core:read32(CALLBACK2) == 0 then
            if active ~= nil then
                gap = reader.interrupt("callback_unavailable")
            end
            frame = next_frame
            if gap then gap.frame = frame end
            return gap
        end

        local next_active, next_flags, next_outcome = M.read_raw(core)
        local event
        if next_active then
            if not active then
                first_frame, partial, saw_clear = next_frame, active == nil, false
                event = {
                    kind = partial and "battle_observed" or "battle_started",
                    frame = next_frame,
                    first_frame = first_frame,
                    partial = partial,
                    flags = next_flags,
                    raw_outcome = next_outcome,
                }
            end
            if next_outcome == 0 then
                saw_clear = true
            elseif saw_clear and next_outcome ~= outcome then
                candidate, candidate_frame = next_outcome, next_frame
            end
        elseif active then
            event = {
                kind = "battle_exited",
                frame = next_frame,
                first_frame = first_frame,
                partial = partial,
                flags = flags,
                last_active_outcome = outcome,
                raw_outcome = next_outcome,
                candidate_outcome = candidate,
                candidate_frame = candidate_frame,
            }
            if not saw_clear then
                event.outcome_status = "initialization_unobserved"
            elseif outcome ~= next_outcome then
                event.outcome_status = "changed_at_exit"
            elseif outcome == 0 then
                event.outcome_status = candidate and "cleared_before_exit" or "not_observed"
            else
                -- A raw code associated with this cycle, including codes with extra bits.
                event.outcome_status = "observed"
                event.outcome = outcome
            end
            first_frame, partial, saw_clear = nil, nil, nil
            candidate, candidate_frame = nil, nil
        end
        frame, active, flags, outcome = next_frame, next_active, next_flags, next_outcome

        if gap then
            gap.frame = frame
            return gap, event
        end
        return event
    end

    return reader
end

return M
