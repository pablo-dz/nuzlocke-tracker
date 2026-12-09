
-- Nuzlocke Tracker
-- Pokemon Emerald PC storage reader
-- Standalone diagnostic entry point

local GAME_CODE_ADDRESS = 0x080000AC
local EXPECTED_GAME_CODE = "BPEE"

local SCAN_INTERVAL = 30
local BOX_COUNT = 14

local frame_count = 0
local previous_snapshot = nil
local previous_error = nil


-- Validate ROM

if not emu then
    error("No ROM loaded.")
end

local game_code = emu:readRange(
    GAME_CODE_ADDRESS, 4
)

if game_code ~= EXPECTED_GAME_CODE then
    error("Unsupported ROM: " .. game_code)
end

local emerald = require("games.emerald.storage")


-- Format IVs and EVs

local function format_stats(s)
    return string.format(
        "HP: %d | ATK: %d | DEF: %d | "
        .. "SPE: %d | SPA: %d | SPD: %d",
        s.hp,
        s.attack,
        s.defense,
        s.speed,
        s.sp_attack,
        s.sp_defense
    )
end


-- Format storage snapshot

local function format_storage(stored)

    local counts = {}

    for box = 1, BOX_COUNT do
        counts[box] = 0
    end

    for _, p in ipairs(stored) do
        counts[p.box] = counts[p.box] + 1
    end

    local lines = {
        "================================",
        string.format(
            "[PC STORAGE] Pokemon: %d/420",
            #stored
        ),
        "--------------------------------"
    }

    -- Box summary

    for box = 1, BOX_COUNT do
        if counts[box] > 0 then
            table.insert(
                lines,
                string.format(
                    "Box %02d: %d/30",
                    box,
                    counts[box]
                )
            )
        end
    end

    if #stored == 0 then
        table.insert(lines, "All boxes are empty.")
    end

    -- Individual Pokemon

    for _, p in ipairs(stored) do

        table.insert(
            lines,
            "--------------------------------"
        )

        table.insert(
            lines,
            string.format(
                "Box %02d | Slot %02d | Species ID: %d",
                p.box,
                p.slot,
                p.species
            )
        )

        table.insert(
            lines,
            string.format(
                "PID: %08X | OT: %08X",
                p.pid,
                p.ot_id
            )
        )

        table.insert(
            lines,
            string.format(
                "Nature: %s | Ability slot: %d",
                p.nature,
                p.ability_slot
            )
        )

        table.insert(
            lines,
            string.format(
                "EXP: %d | Friendship: %d | Item: %d",
                p.experience,
                p.friendship,
                p.held_item
            )
        )

        table.insert(
            lines,
            "IVs: " .. format_stats(p.ivs)
        )

        table.insert(
            lines,
            "EVs: " .. format_stats(p.evs)
        )

        table.insert(
            lines,
            string.format(
                "Met location: %d | Met level: %d | Egg: %s",
                p.met_location,
                p.met_level,
                tostring(p.is_egg)
            )
        )

        for i = 1, 4 do
            if p.moves[i] ~= 0 then
                table.insert(
                    lines,
                    string.format(
                        "Move %d: ID %d | PP: %d",
                        i,
                        p.moves[i],
                        p.pp[i]
                    )
                )
            end
        end
    end

    return table.concat(lines, "\n")
end


-- Scan storage

local function scan()

    local stored, err = emerald.read_storage()

    if not stored then

        local message =
            tostring(err or "Unknown storage error")

        if message ~= previous_error then
            console:log("[WAIT] " .. message)
            previous_error = message
        end

        return
    end

    if previous_error ~= nil then
        console:log("[INFO] Storage reading recovered")
        previous_error = nil
    end

    local snapshot = format_storage(stored)

    if snapshot ~= previous_snapshot then
        console:log(snapshot)
        previous_snapshot = snapshot
    end
end


-- Periodic monitoring

local function update()

    frame_count = frame_count + 1

    if frame_count < SCAN_INTERVAL then
        return
    end

    frame_count = 0

    scan()
end


-- Register callback

if nuzlocke_storage_reader_callback ~= nil then
    callbacks:remove(
        nuzlocke_storage_reader_callback
    )
end

nuzlocke_storage_reader_callback =
    callbacks:add("frame", update)

console:log(
    "[INFO] Pokemon Emerald storage reader started"
)

console:log(
    "[INFO] Checksum validation enabled"
)

console:log(
    "[INFO] Monitoring 14 boxes and 420 slots"
)

scan()
