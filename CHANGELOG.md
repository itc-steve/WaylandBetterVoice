# Changelog

## 2.0.1 — Bar-only meeting indicator

- Meetings no longer show the Arc Core ribbon. The Noctalia bar waveform turns coral while recording. Hover for elapsed time or left-click again to end the meeting.
- Arc Core still shows dictation drafts. The ribbon setting is now called **Show dictation ribbon**.

## 2.0.0 — Draft-based dictation and Arc Core

### Breaking changes

- Pauses no longer type into the active window. Press `Super+Space` to start, focus the destination, then press again to deliver the entire draft. `wbv dictate stop` delivers it; `wbv dictate cancel` discards it. Automatic stops never type.
- The optional Noctalia plugin (2.3.0, API 52+) now toggles **meeting recording** on left-click by default. Right- or middle-click opens controls. Choose **Toggle dictation** in Ribbon settings to restore the old action.
- Automatic typing requires permission to check keyboard state. If WBV can't confirm key release, it keeps the draft. `wbv inject clipboard` lets you copy it without keyboard access.

### What's new

- Arc Core shows provisional captions and scrollable paragraphs. Drag the accent-colored handle to review a passage, then click **Latest** to resume following without changing keyboard focus.
- `wbv status --json --ribbon` returns up to 8,192 live draft characters without `last_text` or meeting paths. The standard JSON preview is limited to 160 characters. Neither limit truncates delivery.
- `vocabulary.txt` supplies optional spelling hints for dictation, not meetings. Edits apply without restarting.
- WBV checks window focus when niri IPC is available and keeps the draft for retry if focus changes before delivery. Dictation goes to typing tools through stdin. Drafts longer than 4,096 characters including the optional trailing space go to the clipboard for manual paste.

**Upgrade:** [Update the CLI, daemon and plugin together](README.md#upgrade-from-1x). Finish recordings and resolve any pending draft first. Restart WBV before using the shortcut; a running 1.x daemon can still type at each pause.

## 1.4.3 — Arch packaging and Blackwell CUDA

- Updated the CUDA package to `pywhispercpp` 1.5.2 (`whisper.cpp` 1.8.5). The build still targets Blackwell compute capability 12.0; the new backend emits `sm_120a` kernels.
- Fixed shared-library lookup so the Python extension finds its packaged Whisper libraries after the build directory is removed. It uses the system NVIDIA driver and CUDA runtime.
- Corrected the Arch audio dependency to `pipewire-audio`, which supplies `pw-record`. Dictation and meeting commands are unchanged.

**Upgrade:** Run a full Arch system upgrade before rebuilding the local packages. Rebuild the CUDA backend first when its source, the Python minor version, or a linked library ABI changes. Compatible driver updates normally need only a GPU transcription test.
