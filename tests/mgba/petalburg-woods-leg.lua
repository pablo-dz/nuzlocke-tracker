-- Continue on foot from the south of Route 104 to the north exit of the woods.
local callback2, overworld = 0x030022C4, 0x08085E5D
local route_104, woods = 0x0013, 0x180B
local button = C.GBA_KEY
local route = {
    {39, 61}, {35, 61}, {35, 60}, {33, 60}, {33, 58}, {29, 58}, {29, 56},
    {27, 56}, {27, 49}, {26, 49}, {26, 47}, {25, 47}, {25, 42}, {15, 42},
    {15, 41}, {11, 41}, {11, 38},
}
local forest = {
    {17, 33}, {13, 33}, {13, 32}, {9, 32}, {9, 24}, {26, 24}, {26, 23},
    {27, 23}, {27, 16}, {7, 16}, {7, 9}, {12, 9}, {12, 6}, {15, 6}, {15, 5},
}

return function(dialogue_idle)
    local waypoint = 1
    local entered, finished
    local leg = {}

    function leg.input(frame, x, y, map)
        if finished then return end
        if emu:read32(callback2) ~= overworld or not dialogue_idle() then
            return frame % 16 < 3 and button.A or nil
        end
        if map ~= (entered and woods or route_104) then return end
        local path = entered and forest or route
        local target = path[waypoint]
        if not target then return button.UP end
        if x ~= target[1] then return x < target[1] and button.RIGHT or button.LEFT end
        if y ~= target[2] then return y < target[2] and button.DOWN or button.UP end
        waypoint = waypoint + 1
    end

    function leg.observe(frame, map, y)
        if not entered and map == woods then
            entered, waypoint = frame, 1
            print(string.format("Entered Petalburg Woods at frame %d", frame))
        elseif entered and not finished and map == route_104 and y < 38 and emu:read32(callback2) == overworld then
            finished = frame
        end
    end

    function leg.result()
        return finished, entered, waypoint
    end

    return leg
end
