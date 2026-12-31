"""Type text into focused window via wtype/ydotool; clipboard fallback.

inject_method (config):
  wtype     — Wayland virtual_keyboard. Fast, no daemon, but uploads its own
              keymap, which Electron/xterm.js apps (Termius, VS Code) ignore —
              they decode the raw keycodes against the system layout and you
              get garbage like "22345" for "Hello". Fine for native terminals.
  ydotool   — kernel uinput, so every app sees ordinary key events. Needs
              ydotoold running and access to /dev/uinput. ASCII only; Unicode
              goes to the clipboard rather than its unsafe byte-to-keycode map.
  clipboard — wl-copy only; paste manually.
"""
from __future__ import annotations

import fcntl
import logging
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

log = logging.getLogger("wbv.inject")

# Linux input-event-codes.h: Space and both sides of Super, Ctrl, Shift and Alt.
_SPACE = 1 << 57
_SUPER = (1 << 125) | (1 << 126)
_SHORTCUT = _SPACE | _SUPER | sum(1 << key for key in (29, 97, 42, 54, 56, 100))
_EVIOCGKEY = 0x80104518  # linux/input.h EVIOCGKEY(16), first 128 bits on x86-64


def shortcut_held() -> bool:
    """Snapshot key state at delivery only. Never grab a keyboard or read its event stream."""
    supported = 0
    word_bits = 8 * struct.calcsize("L")
    for device in Path("/sys/class/input").glob("event[0-9]*"):
        words = (device / "device/capabilities/key").read_text().split()
        bits = sum(int(word, 16) << (i * word_bits) for i, word in enumerate(reversed(words)))
        if not bits & _SHORTCUT:
            continue
        supported |= bits
        with open(f"/dev/input/{device.name}", "rb", buffering=0) as keyboard:
            if int.from_bytes(fcntl.ioctl(keyboard, _EVIOCGKEY, bytes(16)), "little") & _SHORTCUT:
                return True
    if not (supported & _SUPER and supported & _SPACE):
        raise OSError("No keyboard with Super and Space available")
    return False


def _single_line(text: str) -> str:
    # Preserve word boundaries at whitespace, drop other control keys, then collapse spaces.
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", lambda m: " " if m[0].isspace() else "", text)
    return " ".join(text.split())


def clean_dictation(text: str) -> str:
    """Clean one recognition result, never rewrite the assembled draft."""
    s = re.sub(r" ([,.!?]+)(?= |$)", r"\1", _single_line(text))
    # Require a pause: bare 'um' is a word in several languages.
    return re.sub(r"(?:^[Uu][mh]|(?<= )u[mh]),(?: |$)", "", s).strip()


def type_text(text: str, trailing_space: bool = True, method: str = "wtype") -> None:
    """Deliver literal text or raise RuntimeError if clipboard fallback also fails."""
    s = _single_line(text or "")
    if not s:
        return
    if trailing_space:
        s += " "

    # Avoid a partial draft when per-key delays exhaust the typing timeout.
    if len(s) > 4096:
        _clipboard_fallback(s)
        return

    if method == "ydotool" and not s.isascii():
        log.warning("ydotool cannot safely type Unicode — using clipboard")
        _clipboard_fallback(s)
        return

    # Keep dictation out of argv; ydotool must never interpret literal \\n as Enter.
    args = {
        "wtype": ["-"],
        "ydotool": ["type", "--key-delay=1", "--key-hold=1", "--escape=0", "--file=-"],
    }.get(method)

    if args:
        exe = shutil.which(method)
        if exe:
            try:
                subprocess.run(
                    [exe, *args], input=s.encode("utf-8"), check=True, timeout=30,
                    # wtype decodes stdin according to LC_CTYPE, even for UTF-8 input.
                    env=os.environ | {"LC_ALL": "C.UTF-8"} if method == "wtype" else None,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return
            except (subprocess.SubprocessError, OSError, UnicodeError):
                log.warning("%s failed — falling back to clipboard", method)
        else:
            log.warning("%s not installed — falling back to clipboard", method)
    elif method != "clipboard":
        log.warning("unknown inject_method — using clipboard")

    # fallback: clipboard + notify (no synthetic Ctrl+V)
    _clipboard_fallback(s)


def copy_clipboard(s: str) -> None:
    """Send literal UTF-8 to the regular clipboard, without typing or notifying."""
    wl_copy = shutil.which("wl-copy")
    if wl_copy:
        try:
            subprocess.run(
                [wl_copy], input=s.encode("utf-8"), check=True, timeout=5,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (subprocess.SubprocessError, OSError, UnicodeError):
            wl_copy = None
    if not wl_copy:
        raise RuntimeError("Could not deliver dictation to the clipboard")


def notify_clipboard(message: str) -> None:
    try:
        notify = shutil.which("notify-send")
        if notify:
            subprocess.run([notify, "WaylandBetterVoice", message], check=False, timeout=5)
    except (subprocess.SubprocessError, OSError, UnicodeError):
        pass


def _clipboard_fallback(s: str) -> None:
    copy_clipboard(s)
    notify_clipboard("Transcription copied to clipboard — paste to insert")
