
-- Nuzlocke Tracker
-- mGBA to Python TCP bridge

local emerald = require("games.emerald.party")
local json = require("lib.json")

local HOST = "127.0.0.1"
local PORT = 8765

local previous_snapshot = nil
local sequence = 0
local connected = false

-- Validate ROM

if not emu then
    error("No ROM loaded.")
end

local game_code = emu:readRange(0x080000AC, 4)

if game_code ~= "BPEE" then
    error("Unsupported ROM: " .. game_code)
end

-- Connect to Python

local client, err = socket.connect(HOST, PORT)

if not client then
    error("Connection failed: " .. tostring(err))
end

connected = true

console:log("[BRIDGE] Connected to Python")

-- Send complete TCP message

local function send_message(message)
    local data = json.encode(message) .. "\n"
    local remaining = data

    while #remaining > 0 do
        local sent, send_err = client:send(remaining)

        if not sent or sent <= 0 then
            connected = false

            console:log(
                "[ERROR] Send failed: "
                .. tostring(send_err)
            )

            client:close()
            return false
        end

        remaining = remaining:sub(sent + 1)
    end

    return true
end

-- Monitor the game

local function update()
    if not connected then
        return
    end

    local party = emerald.read_party()

    if not party then
        return
    end

    local snapshot = json.encode(party)

    if snapshot == previous_snapshot then
        return
    end

    local message = {
        schema_version = 1,
        type = "party_snapshot",
        game_code = game_code,
        sequence = sequence + 1,
        party = party
    }

    if send_message(message) then
        sequence = sequence + 1
        previous_snapshot = snapshot

        console:log(string.format(
            "[BRIDGE] Snapshot #%d sent | Party: %d",
            sequence,
            #party
        ))
    end
end

callbacks:add("frame", update)

console:log("[BRIDGE] Monitoring started")
