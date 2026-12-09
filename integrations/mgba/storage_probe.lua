
-- Nuzlocke Tracker
-- Phase 3.1.2
-- Purpose: Validate Pokemon Emerald PC storage memory

local GAME_CODE_ADDRESS = 0x080000AC
local EXPECTED_GAME_CODE = "BPEE"

local STORAGE_POINTER_ADDRESS = 0x03005D94

local EWRAM_START = 0x02000000
local EWRAM_END = 0x02040000

local BOX_COUNT = 14
local SLOTS_PER_BOX = 30
local BOX_POKEMON_SIZE = 80

local BOXES_OFFSET = 0x04
local FLAGS_OFFSET = 0x13
local HAS_SPECIES_MASK = 0x02

local SCAN_INTERVAL = 30

local frame_count = 0
local previous_snapshot = nil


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


-- Resolve and validate storage pointer

local function read_storage_pointer()
    local address = emu:read32(
        STORAGE_POINTER_ADDRESS
    )

    local records_size =
        BOX_COUNT
        * SLOTS_PER_BOX
        * BOX_POKEMON_SIZE

    local end_address =
        address + BOXES_OFFSET + records_size

    if address < EWRAM_START
        or end_address > EWRAM_END
        or address % 4 ~= 0 then

        return nil, address
    end

    return address
end


-- Calculate the address of a boxed Pokemon

local function get_pokemon_address(
    storage_address, box, slot
)
    return storage_address
        + BOXES_OFFSET
        + (box * SLOTS_PER_BOX + slot)
        * BOX_POKEMON_SIZE
end


-- Inspect a single storage slot

local function inspect_slot(address)
    local flags = emu:read8(
        address + FLAGS_OFFSET
    )

    local occupied =
        (flags & HAS_SPECIES_MASK) ~= 0

    if not occupied then
        return nil
    end

    return {
        address = address,
        pid = emu:read32(address),
        ot_id = emu:read32(address + 0x04),
        checksum = emu:read16(address + 0x1C),
        is_bad_egg = (flags & 0x01) ~= 0,
        is_egg = (flags & 0x04) ~= 0
    }
end


-- Scan all PC boxes

local function scan_storage()
    local base, invalid_address =
        read_storage_pointer()

    if not base then
        return string.format(
            "[WAIT] Invalid storage pointer: 0x%08X",
            invalid_address
        )
    end

    local current_box = emu:read8(base)

    if current_box >= BOX_COUNT then
        return "[WAIT] Invalid current box."
    end

    local total = 0
    local box_lines = {}
    local pokemon_lines = {}

    for box = 0, BOX_COUNT - 1 do
        local occupied_count = 0

        for slot = 0, SLOTS_PER_BOX - 1 do
            local address = get_pokemon_address(
                base, box, slot
            )

            local p = inspect_slot(address)

            if p then
                occupied_count = occupied_count + 1
                total = total + 1

                table.insert(
                    pokemon_lines,
                    string.format(
                        "Box %02d | Slot %02d | "
                        .. "PID: %08X | OT: %08X | "
                        .. "Address: %08X | "
                        .. "Checksum: %04X | "
                        .. "Egg: %s | Bad Egg: %s",
                        box + 1,
                        slot + 1,
                        p.pid,
                        p.ot_id,
                        p.address,
                        p.checksum,
                        tostring(p.is_egg),
                        tostring(p.is_bad_egg)
                    )
                )
            end
        end

        table.insert(
            box_lines,
            string.format(
                "Box %02d: %d/%d",
                box + 1,
                occupied_count,
                SLOTS_PER_BOX
            )
        )
    end

    local lines = {
        "================================",
        "[PC STORAGE]",
        string.format(
            "Pointer: 0x%08X", base
        ),
        string.format(
            "Current box: %d", current_box + 1
        ),
        string.format(
            "Total Pokemon: %d/%d",
            total,
            BOX_COUNT * SLOTS_PER_BOX
        ),
        "--------------------------------"
    }

    for _, line in ipairs(box_lines) do
        table.insert(lines, line)
    end

    table.insert(lines, "--------------------------------")

    for _, line in ipairs(pokemon_lines) do
        table.insert(lines, line)
    end

    return table.concat(lines, "\n")
end


-- Monitor storage changes

local function update()
    frame_count = frame_count + 1

    if frame_count < SCAN_INTERVAL then
        return
    end

    frame_count = 0

    local snapshot = scan_storage()

    if snapshot ~= previous_snapshot then
        console:log(snapshot)
        previous_snapshot = snapshot
    end
end


-- Register callback

if nuzlocke_storage_probe_callback ~= nil then
    callbacks:remove(
        nuzlocke_storage_probe_callback
    )
end

nuzlocke_storage_probe_callback =
    callbacks:add("frame", update)

console:log(
    "[INFO] Pokemon Emerald storage probe started"
)

console:log(
    "[INFO] Monitoring 14 boxes and 420 slots"
)

update()
