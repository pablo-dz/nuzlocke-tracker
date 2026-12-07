
-- Nuzlocke Tracker
-- Version: 0.0.1
-- Purpose: Validate emulator memory access

local PARTY_COUNT_ADDRESS = 0x020244E9
local GAME_CODE_ADDRESS = 0x080000AC
local EXPECTED_GAME_CODE = "BPEE"

local previous_count = nil

-- Validate emulator connection
if not emu then
    error("No ROM loaded.")
end

-- Validate game
local game_code = emu:readRange(GAME_CODE_ADDRESS, 4)

if game_code ~= EXPECTED_GAME_CODE then
    error("Unsupported ROM: " .. game_code)
end

console:log("[INFO] Emulator connected")
console:log("[INFO] Game: " .. emu:getGameTitle())
console:log("[INFO] Game code: " .. game_code)

-- Read game memory
local function update()
    local count = emu:read8(PARTY_COUNT_ADDRESS)

    if count > 6 then
        return
    end

    if count ~= previous_count then
        console:log(
            string.format("[PARTY] Pokemon count: %d", count)
        )

        previous_count = count
    end
end

-- Register frame callback
callbacks:add("frame", update)

console:log("[INFO] Memory monitoring started")
