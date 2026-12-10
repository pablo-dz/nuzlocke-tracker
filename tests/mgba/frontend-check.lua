-- Load from the scripting toolbar twice: at normal speed, then with fast-forward enabled.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local work = assert(os.getenv("NUZLOCKE_MGBA_FRONTEND_WORKDIR"))
local port = assert(tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT")))
package.path = root .. "/integrations/mgba/?.lua;" .. package.path

local function report(message)
    local file = assert(io.open(work .. "/progress.txt", "a"))
    assert(file:write(message .. "\n"))
    assert(file:close())
    console:log("[FRONTEND TEST] " .. message)
end

local read_battle = require("games.emerald.battle").read_raw

local function watch_native_load()
    local previous = emu:currentFrame()
    local entered
    local native_load
    native_load = callbacks:add("frame", function()
        local frame = emu:currentFrame()
        if frame < previous then
            local battle, _, raw = read_battle(emu)
            assert(battle and raw == 0, "Expected the unfinished battle checkpoint")
            entered = frame
        end
        previous = frame
        if entered and frame >= entered + 12 then
            callbacks:remove(native_load)
            nuzlocke_inventory_close()
            report("native load done")
        end
    end)
end

if os.getenv("NUZLOCKE_MGBA_FRONTEND_NATIVE_ONLY") == "1" then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port)
    watch_native_load()
    report("native load ready")
    return
end

assert(nuzlocke_frontend_phase == nil or nuzlocke_frontend_phase == "normal_done",
    "Wait for the current phase or restart the isolated test")
local normal = nuzlocke_frontend_phase == nil
local label = normal and "normal" or "fast"
assert(emu:loadStateFile(work .. "/wild-escape-midbattle.ss0", C.SAVESTATE.RTC))
if normal then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port)
else
    nuzlocke_inventory_interrupt()
end
nuzlocke_frontend_phase = label
local capture_key = dofile(root .. "/tests/mgba/capture-inputs.lua")
local start = emu:currentFrame()
local input, observer
input = callbacks:add("keysRead", function()
    local key = capture_key(emu:currentFrame() - start, false, false, C.GBA_KEY)
    emu:setKeys(key and 1 << key or 0)
end)

observer = callbacks:add("frame", function()
    local elapsed = emu:currentFrame() - start
    local in_battle, _, outcome = read_battle(emu)
    if not in_battle and outcome == 7 then
        callbacks:remove(observer)
        callbacks:remove(input)
        emu:setKeys(0)
        nuzlocke_frontend_phase = label .. "_done"
        report(label .. " done " .. elapsed)
        if normal then
            console:log("Enable Fast forward from the Emulation menu, then load this script again.")
        else
            console:log("Load wild-escape-midbattle.ss0 via File > Load state file.")
            watch_native_load()
        end
    elseif elapsed > 2050 then
        callbacks:remove(observer)
        callbacks:remove(input)
        emu:setKeys(0)
        nuzlocke_inventory_close()
        report(label .. " failed")
    end
end)
report(label .. " start")
