
-- Minimal JSON encoder for tracker snapshots

local json = {}

local function quote(value)
    local escaped = value:gsub('[%z\1-\31\\"]', function(c)
        if c == '"' then
            return '\\"'
        elseif c == '\\' then
            return '\\\\'
        end

        return string.format("\\u%04X", c:byte())
    end)

    return '"' .. escaped .. '"'
end

local function is_array(value)
    local count = 0
    local max_index = 0

    for key in pairs(value) do
        if type(key) ~= "number"
            or key < 1
            or key % 1 ~= 0 then
            return false
        end

        count = count + 1
        max_index = math.max(max_index, key)
    end

    return count == max_index
end

function json.encode(value)
    local kind = type(value)

    if kind == "nil" then
        return "null"

    elseif kind == "boolean" then
        return tostring(value)

    elseif kind == "number" then
        return tostring(value)

    elseif kind == "string" then
        return quote(value)

    elseif kind == "table" then
        local parts = {}

        if is_array(value) then
            for _, item in ipairs(value) do
                parts[#parts + 1] = json.encode(item)
            end

            return "[" .. table.concat(parts, ",") .. "]"
        end

        local keys = {}

        for key in pairs(value) do
            keys[#keys + 1] = key
        end

        table.sort(keys)

        for _, key in ipairs(keys) do
            parts[#parts + 1] =
                quote(key) .. ":" .. json.encode(value[key])
        end

        return "{" .. table.concat(parts, ",") .. "}"
    end

    error("Unsupported JSON type: " .. kind)
end

return json
