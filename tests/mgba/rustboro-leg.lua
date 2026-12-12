-- Reach Rustboro, train on Route 116, and challenge the first gym.
local FIELD_CALLBACK = 0x08085E5D
local PARTY_MENU_CALLBACK = 0x081B01B1
local ROUTE_104, RUSTBORO, ROUTE_116, CENTER, GYM = 0x0013, 0x0003, 0x001F, 0x0B05, 0x0B03
local COMBUSKEN, DOUBLE_KICK = 281, 24
local WON, OPPONENT_FLED = 1, 10
local button = C.GBA_KEY
local north_route = {{11, 22}, {30, 22}, {30, 16}, {25, 16}, {25, 2}, {17, 2}, {17, -1}}
local city_paths = {
    arrival = {{15, 59}, {15, 47}, {20, 47}, {20, 39}, {16, 39}, {16, 38}},
    train = {{16, 40}, {20, 40}, {20, 9}, {31, 9}, {31, 8}, {40, 8}},
    heal = {{31, 8}, {31, 9}, {20, 9}, {20, 40}, {16, 40}, {16, 38}},
    gym = {{16, 40}, {20, 40}, {20, 20}, {27, 20}, {27, 19}},
}
-- Cross behind Josh, then turn west above Tommy's line of sight.
local gym_path = {{5, 16}, {1, 16}, {1, 12}, {5, 12}, {5, 8}, {2, 8}, {2, 4}, {4, 4}, {4, 3}, {5, 3}}

return function(badges, read_party)
    local purpose, waypoint = "arrival", 1
    local previous_map, arrived, gym_entered, finished
    local wants_heal, ready_for_gym, center_started
    local check_training, gym_approach
    local sweep_left = false
    local leg = {}

    local function follow(path, x, y, fallback)
        local point = path[waypoint]
        if not point then return fallback end
        if x ~= point[1] then return x < point[1] and button.RIGHT or button.LEFT end
        if y ~= point[2] then return y < point[2] and button.DOWN or button.UP end
        waypoint = waypoint + 1
    end

    function leg.input(frame, x, y, map)
        if finished then return end
        local callback = emu:read32(0x030022C4)
        -- Decline the switch that Emerald offers between a trainer's Pokémon.
        if map == GYM and callback == PARTY_MENU_CALLBACK then
            return frame % 16 < 3 and button.B or nil
        end
        local confirm = frame % 16 < 3 and button.A or nil
        if callback ~= FIELD_CALLBACK or not badges.idle() then return confirm end
        if map ~= previous_map then
            previous_map, waypoint = map, 1
        end
        if map == ROUTE_104 then return follow(north_route, x, y, button.UP) end
        if map == RUSTBORO then return follow(city_paths[purpose], x, y) end
        if map == CENTER then
            if center_started and not wants_heal then return button.DOWN end
            if x ~= 7 then return x < 7 and button.RIGHT or button.LEFT end
            if y > 4 then return button.UP end
            center_started = true
            return confirm
        end
        if map == ROUTE_116 then
            if wants_heal or ready_for_gym then
                if y == 7 and x > 7 then return button.LEFT end
                if y ~= 8 then return y < 8 and button.DOWN or button.UP end
                return button.LEFT
            end
            if y ~= 7 and x >= 10 then return y < 7 and button.DOWN or button.UP end
            if x < 7 then return button.RIGHT end
            if y ~= 7 then return y < 7 and button.DOWN or button.UP end
            if x >= 11 then sweep_left = true end
            if x <= 9 then sweep_left = false end
            return sweep_left and button.LEFT or button.RIGHT
        end
        if map == GYM then
            if waypoint <= #gym_path then return follow(gym_path, x, y) end
            gym_approach = gym_approach or frame
            if frame - gym_approach < 20 then return button.UP end
            return confirm
        end
    end

    function leg.observe(frame, map, active, flags, outcome, was_active)
        if not arrived and map == RUSTBORO then
            arrived = frame
            wants_heal = true
            local mon = assert(read_party())[1]
            print(string.format("Reached Rustboro at frame %d, level %d, HP %d/%d, Scratch PP %d",
                frame, mon.level, mon.hp, mon.max_hp, mon.pp[1]))
        end
        if map == CENTER and center_started and wants_heal then
            local team = read_party()
            if team and team[1].hp == team[1].max_hp and team[1].pp[1] >= 30 then
                wants_heal, purpose = false, ready_for_gym and "gym" or "train"
                print(string.format("Healed at Rustboro Pokémon Center at frame %d", frame))
            end
        elseif map ~= CENTER then
            center_started = false
        end
        if not active and was_active then
            local team = assert(read_party())
            local mon = team[1]
            assert((outcome == WON or (map == ROUTE_116 and outcome == OPPONENT_FLED)) and mon.hp > 0, string.format(
                "Unexpected outcome or faint: map=%04X flags=%X outcome=%d HP=%d",
                map, flags, outcome, mon.hp))
            check_training = map == ROUTE_116
            print(string.format("Rustboro leg battle: map=%04X outcome=%d level=%d HP=%d PP=%d",
                map, outcome, mon.level, mon.hp, mon.pp[1]))
        end
        if check_training and not active and map == ROUTE_116 and badges.idle()
            and emu:read32(0x030022C4) == FIELD_CALLBACK then
            local team = read_party()
            if team then
                local mon = team[1]
                check_training = false
                ready_for_gym = mon.species == COMBUSKEN and mon.moves[1] == DOUBLE_KICK
                if ready_for_gym or mon.hp <= 18 or mon.pp[1] <= 5 then
                    wants_heal, purpose = true, "heal"
                end
            end
        end
        if map == GYM then
            gym_entered = gym_entered or frame
            if not finished and badges.mask() == 1 and badges.idle() then
                local save = emu:read32(0x03005D8C)
                -- Emerald sets this flag when Roxanne has also given TM39.
                local tm39_flag = 0xA5
                local flags = emu:read8(save + 0x1270 + (tm39_flag >> 3))
                if flags & (1 << (tm39_flag & 7)) ~= 0 then finished = frame end
            end
        end
    end

    function leg.result()
        return finished, arrived, gym_entered, waypoint, purpose
    end

    return leg
end
