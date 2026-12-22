local wbv = require("./wbv.luau")
local polling, supportsRibbon = false, true
local pinned, visible
local interval = 1000
noctalia.setUpdateInterval(interval)

local function publish(status)
    local mode = status.mode
    local fast = wbv.recording(mode) or mode == "finishing"
    local delay = fast and 350 or 1000
    if delay ~= interval then
        interval = delay
        noctalia.setUpdateInterval(delay)
    end

    local show = noctalia.getConfig("show_indicator") and (fast or mode == "ready" or mode == "meeting")
    if show and pinned == nil then
        local output = noctalia.getConfig("monitor")
        if output == "" then output = noctalia.focusedOutputName() end
        -- Never pass reserved selectors or repick a different screen mid-session.
        pinned = output and output ~= "" and output ~= "all" and output ~= "focused" and output or false
        if pinned then
            local edge = noctalia.getConfig("edge")
            local side = noctalia.getConfig("placement")
            local anchors = {edge}
            local margins = {[edge] = noctalia.getConfig("gap")}
            if side ~= "center" then
                table.insert(anchors, side)
                margins[side] = 16
            end
            noctalia.layer.configure("indicator", {output = pinned, anchors = anchors, margins = margins})
        end
    elseif not show and mode ~= "offline" then
        pinned = nil
    end
    -- A transient CLI failure hides captions but must not redirect them on recovery.
    status.output = ""
    if show and pinned then
        for _, screen in ipairs(noctalia.outputs()) do
            if screen.name == pinned then status.output = pinned; break end
        end
    end
    if status.output == "" then status.preview = "" end
    noctalia.state.set("status", status)
    local want = status.output ~= ""
    if want ~= visible then
        visible = want
        if want then noctalia.layer.show("indicator") else noctalia.layer.hide("indicator") end
    end
end

local function poll(ribbon)
    local argv = {"wbv", "status", "--json"}
    if ribbon then table.insert(argv, "--ribbon") end
    local function finish(result)
        local complete = not result.timedOut and not result.stdoutTruncated and not result.stderrTruncated
        if ribbon and complete and result.exitCode == 2 then
            -- Older CLIs reject --ribbon in argparse. Retry once, still holding the poll lock.
            supportsRibbon = false
            return poll(false)
        end
        polling = false
        local status
        if complete and result.exitCode == 0 then
            local ok, data = pcall(noctalia.json.decode, result.stdout)
            if ok then status = wbv.normalize(data) end
        end
        publish(status or {mode = "offline", level = 0, elapsed = 0,
            error = "Daemon unreachable or invalid status. Check WBV."})
    end
    if not noctalia.runAsync(argv, finish) then finish({exitCode = 1}) end
end

function update()
    if polling then return end
    polling = true
    poll(supportsRibbon and wbv.previewEnabled())
end
