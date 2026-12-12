-- Replay the early Emerald itinerary from the reference Oldale savestate.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = os.getenv("NUZLOCKE_MGBA_SCENARIO")
local save_for_resume = scenario == "oldale-roxanne-resume"
local continue_to_rustboro = save_for_resume or scenario == "oldale-roxanne"
local continue_to_woods = continue_to_rustboro or scenario == "petalburg-woods"
local continue_to_route_104 = continue_to_woods or scenario == "petalburg-wally"
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))

local battle = require("games.emerald.battle")
local party = require("games.emerald.party")
local location = require("games.emerald.location").new(emu)
local badges = dofile(root .. "/tests/mgba/native-badges.lua")
local woods = continue_to_woods and dofile(root .. "/tests/mgba/petalburg-woods-leg.lua")(badges.idle)
local rustboro = continue_to_rustboro and dofile(root .. "/tests/mgba/rustboro-leg.lua")(badges, party.read_party)
assert(battle.supports(emu) and badges.mask() == 0)
local starter = assert(party.read_party())[1]
assert(starter and starter.species == 280 and starter.level == 8)

local OLDALE, ROUTE_102, PETALBURG = 0x000A, 0x0011, 0x0000
local PETALBURG_GYM, ROUTE_104 = 0x0801, 0x0013
local CALLBACK2 = 0x030022C4
local overworld = emu:read32(CALLBACK2)
local start = emu:currentFrame()
local buttons = C.GBA_KEY
local route = {
    {OLDALE, 4, 17}, {OLDALE, 4, 10}, {OLDALE, -1, 10},
    {ROUTE_102, 40, 10}, {ROUTE_102, 40, 14}, {ROUTE_102, 34, 14}, {ROUTE_102, 34, 16},
    {ROUTE_102, 26, 16}, {ROUTE_102, 26, 14}, {ROUTE_102, 25, 14}, {ROUTE_102, 25, 11},
    {ROUTE_102, 20, 11}, {ROUTE_102, 20, 7}, {ROUTE_102, 18, 7}, {ROUTE_102, 18, 5},
    {ROUTE_102, 12, 5}, {ROUTE_102, 12, 4}, {ROUTE_102, 4, 4},
}
local capture_leg = #route + 1
for _, point in ipairs({
    {ROUTE_102, 4, 6}, {ROUTE_102, 3, 6}, {ROUTE_102, 3, 7}, {ROUTE_102, 0, 7},
}) do
    route[#route + 1] = point
end

local waypoint, trainer_wins = 1, 0
local last_x, last_y, last_map, last_step
local was_active, wild_start, sweep_left, caught, arrived
local route_seen
local gym_entered, tutorial_started, tutorial_finished, gym_exited, route_104_arrival
local team_in_petalburg
local woods_battles = 0
local expected_woods_battles = {{0x0013, 4}, {0x180B, 4}, {0x180B, 12}, {0x180B, 4}}

local function position()
    local save = emu:read32(0x03005D8C)
    return emu:read16(save), emu:read16(save + 2), (emu:read8(save + 4) << 8) | emu:read8(save + 5)
end

local function capture_input(elapsed)
    -- Let the introduction finish, open Bag, then select the Poké Ball pocket.
    if elapsed < 840 then
        return elapsed >= 24 and elapsed % 25 < 3 and buttons.B or nil
    end
    local menu = elapsed - 840
    if menu < 4 or (menu >= 110 and menu < 116) then return buttons.RIGHT end
    if (menu >= 28 and menu < 32) or (menu >= 170 and menu % 18 < 3) then return buttons.A end
end

local function petalburg_gym_state()
    local save = emu:read32(0x03005D8C)
    return emu:read16(save + 0x139C + (0x4085 - 0x4000) * 2)
end

local function petalburg_input(frame, x, y, map)
    local next_dialogue = frame % 16 < 3 and buttons.A or nil
    if emu:read32(CALLBACK2) ~= overworld or not badges.idle() then return next_dialogue end
    if not gym_entered and map == PETALBURG then
        if y == 17 and x > 15 then return buttons.LEFT end
        return buttons.UP
    end
    if map == PETALBURG_GYM then
        if tutorial_finished and petalburg_gym_state() == 2 then return buttons.DOWN end
        if not tutorial_started and y > 108 then return buttons.UP end
        return next_dialogue
    end
    if gym_exited and map == PETALBURG then
        if x == 15 and y < 12 then return buttons.DOWN end
        return buttons.LEFT
    end
    return next_dialogue
end

local function travel_input(frame, x, y, map)
    if wild_start and not caught then return capture_input(frame - wild_start) end
    if emu:read32(CALLBACK2) ~= overworld or (last_step and frame - last_step >= 36 and frame % 16 < 3) then
        return frame % 16 < 3 and buttons.A or nil
    end
    if waypoint == capture_leg and not caught then
        if x >= 6 then sweep_left = true end
        if x <= 4 then sweep_left = false end
        return sweep_left and buttons.LEFT or buttons.RIGHT
    end
    local target = route[waypoint]
    if not target then return map == ROUTE_102 and buttons.LEFT or nil end
    local target_map, target_x, target_y = table.unpack(target)
    if target_x == -1 and map == ROUTE_102 then
        waypoint = waypoint + 1
    elseif map == target_map then
        if x ~= target_x then return x < target_x and buttons.RIGHT or buttons.LEFT end
        if y ~= target_y then return y < target_y and buttons.DOWN or buttons.UP end
        waypoint = waypoint + 1
    end
end

console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
if port then assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua"))(port) end

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start
    local key
    if frame >= 12 and not arrived then key = travel_input(frame, position()) end
    if continue_to_route_104 and arrived and not route_104_arrival then
        key = petalburg_input(frame, position())
    elseif rustboro and woods.result() then
        key = rustboro.input(frame, position())
    elseif woods and route_104_arrival then
        key = woods.input(frame, position())
    end
    emu:setKeys(key and (1 << key) or 0)
end)

callbacks:add("frame", function()
    local frame = emu:currentFrame() - start
    local x, y, map = position()
    local stable_map = location.update()
    if x ~= last_x or y ~= last_y or map ~= last_map then
        last_x, last_y, last_map, last_step = x, y, map, frame
    end
    if not route_seen and stable_map == ROUTE_102 then
        route_seen = true
        print("Entered Route 102 from Oldale")
    end

    local active, flags, outcome = battle.read_raw(emu)
    if rustboro and woods.result() then
        rustboro.observe(frame, stable_map or map, active, flags, outcome, was_active)
    elseif woods and route_104_arrival then
        woods.observe(frame, stable_map, y)
        if not active and was_active then
            woods_battles = woods_battles + 1
            local expected = expected_woods_battles[woods_battles]
            assert(expected and map == expected[1] and flags == expected[2] and outcome == 1,
                string.format("Unexpected battle after Petalburg: map %04X, flags 0x%X, outcome %d", map, flags, outcome))
        end
    elseif continue_to_route_104 and arrived then
        if stable_map == PETALBURG_GYM then gym_entered = true end
        if not tutorial_started and active and (flags & 0x200) ~= 0 then
            assert(emu:read32(0x020244EC) ~= starter.pid, "Expected Wally's temporary lead during the tutorial")
            tutorial_started = true
        end
        if not active and was_active then
            assert(tutorial_started and not tutorial_finished and outcome == 7 and (flags & 0x200) ~= 0,
                "Expected Wally's tutorial capture")
            tutorial_finished = frame
            print(string.format("Wally caught his Pokémon at frame %d (flags 0x%X)", frame, flags))
        end
        if stable_map == PETALBURG and tutorial_finished and petalburg_gym_state() == 2 then gym_exited = true end
        if not route_104_arrival and gym_exited and stable_map == ROUTE_104 and emu:read32(CALLBACK2) == overworld then
            local team = assert(party.read_party())
            assert(#team == #team_in_petalburg)
            for slot, before in ipairs(team_in_petalburg) do
                local restored = team[slot]
                assert(restored.pid == before.pid and restored.ot_id == before.ot_id and restored.level == before.level)
            end
            route_104_arrival = frame
        end
    elseif active and not was_active and waypoint == capture_leg and not caught then
        assert(route_seen and not wild_start and trainer_wins == 3)
        wild_start = frame
    elseif not active and was_active then
        if wild_start and not caught then
            assert(flags == 4 and outcome == 7, "Expected to catch the first wild opponent on Route 102")
            caught = true
        else
            assert(flags == 12 and outcome == 1, "Expected a Route 102 trainer victory")
            trainer_wins = trainer_wins + 1
        end
    end
    was_active = active
    if not arrived and caught and waypoint > #route and stable_map == PETALBURG and map == PETALBURG
        and x == 29 and y == 17 and emu:read32(CALLBACK2) == overworld then
        arrived = frame
        if continue_to_route_104 then
            assert(petalburg_gym_state() == 0, "Expected to reach Petalburg before Wally's tutorial")
            team_in_petalburg = assert(party.read_party())
        end
    end
end)

callbacks:add("testFinished", function()
    assert(arrived, string.format("Did not reach Petalburg: waypoint=%d, trainer wins=%d, captured=%s",
        waypoint, trainer_wins, tostring(caught)))
    assert(trainer_wins == 3)
    local team = assert(party.read_party())
    assert(#team == 2 and team[1].pid == starter.pid and team[1].ot_id == starter.ot_id)
    assert(team[1].level > starter.level and team[1].experience > starter.experience)
    if continue_to_route_104 then
        assert(tutorial_finished and route_104_arrival, string.format(
            "Did not reach Route 104: gym=%s, tutorial=%s, returned=%s, position=%d,%d map=%04X",
            tostring(gym_entered), tostring(tutorial_started), tostring(tutorial_finished), position()))
        for slot, before in ipairs(team_in_petalburg) do
            local restored = team[slot]
            assert(restored.pid == before.pid and restored.ot_id == before.ot_id)
        end
        if woods then
            local finished, entered, waypoint = woods.result()
            assert(finished, string.format("Did not exit Petalburg Woods: entered=%s waypoint=%d position=%d,%d map=%04X",
                tostring(entered), waypoint, position()))
            local save = emu:read32(0x03005D8C)
            assert(emu:read16(save + 0x139C + (0x4098 - 0x4000) * 2) == 1, "Expected to defeat Team Aqua")
            assert(woods_battles == #expected_woods_battles)
            if rustboro then
                local complete, city, gym, step, purpose = rustboro.result()
                assert(complete and badges.mask() == 1, string.format(
                    "Did not finish Roxanne's award: Rustboro=%s, gym=%s, step=%d, purpose=%s, position=%d,%d map=%04X",
                    tostring(city), tostring(gym), step, purpose, position()))
                badges.verify_stone_story()
                assert(petalburg_gym_state() == 3, "Expected the Stone Badge to advance Norman's gym state")
                assert(team[1].species == 281 and team[1].level >= 16 and team[1].hp > 0)
                if save_for_resume then
                    local state = assert(emu:saveStateBuffer(C.SAVESTATE.RTC | C.SAVESTATE.SAVEDATA))
                    local file = assert(io.open("stone-badge.ss0", "wb"))
                    assert(file:write(state))
                    assert(file:close())
                end
                print(string.format("TEST_OK Stone Badge and TM39 at frame %d with Combusken level %d",
                    complete, team[1].level))
                return
            end
            assert(petalburg_gym_state() == 2)
            assert(team[1].level == 11 and badges.mask() == 0)
            print(string.format("TEST_OK Exited Petalburg Woods at frame %d with Torchic level %d",
                finished, team[1].level))
            return
        end
        assert(petalburg_gym_state() == 2)
        print(string.format("TEST_OK Reached Route 104 at frame %d with the original party restored", route_104_arrival))
        return
    end
    assert(badges.mask() == 0)
    print(string.format("TEST_OK Reached Petalburg at frame %d with Torchic level %d and species %d from Route 102",
        arrived, team[1].level, team[2].species))
end)
