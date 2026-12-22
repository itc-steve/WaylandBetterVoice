<p align="center">
  <img src="./assets/readme/hero.svg" width="100%"
       alt="WaylandBetterVoice: Super+Space starts a local draft. Focus an app and press again to insert it.">
</p>

<p align="center">
  <a href="#requirements"><img alt="Arch Linux" src="https://img.shields.io/badge/Arch_Linux-1793D1?style=flat-square&logo=archlinux&logoColor=white"></a>
  <a href="#requirements"><img alt="niri" src="https://img.shields.io/badge/compositor-niri-7c5cff?style=flat-square"></a>
  <a href="#requirements"><img alt="NVIDIA Blackwell sm_120" src="https://img.shields.io/badge/CUDA-Blackwell_sm__120-76B900?style=flat-square&logo=nvidia&logoColor=white"></a>
  <a href="#privacy"><img alt="Offline" src="https://img.shields.io/badge/network-never-30a46c?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-blue?style=flat-square"></a>
</p>

**WaylandBetterVoice 2.0.1** is local dictation and meeting transcription for niri on
Wayland. Whisper runs on your GPU. The optional [Noctalia ribbon](#noctalia-v5-voice-ribbon)
shows a live draft without taking keyboard focus.

1. Press `Super+Space` and speak. **Pauses no longer type into the active window.**
2. Review your draft, then focus the text field where it belongs.
3. Press `Super+Space` again and release both keys to insert the draft. To discard it
   instead, choose **Discard** or run `wbv dictate cancel`.

Use `Super+Alt+Space` to record a meeting and save a transcript with optional speaker labels.

[Install](#install) · [Upgrade from 1.x](#upgrade-from-1x) · [Release notes](CHANGELOG.md) · [Privacy](#privacy)

---

<a id="requirements"></a>

## ⚠️ Built for one machine

This is **not** a general-purpose Linux dictation tool. It was written for, and is only
tested on, a single very specific setup:

| | |
|---|---|
| **GPU** | NVIDIA **RTX PRO 6000 Blackwell** — compute capability **12.0 (`sm_120`)** |
| **OS** | CachyOS (Arch Linux), Python 3.14, system packages only — no venv, no pip |
| **Compositor** | niri 26.04, strict Wayland (no X11 fallback) |
| **Shell** | Optional Noctalia v5 plugin (API 52+, developed against 5.8.0) |
| **Audio** | PipeWire 1.6.12; `pipewire-audio` provides `pw-record` |
| **Delivery** | `wtype` for native apps, `ydotool` + `uinput` for Electron, or `wl-copy` for manual paste |

Automatic typing also requires read access to the keyboard devices in `/dev/input`
to check for held keys. If that access is unavailable, use `wbv inject clipboard`
rather than granting broad input permissions just for dictation.

The critical constraint is the GPU. This depends on a **Blackwell-specific build of
`python-pywhispercpp` compiled with `CMAKE_CUDA_ARCHITECTURES=120`** — it contains
only kernels for this GPU (`sm_120a` in the `pywhispercpp` 1.5.2 build). On a
30-series, 40-series, or any pre-Blackwell card it will not run until you rebuild
the CUDA package for your own architecture. On AMD,
Intel, or CPU-only it will not run at all.

If you have different hardware you are welcome to fork it, but expect to change the
CUDA arch, the audio node resolution, and the VAD thresholds. See
[Porting](#porting-to-other-hardware).

---

## Install

Requires the Blackwell CUDA whisper build to exist first — the PKGBUILD is vendored in
[`packaging/python-pywhispercpp-cuda/`](packaging/python-pywhispercpp-cuda/) with build
instructions and the line to change for other GPUs.

```bash
git clone https://github.com/itc-steve/WaylandBetterVoice.git
cd WaylandBetterVoice/packaging
./install-local.sh          # --check first for a dry run
```

Then:

```bash
# 1. get a model (~2.9 GB for large-v3; small.en is 465 MB and much faster)
wbv model list
wbv model download large-v3

# 2. daemon — loads the model into VRAM at session start
systemctl --user enable --now waylandbettervoice.service

# 3. keybinds — the installer copies the snippet but never edits your config
#    add this line to ~/.config/niri/config.kdl yourself:
#      include "./cfg/waylandbettervoice.kdl"
niri validate

# 4. Noctalia v5 (optional) — the installer already copied the plugin
noctalia msg config-reload
noctalia msg plugins enable itc-steve/waylandbettervoice
```

If using Noctalia, add **`itc-steve/waylandbettervoice:mic`** in the bar editor.
For a path source or a manual plugin install, see the [plugin guide](noctalia-plugin/waylandbettervoice/README.md).
Run the installer as your desktop user. Models are downloaded only on request to
`~/.local/share/waylandbettervoice/models/`.

If you dictate into Electron apps (Termius, VS Code, Discord), see [Text injection](#text-injection)
before trying automatic typing.

## Upgrade from 1.x

**Finish any meeting and insert or discard any pending draft before updating.**
Restarting the daemon loses unsent drafts. Until you restart, the 1.x daemon can
still type at each pause, even with the new plugin installed.

For a standard installation, run these commands from the 2.0.1 checkout. If the
plugin directory is a symlink to this checkout, replace the first command with
`(cd packaging && makepkg --install)` to keep the link.

```bash
./packaging/install-local.sh
systemctl --user restart waylandbettervoice.service
wbv --version                              # wbv 2.0.1
systemctl --user is-active waylandbettervoice.service
noctalia msg config-reload                 # only if using Noctalia
```

- Keep your existing `wbv dictate toggle` binding, model files and `config.json`.
  `wbv dictate stop` now delivers the whole draft. Use `wbv dictate cancel` to discard it.
- The bundled **Noctalia plugin 2.3.1** requires API 52+. **Left-click now toggles
  meeting recording** by default. To restore dictation, right-click the waveform and
  choose **Ribbon settings → Left-click action on the bar waveform → Toggle dictation**.
- Archive any old Noctalia v4 QML directory separately. The v5 plugin does not
  import its `settings.json`.

**Updating on Arch:** Use a full system upgrade (`sudo pacman -Syu`), not a partial
Python or CUDA upgrade. Pacman does not rebuild these two local packages. After a
Python minor-version change, rebuild the vendored `sm_120` package first, then rerun
`packaging/install-local.sh`. Keep the vendored build when an AUR helper offers a
generic `python-pywhispercpp-cuda` update.

## Use

| Bind | Action |
|---|---|
| `Super+Space` | Start dictating → press again to stop and insert at the current focus. |
| `Super+Alt+Space` | Start / stop recording a meeting. |

Left-click the bar waveform to **start a meeting** and click again to end it.
The waveform turns coral while recording. Hover for elapsed time. Meetings never
open the Arc Core ribbon.

Right- or middle-click opens controls. Under **Ribbon settings → Left-click action
on the bar waveform**, you can switch to dictation or open controls instead.
The keyboard shortcuts are independent of this setting.

```bash
wbv dictate toggle      # or start / stop / cancel
wbv meeting toggle      # or start / stop
wbv inject wtype        # instant typing in native Wayland apps
wbv inject ydotool      # compatible typing in Electron apps
wbv inject clipboard    # copy the draft on finish; paste it yourself
wbv dictate cancel      # discard the whole draft without typing or copying it
wbv status --json       # includes private text; see Privacy
wbv model list          # what is downloaded, what is available
wbv model download <name>
wbv model load          # load configured STT model into VRAM
wbv model unload        # release STT model VRAM
```

Models come from [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)
on Hugging Face and are public, so no account is needed. If you hit a rate limit or want
to point the downloader at a gated repo, pass a token:

```bash
wbv model download large-v3 --token hf_xxx
# or export HF_TOKEN=hf_xxx, or just run: huggingface-cli login
```

The token is only ever sent to `huggingface.co` — it is stripped before following the
redirect to the CDN that actually serves the file.

### Dictation

Speak normally, without holding the key. During continuous speech, Whisper tries a
provisional caption about every 1.2 seconds, skipping updates if the decoder is busy.
A pause of about `0.8s` or the final keypress commits a phrase. Provisional words
can change; they're replaced, never appended twice. Local cleanup removes extra
whitespace, stray spaces before punctuation and comma-marked hesitations like
“um,” or “uh,”. It doesn't send anything to an AI service or rewrite your meaning.

Focus a text field **before the second press**, release both keys, and leave it
focused until insertion finishes. Before typing, WBV waits up to three seconds for
Space and both sides of Super, Ctrl, Shift and Alt to be up. If they're still held,
the draft stays ready for another press. If the daemon has a niri IPC socket, it
compares the focused window IDs before final decoding and after the release check.
A changed or unavailable ID leaves the draft ready for retry. This can't detect a
different field in the same window or a focus change mid-keystroke.

The listening time limit stops the mic **without pasting**. If a draft is held
(`ready`) after a timeout, capture problem or failed delivery, focus the destination
and press the shortcut to send it, or use **Discard** / `wbv dictate cancel`.
Cancellation also works during final transcription. Drafts live only in the daemon;
restarting it discards them. Without Noctalia, the same two presses still work.

Near-silent audio is discarded rather than transcribed, because whisper reliably
hallucinates phrases like *"Thank you."* when handed silence.

#### Personal vocabulary

Put preferred spellings in `~/.config/waylandbettervoice/vocabulary.txt` (next to
`config.json`), one word or phrase per line. For example:

```text
# Desktop
niri
Noctalia
PipeWire
```

The daemon reads this UTF-8 file for each dictation preview and final transcription.
Blank lines, `#` comment lines and duplicate entries are ignored. To test without
hints, temporarily rename the file and start a new draft. No restart is needed.
Meetings never use the file.

These are hints, not replacements. Keep the list short: large-v3 uses only the last
223 prompt tokens, and similar-sounding words can pick up the wrong spelling. Files
over 4096 characters, unreadable files and invalid UTF-8 are ignored. Don't include
secrets; Whisper can put a suggested term into the text it types.

### Meetings

A meeting records two streams: your microphone (always labelled `Me`) and system audio
— the one stream carrying every remote participant. Speaker embeddings split that stream
into `Speaker 1`, `Speaker 2`, and so on, so a five-person call does not collapse into a
single block of text.

Each meeting writes a folder to `~/.local/share/waylandbettervoice/meetings/<timestamp>/`:

| File | Contents |
|---|---|
| `transcript.md` | Readable — `## Speaker` headings, `[mm:ss]` stamps |
| `transcript.json` | `[{start, end, speaker, source, text}]` |
| `mix.wav` | Both streams mixed, 16 kHz mono |

The transcript is rewritten after every chunk, so an interrupted meeting still leaves a
usable file. Speaker labelling is optional — see [Speaker labelling](#speaker-labelling).
Without it everything still records, and remote speakers are `Speaker ?`.

#### Speaker labelling

Needs `python-sherpa-onnx` plus a speaker-embedding model. The daemon picks up the first
`*.onnx` found under `~/.local/share/waylandbettervoice/models/speaker/`:

```bash
sudo pacman -S python-sherpa-onnx

cd ~/.local/share/waylandbettervoice/models/speaker
curl -LO https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
systemctl --user restart waylandbettervoice
```

Set `meeting_diarization` to `false` to turn it off, or `meeting_speakers` to a known
participant count when auto-detection splits or merges people.

## Noctalia v5 voice ribbon

![Arc Core showing a one-line draft, then an expanded draft with the scroll handle and Latest control](assets/readme/arc-core.png)

The **Arc Core** ribbon expands as you speak. Scroll up or drag the handle to read
earlier paragraphs. New words won't move your place. Click **Latest** or scroll to
the bottom to follow new words again. **Latest** never inserts text.

The ribbon shows up to 8,192 characters. A leading `…` means earlier text has
scrolled out of the preview, not that it was deleted from the draft. The compact
ribbon is click-through. The expanded ribbon accepts pointer input without taking
keyboard focus.

In **Noctalia → Settings → Plugins → WaylandBetterVoice**, set **Monitor connector**
(e.g. `DP-1`, from `niri msg outputs`) or leave it blank to pin the ribbon to the
focused output when recording is detected. A missing named display won't redirect
captions to another screen. Choose **Left**, **Center** or **Right**, above a bottom
bar or below a top bar. These settings move the ribbon, not the paste destination.
**Arc Core scroll accent** colors the handle and the double chevron beside **Latest**.

Turn off **Show live dictation text** before screen sharing, or hide the entire
ribbon. Hiding the plugin does not stop recording. See the [plugin guide](noctalia-plugin/waylandbettervoice/README.md)
for configuration and offline checks.

## Privacy

Dictation and transcription make no network calls. The only network operation is an
explicit `wbv model download` from Hugging Face. The model runs on your GPU, audio never
leaves memory except as files you explicitly record, and there is no telemetry, account,
or cloud fallback. You can verify it with `ss -tunap | grep wbv` while dictating.

The running draft stays in memory. `wbv status --json` includes a bounded `preview`
(up to 160 characters) and, as before, the last delivered phrase in `last_text`.
When captions are enabled, the plugin requests `wbv status --json --ribbon` for the
latest 8,192 characters instead, without `last_text` or meeting paths. This display
limit does not shorten the draft you paste. The runtime state file includes `last_text`
but not the live preview. Don't share status output unredacted. Clipboard delivery
can also enter your clipboard history.

## How it works

```
Super+Space ──▶ wbv CLI ──▶ unix socket ──▶ daemon (model resident in VRAM)
                                               │
                                       pw-record capture
                                               │
                                   Speech detection + Whisper
                                               │
                                Draft in RAM ──┴──▶ Noctalia live preview
                                     │
                              second press ──▶ wtype/ydotool ──▶ focused window
```

Deliberate choices:

- **niri owns the hotkeys.** Binds call a CLI over a Unix socket. WBV does not
  grab keys or read the keyboard event stream. At insertion only, it uses read-only
  Linux key-state snapshots to check the shortcut and modifiers. If it cannot verify
  release, it keeps the draft. Switch to `wbv inject clipboard` to copy it manually.
- **The model is loaded once** and stays in VRAM for the whole session. Cold start is
  about 0.6s at login; after that, transcription of a sentence is ~0.2s.
- **One process, stdlib first.** No D-Bus, no socket activation, no venv. Audio capture
  is `pw-record`; injection is `wtype` (or `ydotool`); the only non-stdlib imports are
  numpy, pywhispercpp, and optionally sherpa-onnx.

## Configuration

Settings live in `~/.config/waylandbettervoice/config.json`. Missing keys use the
defaults below. `wbv inject` saves the delivery method and applies it immediately.

| Key | Default | Description |
|---|---|---|
| `model` | `ggml-large-v3.bin` | Model filename in the model directory |
| `language` | `en` | English only |
| `n_threads` | `8` | Decoder CPU threads |
| `beam_size` | `5` | Beam search width |
| `silence_seconds` | `0.8` | Pause that commits a phrase to the draft without inserting it |
| `vad_start_level` | `0.015` | RMS above which speech is considered started |
| `vad_stop_level` | `0.008` | RMS below which audio counts as silence |
| `min_utterance_seconds` | `0.4` | Shorter utterances are discarded |
| `preroll_seconds` | `0.3` | Audio kept before speech onset, so the first syllable survives |
| `dictation_max_seconds` | `30` | Cap on a single utterance |
| `listen_max_minutes` | `30` | Stop listening without pasting; keep the draft for review |
| `meeting_max_minutes` | `180` | Cap on one meeting |
| `meeting_chunk_seconds` | `12` | Meeting transcription window |
| `meeting_diarization` | `true` | Label remote speakers |
| `meeting_speakers` | `0` | Expected speaker count, `0` = auto |
| `trailing_space` | `true` | Append a space after each injection |
| `inject_method` | `wtype` | How text is typed — `wtype`, `ydotool`, or `clipboard`. See [Text injection](#text-injection) |
| `notify_on_error` | `true` | Desktop notification on failure |

The VAD thresholds are tuned for a Shure MV6 through an EasyEffects chain. A quieter or
hotter mic will want different numbers — that is the first thing to adjust if sentences
are cut short or never trigger.

### Text injection

`inject_method` picks how transcribed text reaches the focused window. Failed typing
falls back to the clipboard plus a notification. Drafts over 4096 characters (including
the optional space) also go to the clipboard to avoid a typing timeout. Paste those
manually. If copying fails too, the daemon keeps the draft for retry.

Dictation is inserted as a single line: line breaks and tabs become spaces, and other
control characters are removed so they cannot press Enter or move focus. Literal
backslash sequences such as `\n` stay literal. Meeting transcript formatting is unchanged.

| Method | Needs | Works in | Notes |
|---|---|---|---|
| `wtype` (default) | `wtype` | Native Wayland apps | No daemon, lowest latency. **Produces garbage in Electron apps** — see below |
| `ydotool` | `ydotool` + `ydotoold` running | Everything, including Electron | Kernel `uinput`; ASCII only. Non-ASCII text is copied for manual paste because its byte-to-keycode map cannot safely type UTF-8 |
| `clipboard` | `wl-clipboard` | Everything | Copies only; you paste manually |

**Why Electron apps get garbage with `wtype`.** `wtype` uses the Wayland
`virtual_keyboard` protocol: it uploads its own temporary keymap and then presses
keycodes in it. Electron/xterm.js apps (Termius, VS Code, Discord) ignore that keymap
and decode the raw keycodes against the *system* layout instead, so `Hello` arrives as
something like `22345`. `ydotool` goes through the kernel and produces real key events,
which every app reads correctly.

Chromium-based browser terminals can have the same problem, including Roamgate in
Brave: a wrong keycode can act like Enter and submit a message even without a newline
in the dictation. Use `wbv inject ydotool` for those too; removing line breaks alone
does not fix a misread keymap.

`ydotool` uses 1 ms key delays and holds instead of its 20 ms defaults for faster
insertion. If an app drops characters, these timings may need increasing.

To use `ydotool`:

```bash
sudo pacman -S ydotool
systemctl --user enable --now ydotool
```

The Arch package ships both the `ydotool.service` user unit and the udev rule that makes
`/dev/uinput` group-`input` writable, so no manual `udevadm` or `modprobe` is normally
needed. Confirm you are in the `input` group with `id -nG | grep input`; if you are not,
run `sudo usermod -aG input "$USER"` and log out and back in.

Then right- or middle-click the bar mic and choose **Electron · ydotool**. The mode
changes immediately and persists through `wbv inject`. To switch without the bar widget, run:

```bash
wbv inject ydotool   # Electron-compatible
wbv inject wtype     # instant native-app typing
```

## Troubleshooting

<details>
<summary><b>Nothing happens when I press the key</b></summary>

```bash
systemctl --user status waylandbettervoice
journalctl --user -u waylandbettervoice -n 50
```

Confirm the include line is in `~/.config/niri/config.kdl` and that `niri validate`
passes.
</details>

<details>
<summary><b>Text is not typed</b></summary>

If the ribbon says **Draft ready**, the draft has not been delivered. Focus the
field and press `Super+Space` again. If WBV can't verify key release, select
**Clipboard** or run `wbv inject clipboard`, then press `Super+Space` to copy.
If you see a clipboard notification, paste manually. Clipboard history may contain
older text, so check the result before sending.
</details>

<details>
<summary><b>Typing produces numbers or garbage (e.g. "Hello" becomes "22345")</b></summary>

You are typing into an Electron app — Termius, VS Code, Discord. They ignore the keymap
`wtype` uploads and decode its keycodes against the system layout. Switch to `ydotool`,
which uses the kernel and works everywhere. See [Text injection](#text-injection).

This is not a terminal emulation setting; changing the terminal type in the app will not
help, because the injection happens outside the SSH session entirely.
</details>

<details>
<summary><b>ydotool types nothing at all</b></summary>

```bash
systemctl --user status ydotool          # must be active
ls -l $XDG_RUNTIME_DIR/.ydotool_socket   # the daemon's socket must exist
ls -l /dev/uinput                        # must be root:input, mode 0660
id -nG | grep input                      # you must be in the input group
```

If `/dev/uinput` is missing, the module is not loaded: `sudo modprobe uinput`. If you
were just added to `input`, log out and back in.
</details>

<details>
<summary><b>The recording indicator never appears or never updates</b></summary>

Check daemon reachability, plugin enablement and the `mic` widget placement. Meetings
use only the bar waveform. For dictation, check **Show dictation ribbon** and the
monitor connector in plugin settings.
Offline validation and shell discovery:

```bash
noctalia plugins lint noctalia-plugin/waylandbettervoice
noctalia msg plugins list
wbv status --json
```

Status output can contain dictated text; do not share it without redaction.
</details>

<details>
<summary><b>Dictation returns nothing</b></summary>

Near-silent audio is discarded deliberately. Check the mic is not muted with
`wpctl status`, then lower `vad_start_level`.
</details>

<details>
<summary><b>Meeting recorded silence</b></summary>

System audio is captured from the sink that is actually playing, not the default sink —
a filter chain like EasyEffects re-routes streams, so the default sink is often silent.
Check which node was chosen:

```bash
journalctl --user -u waylandbettervoice | grep 'starting capture'
```
</details>

<details>
<summary><b>Every meeting speaker is "Speaker ?"</b></summary>

Speaker labelling needs `python-sherpa-onnx` and an embedding model in
`~/.local/share/waylandbettervoice/models/speaker/`. See
[Speaker labelling](#speaker-labelling). It is optional and everything else works
without it — check `journalctl --user -u waylandbettervoice | grep diarization` to see
which of the two is missing.
</details>

## Porting to other hardware

The machine-specific pieces, in the order you will hit them:

1. **CUDA architecture** — rebuild [`packaging/python-pywhispercpp-cuda`](packaging/python-pywhispercpp-cuda/) with your card's compute
   capability instead of `120`.
2. **VAD thresholds** — `vad_start_level` / `vad_stop_level` assume a specific mic and
   filter chain.
3. **Compositor binds** — `packaging/niri-keybinds.kdl` is niri syntax. Hyprland, Sway,
   and others need their own equivalent calling the same `wbv` commands.
4. **The overlay** is a Noctalia plugin. Without Noctalia the daemon works fine, you
   just lose the on-screen indicator.
5. **Injection** — `wtype` needs a compositor implementing `virtual_keyboard`. On a
   compositor without it (or under X11), use `inject_method: ydotool`, which only needs
   the kernel's `uinput`.

Nothing else is hardware-specific.

## Built on

- [whisper.cpp](https://github.com/ggerganov/whisper.cpp) via
  [pywhispercpp](https://github.com/Absadiki/pywhispercpp) — transcription
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) — optional speaker embeddings
- [PipeWire](https://pipewire.org), [wtype](https://github.com/atx/wtype),
  [ydotool](https://github.com/ReimuNotMoe/ydotool),
  [niri](https://github.com/YaLTeR/niri), and
  [Noctalia](https://github.com/noctalia-dev/noctalia)

## License

MIT — see [LICENSE](LICENSE).
