-- Reconcile a finished Emerald encounter with validated inventory observations.
local M = {}
local CAUGHT = 7
local WINDOW = 120
local CONTAINERS = {"party", "storage"}

local function opponent(context)
    if context and context.status == "observed" and context.battle_type == "wild"
        and context.opponents and #context.opponents == 1 then
        return context.opponents[1]
    end
end

local function find_match(inventory, rival, player_ot)
    for _, container in ipairs(CONTAINERS) do
        for _, p in ipairs(inventory[container]) do
            if p.pid == rival.pid and p.species == rival.species and p.ot_id == player_ot then
                return {
                    pid = p.pid, species = p.species, ot_id = p.ot_id,
                    container = container, slot = p.slot, box = p.box,
                }
            end
        end
    end
end

function M.new(player_ot)
    assert(player_ot == nil or (math.type(player_ot) == "integer" and player_ot >= 0 and player_ot <= 0xFFFFFFFF),
        "Expected the player's unsigned 32-bit OT ID")
    local frame, tracked, pending
    local reader = {}

    local function finish(status, reason)
        local result = pending.result
        result.capture_status, result.reason = status, reason
        if status == "confirmed" then
            result.pokemon = pending.match
            result.inventory_frame = pending.match_frame
        end
        pending = nil
        return result
    end

    local function observe(state, inventory, at)
        if inventory == false then
            state.problem = state.problem or "invalid_inventory"
            return
        end
        -- A clean baseline can still be established after an invalid opening read.
        -- Once the baseline exists, a gap can hide the appearance or removal.
        if not inventory or (state.problem and (state.baseline or state.problem ~= "invalid_inventory")) then return end

        local match = find_match(inventory, state.rival, player_ot)
        if not state.baseline then
            if match then
                state.problem = "already_present"
            else
                state.baseline, state.problem = true, nil
            end
        end
        if match then
            state.match = state.match or match
            state.match_frame = state.match_frame or at
        else
            state.match, state.match_frame = nil, nil
        end
    end

    local function handle(event)
        if not event then return end
        if event.kind ~= "battle_exited" then
            tracked = nil
            if pending then return finish("unresolved", event.reason or "next_encounter") end
            return
        end

        local result = {kind = "encounter_result", battle = event}
        local prior = tracked
        tracked = nil
        if event.outcome_status ~= "observed" or event.outcome == nil then
            result.capture_status, result.reason = "unresolved", "outcome_unobserved"
            return result
        end
        if event.outcome ~= CAUGHT then
            local code = event.outcome
            if code >= 1 and code <= 10 or code >= 0x81 and code <= 0x83 then
                result.capture_status = "not_capture"
            else
                result.capture_status, result.reason = "unresolved", "unsupported_outcome"
            end
            return result
        end

        local rival = opponent(event.encounter)
        if not rival or not prior or prior.first_frame ~= event.first_frame
            or prior.rival.pid ~= rival.pid or prior.rival.species ~= rival.species
            or prior.rival.ot_id ~= rival.ot_id or event.candidate_frame == nil then
            result.capture_status, result.reason = "unresolved", "missing_encounter_evidence"
            return result
        end
        if player_ot == nil then
            result.capture_status, result.reason = "unresolved", "player_identity_unavailable"
            return result
        end
        prior.result = result
        pending = prior
        if prior.problem or not prior.baseline then
            return finish("unresolved", prior.problem or "missing_inventory_baseline")
        end
    end

    -- Same emulated frame as encounter.update(); nil inventory means unsampled, false means invalid.
    -- A supplied inventory has passed the Emerald inventory coordinator's integrity checks.
    function reader.update(at, sample, inventory, first, second)
        if at == frame and not first and not second then return end
        local result
        if frame and at ~= frame and at ~= frame + 1 then
            tracked = nil
            if pending then result = finish("unresolved", "frame_discontinuity") end
        end
        frame = at
        result = handle(first) or result
        result = handle(second) or result

        if pending then
            local exit = pending.result.battle
            if at > exit.frame + WINDOW then
                return finish("unresolved", "inventory_timeout")
            end
            observe(pending, inventory, at)
            if pending.problem then return finish("unresolved", pending.problem) end
            if pending.match and pending.match_frame >= exit.candidate_frame - WINDOW then
                return finish("confirmed")
            end
        end

        local rival = sample and sample.active and opponent(sample.encounter)
        if rival and (tracked or sample.raw_outcome == 0) then
            tracked = tracked or {rival = rival, first_frame = sample.first_frame}
            if tracked.baseline or sample.raw_outcome == 0 then
                observe(tracked, inventory, at)
            end
        end
        return result
    end

    return reader
end

return M
