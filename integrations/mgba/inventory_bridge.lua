-- Nuzlocke Tracker
-- Experimental inventory TCP bridge (protocol v2)

local party_reader = require("games.emerald.party")
local emerald = require("games.emerald.inventory")
local json = require("lib.json")

local HOST = "127.0.0.1"
local PORT = 8766
local SCAN_INTERVAL = 30
local STATS_INTERVAL = 600

local sequence = 0
local frames_since_scan = SCAN_INTERVAL
local previous_party = nil
local previous_snapshot = nil
local previous_error = nil
local connected = false

local frames = 0
local scans = 0
local sent_messages = 0
local invalid_reads = 0

if not emu then
    error("No ROM loaded.")
end

local game_code = emu:readRange(0x080000AC, 4)
if game_code ~= "BPEE" then
    error("Unsupported ROM: " .. game_code)
end

local client, err = socket.connect(HOST, PORT)
if not client then
    error("Connection failed: " .. tostring(err))
end
connected = true

local function send_message(message)
    local remaining = json.encode(message) .. "\n"
    while #remaining > 0 do
        local sent, send_err = client:send(remaining)
        if not sent or sent <= 0 then
            connected = false
            console:log("[ERROR] Send failed: " .. tostring(send_err))
            client:close()
            return false
        end
        remaining = remaining:sub(sent + 1)
    end
    return true
end

local function report_invalid(err)
    invalid_reads = invalid_reads + 1
    local message = tostring(err or "Invalid inventory")
    if message ~= previous_error then
        console:log("[WAIT] " .. message)
        previous_error = message
    end
end

local function scan_inventory()
    frames_since_scan = 0
    scans = scans + 1

    local inventory, read_error = emerald.read_inventory()
    if not inventory then
        report_invalid(read_error)
        return
    end

    if previous_error then
        console:log("[INFO] Inventory reading recovered")
        previous_error = nil
    end

    previous_party = json.encode(inventory.party)
    local snapshot = json.encode(inventory)
    if snapshot == previous_snapshot then
        return
    end

    local message = {
        schema_version = 2,
        type = "inventory_snapshot",
        game_code = game_code,
        sequence = sequence + 1,
        party = inventory.party,
        storage = inventory.storage
    }

    if send_message(message) then
        sequence = sequence + 1
        previous_snapshot = snapshot
        sent_messages = sent_messages + 1
        console:log(string.format(
            "[INVENTORY BRIDGE] Snapshot #%d | Party: %d | PC: %d | Total: %d",
            sequence, #inventory.party, #inventory.storage,
            #inventory.party + #inventory.storage
        ))
    end
end

local function update()
    if not connected then return end

    frames = frames + 1
    frames_since_scan = frames_since_scan + 1

    local party = party_reader.read_party()
    if not party then
        report_invalid("Invalid party reading")
    else
        local changed = json.encode(party) ~= previous_party
        if changed or previous_error ~= nil
            or frames_since_scan >= SCAN_INTERVAL then
            scan_inventory()
        end
    end

    if frames >= STATS_INTERVAL then
        console:log(string.format(
            "[PERF] Frames: %d | Inventory scans: %d | Sent: %d | Invalid: %d",
            frames, scans, sent_messages, invalid_reads
        ))
        frames = 0
        scans = 0
        sent_messages = 0
        invalid_reads = 0
    end
end

if nuzlocke_inventory_callback ~= nil then
    callbacks:remove(nuzlocke_inventory_callback)
end
nuzlocke_inventory_callback = callbacks:add("frame", update)

console:log("[INVENTORY BRIDGE] Protocol version 2")
console:log("[INVENTORY BRIDGE] Party: every frame | PC: adaptive")

scan_inventory()
