local M = {}
M.panelId = "itc-steve/waylandbettervoice:panel"
local labels = {idle = "Standby", listening = "Listening", dictating = "Recording",
    transcribing = "Transcribing", finishing = "Finishing…", ready = "Draft ready",
    meeting = "Meeting", error = "Check daemon"}
local methods = {wtype = true, ydotool = true, clipboard = true}

function M.recording(mode)
    return mode == "listening" or mode == "dictating" or mode == "transcribing"
end

function M.draft(mode)
    return M.recording(mode) or mode == "ready"
end

function M.ribbon(mode)
    return M.draft(mode) or mode == "finishing"
end

function M.previewEnabled()
    return noctalia.getConfig("show_indicator") == true and noctalia.getConfig("show_preview") == true
end

function M.caption(mode)
    return M.ribbon(mode) and M.previewEnabled()
end

function M.tail(text, limit)
    if type(text) ~= "string" or limit < 1 then return "" end
    text = text:gsub("\r\n?", "\n")
    local length = utf8.len(text)
    if not length then return "" end
    if length > limit then
        local start = utf8.offset(text, length - limit + 2)
        text = "…" .. text:sub(start)
    end
    -- Keep LF, replacing other C0/C1 controls and bidi overrides/isolates.
    text = text:gsub("[%z\1-\9\11-\31\127]", " "):gsub("\194[\128-\159]", " ")
    return (text:gsub("\226\128[\170-\174]", " "):gsub("\226\129[\166-\169]", " "))
end

local function number(value)
    if type(value) ~= "number" or value ~= value or math.abs(value) == math.huge then return 0 end
    return math.max(0, value)
end

function M.normalize(data)
    if type(data) ~= "table" or not labels[data.mode] then return nil end
    local meeting = type(data.meeting) == "table" and data.meeting or {}
    local legacy = type(data.preview) ~= "string"
    -- Never forward raw error messages, file paths or completed transcripts.
    return {
        mode = data.mode, level = math.min(1, number(data.level)),
        model = type(data.model) == "string" and string.match(data.model, "^[%w_.%-]+$") or "Local Model",
        model_loaded = data.model_loaded == true,
        inject_method = methods[data.inject_method] and data.inject_method or "wtype",
        elapsed = number(meeting.elapsed),
        legacy = legacy,
        preview = M.caption(data.mode) and M.tail(data.preview, 8192) or "",
        error = legacy and "Update and restart WBV." or type(data.error) == "string" and data.error ~= ""
            and "Check WBV status before retrying." or "",
    }
end

function M.status()
    return noctalia.state.get("status") or {mode = "offline", level = 0, elapsed = 0, error = ""}
end

function M.label(status)
    if status.mode == "meeting" then return "Meeting  " .. M.elapsed(status.elapsed) end
    if status.legacy then return M.recording(status.mode) and "Legacy · types on pause" or "Update and restart WBV" end
    return labels[status.mode] or "Offline"
end

function M.elapsed(seconds)
    local n = math.floor(number(seconds))
    return string.format("%02d:%02d", math.floor(n / 60), n % 60)
end

function M.busy(key)
    key = key or "busy"
    local deadline = noctalia.state.get(key)
    if type(deadline) == "number" and deadline > os.time() then return true end
    if deadline then noctalia.state.set(key, false) end
    return false
end

function M.command(command, action)
    local allowed = {dictate = {toggle = true, start = true, stop = true, cancel = true}, meeting = {toggle = true, start = true, stop = true, copy = true},
        model = {load = true, unload = true}, inject = methods}
    if not allowed[command] or not allowed[command][action] then return end
    -- Coalesce copy clicks without blocking End or releasing its lease.
    local copying = command == "meeting" and action == "copy"
    local lease = copying and "copy_busy" or "busy"
    if M.busy() or (copying and M.busy(lease)) then return end
    if command == "dictate" and action ~= "cancel" and M.status().legacy then
        noctalia.notifyError("WaylandBetterVoice", "Update and restart WBV.")
        return
    end
    -- CLI timeout is at most 180s; lease recovers callbacks lost during entry reload.
    noctalia.state.set(lease, os.time() + 185)
    noctalia.state.set("command_error", "")
    local function finish(result)
        noctalia.state.set(lease, false)
        if result.exitCode ~= 0 or result.timedOut then
            local error = copying and "Meeting copy failed — try again"
                or result.timedOut and "Command timed out; check status before retrying."
                or "wbv " .. command .. " " .. action .. " failed. Check the daemon and wbv CLI."
            if not copying or not M.busy() then noctalia.state.set("command_error", error) end
            noctalia.notifyError("WaylandBetterVoice", error)
        end
        -- Command stdout may contain dictated text; do not display, store, or log it.
    end
    if not noctalia.runAsync({"wbv", command, action}, finish, 60000) then
        finish({exitCode = 1})
    end
end

function M.wave(status, phase, tooltip)
    local compact = tooltip ~= nil
    local mode = status.mode
    local live = M.recording(mode)
    local muted = mode == "offline" or mode == "idle"
    local tint = {offline = "on_surface/0.4", idle = "#69afff", error = "error",
        ready = "#78e4d0", meeting = "#ff998f", finishing = "#b1bdff"}
    local bars = {}
    local span = compact and 2 or 4
    for i = -span, span do
        local crest = 1 - math.abs(i) / (span + 1)
        local ripple = (1 + math.cos(phase - i * 1.15)) / 2
        local amplitude = 0.55 * crest
        if live then
            amplitude = crest * (0.16 + 0.12 * ripple + math.min(1, status.level * 7) * (0.3 + 0.42 * ripple))
        elseif mode == "finishing" then
            amplitude = 0.1 + 0.42 * ripple
        end
        table.insert(bars, ui.box({width = compact and 2 or 3, radius = 2,
            height = 3 + amplitude * (compact and 14 or 20),
            fill = tint[mode] or (i < 0 and "#69afff" or "#89dbff"),
            opacity = muted and 0.8 or 0.6 + 0.4 * crest}))
    end
    return ui.row({gap = 2, height = compact and 18 or 24, align = "center", tooltip = tooltip}, bars)
end
return M
