-- Nuzlocke Tracker: filtered location diagnostic.
if not emu then error("No ROM loaded.") end
local game_code = emu:readRange(0x080000AC, 4)
if game_code ~= "BPEE" then error("Unsupported ROM: " .. game_code) end

local location = require("games.emerald.location")
local reader = location.new()
local frames, changes, discarded = 0, 0, 0
local last_confirmed, last_pointer, last_status
local pending_map

local function update()
    frames = frames + 1
    local map_id, status, raw, base = reader.update()

    if base and base ~= last_pointer then
        console:log(string.format("[MEMORY] SaveBlock1: 0x%08X", base))
        last_pointer = base
    end

    -- Count unconfirmed candidates that disappeared or changed.
    if pending_map ~= nil and (raw ~= pending_map or status ~= "pending") then
        if not (status == "stable" and map_id == pending_map) then
            discarded = discarded + 1
            console:log(string.format(
                "[FILTER] Candidate 0x%04X not confirmed | Frame: %d | Total: %d",
                pending_map, frames, discarded))
        end
        pending_map = nil
    end

    if status == "pending" then
        if pending_map ~= raw then
            console:log(string.format("[PENDING] 0x%04X | Frame: %d", raw, frames))
        end
        pending_map = raw
    elseif status ~= "stable" and status ~= last_status then
        console:log("[WAIT] " .. status)
    end

    if status == "stable" and last_status ~= "stable" then
        console:log(string.format("[READY] Map confirmed: 0x%04X", map_id))
    end
    last_status = status

    if map_id == nil or map_id == last_confirmed then return end
    changes = changes + 1
    console:log(string.format(
        "[LOCATION] #%d | Frame: %d | Group: %d | Number: %d | Map: 0x%04X | Previous: %s",
        changes, frames, map_id >> 8, map_id & 0xFF, map_id,
        last_confirmed and string.format("0x%04X", last_confirmed) or "none"))
    last_confirmed = map_id
end

if nuzlocke_location_probe_callback ~= nil then
    callbacks:remove(nuzlocke_location_probe_callback)
end
nuzlocke_location_probe_callback = callbacks:add("frame", update)
console:log("[INFO] Filtered location probe started | 3 consecutive frames")
-- Do not call update here: every sample must correspond to a frame callback.
