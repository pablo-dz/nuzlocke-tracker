-- Nuzlocke Tracker entry point

-- Validate ROM

if not emu then
    error("No ROM loaded.")
end

if emu:readRange(0x080000AC, 4) ~= "BPEE" then
    error("Unsupported ROM.")
end

local emerald = require("games.emerald.party")
local previous_snapshot = nil

-- Format stats

local function format_stats(s)
    return string.format(
        "HP: %d | ATK: %d | DEF: %d | SPE: %d | SPA: %d | SPD: %d",
        s.hp, s.attack, s.defense,
        s.speed, s.sp_attack, s.sp_defense
    )
end

-- Format party snapshot

local function format_party(party)
    local lines = {
        string.format("[PARTY] Size: %d", #party)
    }

    for _, p in ipairs(party) do

        table.insert(lines, "------------------------")

        table.insert(lines, string.format(
            "Slot %d | Species ID: %d | Lv: %d",
            p.slot, p.species, p.level
        ))

        table.insert(lines, string.format(
            "PID: %08X | OT: %08X",
            p.pid, p.ot_id
        ))

        table.insert(lines, string.format(
            "Nature: %s | Ability slot: %d",
            p.nature, p.ability_slot
        ))

        table.insert(lines, string.format(
            "HP: %d/%d | EXP: %d | Status: %08X",
            p.hp, p.max_hp, p.experience, p.status
        ))

        table.insert(lines, string.format(
            "ATK: %d | DEF: %d | SPE: %d | SPA: %d | SPD: %d",
            p.attack, p.defense, p.speed,
            p.sp_attack, p.sp_defense
        ))

        table.insert(lines,
            "IVs: " .. format_stats(p.ivs)
        )

        table.insert(lines,
            "EVs: " .. format_stats(p.evs)
        )

        table.insert(lines, string.format(
            "Item: %d | Friendship: %d",
            p.held_item, p.friendship
        ))

        table.insert(lines, string.format(
            "Met location: %d | Met level: %d | Egg: %s",
            p.met_location, p.met_level,
            tostring(p.is_egg)
        ))

        for i = 1, 4 do
            if p.moves[i] ~= 0 then
                table.insert(lines, string.format(
                    "Move %d: ID %d | PP: %d",
                    i, p.moves[i], p.pp[i]
                ))
            end
        end
    end

    return table.concat(lines, "\n")
end

-- Monitor changes

local function update()
    local party = emerald.read_party()

    if not party then
        return
    end

    local snapshot = format_party(party)

    if snapshot ~= previous_snapshot then
        console:log(snapshot)
        previous_snapshot = snapshot
    end
end

-- Register callback

if nuzlocke_party_callback ~= nil then
    callbacks:remove(nuzlocke_party_callback)
end

nuzlocke_party_callback = callbacks:add("frame", update)

console:log("[INFO] Pokemon Emerald advanced reader started")
console:log("[INFO] Checksum validation enabled")
