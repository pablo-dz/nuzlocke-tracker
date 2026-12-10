package.path = "integrations/mgba/?.lua;" .. package.path
local battle = require("games.emerald.battle")

local core = { code = "BPEE", revision = 0, crc32 = 0x1F1C08FB, reads = 0 }
function core:readRange(address, length)
    assert(address == 0x080000AC and length == 4)
    return self.code
end
function core:checksum()
    return string.pack(">I4", self.crc32)
end
function core:currentFrame()
    return self.frame
end
function core:read8(address)
    if address == 0x080000BC then return self.revision end
    self.reads = self.reads + 1
    if address == 0x030026F9 then return self.active and 3 or 1 end
    assert(address == 0x0202433A)
    return self.outcome
end
function core:read32(address)
    self.reads = self.reads + 1
    if address == 0x030022C4 then return self.callback2 end
    assert(address == 0x02022FEC)
    return self.flags
end

core.crc32 = 1
assert(not pcall(battle.new, core))
core.crc32, core.revision = 0x1F1C08FB, 1
assert(not pcall(battle.new, core))
core.revision, core.code = 0, "BPRE"
assert(not pcall(battle.new, core))
core.code = "BPEE"

local function sample(reader, frame, active, flags, outcome, callback2)
    core.frame, core.active, core.flags, core.outcome = frame, active, flags, outcome
    core.callback2 = callback2 or 0x08085E5D
    return reader.update()
end

local function expect(event, kind)
    assert(event and event.kind == kind, event and event.kind or "missing " .. kind)
    return event
end

local reader = battle.new(core)
assert(reader.current() == nil)
assert(sample(reader, 10, false, 4, 4) == nil)
assert(reader.current().active == false)
local start = expect(sample(reader, 11, true, 0, 4), "battle_started")
assert(start.first_frame == 11 and not start.partial and start.raw_outcome == 4)
local reads = core.reads
assert(reader.update() == nil and core.reads == reads)
assert(sample(reader, 12, true, 4, 4) == nil)
assert(core.reads - reads == 4)
assert(sample(reader, 13, true, 4, 0) == nil)
assert(sample(reader, 14, true, 4, 4) == nil)
assert(sample(reader, 15, true, 0x8000000C, 9) == nil)
local current = reader.current()
assert(current.frame == 15 and current.flags == 0x8000000C and current.raw_outcome == 9)
current.raw_outcome = 0
assert(reader.current().raw_outcome == 9)
local exit = expect(sample(reader, 16, false, 0, 9), "battle_exited")
assert(exit.first_frame == 11 and exit.flags == 0x8000000C and exit.outcome_status == "observed"
    and exit.outcome == 9 and exit.candidate_frame == 15)
assert(sample(reader, 17, false, 0, 9) == nil)

local gap, resumed = sample(reader, 21, true, 4, 9)
assert(expect(gap, "observation_interrupted").reason == "frame_gap" and gap.last_frame == 17)
assert(expect(resumed, "battle_observed").partial and resumed.first_frame == 21)
exit = expect(sample(reader, 22, false, 0, 9), "battle_exited")
assert(exit.partial and exit.outcome == nil and exit.outcome_status == "initialization_unobserved")

gap, resumed = sample(reader, 4, true, 4, 0)
assert(expect(gap, "observation_interrupted").reason == "frame_rewind")
assert(expect(resumed, "battle_observed").partial)
assert(sample(reader, 5, true, 4, 0x83) == nil)
exit = expect(sample(reader, 6, false, 4, 0x83), "battle_exited")
assert(exit.partial and exit.outcome == 0x83 and exit.outcome_status == "observed")

expect(sample(reader, 7, true, 4, 0), "battle_started")
assert(sample(reader, 8, true, 4, 7) == nil)
local interrupted = expect(reader.interrupt("savestate_loaded"), "observation_interrupted")
assert(interrupted.last_frame == 8 and interrupted.first_frame == 7 and interrupted.candidate_outcome == 7)
assert(reader.current() == nil)
assert(expect(sample(reader, 8, true, 4, 7), "battle_observed").partial)
gap = expect(sample(reader, 9, false, 0, 0, 0), "observation_interrupted")
assert(gap.reason == "callback_unavailable" and gap.frame == 9)
assert(sample(reader, 10, false, 0, 0, 0) == nil and reader.current() == nil)
assert(sample(reader, 11, false, 0, 0) == nil)

expect(sample(reader, 12, true, 4, 0), "battle_started")
exit = expect(sample(reader, 13, false, 4, 0), "battle_exited")
assert(exit.outcome == nil and exit.outcome_status == "not_observed")
expect(sample(reader, 14, true, 4, 0), "battle_started")
exit = expect(sample(reader, 15, false, 4, 7), "battle_exited")
assert(exit.raw_outcome == 7 and exit.outcome == nil and exit.outcome_status == "changed_at_exit")
expect(sample(reader, 16, true, 4, 0), "battle_started")
assert(sample(reader, 17, true, 4, 2) == nil)
assert(sample(reader, 18, true, 4, 0) == nil)
exit = expect(sample(reader, 19, false, 4, 0), "battle_exited")
assert(exit.outcome == nil and exit.outcome_status == "cleared_before_exit"
    and exit.candidate_outcome == 2 and exit.candidate_frame == 17)
expect(sample(reader, 20, true, 4, 0), "battle_started")
assert(sample(reader, 21, true, 4, 4) == nil)
exit = expect(sample(reader, 22, false, 4, 9), "battle_exited")
assert(exit.outcome == nil and exit.outcome_status == "changed_at_exit"
    and exit.last_active_outcome == 4 and exit.candidate_outcome == 4 and exit.raw_outcome == 9)

print("Battle reader tests: OK")
