
-- Nuzlocke Tracker
-- Pokemon Emerald party memory adapter

local pokemon = require("games.emerald.pokemon")

local PARTY_ADDRESS = 0x020244EC
local PARTY_COUNT_ADDRESS = 0x020244E9
local POKEMON_SIZE = 100
local MAX_PARTY_SIZE = 6


-- Read an individual party Pokemon

local function read_pokemon(slot)
    local address =
        PARTY_ADDRESS + slot * POKEMON_SIZE

    -- Read the common 80-byte structure

    local p = pokemon.read_box_pokemon(address)

    if not p then
        return nil
    end

    -- Party position

    p.slot = slot + 1

    -- Party-exclusive data (remaining 20 bytes)

    p.status = emu:read32(address + 0x50)

    p.level = emu:read8(address + 0x54)

    p.hp = emu:read16(address + 0x56)
    p.max_hp = emu:read16(address + 0x58)

    p.attack = emu:read16(address + 0x5A)
    p.defense = emu:read16(address + 0x5C)
    p.speed = emu:read16(address + 0x5E)
    p.sp_attack = emu:read16(address + 0x60)
    p.sp_defense = emu:read16(address + 0x62)

    return p
end


-- Read and validate the entire party

local function read_party()
    local count = emu:read8(
        PARTY_COUNT_ADDRESS
    )

    if count > MAX_PARTY_SIZE then
        return nil
    end

    local party = {}

    for slot = 0, count - 1 do
        local p = read_pokemon(slot)

        if not p
            or p.species == 0
            or p.level < 1
            or p.level > 100
            or p.max_hp == 0
            or p.hp > p.max_hp then

            return nil
        end

        table.insert(party, p)
    end

    return party
end


-- Public interface

return {
    read_party = read_party
}
