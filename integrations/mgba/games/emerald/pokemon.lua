
-- Nuzlocke Tracker
-- Pokemon Emerald common Pokemon decoder
--
-- Reads the 80-byte BoxPokemon structure shared
-- by both party and stored Pokemon.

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


-- Decrypt Pokemon substructures and validate checksum

local function decrypt_pokemon(address, key, order, expected, core)

    local blocks = {}
    local checksum = 0

    for i = 0, 3 do
        local block_name = order:sub(i + 1, i + 1)
        local words = {}

        for j = 0, 2 do
            local offset = 0x20 + i * 12 + j * 4

            local encrypted = core:read32(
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

    if (checksum & 0xFFFF) ~= expected then
        return nil
    end

    return blocks
end

local function matches_plaintext(address, order, blocks, core)
    for i = 0, 3 do
        local words = blocks[order:sub(i + 1, i + 1)]
        for j = 0, 2 do
            if core:read32(address + 0x20 + i * 12 + j * 4) ~= words[j + 1] then
                return false
            end
        end
    end
    return true
end


-- Read the common 80-byte Pokemon structure

local function read_box_pokemon(address, core, prior)
    core = core or emu
    local pid = core:read32(address)
    local ot_id = core:read32(address + 0x04)

    local key = (pid ~ ot_id) & 0xFFFFFFFF
    local order = ORDERS[(pid % 24) + 1]
    local expected = core:read16(address + 0x1C)
    local blocks = decrypt_pokemon(address, key, order, expected, core)

    if not blocks then
        -- Emerald sometimes leaves its party data decrypted at a frame boundary.
        -- A checksum alone cannot distinguish that from a partially processed slot.
        if not prior or not prior.blocks or prior.pid ~= pid or prior.ot_id ~= ot_id
            or prior.checksum ~= expected or not matches_plaintext(address, order, prior.blocks, core) then
            return nil
        end
        blocks = prior.blocks
    elseif prior then
        prior.pid, prior.ot_id, prior.checksum, prior.blocks = pid, ot_id, expected, blocks
    end

    local g = blocks.G
    local a = blocks.A
    local e = blocks.E
    local m = blocks.M

    local iv = m[2]

    return {
        pid = pid,
        ot_id = ot_id,

        species = g[1] & 0xFFFF,
        held_item = (g[1] >> 16) & 0xFFFF,
        experience = g[2],
        friendship = (g[3] >> 8) & 0xFF,

        nature = NATURES[(pid % 25) + 1],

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


-- Public interface

return {
    read_box_pokemon = read_box_pokemon
}
