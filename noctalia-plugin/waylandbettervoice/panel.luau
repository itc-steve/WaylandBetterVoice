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
            width = command == "model" and 76 or 160, flexGrow = command == "model" and 0 or 1,
            contentAlign = "center", onClick = function()
                if command == "dictate" and action ~= "cancel" then panel.close() end
                wbv.command(command, action)
            end})
    end
    local function method(name, key)
        return button(name, "inject", key, idle or draft, status.inject_method == key and "primary" or "outline")
    end
    local copy = status.inject_method == "clipboard"
    local action = status.legacy and "Unavailable" or mode == "ready" and (copy and "Copy Draft" or "Paste Draft")
        or draft and (copy and "Finish & Copy" or "Finish & Paste") or mode == "finishing" and "Finishing…" or "Start Dictation"
    local hint = status.legacy and "Old daemon: pauses may type immediately. Update and restart WBV before dictating."
        or mode == "meeting" and "Right-click the bar waveform to copy new speech."
        or copy and "Super+Space to dictate. Press again to copy, then paste manually."
        or "Super+Space to dictate. Press again in a text field to paste."
    local muted = "on_surface/0.78"
    local outputs = {}
    for _, screen in ipairs(noctalia.outputs()) do table.insert(outputs, screen.name) end
    panel.render(ui.column({gap = 16, padding = 16}, {
        ui.column({gap = 8}, {
            ui.row({gap = 10}, {
                -- A stale Start label must never send a draft that a shortcut just started.
                button(action, "dictate", draft and "stop" or "start", not status.legacy and (idle or draft), "primary"),
                button("Discard", "dictate", "cancel", draft, draft and "destructive" or "outline"),
                button(mode == "meeting" and "End Meeting" or "Start Meeting", "meeting", "toggle", idle or mode == "meeting"),
            }),
            ui.label({text = hint, textAlign = "center", fontSize = 13, color = status.legacy and "error" or muted, maxLines = 2}),
        }),
        ui.column({gap = 8}, {
            ui.row({align = "center", justify = "space_between"}, {
                ui.label({text = "Text Delivery", fontWeight = "bold"}),
                ui.label({text = "Saved Automatically", fontSize = 13, color = muted}),
            }),
            ui.row({gap = 10}, {method("Native · Wtype", "wtype"), method("Electron · Ydotool", "ydotool"),
                method("Clipboard", "clipboard")}),
        }),
        ui.row({gap = 8, align = "center"}, {
            ui.column({gap = 2, flexGrow = 1}, {
                ui.label({text = "Speech Model", fontWeight = "bold"}),
                ui.label({text = (status.model_loaded and "Loaded" or "Unloaded") .. " · " .. (status.model or "Local Model"),
                    fontSize = 13, color = muted, maxWidth = 320, maxLines = 1}),
            }),
            button("Load", "model", "load", idle and not status.model_loaded),
            button("Unload", "model", "unload", idle and status.model_loaded == true),
        }),
        ui.separator({spacing = 0, color = "on_surface/0.16"}),
        ui.row({align = "center", gap = 10}, {
            ui.button({text = "Ribbon Settings", width = 160, variant = "outline", contentAlign = "center",
                tooltip = "Monitors: " .. table.concat(outputs, ", "), onClick = function() noctalia.openSettings() end}),
            ui.label({text = busy and "Working…" or error, color = busy and muted or "error", fontSize = 13,
                maxLines = 2, maxWidth = 240, textAlign = "center", flexGrow = 1}),
            ui.button({text = "Close", width = 76, variant = "outline", onClick = function() panel.close() end}),
        }),
    }))
end

function onOpen() opened = true; panel.setWantsSecondTicks(true); update() end
function onClose() opened = false end
noctalia.state.watch("status", update)
noctalia.state.watch("busy", update)
noctalia.state.watch("command_error", update)
