local scenario = assert(os.getenv("NUZLOCKE_MGBA_SCENARIO"))
local check_closed_context = ...
local reader = require("games.emerald.encounter").new()
local trainer = scenario == "trainer-victory" or scenario == "trainer-team"
local capture = {
    {kind = "battle_observed", partial = true},
    {kind = "battle_exited", partial = true, outcome = 7, outcome_status = "observed"},
}
local expected = ({
    ["wild-escape"] = {
        {kind = "battle_started", partial = false, flags = 0},
        {kind = "battle_exited", partial = false, outcome = 4, outcome_status = "observed"},
        {kind = "battle_started", partial = false, raw_outcome = 4},
    },
    ["wild-escape-midbattle"] = {
        {kind = "battle_observed", partial = true},
        {kind = "battle_exited", partial = true, outcome = 4, outcome_status = "observed"},
    },
    ["wild-victory"] = {
        {kind = "battle_observed", partial = true},
        {kind = "battle_exited", partial = true, outcome = 1, outcome_status = "observed"},
        {kind = "battle_started", partial = false, raw_outcome = 1},
    },
    ["trainer-victory"] = {
        {kind = "battle_started", partial = false, flags = 8},
        {kind = "battle_exited", partial = false, flags = 12, outcome = 1, outcome_status = "observed"},
    },
    ["trainer-team"] = {
        {kind = "battle_started", partial = false, flags = 8},
        {kind = "battle_exited", partial = false, flags = 12, outcome = 1, outcome_status = "observed"},
        {kind = "battle_started", partial = false, flags = 8, raw_outcome = 1},
    },
    ["wild-defeat"] = {
        {kind = "battle_observed", partial = true},
        {kind = "battle_exited", partial = true, outcome = 2, outcome_status = "observed"},
    },
    ["wild-capture"] = capture,
    ["wild-capture-shiny-bonus"] = capture,
    ["wild-capture-alternate-ot"] = capture,
    ["wild-capture-retry"] = capture,
    ["wild-capture-to-pc"] = capture,
    ["battle-interruptions"] = {
        {kind = "battle_observed", partial = true},
        {kind = "observation_interrupted", reason = "frame_rewind"},
        {kind = "observation_interrupted", reason = "frame_gap"},
        {kind = "battle_observed", partial = true},
        {kind = "observation_interrupted", reason = "reset"},
        {kind = "observation_interrupted", reason = "savestate_loaded"},
        {kind = "battle_observed", partial = true},
        {kind = "observation_interrupted", reason = "callback_unavailable"},
    },
})[scenario]
assert(expected, "No battle reader expectations for " .. scenario)

local count, closed_context = 0, nil
local reconciler, read_inventory, capture_result, deferred_scan, party_count
local start_frame = emu:currentFrame()
if expected == capture then
    local save_block = emu:read32(0x03005D90)
    local player_ot = string.unpack("<I4", emu:readRange(save_block + 0x0A, 4))
    reconciler = require("games.emerald.capture").new(player_ot)
    read_inventory = require("games.emerald.inventory").read_inventory
    party_count = emu:read8(0x020244E9)
end

local function check(event)
    if not event then return end
    count = count + 1
    local wanted = assert(expected[count], "Unexpected reader event: " .. event.kind)
    for field, value in pairs(wanted) do
        assert(event[field] == value, string.format("Reader event %d: expected %s = %s, got %s",
            count, field, tostring(value), tostring(event[field])))
    end
    assert(event.outcome == wanted.outcome, "Unexpected attributed outcome")
    if event.outcome ~= nil then
        assert(event.candidate_frame >= event.first_frame and event.candidate_frame < event.frame,
            "Outcome must have been seen inside the cycle")
    end
    if event.kind == "battle_exited" then
        local context = assert(event.encounter, "Missing encounter evidence at exit")
        assert(context.status == "observed" and context.battle_type == (trainer and "trainer" or "wild"))
        assert(context.map_id == (trainer and 0x0011 or 0x0010))
        assert(context.opponents_frame >= event.first_frame and context.opponents_frame < event.frame)
        assert(context.map_frame >= context.opponents_frame and context.map_frame < event.frame)
        assert(#context.opponents == 1 and context.opponents[1].slot == 1)
        assert(reader.current().encounter == nil, "Ended encounter still appears as current")
        closed_context = context
    elseif event.kind == "battle_started" and event.raw_outcome ~= 0 then
        assert(reader.current().encounter.status == "pending", "Inherited an opponent from a previous result")
    elseif event.kind == "observation_interrupted" then
        if event.first_frame then
            assert(event.encounter and event.encounter.status == "observed")
            local current = reader.current()
            if current and current.active then
                assert(current.partial and current.first_frame ~= event.first_frame)
            end
        else
            assert(event.encounter == nil, "An idle observation has encounter evidence")
        end
    end
end

callbacks:add("frame", function()
    local first, second = reader.update()
    check(first)
    check(second)
    if reconciler and not capture_result then
        local at = emu:currentFrame()
        local elapsed = at - start_frame
        local inventory
        if scenario == "wild-capture-to-pc" then
            if first and first.kind == "battle_exited" then deferred_scan = at + 5 end
            if elapsed < 650 and elapsed % 15 == 0 or at == deferred_scan then
                inventory = read_inventory() or false
            end
        else
            local count_now = emu:read8(0x020244E9)
            if elapsed % 15 == 0 or count_now ~= party_count then
                inventory = read_inventory() or false
                party_count = count_now
            end
        end
        capture_result = reconciler.update(at, reader.current(), inventory, first, second)
    end
end)

callbacks:add("testFinished", function()
    assert(count == #expected, string.format("Expected %d reader events, observed %d", #expected, count))
    if scenario == "trainer-team" then
        local context = assert(reader.current().encounter)
        assert(context.status == "observed" and context.battle_type == "trainer" and context.map_id == 0x0011)
        local first, second = table.unpack(context.opponents)
        assert(#context.opponents == 2 and first.slot == 1 and second.slot == 2
            and first.species == 290 and second.species == 290 and first.level == 4 and second.level == 4,
            "Expected both of Rick's rival party records from the new cycle")
        print("Encounter context observed Rick's two rivals in their party slots")
    end
    if check_closed_context then check_closed_context(closed_context) end
    if reconciler then
        assert(capture_result and capture_result.battle.outcome == 7, "Missing capture reconciliation result")
        if scenario == "wild-capture-alternate-ot" then
            assert(capture_result.capture_status == "unresolved" and capture_result.reason == "invalid_inventory")
        else
            assert(capture_result.capture_status == "confirmed", capture_result.reason)
            local p = capture_result.pokemon
            assert(p.pid == closed_context.opponents[1].pid and p.species == closed_context.opponents[1].species)
            if scenario == "wild-capture-to-pc" then
                assert(p.container == "storage" and capture_result.inventory_frame > capture_result.battle.frame)
            else
                assert(p.container == "party" and capture_result.inventory_frame < capture_result.battle.candidate_frame)
            end
        end
        print("Capture reconciliation: " .. capture_result.capture_status)
    end
    print(string.format("Battle reader checked %d events", count))
end)

return function(reason)
    check(reader.interrupt(reason))
    assert(reader.current() == nil, "Current sample survived an interruption")
end
