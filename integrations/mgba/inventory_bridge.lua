-- Nuzlocke Tracker
-- Inventory v2 and game context v3 over one local connection.

local party = require("games.emerald.party")
local emerald = require("games.emerald.inventory")
local json = require("lib.json")

local port, release_evidence = ...
local HOST = "127.0.0.1"
local PORT = port or 8766
local SCAN_INTERVAL = 30
local STATS_INTERVAL = 600

local context
local party_reader = party
local inventory_reader = emerald
local sequence = 0
local frames_since_scan = SCAN_INTERVAL
local previous_party = nil
local previous_snapshot = nil
local previous_inventory = nil
local previous_error = nil
local connected = false
local tutorial_suspended = false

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

if nuzlocke_inventory_close then nuzlocke_inventory_close() end

local client, err = socket.connect(HOST, PORT)
if not client then
    error("Connection failed: " .. tostring(err))
end
connected = true

local function send_message(message)
    if not connected then return false end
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

if require("games.emerald.battle").supports(emu) then
    context = require("context_bridge").new(emu, send_message, release_evidence == true)
    party_reader = party.new(emu)
    inventory_reader = emerald.new(emu)
end

local function forget_inventory()
    previous_party, previous_snapshot, previous_inventory = nil, nil, nil
    frames_since_scan = SCAN_INTERVAL
end

local function reset_readers()
    party_reader.reset()
    inventory_reader.reset()
end

local function report_invalid(err)
    if context and previous_error == nil then
        context.inventory_invalid()
        reset_readers()
        forget_inventory()
    end
    invalid_reads = invalid_reads + 1
    local message = tostring(err or "Invalid inventory")
    if message ~= previous_error then
        console:log("[WAIT] " .. message)
        previous_error = message
    end
end

local function scan_inventory(party, party_json)
    frames_since_scan = 0
    scans = scans + 1

    local inventory, read_error = inventory_reader.read_with_party(party, party_json)
    if not inventory then
        report_invalid(read_error)
        return false
    end

    if previous_error then
        console:log("[INFO] Inventory reading recovered")
        previous_error = nil
    end

    previous_party = party_json
    if inventory == previous_inventory then return inventory end

    local snapshot = json.encode(inventory)
    if snapshot == previous_snapshot then
        previous_inventory = inventory
        return inventory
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
        previous_inventory = inventory
        sent_messages = sent_messages + 1
        console:log(string.format(
            "[INVENTORY BRIDGE] Snapshot #%d | Party: %d | PC: %d | Total: %d",
            sequence, #inventory.party, #inventory.storage,
            #inventory.party + #inventory.storage
        ))
    end
    return inventory
end

local function sample_inventory(gap, progress_baseline, tutorial_active)
    if gap then reset_readers() end
    if gap or progress_baseline then forget_inventory() end
    if tutorial_active then
        if not tutorial_suspended then
            context.inventory_invalid("wally_tutorial")
            reset_readers()
            forget_inventory()
        end
        tutorial_suspended = true
        return false
    end
    tutorial_suspended = false
    local party, party_error = party_reader.read_party()
    if not party then
        report_invalid(party_error)
        return false
    end
    local party_json = json.encode(party)
    if party_json ~= previous_party or previous_error ~= nil or frames_since_scan >= SCAN_INTERVAL then
        return scan_inventory(party, party_json)
    end
end

local function update()
    if not connected then return end

    frames = frames + 1
    frames_since_scan = frames_since_scan + 1

    if context then
        context.update(sample_inventory)
    else
        sample_inventory()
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

local frame_callback = callbacks:add("frame", update)
local reset_callback

if context then
    -- mGBA v0.10.5 exposes reset; callers that load a state can signal the load here.
    nuzlocke_inventory_interrupt = function(reason)
        if connected then
            context.interrupt(reason or "savestate_loaded")
            reset_readers()
            forget_inventory()
        end
    end
    reset_callback = callbacks:add("reset", function() nuzlocke_inventory_interrupt("reset") end)
end

nuzlocke_inventory_close = function()
    callbacks:remove(frame_callback)
    if reset_callback then callbacks:remove(reset_callback) end
    if connected then client:close() end
    connected = false
    nuzlocke_inventory_interrupt = nil
    nuzlocke_inventory_close = nil
end

console:log(context and "[INVENTORY BRIDGE] Inventory v2 | Context v3" or "[INVENTORY BRIDGE] Inventory v2")
console:log("[INVENTORY BRIDGE] Party: every frame | PC: adaptive")

update()
