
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

local function assemble_inventory(party, storage)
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

local function read_with_party(party)
    if not party then return nil, "Invalid party reading" end
    local storage, err = storage_reader.read_storage()
    if not storage then return nil, err end
    return assemble_inventory(party, storage)
end

local function new(core)
    local pc = storage_reader.new(core)
    local previous_json, previous_inventory
    local reader = {}

    function reader.reset()
        pc.reset()
        previous_json, previous_inventory = nil, nil
    end

    function reader.read_with_party(party, party_json)
        local storage, err = pc.read_storage()
        if not storage then
            reader.reset()
            return nil, err
        end
        if previous_inventory and storage == previous_inventory.storage and party_json == previous_json then
            return previous_inventory
        end

        local inventory, identity_error = assemble_inventory(party, storage)
        if not inventory then
            reader.reset()
            return nil, identity_error
        end
        previous_json, previous_inventory = party_json, inventory
        return inventory
    end

    return reader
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
    new = new,
}
