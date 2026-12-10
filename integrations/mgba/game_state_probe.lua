-- Diagnostic only: Pokemon Emerald (BPEE) battle memory.
-- No game writes, TCP messages, or rule decisions.
local battle = require("games.emerald.battle")
local CALLBACK2_ADDR = 0x030022C4
local observe_change = ... -- Optional diagnostic callback for raw observations.

if not emu then error("No ROM loaded") end
if emu:readRange(0x080000AC, 4) ~= "BPEE" then
    error("Unsupported ROM: expected BPEE")
end

local outcomes = {
    [0] = "unset", [1] = "won", [2] = "lost", [3] = "draw",
    [4] = "player_ran", [5] = "player_teleported", [6] = "mon_fled",
    [7] = "caught", [8] = "no_safari_balls", [9] = "forfeited",
    [10] = "mon_teleported"
}

local function outcome_name(value)
    if (value & 0x80) ~= 0 then
        return "link_ran/" .. (outcomes[value & 0x7F] or "unknown")
    end
    return outcomes[value] or "unknown"
end

local frame = 0
local prev_active, prev_flags, prev_outcome

local function scan()
    local active, flags, outcome = battle.read_raw(emu)

    if active == prev_active and flags == prev_flags
        and outcome == prev_outcome then return end

    local tag = "CHANGE"
    if prev_active == nil then
        tag = "INITIAL"
    elseif active ~= prev_active then
        tag = active and "IN_BATTLE_RISE" or "IN_BATTLE_FALL"
    end

    local callback2 = emu:read32(CALLBACK2_ADDR) & 0xFFFFFFFF
    console:log(string.format(
        "[%s] Frame: %d | Active: %d | Flags: 0x%08X | Outcome: %d (%s) | CB2: 0x%08X",
        tag, frame, active and 1 or 0, flags, outcome,
        outcome_name(outcome), callback2
    ))
    prev_active, prev_flags, prev_outcome = active, flags, outcome
    if type(observe_change) == "function" then
        observe_change(frame, tag, active, flags, outcome)
    end
end

local function update()
    frame = frame + 1
    scan()
end

if nuzlocke_game_state_probe_callback ~= nil then
    callbacks:remove(nuzlocke_game_state_probe_callback)
end
nuzlocke_game_state_probe_callback = callbacks:add("frame", update)

console:log(string.format("[GAME STATE PROBE] BPEE | ROM revision: %d",
    emu:read8(0x080000BC)))
console:log("[INFO] Raw changes only; not confirmed battle events")
scan()
