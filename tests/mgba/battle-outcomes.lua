local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = assert(os.getenv("NUZLOCKE_MGBA_SCENARIO"))
local trainer_team = scenario == "trainer-team"
local trainer = scenario == "trainer-victory" or trainer_team
local defeat = scenario == "wild-defeat"
local full_party = scenario == "wild-capture-to-pc"
local alternate_ot = scenario == "wild-capture-alternate-ot"
local shiny_bonus = scenario == "wild-capture-shiny-bonus"
local capture = scenario == "wild-capture" or scenario == "wild-capture-retry"
    or full_party or alternate_ot or shiny_bonus
local retry = scenario == "wild-capture-retry"
local fixture = trainer and "oldale.ss0" or (full_party and "wild-full-party.ss0" or "wild-escape.ss0")

if not emu:loadStateFile(fixture, C.SAVESTATE.RTC) then
    print("TEST_INCONCLUSIVE Could not load " .. fixture)
    return
end

package.path = root .. "/integrations/mgba/?.lua;" .. package.path
local pokemon = require("games.emerald.pokemon")
local party = require("games.emerald.party")
local initial_party = assert(party.read_party())
local storage = full_party and require("games.emerald.storage")
local initial_box = full_party and assert(storage.read_storage())
if full_party then assert(#initial_party == 6, "Expected the prepared full-party fixture") end
if alternate_ot then
    -- Seed only the opponent's OT ID in the temporary instance and re-key the secure words.
    local enemy = 0x02024744
    emu:write32(enemy + 4, emu:read32(enemy + 4) ~ 1)
    for offset = 0x20, 0x4C, 4 do
        emu:write32(enemy + offset, emu:read32(enemy + offset) ~ 1)
    end
end
if shiny_bonus then
    -- Seed a shiny PID in the temporary opponent record, preserving the block order.
    local address = 0x02024744
    local original = emu:read32(address)
    local ot = emu:read32(address + 4)
    local replacement
    for low = 0, 0xFFFF do
        local high = (ot ~ (ot >> 16) ~ low) & 0xFFFF
        local candidate = (high << 16) | low
        if candidate % 24 == original % 24 then
            replacement = candidate
            break
        end
    end
    assert(replacement, "Expected a shiny PID with the original substructure order")
    emu:write32(address, replacement)
    for offset = 0x20, 0x4C, 4 do
        emu:write32(address + offset, emu:read32(address + offset) ~ original ~ replacement)
    end
end
local expected_outcome = trainer and 1 or (defeat and 2 or 7)
local battle_flags = trainer and 0x0C or 0x04
local start = emu:currentFrame()
local callback2_address = 0x030022C4
local overworld = 0x08085E5D
local battle_bag = 0x081AAD5D
local button = C.GBA_KEY
local prepared_trainer, result_frame, fall_frame, return_frame
local active, outcome

console = {log = function(_, message) print(message) end}
local bridge_port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if bridge_port then
    assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(bridge_port)
end
assert(loadfile(root .. "/integrations/mgba/game_state_probe.lua"))(
    function(frame, tag, is_active, flags, result)
        active, outcome = is_active, result
        if tag == "INITIAL" then
            assert(active ~= trainer and outcome == 0, "Unexpected initial battle state")
        elseif trainer and not prepared_trainer and not active and flags == 0x08 and outcome == 0 then
            prepared_trainer = frame
        end
        if outcome ~= 0 and not result_frame then
            assert(active and outcome == expected_outcome and flags == battle_flags,
                "Unexpected result or battle type")
            result_frame = frame
        end
        if tag == "IN_BATTLE_FALL" then
            assert(result_frame and outcome == expected_outcome, "Battle fell without the expected result")
            fall_frame = frame
        end
    end
)

-- Walk from Oldale to Youngster Calvin on Route 102.
local trainer_walk = {
    {12, 38, button.LEFT}, {75, 185, button.UP}, {220, 440, button.LEFT}, {470, 480, button.DOWN},
    {540, 646, button.LEFT}, {680, 730, button.DOWN}, {770, 820, button.LEFT},
}
if trainer_team then
    -- Continue past Calvin to Rick, whose team has two members.
    for _, step in ipairs({
        {4320, 4348, button.DOWN}, {4390, 4514, button.LEFT},
        {4560, 4570, button.UP}, {4610, 4620, button.LEFT},
    }) do
        trainer_walk[#trainer_walk + 1] = step
    end
end

local capture_key = dofile(root .. "/tests/mgba/capture-inputs.lua")

local function held(frame, first, stop)
    return frame >= first and frame < stop
end

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start
    local key
    if trainer then
        for _, step in ipairs(trainer_walk) do
            if held(frame, step[1], step[2]) then
                key = step[3]
                break
            end
        end
        if frame >= 840 and not return_frame and frame % 16 < 3 then
            key = button.A
        elseif trainer_team and held(frame, 4050, 4295) and frame % 16 < 3 then
            key = button.B
        elseif trainer_team and frame >= 4650 and not active and frame % 16 < 3 then
            key = button.A
        end
    elseif defeat then
        -- Keep using Focus Energy and let the opponent exhaust the player's HP.
        if held(frame, 16, 20) or frame >= 87 and not return_frame and frame % 16 < 3 then
            key = button.A
        elseif held(frame, 60, 64) then
            key = button.DOWN
        end
    elseif capture then
        key = capture_key(frame, retry, return_frame, button)
    end
    emu:setKeys(key and 1 << key or 0)
end)

local function pokeball_count()
    local block1 = emu:read32(0x03005D8C)
    local block2 = emu:read32(0x03005D90)
    if block1 < 0x02000000 or block1 + 0x654 > 0x02040000
        or block2 < 0x02000000 or block2 + 0xAE > 0x02040000
        or emu:read16(block1 + 0x650) ~= 4 then
        return nil
    end
    return emu:read16(block1 + 0x652) ~ emu:read16(block2 + 0xAC)
end

local opponent = capture and assert(pokemon.read_box_pokemon(0x02024744))
local last_balls = capture and assert(pokeball_count())
local consumed, party_added_frame, received_opponent = 0, nil, nil
local bag_observed, faint_frame
callbacks:add("frame", function()
    local frame = emu:currentFrame() - start + 1
    local callback2 = emu:read32(callback2_address)
    if capture then
        if not bag_observed and callback2 == battle_bag then
            assert(active and outcome == 0, "Opening the bag changed the battle result")
            bag_observed = frame
            print(string.format("Frame %d: battle bag open, battle active, outcome unset", frame))
        end
        local balls = pokeball_count()
        if balls and balls ~= last_balls then
            assert(balls == last_balls - 1, "Unexpected Poké Ball count")
            consumed = consumed + 1
            last_balls = balls
            print(string.format("Frame %d: ball %d consumed, outcome %d", frame, consumed, outcome))
        end
        if not party_added_frame and emu:read8(0x020244E9) > #initial_party then
            local team = party.read_party()
            if alternate_ot then
                -- Emerald assigns the OT header without re-keying this artificial record.
                assert(team == nil, "Expected a checksum failure with the seeded alternate OT")
                local address = 0x020244EC + #initial_party * 100
                received_opponent = {pid = emu:read32(address), ot_id = emu:read32(address + 4)}
                print(string.format("Frame %d: transferred record rejected by party validation", frame))
            else
                assert(team and #team == #initial_party + 1, "Unexpected party after capture")
                received_opponent = team[#initial_party + 1]
                assert(received_opponent.pid == opponent.pid and received_opponent.species == opponent.species,
                    "Party did not receive the observed opponent")
                print(string.format("Frame %d: opponent appears in party, outcome %d", frame, outcome))
            end
            party_added_frame = frame
        end
    elseif defeat and not faint_frame and emu:read16(0x020244EC + 0x56) == 0 then
        faint_frame = frame
        print(string.format("Frame %d: player's only Pokémon reaches zero HP", frame))
    end

    if fall_frame and not return_frame and callback2 == overworld then
        assert(not active and outcome == expected_outcome, "Result did not remain on return")
        return_frame = frame
        print(string.format("Frame %d: overworld callback restored, outcome %d", frame, outcome))
    end
end)

callbacks:add("testFinished", function()
    assert(result_frame and fall_frame and return_frame, "Expected a result, battle exit and return to the map")
    if trainer then
        assert(prepared_trainer and prepared_trainer < result_frame, "Trainer flag was not observed before battle")
    elseif defeat then
        local team = assert(party.read_party())
        assert(faint_frame and faint_frame < result_frame and #team == 1
            and team[1].pid == initial_party[1].pid and team[1].hp == team[1].max_hp,
            "Expected a faint, then the same Pokémon healed after whiteout")
    elseif capture then
        assert(bag_observed and consumed == (retry and 2 or 1), "Unexpected bag or throw sequence")
        if full_party then
            local team = assert(party.read_party())
            local box = assert(storage.read_storage())
            for _, candidate in ipairs(box) do
                if candidate.pid == opponent.pid and candidate.species == opponent.species then
                    received_opponent = candidate
                    break
                end
            end
            assert(not party_added_frame and #team == 6 and #box == #initial_box + 1 and received_opponent,
                "Expected the opponent in PC storage with the party still full")
            print("Opponent found in PC storage after outcome 7")
        else
            assert(party_added_frame and party_added_frame < result_frame,
                "Expected the opponent added to the party before outcome 7")
        end
    end
    print("TEST_OK " .. scenario .. " lifecycle observed")
end)

assert(loadfile(root .. "/tests/mgba/check-battle-reader.lua"))(function(context)
    if not capture then return end
    local opening = assert(context.opponents[1])
    assert(opening.pid == opponent.pid and opening.species == opponent.species and opening.ot_id == opponent.ot_id,
        "Expected the pre-capture opponent identity in the closed context")
    assert(opening.pid == received_opponent.pid, "Expected the same PID after the transfer")
    local block2 = emu:read32(0x03005D90)
    local player_ot = string.unpack("<I4", emu:readRange(block2 + 0x0A, 4))
    assert(received_opponent.ot_id == player_ot, "Expected the caught Pokémon's OT ID to match the player")
    assert((opening.ot_id ~= received_opponent.ot_id) == alternate_ot, "Unexpected OT ID transition")
    if alternate_ot then
        print("Opening OT evidence survives the header rewrite and invalid transfer")
    else
        assert(opening.species == received_opponent.species, "Expected the same species after the transfer")
        print("Normal capture preserved the numeric OT ID, PID and species")
    end
end)
