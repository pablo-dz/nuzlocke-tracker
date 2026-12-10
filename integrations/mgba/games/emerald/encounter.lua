-- Opening context for a continuous battle observation in Emerald BPEE rev 0.
local battle = require("games.emerald.battle")
local location = require("games.emerald.location")
local pokemon = require("games.emerald.pokemon")

local CALLBACK2 = 0x030022C4
local BATTLE_MAIN = 0x08038421
local IS_MASTER = 0x04
local TRAINER = 0x08
local NORMAL_FLAGS = IS_MASTER | TRAINER
local ENEMY_PARTY = 0x02024744
local PARTY_SIZE = 6
local RECORD_SIZE = 100
local BOX_FLAGS = 0x13
local HAS_SPECIES = 0x02
local EGG_FLAGS = 0x01 | 0x04
local SPECIES_EGG = 412
local LEVEL = 0x54

local function read_opponents(core, flags)
    local opponents = {}
    for slot = 1, PARTY_SIZE do
        local address = ENEMY_PARTY + (slot - 1) * RECORD_SIZE
        local header = core:read8(address + BOX_FLAGS)
        if (header & EGG_FLAGS) ~= 0 then return nil, "invalid_opponents" end
        if (header & HAS_SPECIES) ~= 0 then
            local p = pokemon.read_box_pokemon(address, core)
            local level = core:read8(address + LEVEL)
            if not p or p.is_egg or p.species < 1 or p.species >= SPECIES_EGG
                or level < 1 or level > 100 then
                return nil, "invalid_opponents"
            end
            opponents[#opponents + 1] = {
                slot = slot, pid = p.pid, ot_id = p.ot_id, species = p.species, level = level,
            }
        end
    end
    if #opponents == 0 then return nil, "pending" end
    if flags == IS_MASTER and (#opponents ~= 1 or opponents[1].slot ~= 1) then
        return nil, "invalid_opponents"
    end
    return opponents, "observed"
end

local function copy_context(context)
    local copy = {}
    for key, value in pairs(context) do
        if key ~= "opponents" then copy[key] = value end
    end
    if context.opponents then
        copy.opponents = {}
        for index, p in ipairs(context.opponents) do
            copy.opponents[index] = {
                slot = p.slot, pid = p.pid, ot_id = p.ot_id, species = p.species, level = p.level,
            }
        end
    end
    return copy
end

local M = {}

function M.new(core)
    core = core or emu
    local cycle = battle.new(core)
    local map_reader = location.new(core)
    local context, last_sample_frame
    local reader = {}

    local function handle(event)
        if not event then return end
        map_reader.reset()
        last_sample_frame = nil
        if event.kind == "battle_started" or event.kind == "battle_observed" then
            context = {status = "pending"}
        else
            event.encounter = context
            context = nil
        end
    end

    local function sample_context()
        if context.status == "unsupported" or (context.opponents and context.map_id ~= nil) then return end
        local sample = cycle.current()
        -- Do not advance the location filter on duplicate calls in the same frame.
        if sample.frame == last_sample_frame then return end
        last_sample_frame = sample.frame
        if sample.raw_outcome ~= 0 or core:read32(CALLBACK2) ~= BATTLE_MAIN then
            map_reader.reset()
            return
        end
        if context.opponents and sample.flags ~= context.flags then
            map_reader.reset()
            return
        end

        if (sample.flags & ~NORMAL_FLAGS) ~= 0 then
            context.status, context.flags = "unsupported", sample.flags
            return
        end
        if (sample.flags & IS_MASTER) == 0 then
            map_reader.reset()
            return
        end

        -- Preserve the opening party before capture can rewrite the opponent's OT ID.
        if not context.opponents then
            context.opponents, context.status = read_opponents(core, sample.flags)
            if not context.opponents then return end
            context.opponents_frame, context.flags = sample.frame, sample.flags
            context.battle_type = sample.flags == IS_MASTER and "wild" or "trainer"
        end
        if context.map_id == nil then
            local map_id = map_reader.update()
            if map_id ~= nil then
                context.map_id, context.map_frame = map_id, sample.frame
            end
        end
    end

    function reader.update()
        local first, second = cycle.update()
        handle(first)
        handle(second)
        if context then sample_context() end
        return first, second
    end

    function reader.current()
        local sample = cycle.current()
        if sample and context then
            sample.encounter = copy_context(context)
        end
        return sample
    end

    function reader.interrupt(reason)
        local event = cycle.interrupt(reason)
        handle(event)
        return event
    end

    return reader
end

return M
