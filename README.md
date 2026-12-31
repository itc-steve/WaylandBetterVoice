<h1 align="center">
  <img src="./assets/logo.svg" width="120" height="120" alt=""><br>
  WaylandBetterVoice
</h1>

<p align="center">
  Local dictation and meeting transcription for niri on Wayland. Whisper runs on your GPU.
</p>

<p align="center">
  <a href="#requirements"><img alt="Arch Linux" src="https://img.shields.io/badge/Arch_Linux-1793D1?style=flat-square&logo=archlinux&logoColor=white"></a>
  <a href="#requirements"><img alt="niri" src="https://img.shields.io/badge/compositor-niri-7c5cff?style=flat-square"></a>
  <a href="#requirements"><img alt="NVIDIA Blackwell sm_120" src="https://img.shields.io/badge/CUDA-Blackwell_sm__120-76B900?style=flat-square&logo=nvidia&logoColor=white"></a>
  <a href="#privacy"><img alt="Offline" src="https://img.shields.io/badge/network-never-30a46c?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-blue?style=flat-square"></a>
</p>

<a id="use"></a>

## Quick controls

`Mod` is usually `Super` (the Windows key) in niri. The [keyboard shortcuts](packaging/niri-keybinds.kdl)
work without Noctalia. The waveform is part of the optional Noctalia bar widget.

| Task | Default control | What happens |
|---|---|---|
| [Dictate into an app](#dictation) | `Mod+Space` | Tap once and speak. Focus a text field, then tap again to insert the draft. |
| [Record a meeting](#meetings) | `Mod+Alt+Space` or **left-click** the waveform | Record your mic and system audio. Repeat to stop and save. |
| [Copy new meeting speech](#copy-new-meeting-speech) | **Right-click** the coral waveform | Copy only what's been transcribed since your last copy. Recording continues. |

**Middle-click** always opens controls. **Right-click** opens controls outside
a meeting. During a meeting it copies directly, without a menu.

[Install](#install) · [Upgrade](#upgrade) · [Troubleshooting](#troubleshooting) · [Privacy](#privacy) · [Release notes](CHANGELOG.md)

### Dictation

Speak at your own pace. The [Noctalia ribbon](#noctalia-v5-voice-ribbon) shows a
live draft that may change as you speak. **Pauses never type into your app.**
After the second `Super+Space`, release both keys and keep the field focused
until the text appears.

- **Draft ready** means the text hasn't been sent. Check the field and press
  `Super+Space` again. The 30-minute listening limit stops the mic without pasting.
- **Discard** cancels the draft without typing or copying it. You can also run
  `wbv dictate cancel`.
- **Clipboard** mode copies the draft on the second press. Paste it yourself.
  See [Text injection](#text-injection) for Electron apps and browser terminals.

### Meetings

Finish or discard your draft first. Press `Super+Alt+Space` to start a meeting.
The Noctalia waveform turns coral. Hover for elapsed time. There's no dictation
ribbon during a meeting.

Press the shortcut again to stop. Open `transcript.md` in
`~/.local/share/waylandbettervoice/meetings/<timestamp>/` for the conversation
with timestamps. The same folder holds `transcript.json` and the audio (`mix.wav`).
Your mic is labelled `Me`. Remote voices appear as `Speaker ?` unless you set up
[speaker labelling](#speaker-labelling).

### Copy new meeting speech

While recording, **right-click the waveform** or run `wbv meeting copy`.
When you see **Meeting speech copied to clipboard**, paste into your notes.

- **First copy:** all speech transcribed so far in this meeting, with speaker labels.
- **Later copies:** only lines completed since the last successful copy, even if
  you switch between the widget and the command.
- **No new meeting speech yet:** your clipboard hasn't changed. Wait and try
  again. Speech is transcribed in 12-second chunks by default.

If a copy fails, retry without losing your place. Copying never stops recording
or removes lines from the saved transcript.

---

## Requirements

**Tested on one setup only:** CachyOS (Arch Linux), niri and an NVIDIA RTX PRO
6000 Blackwell. The bundled CUDA build targets `sm_120` only. Other NVIDIA GPUs
need a [rebuild](#porting-to-other-hardware). AMD, Intel and CPU-only setups
aren't supported.

Automatic typing needs read access to keyboard devices in `/dev/input` to check
for held keys. If you don't have access, use `wbv inject clipboard` rather than
granting broad input permissions just for dictation.

<details>
<summary>Tested hardware and software versions</summary>

| | |
|---|---|
| **GPU** | NVIDIA **RTX PRO 6000 Blackwell** — compute capability **12.0 (`sm_120`)** |
| **OS** | CachyOS (Arch Linux), Python 3.14, system packages only — no venv, no pip |
| **Compositor** | niri 26.04, strict Wayland (no X11 fallback) |
| **Shell** | Optional Noctalia v5 plugin (API 52+, developed against 5.8.0) |
| **Audio** | PipeWire 1.6.12; `pipewire-audio` provides `pw-record` |
| **Delivery** | `wtype` for native apps, `ydotool` + `uinput` for Electron, or `wl-copy` for manual paste |

`python-pywhispercpp` is built with `CMAKE_CUDA_ARCHITECTURES=120` (`sm_120a`
kernels in the `pywhispercpp` 1.5.2 build).

</details>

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

<a id="upgrade-from-1x"></a>

## Upgrade

**Finish any meeting and insert or discard any pending draft before updating.**
Restarting the daemon loses unsent drafts. Until you restart, the 1.x daemon can
still type at each pause, even with the new plugin installed.

Update the CLI, daemon and plugin together. Run these commands from the repository
root. If the plugin directory is a symlink to this checkout, replace the first command with
`(cd packaging && makepkg --install)` to keep the link.

```bash
./packaging/install-local.sh
systemctl --user restart waylandbettervoice.service
wbv --version                              # wbv 2.1.0
systemctl --user is-active waylandbettervoice.service
noctalia msg config-reload                 # only if using Noctalia
```

- Keep your existing `wbv dictate toggle` binding, model files and `config.json`.
  `wbv dictate stop` now delivers the whole draft. Use `wbv dictate cancel` to discard it.
- The bundled **Noctalia plugin 2.4.0** requires API 52+. Right-click copies new
  speech during a meeting. Middle-click always opens controls.
- Left-click toggles meeting recording by default. To switch to dictation,
  middle-click the waveform and
  choose **Ribbon Settings → Left-click action on the bar waveform → Toggle dictation**.
- Archive any old Noctalia v4 QML directory separately. The v5 plugin does not
  import its `settings.json`.

**Updating on Arch:** Use a full system upgrade (`sudo pacman -Syu`), not a partial
Python or CUDA upgrade. Pacman does not rebuild these two local packages. After a
Python minor-version change, rebuild the vendored `sm_120` package first, then rerun
`packaging/install-local.sh`. Keep the vendored build when an AUR helper offers a
generic `python-pywhispercpp-cuda` update.

## Reference

<details>
<summary>Commands and model downloads</summary>

```bash
wbv dictate toggle      # or start / stop / cancel
wbv meeting toggle      # or start / stop
wbv meeting copy        # copy newly completed speech during recording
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

</details>

<details>
<summary>How dictation previews and focus checks work</summary>

Whisper updates the preview about every 1.2 seconds when available. A pause of
about 0.8 seconds or the final keypress commits a phrase to the draft. Local
cleanup removes extra spaces and hesitations like “um,” or “uh,”. Near-silent
audio is skipped to avoid inventing words.

Before typing, WBV waits up to three seconds for Space, Super, Ctrl, Shift and Alt
to be released. With niri IPC it also checks that the same window is focused
before and after final transcription. If either check fails, the draft stays ready.
WBV can't detect a different field in the same window or a focus change mid-typing.
You can cancel during final transcription. Restarting the daemon discards drafts.

</details>

### Personal vocabulary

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

### Speaker labelling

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

![Arc Core recording a one-line draft: Let’s move the design review to Friday.](assets/readme/arc-core.png)

To change what a left-click does, middle-click the waveform and open **Ribbon
Settings → Left-click action on the bar waveform**. Choose meetings (default),
dictation or controls. This doesn't change the keyboard shortcuts.

The **Arc Core** ribbon expands as you speak without taking keyboard focus.
Scroll up or drag the handle to review your draft. Click **Latest** to follow
new words again without pasting. A leading `…` means older text is outside the
preview, not missing from the draft.

Before screen sharing, turn off **Show live dictation text**. Hiding the ribbon
doesn't stop recording. See the [plugin guide](noctalia-plugin/waylandbettervoice/README.md)
for monitor placement, appearance and other settings.

## Privacy

- Dictation and transcription run offline. Only `wbv model download` contacts
  Hugging Face. Meeting audio and transcripts are saved locally.
- Drafts stay in memory. `wbv status --json` can show 160 characters of the draft
  and the last delivered phrase. The runtime state file also stores that phrase.
  **Redact status output before sharing.** The live ribbon can show up to 8,192
  characters without shortening the draft you insert.
- Clipboard managers may save or sync dictated text and meeting copies. Meeting
  copies don't show the conversation in notifications, status or terminal output.

## How it works

<details>
<summary>From keyboard shortcut to inserted text</summary>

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

</details>

## Configuration

Settings live in `~/.config/waylandbettervoice/config.json`. `wbv inject` saves
the delivery method and applies it immediately.

<details>
<summary>All settings and their defaults</summary>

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

</details>

### Text injection

Middle-click the waveform and choose **Text Delivery**, or run the matching command:

| Where you dictate | Choose | Command |
|---|---|---|
| Native Wayland apps (default) | **Native · Wtype** | `wbv inject wtype` |
| Electron apps and browser terminals | **Electron · Ydotool** | `wbv inject ydotool` |
| Any app where you prefer to paste manually | **Clipboard** | `wbv inject clipboard` |

**Avoid `wtype` in Electron apps and Chromium-based terminals.** They can misread
keystrokes, type numbers instead of letters or even submit a message. Use
**Clipboard** until you've set up `ydotool`.

Dictation inserts a single line. If typing fails, the draft exceeds 4,096 characters
(including the trailing space), or `ydotool` encounters non-ASCII text, WBV copies
the draft and notifies you to paste it manually. If copying fails too, the draft
stays ready for another try.

<details>
<summary>Set up ydotool on Arch</summary>

```bash
sudo pacman -S ydotool
systemctl --user enable --now ydotool
```

The Arch package ships both the `ydotool.service` user unit and the udev rule that makes
`/dev/uinput` group-`input` writable, so no manual `udevadm` or `modprobe` is normally
needed. Confirm you are in the `input` group with `id -nG | grep input`; if you are not,
run `sudo usermod -aG input "$USER"` and log out and back in.

Then select **Electron · Ydotool** or run `wbv inject ydotool`.

</details>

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

Some apps ignore the keymap `wtype` supplies. Switch to **Clipboard** or set up
**Electron · Ydotool**. See [Text injection](#text-injection).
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
<summary><b>Right-click opens controls instead of copying</b></summary>

Check that the waveform is coral. Copy only works during a meeting. If it's
coral and you still get controls, make sure the plugin, CLI and daemon all
support `wbv meeting copy`. Finish recording before updating or restarting.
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
