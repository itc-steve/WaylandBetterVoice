local wbv = require("./wbv.luau")
local placement = noctalia.getConfig("placement")
local accent = noctalia.getConfig("scroll_accent")
local width, core, body = 536, 112, 382
local compactHeight, reviewHeight = 26, 66
local scale = noctalia.getSetting("accessibility.ui_scale") or 1
local inset = 8 / scale -- Noctalia's viewport padding is not scaled with the controls.
local offset, extent, measuring = 0, 0, false
local status, caption, level
local phase, pending, reveal = 0, 0, 1
local expanded, reviewing, jump = false, false, 0

local function waveform()
    local bars = {}
    local gain = math.min(1, level * 7)
    for i = 1, 41 do
        local crest = (0.5 + 0.5 * math.sin(i * 0.49 - phase * 4 + math.sin(i * 0.65))) ^ 2
        local pulse = 0.65 + 0.35 * math.cos(i * 2.7 + phase * 5)
        bars[i] = ui.box({width = 2, height = 2 + (4 + 14 * gain) * crest * pulse, radius = 1,
            fill = crest > 0.6 and "#ffd49a" or "#ffab4d"})
    end
    return ui.row({key = "signal", height = 20, align = "center", gap = 2}, bars)
end

local function latest()
    reviewing, offset, jump = false, extent, jump + 1
    update()
end

local function draftRow(height, measure)
    local viewport = height + 2 * inset
    local length = math.max(32, reviewHeight ^ 2 / (reviewHeight + extent))
    local y = extent > 0 and (reviewHeight - length) * (offset / extent - 0.5) or 0
    return ui.row({height = viewport, translateY = -inset, align = "center"}, {
        ui.scroll({key = measure and "measure" or "draft", flexGrow = 1, translateX = 8, height = viewport,
            radius = 0, stickToBottom = true, scrollToBottomRev = jump,
            onScroll = measure and "onDraftMeasure" or "onDraftScroll"}, {
            ui.label({text = caption, fontSize = 16, color = "#ebf8ff", maxWidth = body - 14,
                textAlign = placement, opacity = 0.8 + 0.2 * reveal}),
        }),
        -- shortcut: a 15px block glyph lets drags through, replace when ui.scroll exposes thumb color.
        ui.label({key = "thumb", text = "█", fontFamily = "monospace", fontSize = 12,
            baseline = "inkCentered", color = accent, opacity = not measure and extent > 0 and 1 or 0,
            scaleX = 0.82, scaleY = length / 15, translateX = 2 - inset / 2, translateY = y}),
    })
end

local function render()
    local height = expanded and reviewHeight or compactHeight
    local header = {
        ui.box({width = 6, height = 6, radius = 3, fill = "#ffb85e"}),
        ui.label({text = string.upper(wbv.label(status)), fontSize = 12, fontWeight = "bold", color = "#ffc581"}),
        ui.spacer({flexGrow = 1}),
        waveform(),
    }
    if reviewing then
        table.insert(header, ui.row({key = "latest", onClick = latest, paddingH = 6, height = 22, align = "center", gap = 3}, {
            ui.glyph({name = "chevrons-down", size = 15, color = accent}),
            ui.label({text = "LATEST", fontSize = 11, fontWeight = "bold", color = "#d9f3ff"}),
        }))
    end
    local content = {ui.row({height = 22, align = "center", gap = 8, paddingH = 3}, header)}
    if caption then
        table.insert(content, ui.box({height = 1, fill = "#28516a"}))
        local rows = {draftRow(height)}
        -- Noctalia only reports offset changes. A clipped 1px viewport forces a fresh measurement.
        if measuring then table.insert(rows, draftRow(1, true)) end
        table.insert(content, ui.column({height = height, clip = true}, rows))
    end
    -- Paint the glass and rotor in the same fixed footprint. Only the text viewport scrolls.
    layer.render(ui.row({width = width, height = core, align = "center"}, {
        ui.image({path = "arc-frame.svg", width = width, height = expanded and 112 or 76, fit = "stretch"}),
        ui.row({width = width, height = core, translateX = -width, align = "center", gap = 12}, {
            ui.row({width = core, height = core, align = "center"}, {
                ui.image({path = "arc-core.png", width = core, height = core}),
                ui.image({path = "arc-rotor.png", width = core, height = core,
                    translateX = -core, rotation = phase * 180 / math.pi, opacity = 0.76 + 0.24 * math.min(1, level * 7)}),
            }),
            ui.column({width = body, gap = 3}, content),
        }),
    }))
end

function onDraftScroll(position, maximum)
    if not caption then return end
    measuring = false
    offset, extent = tonumber(position) / scale, tonumber(maximum) / scale
    if not expanded then
        -- This first measurement is for the compact viewport, before the glass expands.
        extent = math.max(0, extent - (reviewHeight - compactHeight))
        expanded = true
        noctalia.layer.configure("indicator", {clickThrough = false})
    end
    offset = math.min(offset, extent)
    reviewing = offset < extent - 1 / scale
    render()
end

function onDraftMeasure(_, maximum)
    if not measuring or not caption then return end
    local limit = math.max(0, tonumber(maximum) - (reviewHeight - 1) * scale)
    onDraftScroll(reviewing and offset * scale or limit, limit)
end

function update()
    local nextStatus = wbv.status()
    local mode = nextStatus.mode
    if not noctalia.getConfig("show_indicator") or not nextStatus.output or nextStatus.output == ""
        or nextStatus.output ~= layer.outputName()
        or not (wbv.draft(mode) or mode == "finishing" or mode == "meeting") then
        status, caption = nil, nil
        layer.setNeedsFrameTick(false)
        layer.render(ui.column({}, {}))
        return
    end
    local animate = wbv.recording(mode) or mode == "finishing"
    local text = wbv.caption(mode) and nextStatus.preview or ""
    -- A short correction can silently clamp the scroll offset. Recheck compact layout on shrink.
    if not status or (expanded and #text < #caption and #text <= 120) then
        expanded, reviewing, jump = false, false, jump + 1
        offset, extent, measuring = 0, 0, false
        noctalia.layer.configure("indicator", {clickThrough = true})
    elseif expanded and text ~= caption then
        measuring = reviewing or text:sub(1, #caption) ~= caption
    end
    if not status or not animate then level = nextStatus.level end
    status = nextStatus
    if not animate or expanded then reveal = 1 elseif text ~= caption then reveal = 0 end
    caption = text ~= "" and text or nil
    layer.setNeedsFrameTick(animate)
    render()
end

function onFrameTick(deltaMs)
    if not status or not (wbv.recording(status.mode) or status.mode == "finishing") then return end
    pending = pending + tonumber(deltaMs)
    if pending < 33 then return end
    level = status.level + (level - status.level) * math.exp(-pending / 100)
    phase = (phase + pending / 1050) % (2 * math.pi)
    reveal = math.min(1, reveal + pending / 150)
    pending = 0
    render()
end

noctalia.state.watch("status", update)
update()
