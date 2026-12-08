
-- Nuzlocke Tracker
-- Pokemon Emerald party reader

local PARTY_ADDRESS = 0x020244EC
local PARTY_COUNT_ADDRESS = 0x020244E9
local POKEMON_SIZE = 100
local MAX_PARTY_SIZE = 6

local previous_snapshot = nil

-- Validate the ROM

if not emu then
    error("No ROM loaded.")
end

if emu:readRange(0x080000AC, 4) ~= "BPEE" then
    error("Unsupported ROM.")
end

-- Read an individual Pokemon

local function read_pokemon(slot)
    local address = PARTY_ADDRESS + slot * POKEMON_SIZE

    return {
        slot = slot + 1,
        pid = emu:read32(address + 0x00),
        ot_id = emu:read32(address + 0x04),
        status = emu:read32(address + 0x50),

        level = emu:read8(address + 0x54),
        hp = emu:read16(address + 0x56),
        max_hp = emu:read16(address + 0x58),

        attack = emu:read16(address + 0x5A),
        defense = emu:read16(address + 0x5C),
        speed = emu:read16(address + 0x5E),
        sp_attack = emu:read16(address + 0x60),
        sp_defense = emu:read16(address + 0x62)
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
        local pokemon = read_pokemon(slot)

        if pokemon.level < 1
            or pokemon.level > 100
            or pokemon.max_hp == 0
            or pokemon.hp > pokemon.max_hp then
            return nil
        end

        table.insert(party, pokemon)
    end

    return party
end

-- Format the current snapshot

local function format_party(party)
    local lines = {
        string.format("[PARTY] Size: %d", #party)
    }

    for _, p in ipairs(party) do
        table.insert(lines, string.format(
            "Slot %d | PID: %08X | OT: %08X | Lv: %d",
            p.slot, p.pid, p.ot_id, p.level
        ))

        table.insert(lines, string.format(
            "HP: %d/%d | Status: %08X",
            p.hp, p.max_hp, p.status
        ))

        table.insert(lines, string.format(
            "ATK: %d | DEF: %d | SPE: %d | SPA: %d | SPD: %d",
            p.attack,
            p.defense,
            p.speed,
            p.sp_attack,
            p.sp_defense
        ))
    end

    return table.concat(lines, "\n")
end

-- Monitor changes

local function update()
    local party = read_party()

    if party == nil then
        return
    end

    local snapshot = format_party(party)

    if snapshot ~= previous_snapshot then
        console:log(snapshot)
        previous_snapshot = snapshot
    end
end

-- Prevent duplicate callback registration

if nuzlocke_party_callback ~= nil then
    callbacks:remove(nuzlocke_party_callback)
end

nuzlocke_party_callback = callbacks:add("frame", update)

console:log("[INFO] Pokemon Emerald party reader started")
