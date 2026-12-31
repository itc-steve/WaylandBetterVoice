local wbv = require("./wbv.luau")

local function leftAction(mode)
    local choice = noctalia.getConfig("left_click")
    local idle = mode == "idle" or mode == "error"
    if choice == "controls" then return "Open controls", "controls" end
    -- A stale status must not turn an End click into a new recording.
    if choice == "meeting" then
        if idle then return "Start meeting", "meeting", "start" end
        if mode == "meeting" then return "End meeting", "meeting", "stop" end
    elseif choice == "dictate" then
        if idle then return "Start dictation", "dictate", "start" end
        if wbv.draft(mode) then return mode == "ready" and "Deliver draft" or "Finish dictation", "dictate", "stop" end
    end
end

function update()
    local status = wbv.status()
    local hint = leftAction(status.mode)
    local tooltip = wbv.label(status) .. (hint and " · Left-click: " .. hint or "")
    if status.mode == "meeting" then tooltip = tooltip .. " · Right-click: Copy new completed speech" end
    barWidget.render(wbv.wave(status, 0, tooltip))
end
noctalia.state.watch("status", update)

function onClick()
    local _, command, action = leftAction(wbv.status().mode)
    if command == "controls" then noctalia.togglePanel(wbv.panelId)
    elseif command then wbv.command(command, action) end
end
function onRightClick()
    if wbv.status().mode == "meeting" then wbv.command("meeting", "copy")
    else noctalia.togglePanel(wbv.panelId) end
end
function onMiddleClick() noctalia.togglePanel(wbv.panelId) end
