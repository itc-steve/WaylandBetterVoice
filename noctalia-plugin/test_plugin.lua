-- Run from repository root. Mock host only; no daemon, shell session or device.
local root = 'noctalia-plugin/waylandbettervoice/'
local values, queued, notices = {}, {}, {}
local fixture, interval, props, shown, ticks, tree, clickThrough
local accept, focused, output = true, 'DP-1', 'DP-1'
local config = {left_click = 'meeting', show_indicator = true, show_preview = true,
    monitor = '', placement = 'center', edge = 'top', gap = 12, scroll_accent = '#ffae56'}
noctalia = {
    state = {get = function(k) return values[k] end, set = function(k,v) values[k] = v end, watch = function() end},
    json = {decode = function() if fixture == 'bad' then error('invalid') end; return fixture end},
    getConfig = function(key) assert(config[key] ~= nil); return config[key] end,
    getSetting = function(key) assert(key == 'accessibility.ui_scale'); return 1 end,
    focusedOutputName = function() return focused end,
    outputs = function() return {{name = 'DP-1'}, {name = 'DP-2'}, {name = output}} end,
    openSettings = function() values.settings = true end,
    setUpdateInterval = function(ms) interval = ms end,
    runAsync = function(argv, cb, timeout)
        if not accept then return false end
        assert(type(argv) == 'table' and argv[1] == 'wbv')
        assert(#argv == 3 or (#argv == 4 and argv[2] == 'status' and argv[4] == '--ribbon'))
        table.insert(queued, {argv = argv, cb = cb, timeout = timeout})
        return true
    end,
    notifyError = function(_, body) table.insert(notices, body) end,
    togglePanel = function(id) values.panel = id end,
    layer = {
        configure = function(id,p)
            assert(id == 'indicator' and p.output ~= 'all')
            if p.output then props = p end
            if p.clickThrough ~= nil then clickThrough = p.clickThrough end
        end,
        show = function(id) assert(id == 'indicator' and props); shown = true end,
        hide = function(id) assert(id == 'indicator'); shown = false end,
    },
}
ui = setmetatable({}, {__index = function(_, kind)
    return function(p, children) return {kind = kind, props = p, children = children or {}} end
end})
local function render(t) tree = t end
layer = {render = render, setNeedsFrameTick = function(v) ticks = v end, outputName = function() return output end}
barWidget = {render = render}
panel = {render = render, close = function() values.closed = true; onClose() end, setWantsSecondTicks = function() end}
require = function(path) assert(path == './wbv.luau'); return dofile(root .. 'wbv.luau') end
local wbv = require('./wbv.luau')
local function lookup(prop, value, node)
    node = node or tree
    if node.props[prop] == value then return node end
    for _, child in ipairs(node.children) do
        local match = lookup(prop, value, child)
        if match then return match end
    end
end
local function find(text, node)
    local match = lookup('text', text, node)
    return match and match.props
end
assert(not wbv.normalize(nil) and not wbv.normalize({mode = 'bogus'}))
local s = wbv.normalize({mode = 'meeting', meeting = {elapsed = 125, path = '/private'}, level = 5,
    last_text = 'PRIVATE', preview = 'PRIVATE', error = '/private', model = '/private', inject_method = '/private'})
assert(s.level == 1 and s.elapsed == 125 and wbv.elapsed(125) == '02:05' and wbv.elapsed(-1) == '00:00')
assert(not s.last_text and not s.meeting and s.preview == '')
for _, v in pairs(s) do assert(v ~= '/private') end
assert(wbv.normalize({mode = 'idle', preview = '', meeting = 'bad', level = 'bad'}).elapsed == 0)
assert(wbv.normalize({mode = 'idle', preview = '', level = math.huge}).level == 0)
assert(wbv.tail('\255', 10) == '' and wbv.tail('a\r\n\nb\0\t', 10) == 'a\n\nb  ')
assert(wbv.normalize({mode = 'ready', preview = 'a' .. ('é'):rep(8192)}).preview == '…' .. ('é'):rep(8191))

values.busy = os.time() - 1
assert(not wbv.busy() and not values.busy)
wbv.command('dictate', 'toggle')
wbv.command('meeting', 'toggle')
assert(values.busy and #queued == 1)
queued[1].cb({exitCode = 1, stderr = 'PRIVATE'})
assert(not values.busy and not values.command_error:find('PRIVATE') and #notices == 1)
accept = false
wbv.command('inject', 'ydotool')
assert(not values.busy and #notices == 2)
accept = true
wbv.command('model', 'download')
assert(#queued == 1)
local function verify(command, action)
    local run = queued[#queued]
    assert(run.argv[2] == command and run.argv[3] == action and run.timeout == 60000)
    run.cb({exitCode = 0, stdout = 'PRIVATE'})
    assert(not values.busy and values.command_error == '')
end
for _, args in ipairs({{'dictate', 'toggle'}, {'dictate', 'cancel'}, {'meeting', 'toggle'},
    {'model', 'load'}, {'model', 'unload'}, {'inject', 'wtype'}, {'inject', 'ydotool'}, {'inject', 'clipboard'}}) do
    wbv.command(args[1], args[2]); verify(args[1], args[2])
end

dofile(root .. 'service.luau')
local poll = update
local function publish(data, result)
    fixture = data
    local count = #queued
    poll(); poll()
    local job = queued[#queued]
    assert(#queued == count + 1 and job.argv[2] == 'status' and job.argv[3] == '--json')
    assert((job.argv[4] == '--ribbon') == (config.show_indicator and config.show_preview))
    job.cb(result or {exitCode = 0, stdout = '{}'})
end
local active = {mode = 'listening', level = 0.13, preview = 'live', last_text = 'PRIVATE'}
publish(active)
assert(shown and props.output == 'DP-1' and props.anchors[1] == 'top' and #props.anchors == 1)
assert(props.margins.top == 12 and interval == 350)
focused = 'DP-2'
publish(active)
assert(values.status.output == 'DP-1')
dofile(root .. 'indicator.luau')
local ribbon = update
assert(ticks and clickThrough and find('LISTENING') and find('live').textAlign == 'center')
assert(not find('PRIVATE') and not values.status.last_text)
local function rotor() return lookup('path', 'arc-rotor.png').props end
local function viewport() return lookup('key', 'draft').props end
local function thumb() return lookup('key', 'thumb').props end
local function crest()
    local peak = 0
    for _, bar in ipairs(lookup('key', 'signal').children) do peak = math.max(peak, bar.props.height) end
    return peak
end
local high, angle = crest(), rotor().rotation
onFrameTick('66')
assert(rotor().rotation ~= angle and find('live').opacity > 0.8)
publish({mode = 'listening', level = 0, preview = 'changed'}); ribbon()
assert(find('changed').opacity == 0.8)
onFrameTick('300')
assert(crest() < high and find('changed').opacity == 1)
local paragraphs = ('This is a paragraph.\n\n'):rep(90) .. ('界'):rep(160)
local compact = viewport().height
publish({mode = 'dictating', preview = paragraphs}); ribbon()
assert(viewport().stickToBottom and viewport().onScroll == 'onDraftScroll' and find(paragraphs))
onDraftScroll('250', '250') -- host reports first overflow
assert(not clickThrough and viewport().height > compact and thumb().color == config.scroll_accent)
assert(thumb().opacity == 1 and not thumb().onClick)
local expanded, rev = viewport().height, viewport().scrollToBottomRev
local bottom = thumb().translateY
onDraftScroll('40', '218')
local middle = thumb().translateY
onDraftScroll('0', '218')
assert(thumb().translateY < middle and middle < bottom)
onDraftScroll('40', '218')
publish({mode = 'transcribing', preview = paragraphs .. ' New words'}); ribbon(); onFrameTick('66')
assert(find(paragraphs .. ' New words') and viewport().scrollToBottomRev == rev and find('LATEST'))
assert(lookup('key', 'measure').props.onScroll == 'onDraftMeasure')
onDraftMeasure('365', '365')
assert(thumb().translateY < middle and not lookup('onScroll', 'onDraftMeasure'))
local latest = lookup('key', 'latest').props
assert(not latest.border and not latest.fill and lookup('name', 'chevrons-down').props.color == config.scroll_accent)
assert(viewport().height == expanded and tree.props.height == 112 and tree.props.width == 536)
for _, path in ipairs({'arc-core.png', 'arc-rotor.png'}) do
    local icon = lookup('path', path).props
    assert(icon.width == 112 and icon.height == 112 and not icon.scale)
end
latest.onClick()
assert(not find('LATEST') and viewport().scrollToBottomRev == rev + 1 and thumb().translateY == bottom)
onDraftScroll('10', '260'); onDraftScroll('260', '260')
assert(not find('LATEST'))
local minLength = thumb().scaleY
publish({mode = 'ready', preview = paragraphs:sub(1, 150)}); ribbon()
onDraftMeasure('90', '90') -- silent clamp to a shorter draft
assert(thumb().scaleY > minLength and thumb().translateY > 0 and not find('LATEST'))
onDraftScroll('0', '25')
publish({mode = 'ready', preview = 'Short.'}); ribbon()
assert(clickThrough and not find('LATEST') and viewport().height == compact and find('Short.'))
assert(thumb().opacity == 0 and not lookup('onScroll', 'onDraftMeasure'))
for _, mode in ipairs({'transcribing', 'finishing', 'ready'}) do
    publish({mode = mode, preview = 'draft'}); ribbon()
    assert(shown and find('draft') and ticks == (mode ~= 'ready'))
end
config.show_preview = false
publish(active); ribbon()
assert(shown and ticks and clickThrough and values.status.preview == '' and not lookup('key', 'draft'))
config.show_preview = true
publish(active); ribbon()
assert(find('live'))
for _, result in ipairs({{exitCode = 1}, {exitCode = 0, timedOut = true}, {exitCode = 0, stdoutTruncated = true}}) do
    publish(active, result); ribbon(); onFrameTick('50')
    assert(not shown and not ticks and #tree.children == 0 and values.status.preview == '' and values.status.mode == 'offline')
end
publish('bad'); assert(values.status.mode == 'offline')
publish({mode = 'invalid'}); assert(values.status.mode == 'offline')
publish(active); ribbon(); assert(find('live') and values.status.output == 'DP-1')
config.show_indicator = false
publish(active); ribbon(); onFrameTick('50')
assert(not shown and not ticks and #tree.children == 0 and values.status.preview == '')
config.show_indicator = true
publish({mode = 'idle', preview = 'PRIVATE'})
assert(not shown and interval == 1000 and values.status.preview == '')
for _, invalid in ipairs({'all', 'focused'}) do
    config.monitor = invalid; publish(active)
    assert(not shown and values.status.preview == '')
    publish({mode = 'idle', preview = ''})
end
config.monitor, config.edge = 'HDMI-A-1', 'bottom'
for _, side in ipairs({'left', 'right'}) do
    config.placement = side
    output = 'DP-2'
    publish(active); dofile(root .. 'indicator.luau')
    assert(props.output == 'HDMI-A-1' and #tree.children == 0 and not ticks) -- no fallback
    assert(not shown and values.status.preview == '')
    assert(props.anchors[1] == 'bottom' and props.anchors[2] == side and props.margins.bottom == 12)
    output = 'HDMI-A-1'; publish(active); update()
    assert(shown and find('live').textAlign == side)
    output = 'DP-2'; update(); assert(#tree.children == 0) -- wrong layer instance
    output = 'HDMI-A-1'
    publish({mode = 'idle', preview = ''}); update(); assert(not shown and #tree.children == 0 and not ticks)
end
publish(active); update(); assert(shown and ticks)
publish({mode = 'meeting', meeting = {elapsed = 125}, preview = 'PRIVATE'}); update()
assert(not shown and not ticks and #tree.children == 0 and interval == 1000)
assert(values.status.output == '' and values.status.preview == '')

dofile(root .. 'widget.luau')
update(); assert(tree.children[1].props.fill == '#ff998f')
assert(tree.props.tooltip:find('Meeting  02:05') and tree.props.tooltip:find('End meeting'))
assert(tree.props.tooltip:find('Right-click: Copy new completed speech', 1, true))
local count, before = #queued, #notices
onRightClick(); onRightClick()
local copy = queued[#queued]
assert(#queued == count + 1 and table.concat(copy.argv, ' ') == 'wbv meeting copy' and copy.timeout == 60000)
assert(not values.panel and not wbv.busy())
onMiddleClick(); assert(values.panel == wbv.panelId and #queued == count + 1)
values.panel = nil
onClick(); assert(wbv.busy() and #queued == count + 2)
copy.cb({exitCode = 0, stdout = 'PRIVATE'})
assert(wbv.busy() and #notices == before)
onRightClick(); assert(#queued == count + 2 and not values.panel)
verify('meeting', 'stop')
config.left_click = 'controls'
onClick(); assert(values.panel == wbv.panelId and #queued == count + 2)
values.panel = nil
config.left_click = 'dictate'
update(); assert(tree.props.tooltip:find('Right-click: Copy', 1, true))
local failure = 'Meeting copy failed — try again'
onRightClick(); assert(#queued == count + 3 and not values.panel)
queued[#queued].cb({exitCode = 1, stdout = 'PRIVATE', stderr = 'DIAGNOSTIC'})
assert(#notices == before + 1 and notices[#notices] == failure and values.command_error == failure)
assert(not values.copy_busy)
accept = false
onRightClick()
assert(#notices == before + 2 and notices[#notices] == failure and not values.copy_busy)
accept = true
onRightClick(); assert(#queued == count + 4)
verify('meeting', 'copy')
assert(#notices == before + 2 and not values.copy_busy)
count = #queued
onClick(); assert(#queued == count) -- no dictation during a meeting
config.left_click = 'meeting'
for _, mode in ipairs({'listening', 'dictating', 'transcribing', 'ready', 'finishing', 'offline'}) do
    publish({mode = mode, preview = ''}); update()
    count = #queued; onClick(); assert(#queued == count and not tree.props.tooltip:find('Left-click', 1, true))
    onRightClick(); assert(#queued == count and values.panel == wbv.panelId and not tree.props.tooltip:find('Copy'))
    values.panel = nil
end
publish({mode = 'idle', preview = ''}); update()
assert(tree.props.tooltip:find('Start meeting'))
onClick(); verify('meeting', 'start')
config.left_click = 'controls'
count = #queued; onClick(); assert(#queued == count and values.panel == wbv.panelId)
values.panel = nil
config.left_click = 'dictate'
publish(active); onClick(); verify('dictate', 'stop')
publish({mode = 'ready', preview = 'draft'}); onClick(); verify('dictate', 'stop')
publish({mode = 'idle'}) -- legacy daemon has no preview
count = #queued; onClick(); assert(#queued == count and notices[#notices] == 'Update and restart WBV.')
publish({mode = 'idle', preview = ''}); update()
assert(tree.kind == 'row' and #tree.children == 5 and tree.children[1].props.fill == '#69afff')
for _, child in ipairs(tree.children) do assert(child.kind == 'box') end
onClick(); verify('dictate', 'start')
count = #queued; onRightClick(); assert(#queued == count and values.panel == wbv.panelId)
values.panel = nil; onMiddleClick(); assert(values.panel == wbv.panelId)
dofile(root .. 'panel.luau')
onOpen(); assert(find('Start Dictation', tree.children[1]).enabled and not find('Discard').enabled and find('Load').enabled)
assert(not find('WaylandBetterVoice') and not find('Standby'))
assert(find('Text Delivery') and find('Saved Automatically') and find('Speech Model'))
local first = find('Start Dictation')
for _, name in ipairs({'Discard', 'Start Meeting', 'Native · Wtype', 'Electron · Ydotool', 'Clipboard'}) do
    local item = find(name)
    assert(item.width == first.width and item.flexGrow == first.flexGrow and item.contentAlign == 'center')
end
assert(find('Ribbon Settings').tooltip:find('DP-1', 1, true))
find('Ribbon Settings').onClick(); assert(values.settings)
find('Start Dictation').onClick(); verify('dictate', 'start'); onOpen()
find('Load').onClick(); verify('model', 'load')
find('Clipboard').onClick(); verify('inject', 'clipboard')
find('Start Meeting').onClick(); verify('meeting', 'toggle')
publish(active); update()
assert(find('Finish & Paste').enabled and find('Discard').enabled and not find('Start Meeting').enabled and not find('live'))
find('Finish & Paste').onClick(); assert(values.closed); verify('dictate', 'stop')
publish({mode = 'finishing', preview = ''}); onOpen()
assert(not find('Finishing…').enabled and not find('Discard').enabled)
publish({mode = 'ready', preview = 'draft'}); update()
assert(find('Paste Draft').enabled and find('Discard').enabled)
publish({mode = 'ready', preview = 'draft', inject_method = 'clipboard'}); update()
assert(find('Copy Draft').enabled and not find('Paste Draft'))
find('Discard').onClick(); verify('dictate', 'cancel')
publish({mode = 'listening', preview = false}); update()
assert(find('Old daemon: pauses may type immediately. Update and restart WBV before dictating.'))
assert(not find('Unavailable').enabled and not find('Finish & Paste'))
assert(find('Discard').enabled and find('Update and restart WBV.'))
publish({mode = 'meeting'}); update(); assert(find('End Meeting').enabled)
publish({mode = 'meeting', preview = ''}); update()
assert(find('Right-click the bar waveform to copy new speech.').textAlign == 'center')
publish('bad'); update(); assert(not find('Start Dictation').enabled)
-- Legacy CLI fallback retries under the same lock and stays on three arguments until reload.
fixture = active
poll(); local rejected = queued[#queued]
assert(rejected.argv[4] == '--ribbon')
rejected.cb({exitCode = 2}); local retry = queued[#queued]
poll(); assert(queued[#queued] == retry and #retry.argv == 3)
retry.cb({exitCode = 0, stdout = '{}'}); assert(values.status.preview == 'live')
poll(); assert(#queued[#queued].argv == 3)
queued[#queued].cb({exitCode = 0, stdout = '{}', stderrTruncated = true})
assert(values.status.mode == 'offline')
print('plugin self-check: passed (commands, privacy, recovery, output pinning, placement, fixed core, scrollback, bar and controls)')
