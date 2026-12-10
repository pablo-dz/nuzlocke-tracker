-- Execute from repository root: lua tests/lua/test_game_state_probe.lua
package.path = "integrations/mgba/?.lua;" .. package.path
local path = "integrations/mgba/game_state_probe.lua"
local mem = {[0x030026F9]=0, [0x02022FEC]=0, [0x0202433A]=7,
    [0x030022C4]=0x08000001, [0x080000BC]=0}
local lines, reads = {}, 0
local code = "BPEE"
local handler, removed
emu = {}
function emu:readRange(a,n) assert(a==0x080000AC and n==4); return code end
function emu:read8(a) reads=reads+1; return assert(mem[a]) end
function emu:read32(a) reads=reads+1; return assert(mem[a]) end
console = {log=function(_,s) lines[#lines+1]=s end}
callbacks = {}
function callbacks:add(event,fn) assert(event=="frame"); handler=fn; return 1 end
function callbacks:remove(id) assert(id==1); removed=true end
local function tick() handler() end
local function last_has(s) assert(lines[#lines]:find(s,1,true),lines[#lines]) end

dofile(path)
last_has("[INITIAL]"); last_has("Active: 0"); last_has("Outcome: 7 (caught)")
local count, before = #lines, reads
for i=1,600 do tick() end
assert(#lines==count and reads-before==1800)
mem[0x030026F9]=1; tick(); assert(#lines==count) -- unrelated bit
mem[0x030026F9]=3; tick(); last_has("[IN_BATTLE_RISE]")
last_has("Outcome: 7 (caught)") -- raw stale result, not new capture
mem[0x0202433A]=0; tick(); last_has("[CHANGE]"); last_has("Outcome: 0 (unset)")
mem[0x02022FEC]=4; tick(); last_has("Flags: 0x00000004")
mem[0x0202433A]=4; tick(); last_has("player_ran")
mem[0x030026F9]=0; tick(); last_has("[IN_BATTLE_FALL]")
count=#lines; tick(); assert(#lines==count)
mem[0x02022FEC]=0x8000000D; tick(); last_has("Flags: 0x8000000D")
mem[0x0202433A]=0x84; tick(); last_has("link_ran/player_ran")
mem[0x0202433A]=42; tick(); last_has("42 (unknown)")
mem[0x030026F9]=2; tick(); last_has("[IN_BATTLE_RISE]")
dofile(path); assert(removed); last_has("[INITIAL]"); last_has("Active: 1")
local observed = {}
assert(loadfile(path))(function(frame, tag, active, flags, outcome)
    observed[#observed + 1] = {frame, tag, active, flags, outcome}
end)
local initial = observed[1]
assert(initial[1] == 0 and initial[2] == "INITIAL" and initial[3]
    and initial[4] == 0x8000000D and initial[5] == 42)
tick(); assert(#observed == 1)
mem[0x030026F9] = 0; tick()
local fall = observed[2]
assert(fall[1] == 2 and fall[2] == "IN_BATTLE_FALL" and not fall[3] and fall[5] == 42)

local base_names = {
    [0] = "unset", "won", "lost", "draw", "player_ran", "player_teleported",
    "mon_fled", "caught", "no_safari_balls", "forfeited", "mon_teleported",
}
for value = 0, 0xFF do
    mem[0x0202433A] = value
    tick()
    local label = base_names[value & 0x7F] or "unknown"
    if (value & 0x80) ~= 0 then label = "link_ran/" .. label end
    assert(observed[#observed][5] == value)
    last_has(string.format("Outcome: %d (%s)", value, label))
end
for bit = 0, 31 do
    local flags = 1 << bit
    mem[0x02022FEC] = flags
    tick()
    assert(observed[#observed][4] == flags)
    last_has(string.format("Flags: 0x%08X", flags))
end
code="XXXX"; local ok=pcall(dofile,path); assert(not ok)
print("Game state probe tests: OK")
