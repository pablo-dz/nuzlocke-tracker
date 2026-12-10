package.path = "integrations/mgba/?.lua;" .. package.path
local capture = require("games.emerald.capture")
local rival = {pid = 42, ot_id = 31, species = 290}
local player = {pid = 42, ot_id = 123, species = 290, slot = 2, box = 1}
local context = {status = "observed", battle_type = "wild", opponents = {rival}}
local empty = {party = {}, storage = {}}
local party = {party = {player}, storage = {}}
local storage = {party = {}, storage = {player}}
local sample = {active = true, raw_outcome = 0, first_frame = 10, encounter = context}
local function exit(frame, result, encounter)
    return {kind = "battle_exited", frame = frame, first_frame = 10, candidate_frame = frame - 1,
        outcome = result, outcome_status = result and "observed" or "not_observed",
        encounter = encounter or context}
end

local reader = capture.new(123)
assert(reader.update(10, sample, empty) == nil)
assert(reader.update(11, sample, party) == nil)
assert(reader.update(12, sample, party) == nil)
local result = reader.update(13, nil, party, exit(13, 7))
assert(result.capture_status == "confirmed" and result.inventory_frame == 11
    and result.pokemon.ot_id == 123 and result.pokemon.container == "party" and result.battle.encounter == context)
assert(reader.update(14, nil, party) == nil)

reader = capture.new(123)
reader.update(10, sample, empty)
assert(reader.update(11, nil, nil, exit(11, 7)) == nil)
result = reader.update(12, nil, storage)
assert(result.capture_status == "confirmed" and result.inventory_frame == 12
    and result.pokemon.container == "storage" and result.pokemon.box == 1)

reader = capture.new(123)
reader.update(10, sample, party)
result = reader.update(11, nil, party, exit(11, 7))
assert(result.capture_status == "unresolved" and result.reason == "already_present")

reader = capture.new(123)
reader.update(10, sample, empty)
reader.update(11, sample, false)
result = reader.update(12, nil, party, exit(12, 7))
assert(result.capture_status == "unresolved" and result.reason == "invalid_inventory")

reader = capture.new(123)
reader.update(10, sample, false)
reader.update(11, sample, empty)
reader.update(12, sample, party)
result = reader.update(13, nil, party, exit(13, 7))
assert(result.capture_status == "confirmed" and result.inventory_frame == 12)

reader = capture.new(123)
reader.update(10, sample, party)
reader.update(11, sample, false)
reader.update(12, sample, empty)
result = reader.update(13, nil, party, exit(13, 7))
assert(result.capture_status == "unresolved" and result.reason == "already_present")

reader = capture.new(123)
reader.update(10, sample, empty)
reader.update(11, nil, nil, exit(11, 7))
result = reader.update(12, nil, storage, {kind = "observation_interrupted", reason = "reset"})
assert(result.capture_status == "unresolved" and result.reason == "reset")

reader = capture.new(123)
reader.update(10, sample, empty)
reader.update(11, nil, nil, exit(11, 7))
result = reader.update(13, nil, storage)
assert(result.capture_status == "unresolved" and result.reason == "frame_discontinuity")

reader = capture.new(123)
reader.update(10, sample, empty)
reader.update(11, nil, nil, exit(11, 7))
local wrong_owner = {party = {{pid = 42, ot_id = 31, species = 290}}, storage = {}}
for frame = 12, 131 do assert(reader.update(frame, nil, wrong_owner) == nil) end
result = reader.update(132, nil, party)
assert(result.capture_status == "unresolved" and result.reason == "inventory_timeout")

reader = capture.new(123)
reader.update(10, sample, empty)
for frame = 11, 132 do assert(reader.update(frame, sample, party) == nil) end
assert(reader.update(133, nil, party, exit(133, 7)) == nil)
for frame = 134, 253 do assert(reader.update(frame, nil, party) == nil) end
result = reader.update(254, nil, party)
assert(result.capture_status == "unresolved" and result.reason == "inventory_timeout")

reader = capture.new(123)
reader.update(10, sample, empty)
reader.update(11, sample, party)
reader.update(12, sample, empty)
assert(reader.update(13, nil, nil, exit(13, 7)) == nil)
result = reader.update(14, nil, party, {kind = "battle_started"})
assert(result.capture_status == "unresolved" and result.reason == "next_encounter")

for _, outcome in ipairs({1, 2, 3, 4, 5, 6, 8, 9, 10}) do
    result = capture.new(123).update(11, nil, party, exit(11, outcome))
    assert(result.capture_status == "not_capture" and result.battle.outcome == outcome)
end
result = capture.new(123).update(11, nil, party, exit(11, 7, {status = "unsupported"}))
assert(result.capture_status == "unresolved" and result.reason == "missing_encounter_evidence")
result = capture.new(123).update(11, nil, party, exit(11, nil))
assert(result.capture_status == "unresolved" and result.reason == "outcome_unobserved")
result = capture.new(123).update(11, nil, party, exit(11, 0x87))
assert(result.capture_status == "unresolved" and result.reason == "unsupported_outcome")
reader = capture.new(123)
reader.update(10, sample, nil)
local post_result = {active = true, raw_outcome = 7, first_frame = 10, encounter = context}
reader.update(11, post_result, empty)
result = reader.update(12, nil, party, exit(12, 7))
assert(result.capture_status == "unresolved" and result.reason == "missing_inventory_baseline")

print("Capture reconciliation tests: OK")
