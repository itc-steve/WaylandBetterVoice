local wbv = require("./wbv.luau")
local opened = false

function update()
    if not opened then return end
    local status = wbv.status()
    local mode = status.mode
    local busy = wbv.busy()
    local idle = mode == "idle" or mode == "error"
    local draft = wbv.draft(mode)
    local error = noctalia.state.get("command_error")
    if not error or error == "" then error = status.error or "" end
    local function button(text, command, action, enabled, variant)
        return ui.button({text = text, variant = variant or "outline", enabled = enabled and not busy,
            onClick = function()
                if command == "dictate" and action ~= "cancel" then panel.close() end
                wbv.command(command, action)
            end})
    end
    local function method(name, key)
        return button(name, "inject", key, idle or draft, status.inject_method == key and "primary" or "outline")
    end
    local copy = status.inject_method == "clipboard"
    local action = status.legacy and "Unavailable" or mode == "ready" and (copy and "Copy draft" or "Paste draft")
        or draft and (copy and "Finish & copy" or "Finish & paste") or mode == "finishing" and "Finishing…" or "Start"
    local outputs = {}
    for _, screen in ipairs(noctalia.outputs()) do table.insert(outputs, screen.name) end
    panel.render(ui.column({gap = 12, padding = 14}, {
        ui.row({fill = "#0b203bea", border = "#79bcff66", borderWidth = 1, radius = 16, padding = 16, gap = 14, align = "center"}, {
            wbv.wave(status, 0),
            ui.column({gap = 3}, {
                ui.label({text = "WaylandBetterVoice", color = "#acd9ff", fontSize = 13}),
                ui.label({text = wbv.label(status), color = "#f1f8ff", fontWeight = "bold", fontSize = 20}),
            }),
        }),
        ui.row({gap = 8}, {
            -- A stale Start label must never send a draft that a shortcut just started.
            button(action, "dictate", draft and "stop" or "start", not status.legacy and (idle or draft), "primary"),
            button("Discard", "dictate", "cancel", draft, "destructive"),
            button(mode == "meeting" and "End meeting" or "Start meeting", "meeting", "toggle", idle or mode == "meeting"),
        }),
        ui.label({text = status.legacy and "Old daemon: pauses may type immediately. Update and restart WBV before dictating."
            or copy and "Super+Space starts dictation. Press again to copy, then paste manually."
            or "Super+Space starts dictation. Press again in the target field to paste. Pauses never type.", maxLines = 2}),
        ui.row({gap = 8, align = "center"}, {
            ui.label({text = (status.model or "Local model") .. (status.model_loaded and " · loaded" or " · unloaded"),
                maxWidth = 290, maxLines = 1, flexGrow = 1}),
            button("Load", "model", "load", idle and not status.model_loaded),
            button("Unload", "model", "unload", idle and status.model_loaded == true),
        }),
        ui.label({text = "Text delivery · saved immediately", fontWeight = "bold"}),
        ui.row({gap = 8}, {method("Native · wtype", "wtype"), method("Electron · ydotool", "ydotool"),
            method("Clipboard", "clipboard")}),
        ui.row({align = "center", gap = 8}, {
            ui.label({text = busy and "Working…" or error, color = busy and "on_surface" or "error", maxLines = 2, flexGrow = 1}),
            ui.button({text = "Ribbon settings", variant = "outline", tooltip = "Monitors: " .. table.concat(outputs, ", "),
                onClick = function() noctalia.openSettings() end}),
            ui.button({text = "Close", variant = "ghost", onClick = function() panel.close() end}),
        }),
    }))
end

function onOpen() opened = true; panel.setWantsSecondTicks(true); update() end
function onClose() opened = false end
noctalia.state.watch("status", update)
noctalia.state.watch("busy", update)
noctalia.state.watch("command_error", update)
