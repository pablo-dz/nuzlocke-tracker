
-- Nuzlocke Tracker
-- Pokemon Emerald PC storage memory adapter

local pokemon = require("games.emerald.pokemon")

local STORAGE_POINTER_ADDRESS = 0x03005D94

local EWRAM_START = 0x02000000
local EWRAM_END = 0x02040000

local BOX_COUNT = 14
local SLOTS_PER_BOX = 30
local BOX_POKEMON_SIZE = 80
local RECORDS_SIZE = BOX_COUNT * SLOTS_PER_BOX * BOX_POKEMON_SIZE

local BOXES_OFFSET = 0x04
local FLAGS_OFFSET = 0x13

local HAS_SPECIES_MASK = 0x02
local BAD_EGG_MASK = 0x01


-- Resolve and validate the dynamic storage pointer

local function checked_base(core)
    local base = core:read32(
        STORAGE_POINTER_ADDRESS
    )

    if base < EWRAM_START
        or base % 4 ~= 0
        or base + BOXES_OFFSET + RECORDS_SIZE > EWRAM_END then

        return nil, string.format(
            "Invalid storage pointer: 0x%08X",
            base
        )
    end

    if core:read8(base) >= BOX_COUNT then
        return nil, "Invalid current box"
    end
    return base
end


-- Read and validate all stored Pokemon

local function decode_storage(core, base)
    local stored = {}

    for box = 0, BOX_COUNT - 1 do
        for slot = 0, SLOTS_PER_BOX - 1 do

            local address =
                base + BOXES_OFFSET
                + (box * SLOTS_PER_BOX + slot)
                * BOX_POKEMON_SIZE

            local flags = core:read8(
                address + FLAGS_OFFSET
            )

            -- Reject corrupted Pokemon

            if (flags & BAD_EGG_MASK) ~= 0 then
                return nil, string.format(
                    "Bad Egg at box %d, slot %d",
                    box + 1,
                    slot + 1
                )
            end

            -- Decode occupied slots only

            if (flags & HAS_SPECIES_MASK) ~= 0 then

                local p =
                    pokemon.read_box_pokemon(address, core)

                if not p or p.species == 0 then
                    return nil, string.format(
                        "Invalid Pokemon at box %d, slot %d",
                        box + 1,
                        slot + 1
                    )
                end

                p.box = box + 1
                p.slot = slot + 1

                table.insert(stored, p)
            end
        end
    end

    -- Ensure the storage base has not changed

    if core:read32(STORAGE_POINTER_ADDRESS) ~= base then
        return nil, "Storage pointer changed during scan"
    end

    return stored
end

local function read_storage()
    local base, err = checked_base(emu)
    if not base then return nil, err end
    return decode_storage(emu, base)
end

local function new(core)
    local saved_base, saved_bytes, saved_records
    local reader = {}

    function reader.reset()
        saved_base, saved_bytes, saved_records = nil, nil, nil
    end

    function reader.read_storage()
        local base, err = checked_base(core)
        if not base then
            reader.reset()
            return nil, err
        end
        local bytes = core:readRange(base + BOXES_OFFSET, RECORDS_SIZE)
        if not bytes or #bytes ~= RECORDS_SIZE or core:read32(STORAGE_POINTER_ADDRESS) ~= base then
            reader.reset()
            return nil, "Invalid storage sample"
        end
        -- A fresh, byte-identical sample preserves the prior validation of every slot.
        if base == saved_base and bytes == saved_bytes then return saved_records end

        local records, decode_error = decode_storage(core, base)
        if not records then
            reader.reset()
            return nil, decode_error
        end
        saved_base, saved_bytes, saved_records = base, bytes, records
        return records
    end

    return reader
end

-- Public interface

return {
    read_storage = read_storage,
    new = new
}
