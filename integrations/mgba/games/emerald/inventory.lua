
-- Nuzlocke Tracker
-- Pokemon Emerald inventory coordinator

local party_reader = require("games.emerald.party")
local storage_reader = require("games.emerald.storage")


-- Return a provisional persistent Pokemon identity

local function pokemon_identity(p)
    return string.format(
        "%08X:%08X",
        p.ot_id,
        p.pid
    )
end


-- Validate identities across observed containers

local function validate_identities(party, storage)

    local seen = {}

    local function inspect(container)

        for _, p in ipairs(container) do

            local identity = pokemon_identity(p)

            if seen[identity] then
                return nil, string.format(
                    "Duplicate Pokemon identity: %s",
                    identity
                )
            end

            seen[identity] = true
        end

        return true
    end

    local valid, err = inspect(party)

    if not valid then
        return nil, err
    end

    valid, err = inspect(storage)

    if not valid then
        return nil, err
    end

    return true
end


-- Read the observed inventory

local function read_with_party(party)

    if not party then
        return nil, "Invalid party reading"
    end

    local storage, err =
        storage_reader.read_storage()

    if not storage then
        return nil, err or "Invalid storage reading"
    end

    local valid, identity_error =
        validate_identities(party, storage)

    if not valid then
        return nil, identity_error
    end

    return {
        party = party,
        storage = storage
    }
end


-- Public interface

local function read_inventory()
    local party, err = party_reader.read_party()
    if not party then
        return nil, err
    end
    return read_with_party(party)
end

return {
    read_inventory = read_inventory,
    read_with_party = read_with_party,
}
