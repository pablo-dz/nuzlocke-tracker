-- Enter the original award scripts on the reference Emerald ROM in test fixtures.
local save_block = 0x03005D8C
local flags_offset = 0x1270 + (0x860 >> 3)
local script_context = 0x03000E40
local script_status = 0x03000E38
local awards = {
    stone = {address = 0x08212F79, signature = string.char(
        0x29, 0xF0, 0x04, 0x29, 0x67, 0x08, 0x16, 0x5A, 0x40, 0x01, 0x00)},
    knuckle = {address = 0x081FC80F, signature = string.char(
        0x29, 0xF1, 0x04, 0x29, 0x68, 0x08, 0x17, 0x85, 0x40, 0x01, 0x00)},
}

local M = {}

function M.mask()
    local base = emu:read32(save_block)
    assert(base >= 0x02000000 and base + flags_offset + 2 <= 0x02040000)
    return (emu:read16(base + flags_offset) >> 7) & 0xFF
end

function M.idle()
    return emu:read8(script_status) == 2 and emu:read8(script_context + 1) == 0
end

function M.start(badge)
    local award = assert(awards[badge])
    assert(emu:readRange(award.address, #award.signature) == award.signature,
        "Expected the reference badge award script")
    assert(emu:read32(0x030022C4) == 0x08085E5D, "Expected the overworld callback")
    assert(emu:read32(script_context + 0x5C) == 0x081DB67C, "Unexpected script table")
    assert(M.idle(), "Expected the global script engine to be idle")
    -- The harness supplies the entry point; the game executes the award.
    emu:write32(script_context + 8, award.address)
    emu:write8(script_context + 1, 1)
    emu:write8(script_status, 0)
end

function M.verify_stone_story()
    local base = emu:read32(save_block)
    assert(emu:read16(base + 0x139C + (0x405A - 0x4000) * 2) == 1,
        "The game did not record the gym script's story state")
end

return M
