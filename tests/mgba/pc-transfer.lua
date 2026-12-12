-- Exercise native Oldale PC menus with the same reference starter.
local root = assert(os.getenv("NUZLOCKE_MGBA_ROOT"))
local scenario = os.getenv("NUZLOCKE_MGBA_SCENARIO")
local move_between_boxes = scenario == "pc-box-move"
local reject_release = scenario == "pc-release-blocked"
local release_from_cursor = scenario == "pc-release-held" or reject_release
local party_gap = ({
    ["pc-release-party-gap-before"] = {910, 1120},
    ["pc-release-party-gap-after"] = {1125, 1185},
})[scenario]
local release_savestate = scenario == "pc-release-party-savestate"
local release_rewind = scenario == "pc-release-party-rewind"
local legacy_bridge = scenario == "pc-release-party-legacy"
local release_from_party = scenario == "pc-release-party" or party_gap ~= nil
    or release_savestate or release_rewind or legacy_bridge
local confirm_release = scenario == "pc-release" or release_from_cursor
local test_release = confirm_release or scenario == "pc-release-cancel"
package.path = root .. "/integrations/mgba/?.lua;" .. package.path
assert(emu:loadStateFile("oldale.ss0", C.SAVESTATE.RTC))

local inventory = require("games.emerald.inventory")
local starter = assert(inventory.read_inventory()).party[1]
assert(starter.species == 280 and starter.level == 8)
local party_base = 0x020244EC
-- Make a second valid fixture slot so the game will allow depositing the starter.
for offset = 0, 96, 4 do
    local word = emu:read32(party_base + offset)
    if offset == 4 or (offset >= 0x20 and offset < 0x50) then word = word ~ 1 end
    emu:write32(party_base + 100 + offset, word)
end
emu:write8(0x020244E9, 2)

local surf = 57
if reject_release then
    -- Change only the original starter's first move in this private fixture.
    local key = starter.pid ~ starter.ot_id
    local first_moves = starter.moves[1] | (starter.moves[2] << 16)
    local moves_address
    for offset = 0x20, 0x4C, 4 do
        if (emu:read32(party_base + offset) ~ key) == first_moves then
            assert(not moves_address, "Expected exactly one attack block")
            moves_address = party_base + offset
        end
    end
    assert(moves_address, "Expected to locate the starter's moves")
    emu:write32(moves_address, ((first_moves & 0xFFFF0000) | surf) ~ key)
    local checksum = emu:read16(party_base + 0x1C)
    emu:write16(party_base + 0x1C, (checksum - starter.moves[1] + surf) & 0xFFFF)
end

local initial = assert(inventory.read_inventory())
assert(#initial.party == 2)
if reject_release then
    local surf_users = 0
    for _, container in ipairs({initial.party, initial.storage}) do
        for _, mon in ipairs(container) do
            for _, move in ipairs(mon.moves) do
                if move == surf then
                    assert(mon.pid == starter.pid and mon.ot_id == starter.ot_id)
                    surf_users = surf_users + 1
                end
            end
        end
    end
    assert(surf_users == 1, "Expected exactly one Pokémon with Surf")
end

local start = emu:currentFrame()
local buttons = C.GBA_KEY
local arrived, deposited, held
local release_prompt, release_result, party_commit
local release_reader = require("games.emerald.release").new(emu)
local release_evidence
local release_count = 0

local function observation_enabled()
    if not party_gap or not arrived then return true end
    local frame = emu:currentFrame() - start - arrived
    return frame < party_gap[1] or frame >= party_gap[2]
end

console = {log = function(_, message) print(message) end}
local port = tonumber(os.getenv("NUZLOCKE_MGBA_TEST_BRIDGE_PORT"))
local bridge_env = _G
if port then
    if party_gap then
        -- Skip only bridge observations. The game and the native test probe keep running.
        bridge_env = setmetatable({callbacks = {
            add = function(_, name, callback)
                if name ~= "frame" then return callbacks:add(name, callback) end
                return callbacks:add(name, function()
                    if observation_enabled() then callback() end
                end)
            end,
            remove = function(_, id) callbacks:remove(id) end,
        }}, {__index = _G})
    end
    local bridge = assert(loadfile(root .. "/integrations/mgba/inventory_bridge.lua", "t", bridge_env))
    if legacy_bridge then bridge(port) else bridge(port, true) end
end

if release_savestate then
    callbacks:add("testBeforeFrame", function()
        if not arrived or emu:currentFrame() - start - arrived ~= 910 then return end
        local frame = emu:currentFrame()
        assert(release_prompt, "Expected to reload the state during the release prompt")
        local state = assert(emu:saveStateBuffer(C.SAVESTATE.RTC))
        assert(emu:loadStateBuffer(state, C.SAVESTATE.RTC))
        assert(emu:currentFrame() == frame, "Expected the savestate load to keep the same frame")
        release_reader.interrupt()
        if port then bridge_env.nuzlocke_inventory_interrupt() end
        print("Reloaded the release prompt at the same frame and signaled the discontinuity")
    end)
end

if release_rewind then
    local checkpoint, rewound
    callbacks:add("testBeforeFrame", function()
        if not arrived or rewound then return end
        local frame = emu:currentFrame() - start - arrived
        if frame == 760 then
            checkpoint = assert(emu:saveStateBuffer(C.SAVESTATE.RTC))
        elseif frame == 1680 then
            assert(release_evidence and release_count == 1, "Expected the first confirmed release")
            assert(emu:loadStateBuffer(checkpoint, C.SAVESTATE.RTC))
            rewound = true
            release_prompt, party_commit, release_evidence = nil, nil, nil
            print("Rewound to before the original release attempt")
        end
    end)
end

-- Test-only addresses in the reference ROM for gTasks, sStorage, and its callbacks.
local tasks_base = 0x03005E00
local task_release = 0x080C8EB5
local task_storage_main = 0x080C82AD
local storage_state_ptr = 0x02039D08
local holding_mon = 0x02039D7A
local moving_mon_offset = 0x20A4
local callback2 = 0x030022C4
local storage_screen = 0x080C7D55

local function box_one_slot_one()
    return emu:read32(0x03005D94) + 4
end

local function read_storage_task()
    assert(emu:read32(callback2) == storage_screen, "Expected the PC storage screen")
    local storage = emu:read32(storage_state_ptr)
    assert(storage >= 0x02000000 and storage < 0x02040000, "Expected a storage state in EWRAM")
    local task_id = emu:read8(storage + 4)
    assert(task_id < 16, "Invalid storage task ID")
    local task = tasks_base + task_id * 40
    assert(emu:read8(task + 4) == 1, "Expected an active storage task")
    return emu:read32(task), emu:read8(storage), storage
end

local function assert_release_state(expected)
    local task, state, storage = read_storage_task()
    assert(task == task_release, "Expected the native release task")
    assert(state == expected, string.format("Expected native release state %d, got %d", expected, state))
    return storage
end

local function assert_starter_identity(address)
    assert(emu:read32(address) == starter.pid and emu:read32(address + 4) == starter.ot_id,
        "Expected the original starter's PID and OT")
end

local function field_position()
    local save = emu:read32(0x03005D8C)
    return emu:read16(save), emu:read16(save + 2), (emu:read8(save + 4) << 8) | emu:read8(save + 5)
end

local function walk_to_pc(frame)
    local x, y, map = field_position()
    if map == 0x000A and frame >= 12 then return buttons.UP end
    if map ~= 0x0202 then return end
    if y > 5 then return buttons.UP end
    if x < 10 then return buttons.RIGHT end
    if y > 2 then return buttons.UP end
    assert(x == 10 and y == 2, "Expected to reach the PC terminal")
    arrived = frame
end

local release_delay = release_from_cursor and 160 or 0

local function pc_input(frame)
    if release_from_party then
        if frame % 20 == 0 and frame >= 25 and frame <= 500 then return buttons.A end
        -- Open Deposit, select the first party slot, then choose Release.
        if frame == 660 or frame == 800 or frame == 820 or frame == 840 then return buttons.DOWN end
        if frame == 700 or frame == 780 or frame == 860 or frame == 960 then return buttons.A end
        if frame == 930 then return buttons.UP end
        if frame == 1140 or frame == 1200 or frame == 1380 then return buttons.A end
        if frame == 1260 or frame == 1520 or frame == 1600 then return buttons.B end
        if frame == 1320 then return buttons.DOWN end
        return
    end

    -- Deposit in the first box and return to the storage menu.
    if frame == 660 or frame == 1060 then return buttons.DOWN end
    if frame == 1000 then return buttons.B end
    if frame == 1100 then return buttons.A end
    if frame % 20 == 0 and ((frame >= 25 and frame <= 500) or (frame >= 690 and frame <= 800)) then
        return buttons.A
    end

    if move_between_boxes or test_release then
        if frame == 1320 then return buttons.DOWN end
        if frame == 1360 or frame == 1520 then return buttons.A end
    end

    if test_release then
        if release_from_cursor and (frame == 1580 or frame == 1680) then return buttons.A end
        frame = frame - release_delay
        -- Move, Summary, Withdraw, Mark, Release. The confirmation defaults to No.
        if frame == 1560 or frame == 1580 or frame == 1600 or frame == 1620 then return buttons.DOWN end
        if frame == 1660 then return buttons.A end
        if frame == 1720 and confirm_release then return buttons.UP end
        if frame == 1760 then return buttons.A end
        if reject_release then
            -- Dismiss the return messages, place the held Pokémon, then close the PC.
            if frame == 1940 or frame == 2020 or frame == 2140 or frame == 2220
                or frame == 2300 or frame == 2360 or frame == 2560 then return buttons.A end
            if frame == 2440 or frame == 2700 or frame == 2780 then return buttons.B end
            if frame == 2500 then return buttons.DOWN end
            return
        end
        if confirm_release and (frame == 1940 or frame == 2020) then return buttons.A end
        -- Exit Move Pokémon, answer No to Continue, then close the PC menu.
        if frame == 2100 or frame == 2360 or frame == 2440 then return buttons.B end
        if frame == 2160 then return buttons.DOWN end
        if frame == 2220 then return buttons.A end
        return
    end

    if move_between_boxes then
        -- Move Pokémon, pick up the starter, then use the box title to scroll right.
        if frame == 1820 then return buttons.DOWN end
        if frame == 1580 or frame == 1880 or frame == 1940 then
            return buttons.A
        end
        if frame == 1680 then return buttons.START end
        if frame == 1740 then return buttons.RIGHT end
        return
    end

    if frame == 1960 then return buttons.DOWN end
    if frame == 1900 or frame == 2190 or frame == 2270 then return buttons.B end
    if frame == 1320 then return buttons.UP end
    if frame == 2000 or (frame % 20 == 0 and frame >= 1360 and frame <= 1620) then return buttons.A end
end

callbacks:add("keysRead", function()
    local frame = emu:currentFrame() - start
    local key
    if arrived then key = pc_input(frame - arrived) else key = walk_to_pc(frame) end
    emu:setKeys(key and (1 << key) or 0)
end)

local function find_starter(records)
    for _, mon in ipairs(records) do
        if mon.pid == starter.pid and mon.ot_id == starter.ot_id then
            assert(mon.species == starter.species and mon.experience == starter.experience)
            return mon
        end
    end
end

callbacks:add("frame", function()
    if observation_enabled() then
        local evidence = release_reader.update()
        if evidence then
            assert(not release_evidence, "Expected at most one release")
            assert(evidence.pid == starter.pid and evidence.ot_id == starter.ot_id and evidence.species == starter.species)
            assert(evidence.prompt_frame < evidence.frame and evidence.frame == emu:currentFrame())
            assert_release_state(4)
            release_evidence = evidence
            release_count = release_count + 1
            print("Release reader observed one confirmed release from " .. evidence.source.type)
        end
    end
    if not arrived then return end
    local frame = emu:currentFrame() - start - arrived
    if release_from_party then
        if frame == 900 then
            assert_release_state(1)
            assert(emu:read8(holding_mon) == 0)
            assert_starter_identity(party_base)
            release_prompt = true
            print("Native release prompt observed with starter in party slot 1")
        elseif release_prompt and not party_commit and frame <= 1110 then
            local task, state = read_storage_task()
            if task == task_release and state == 4 then
                assert(emu:read32(party_base) == 0 and emu:read32(party_base + 4) == 0)
                assert(emu:read32(party_base + 100) == starter.pid
                    and emu:read32(party_base + 104) == initial.party[2].ot_id)
                party_commit = frame
                print(string.format("Native release cleared party slot 1 at frame %d after reaching the PC", frame))
            end
        end
        return
    end
    if frame == 1250 then
        local observed = assert(inventory.read_inventory())
        deposited = assert(find_starter(observed.storage), "Expected the original starter in the PC")
        assert(not find_starter(observed.party))
        assert(deposited.box == 1 and deposited.slot == 1 and #observed.storage == #initial.storage + 1)
        print("Starter deposited into box 1, slot 1")
    end
    if (move_between_boxes or release_from_cursor) and frame == 1640 then
        local observed = assert(inventory.read_inventory())
        assert(not find_starter(observed.party) and not find_starter(observed.storage),
            "Expected the starter to be held by the PC cursor")
        assert(#observed.party == #initial.party - 1 and #observed.storage == #initial.storage)
        local _, _, storage = read_storage_task()
        assert(emu:read8(holding_mon) == 1)
        assert_starter_identity(storage + moving_mon_offset)
        held = true
        print("Starter temporarily absent from party and boxes while held by the cursor")
    end
    if test_release and frame == 1700 + release_delay then
        local storage = assert_release_state(1)
        local slot = box_one_slot_one()
        if release_from_cursor then
            assert(held and emu:read8(holding_mon) == 1 and emu:read32(slot) == 0)
            assert_starter_identity(storage + moving_mon_offset)
            print("Native release prompt observed with the starter held by the cursor")
        else
            assert_starter_identity(slot)
            print("Native release prompt observed with starter still in box 1, slot 1")
        end
        release_prompt = true
    end
    if test_release and frame == 1900 + release_delay then
        local slot = box_one_slot_one()
        if reject_release then
            local storage = assert_release_state(9)
            assert(emu:read8(holding_mon) == 1 and emu:read32(slot) == 0)
            assert_starter_identity(storage + moving_mon_offset)
            print("Native release task entered the forced return branch with the starter still held")
        elseif confirm_release then
            local storage = assert_release_state(4)
            assert(emu:read32(slot) == 0 and emu:read32(slot + 4) == 0)
            if release_from_cursor then
                assert(emu:read8(holding_mon) == 0)
                assert_starter_identity(storage + moving_mon_offset)
                print("Native release task cleared the holding flag while the cursor buffer retained the starter bytes")
            else
                print("Native release task committed and cleared the original box slot")
            end
        else
            assert(read_storage_task() == task_storage_main)
            assert_starter_identity(slot)
            print("Native release task returned to the storage menu with the slot unchanged")
        end
        release_result = true
    end
    if reject_release and frame == 2080 + release_delay then
        local storage = assert_release_state(12)
        assert(emu:read8(holding_mon) == 1)
        assert_starter_identity(storage + moving_mon_offset)
        print("The forced return kept the same starter attached to the cursor")
    end
end)

callbacks:add("testFinished", function()
    local final = assert(inventory.read_inventory())
    local expected = ((confirm_release and not reject_release) or release_from_party)
        and scenario ~= "pc-release-party-gap-before" and not release_savestate
    if expected then
        local evidence = assert(release_evidence, "Release reader missed a confirmed release")
        if release_from_party then
            assert(evidence.source.type == "party" and evidence.source.slot == 1)
            assert(evidence.frame == start + arrived + party_commit, "The reader emitted before the native commit")
        elseif release_from_cursor then
            assert(evidence.source.type == "cursor" and evidence.source.slot == nil and evidence.source.box == nil)
        else
            assert(evidence.source.type == "box" and evidence.source.box == 1 and evidence.source.slot == 1)
        end
    else
        assert(not release_evidence, "Release reader attributed an incomplete or unsuccessful attempt")
    end
    if release_from_party then
        assert(release_prompt and party_commit, "Expected the party release prompt and its resolution")
        if scenario == "pc-release-party-gap-before" then
            assert(party_gap[1] < party_commit and party_commit < party_gap[2], "Expected the release inside the gap")
        elseif party_gap then
            assert(party_commit < party_gap[1], "Expected the release before the gap")
        end
        assert(emu:read32(callback2) ~= storage_screen, "Expected to close the PC after releasing from the party")
        assert(not find_starter(final.party) and not find_starter(final.storage))
        assert(#final.storage == #initial.storage and #final.party == #initial.party - 1)
        assert(final.party[1].pid == initial.party[2].pid and final.party[1].ot_id == initial.party[2].ot_id)
        if release_rewind then assert(release_count == 2, "Expected both confirmed releases across the rewind") end
        print("TEST_OK Emerald released the original starter and compacted the party")
        return
    end
    assert(deposited, "Deposit was not observed")
    if test_release then
        assert(release_prompt and release_result, "Expected to observe the release prompt and its resolution")
        assert(emu:read32(callback2) ~= storage_screen, "Expected to close the PC after the release prompt")
        assert(not find_starter(final.party) and #final.party == #initial.party - 1)
        local boxed = find_starter(final.storage)
        if confirm_release and not reject_release then
            assert(not boxed and #final.storage == #initial.storage, "Expected the released starter to be absent")
            print("TEST_OK Emerald confirmed a release and removed the starter")
        else
            assert(boxed and boxed.box == 1 and boxed.slot == 1 and #final.storage == #initial.storage + 1,
                "Expected the starter to remain in box 1, slot 1")
            if reject_release then
                assert(boxed.moves[1] == surf)
                print("TEST_OK Emerald blocked the release and the Surf user returned to the original slot")
            else
                print("TEST_OK Emerald cancelled a release and kept the starter")
            end
        end
        return
    end
    if move_between_boxes then
        assert(held, "The cursor pickup was not observed")
        local moved = assert(find_starter(final.storage), "Expected to place the original starter")
        assert(moved.box == 2 and moved.slot == 3, "Expected the starter in box 2, slot 3")
        assert(not find_starter(final.party))
        assert(#final.party == #initial.party - 1 and #final.storage == #initial.storage + 1)
        print("TEST_OK Emerald moved the same starter from box 1, slot 1 to box 2, slot 3")
        return
    end
    local returned = assert(find_starter(final.party), "Expected to withdraw the original starter")
    assert(returned.slot == 2 and returned.level == starter.level)
    assert(not find_starter(final.storage) and #final.storage == #initial.storage and #final.party == #initial.party)
    print("TEST_OK Emerald deposited and withdrew the same level-eight starter")
end)
