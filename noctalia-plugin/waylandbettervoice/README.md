# WaylandBetterVoice — Noctalia v5 plugin

Plugin **2.4.0** ships with **WaylandBetterVoice 2.1.0**. It requires Noctalia plugin
API **52+** (tested on **v5.8.0**), `wbv` on Noctalia's PATH and the matching WBV
daemon. **Live text is visible by default**; turn off *Show live dictation text*
before sharing your screen.

**Upgrade the CLI, daemon and plugin together.** Stop old recordings before updating,
then restart the WBV daemon before using the key binding. If status lacks a string
`preview`, the plugin blocks dictation toggles, warns about legacy typing and still
allows Discard and End Meeting. An old daemon may still type on every pause through
external shortcuts; the plugin cannot intercept those.

## Install from repository

From the repository root, validate before copying:

```bash
noctalia plugins lint noctalia-plugin/waylandbettervoice
lua noctalia-plugin/test_plugin.lua
plugin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/noctalia/plugins/waylandbettervoice"
mkdir -p "$plugin_dir"
cp -r noctalia-plugin/waylandbettervoice/. "$plugin_dir/"
noctalia msg config-reload
noctalia msg plugins enable itc-steve/waylandbettervoice
noctalia msg plugins list
```

Do not merge into an old QML directory. Archive any old v4 user copy separately;
`settings.json` is not migrated. V5 settings live in Noctalia's configuration, not
inside the plugin directory. The package installer uses the same v5 data-home path.

Alternatively add a **path source** whose location is this repo's `noctalia-plugin`
directory (the directory containing `waylandbettervoice`):

```bash
noctalia msg plugins source add wbv-dev path "$PWD/noctalia-plugin"
noctalia msg config-reload
noctalia msg plugins enable itc-steve/waylandbettervoice
```

Choose copy **or** path source, not both. Add widget type
**`itc-steve/waylandbettervoice:mic`** using Noctalia's bar editor. Enabling alone does
not place a widget. Luau edits hot reload; manifest edits require config reload.

## Entries and controls

| Entry | Purpose |
|---|---|
| `itc-steve/waylandbettervoice:mic` | The waveform turns coral during meetings. Hover for elapsed time and click actions. Left-click starts or ends a meeting by default. Right-click copies new speech during a meeting and opens controls otherwise. Middle-click always opens controls. |
| `itc-steve/waylandbettervoice:panel` | Start Dictation, Finish & Paste, Paste Draft, Discard, meeting, text delivery and model controls. Dictation toggle closes controls first. |
| `itc-steve/waylandbettervoice:status` | Only entry polling `wbv status --json`; adds `--ribbon` when live captions are enabled. Shares display data in memory. |
| `itc-steve/waylandbettervoice:indicator` | Arc Core overlay with scrollable dictation captions. Never appears during meetings or takes keyboard focus. |

During a meeting, **right-click the waveform** to copy completed speech since the
last successful copy (or the meeting start). `wbv meeting copy` runs asynchronously
without stopping recording or starting another transcription. The daemon reports
success or no new speech. On failure, the widget shows one notification:
**Meeting copy failed — try again**.
Repeated clicks while copying are ignored, but **End Meeting** stays available.
This requires a CLI and daemon that support `wbv meeting copy`.

With the WBV niri bindings, **Super+Space** starts a draft. Pauses can update or
correct the preview but never type. Focus the destination and press **Super+Space**
again to finish and deliver the draft once using the selected method. The ribbon's
monitor does not select the destination. Keep the destination focused while finishing.
If the time limit or a failure leaves a *Draft ready*, check the destination before
pasting, or choose **Discard**. **Super+Alt+Space** toggles meeting capture.
The plugin does not install or inspect shortcuts.

Open controls directly:

```bash
noctalia msg panel-toggle itc-steve/waylandbettervoice:panel
```

Every action executes an argument array, never interpolated shell input. Cross-entry
busy state blocks overlapping UI commands except that copy holds its own lock; CLI/niri remain independent. Failed commands
produce a generic error notification and panel message; raw stdout/stderr are not logged.
Timeout does not mean recording stopped: check current state before retrying. Status
requests do not overlap; missing executable/daemon, failed or truncated status, malformed
JSON and invalid mode become offline until a later successful poll. No automatic model
load/download, daemon start/stop, transcript file reads or network requests.

## Reviewing a draft

The reactor stays at 112 × 112 logical pixels. Once a line overflows, the glass behind
the text expands within the same footprint. Scroll over the text or drag the handle
to read earlier paragraphs. New speech won't force you back to the bottom. Scroll to
the end or click **Latest** to resume following. **Arc Core scroll accent** changes
the handle and the double chevron beside Latest. Noctalia still handles dragging.

The compact ribbon is click-through. While expanded, the whole overlay rectangle
receives pointer events, including over the reactor. Keyboard focus stays with your
application; scrolling never delivers a draft. Turn off live text for status only.

## Ribbon settings and limits

Choose **Ribbon Settings** in controls, or the gear under **Settings → Plugins →
WaylandBetterVoice**. Settings reload the plugin; set the monitor before recording.

| Key | Default | Behavior |
|---|---|---|
| `left_click` | `meeting` | Left-click the bar waveform to start or end a meeting, toggle dictation (`dictate`), or open controls (`controls`). Meeting clicks leave dictation drafts untouched and vice versa. |
| `show_indicator` | true | Show the dictation ribbon. The bar and controls still work when off. |
| `show_preview` | true | Turn off for status only. The bar and controls never show dictated words. |
| `scroll_accent` | `#64d9ff` | Color of the scroll handle and Latest chevrons. |
| `monitor` | blank | Pin the focused output when the service first observes a session. For a fixed screen use the exact connector, e.g. `DP-1`. A missing connector gets no fallback. `all` and `focused` are reserved, not connector names. |
| `placement` | `center` | `left`, `center` or `right` anchors the ribbon and aligns its contents. |
| `edge` | `top` | Below the top bar or, with `bottom`, above the bottom bar. |
| `gap` | 12 | Extra logical pixels from that edge (0–200). Zone 0 respects reserved space without reserving more; add the bar height here if your bar floats without reserving space. |

The service checks status every second, or every 350 ms during dictation and
finishing. Local frame ticks animate the sampled level without spawning more
processes. `--ribbon` returns only display fields, including up to 8,192 Unicode
code points of `preview`. A leading `…` marks older text that has left the scrollback
window. The draft itself is not truncated. The display preserves paragraph breaks;
delivery still flattens whitespace for safe typing. An older CLI or daemon with
preview support falls back to at most 160 characters until upgraded and restarted.
Provisional words can change. Disabling captions clears the plugin preview; idle,
error, offline and meeting states also clear it. Noctalia can time out a command
after 60 seconds even if the daemon is still working. Hiding the ribbon or disabling
the plugin **does not stop recording or discard a draft**.

## Verify safely

```bash
lua noctalia-plugin/test_plugin.lua             # mocks only, no daemon
noctalia plugins lint noctalia-plugin/waylandbettervoice
python -m waylandbettervoice.selftest            # synthetic/mocked core checks
```

After installation, inspect enabled state/bar/control panel and shell health. Recording
and focus/injection tests require user consent and speech; offline checks do not prove
microphone capture, GPU transcription or typing into real apps. `wbv status --json`
contains private text: do not paste unredacted output into bug reports.

Official Noctalia v5.8.0 references:
[manifest](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/manifest/),
[entries](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/entries/),
[UI](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/declarative-ui/),
[runtime](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/).
