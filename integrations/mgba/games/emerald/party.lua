-- Pokemon Emerald memory adapter

local PARTY_ADDRESS = 0x020244EC
local PARTY_COUNT_ADDRESS = 0x020244E9
local POKEMON_SIZE = 100
local MAX_PARTY_SIZE = 6

local ORDERS = {
    "GAEM", "GAME", "GEAM", "GEMA", "GMAE", "GMEA",
    "AGEM", "AGME", "AEGM", "AEMG", "AMGE", "AMEG",
    "EGAM", "EGMA", "EAGM", "EAMG", "EMGA", "EMAG",
    "MGAE", "MGEA", "MAGE", "MAEG", "MEGA", "MEAG"
}

local NATURES = {
    "Hardy", "Lonely", "Brave", "Adamant", "Naughty",
    "Bold", "Docile", "Relaxed", "Impish", "Lax",
    "Timid", "Hasty", "Serious", "Jolly", "Naive",
    "Modest", "Mild", "Quiet", "Bashful", "Rash",
    "Calm", "Gentle", "Sassy", "Careful", "Quirky"
}

-- Decrypt Pokemon substructures

local function decrypt_pokemon(address, pid, ot_id)
    local key = (pid ~ ot_id) & 0xFFFFFFFF
    local order = ORDERS[(pid % 24) + 1]

    local blocks = {}
    local checksum = 0

    for i = 0, 3 do
        local block_name = order:sub(i + 1, i + 1)
        local words = {}

        for j = 0, 2 do
            local offset = 0x20 + i * 12 + j * 4

            local encrypted = emu:read32(
                address + offset
            )

            local decrypted =
                (encrypted ~ key) & 0xFFFFFFFF

            words[j + 1] = decrypted

            checksum = checksum
                + (decrypted & 0xFFFF)
                + ((decrypted >> 16) & 0xFFFF)
        end

        blocks[block_name] = words
    end

    local expected = emu:read16(address + 0x1C)

    if (checksum & 0xFFFF) ~= expected then
        return nil
    end

    return blocks
end

-- Read an individual Pokemon

local function read_pokemon(slot)
    local address = PARTY_ADDRESS + slot * POKEMON_SIZE

    local pid = emu:read32(address)
    local ot_id = emu:read32(address + 0x04)

    local blocks = decrypt_pokemon(
        address, pid, ot_id
    )

    if not blocks then
        return nil
    end

    local g = blocks.G
    local a = blocks.A
    local e = blocks.E
    local m = blocks.M

    local iv = m[2]

    return {
        slot = slot + 1,
        pid = pid,
        ot_id = ot_id,

        species = g[1] & 0xFFFF,
        held_item = (g[1] >> 16) & 0xFFFF,
        experience = g[2],
        friendship = (g[3] >> 8) & 0xFF,

        nature = NATURES[(pid % 25) + 1],

        level = emu:read8(address + 0x54),
        hp = emu:read16(address + 0x56),
        max_hp = emu:read16(address + 0x58),
        status = emu:read32(address + 0x50),

        attack = emu:read16(address + 0x5A),
        defense = emu:read16(address + 0x5C),
        speed = emu:read16(address + 0x5E),
        sp_attack = emu:read16(address + 0x60),
        sp_defense = emu:read16(address + 0x62),

        moves = {
            a[1] & 0xFFFF,
            (a[1] >> 16) & 0xFFFF,
            a[2] & 0xFFFF,
            (a[2] >> 16) & 0xFFFF
        },

        pp = {
            a[3] & 0xFF,
            (a[3] >> 8) & 0xFF,
            (a[3] >> 16) & 0xFF,
            (a[3] >> 24) & 0xFF
        },

        ivs = {
            hp = iv & 31,
            attack = (iv >> 5) & 31,
            defense = (iv >> 10) & 31,
            speed = (iv >> 15) & 31,
            sp_attack = (iv >> 20) & 31,
            sp_defense = (iv >> 25) & 31
        },

        evs = {
            hp = e[1] & 0xFF,
            attack = (e[1] >> 8) & 0xFF,
            defense = (e[1] >> 16) & 0xFF,
            speed = (e[1] >> 24) & 0xFF,
            sp_attack = e[2] & 0xFF,
            sp_defense = (e[2] >> 8) & 0xFF
        },

        met_location = (m[1] >> 8) & 0xFF,
        met_level = (m[1] >> 16) & 0x7F,

        is_egg = ((iv >> 30) & 1) == 1,
        ability_slot = ((iv >> 31) & 1) + 1
    }
end

-- Read the entire party

local function read_party()
    local count = emu:read8(PARTY_COUNT_ADDRESS)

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


return { read_party = read_party }
