
-- Nuzlocke Tracker
-- Pokemon Emerald party memory adapter

local pokemon = require("games.emerald.pokemon")

local PARTY_ADDRESS = 0x020244EC
local PARTY_COUNT_ADDRESS = 0x020244E9
local POKEMON_SIZE = 100
local MAX_PARTY_SIZE = 6


-- Read an individual party Pokemon

local function read_pokemon(slot, core, prior)
    local address =
        PARTY_ADDRESS + slot * POKEMON_SIZE

    -- Read the common 80-byte structure

    local p = pokemon.read_box_pokemon(address, core, prior)

    if not p then
        return nil, "checksum mismatch"
    end

    -- Party position

    p.slot = slot + 1

    -- Party-exclusive data (remaining 20 bytes)

    p.status = core:read32(address + 0x50)

    p.level = core:read8(address + 0x54)

    p.hp = core:read16(address + 0x56)
    p.max_hp = core:read16(address + 0x58)

    p.attack = core:read16(address + 0x5A)
    p.defense = core:read16(address + 0x5C)
    p.speed = core:read16(address + 0x5E)
    p.sp_attack = core:read16(address + 0x60)
    p.sp_defense = core:read16(address + 0x62)

    return p
end

local function validate_pokemon(p)
    if p.species == 0 then
        return "empty species"
    end
    if p.level < 1 or p.level > 100 then
        return "level out of range"
    end
    if p.max_hp == 0 or p.hp > p.max_hp then
        return "HP out of range"
    end
end


-- Read and validate the entire party

local function read_party(core, previous)
    local count = core:read8(
        PARTY_COUNT_ADDRESS
    )

    if count > MAX_PARTY_SIZE then
        return nil, "Invalid party size"
    end

    local party = {}

    for slot = 0, count - 1 do
        local prior
        if previous then
            prior = previous[slot] or {}
            previous[slot] = prior
        end
        local p, err = read_pokemon(slot, core, prior)
        err = err or validate_pokemon(p)
        if err then
            return nil, string.format("Invalid party slot %d: %s", slot + 1, err)
        end

        table.insert(party, p)
    end

    if previous then
        for slot = count, MAX_PARTY_SIZE - 1 do previous[slot] = nil end
    end
    return party
end

local function new(core)
    local previous = {}
    local reader = {}

    function reader.reset()
        previous = {}
    end

    function reader.read_party()
        local party, err = read_party(core, previous)
        if not party then reader.reset() end
        return party, err
    end

    return reader
end

-- Public interface

return {
    read_party = function() return read_party(emu) end,
    new = new
}
