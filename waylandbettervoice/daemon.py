"""Daemon orchestrator: load model, IPC, continuous dictation. Meeting via lazy import."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Optional

from waylandbettervoice import audio, inject, ipc, state, stt
from waylandbettervoice.config import LOG_PATH, SOCKET_PATH, STATE_PATH, load_config, mkdirs

log = logging.getLogger("wbv.daemon")

_config: dict = {}
_capture: Optional[audio.Capture] = None
_capture_thread: Optional[threading.Thread] = None
_endpointer: Optional[audio.Endpointer] = None
_listening = threading.Event()  # continuous listen session active
_in_speech = False
_worker_busy = False
_mode_lock = threading.Lock()
# Serializes start/stop/cancel so a double-tapped hotkey cannot spawn two captures.
_session_lock = threading.RLock()
_drained = threading.Condition(_session_lock)
_draft: list[str] = []  # complete phrases, never provisional text
_preview = ""  # bounded IPC-only caption; don't write a running transcript to state.json
_ribbon = _confirmed_ribbon = ""
_decode_failed = False
_PREVIEW_INTERVAL = 1.2
_utt_q: queue.Queue = queue.Queue()
_pending_lock = threading.Lock()
_pending_utterances = 0
_worker_thread: Optional[threading.Thread] = None
_server: Optional[ipc.Server] = None
_quit_event = threading.Event()

# whisper hallucinates ("Thank you.") on pure silence — keep per-utterance gate
_SILENCE_RMS = 0.004
# Bumped on cancel; a worker that dequeued before the bump drops its in-flight result.
_cancel_seq = 0
# Persistent read_chunk() EOF while still listening means the capture process died.
# ~0.5 s of 20 ms frames (reads are faster once the pipe is closed) before failing.
_EOF_GRACE_READS = 25


def _setup_logging() -> None:
    mkdirs()
    root = logging.getLogger()
    if not root.handlers:
        root.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        # cap log growth: 5 × 2 MiB rotated files under DATA_DIR
        fh = logging.handlers.RotatingFileHandler(
            LOG_PATH, maxBytes=2 * 1024 * 1024, backupCount=4, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        root.addHandler(fh)
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        root.addHandler(sh)


def _notify(msg: str) -> None:
    if not _config.get("notify_on_error", True):
        return
    n = shutil.which("notify-send")
    if not n:
        return
    try:
        subprocess.run([n, "WaylandBetterVoice", msg], check=False, timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        pass


def _set_error(err: str) -> None:
    # Error persists in state until the next successful action clears it
    # (dictate start/stop/cancel, model load/unload, meeting stop all write error=None).
    log.error("%s", err)
    state.write_state(mode="error", error=err, level=0.0)
    _notify(err)


def _session_active() -> bool:
    return _listening.is_set()


def _refresh_listen_mode() -> None:
    """Pick listening|dictating|transcribing from speech + worker flags."""
    if not _listening.is_set():
        return
    with _mode_lock:
        if not _listening.is_set():
            return
        if _in_speech:
            mode = "dictating"
        elif _worker_busy:
            mode = "transcribing"
        else:
            mode = "listening"
        state.write_state(mode=mode, error=None)


def _enqueue_utterance(pcm: bytes, *, source: audio.Capture | None = None, provisional: bool = False) -> None:
    global _pending_utterances
    if not pcm:
        return
    # ponytail: flat RMS gate — whisper hallucinates on silence; promote to config if needed
    if audio.rms_level(pcm) < _SILENCE_RMS:
        log.info("discarding near-silent utterance (%d bytes)", len(pcm))
        return
    with _pending_lock:
        if source is not None and source is not _capture:
            return  # a reader that missed its join deadline belongs to an old session
        # Slow hardware skips previews rather than building up a second decode queue.
        if provisional and _pending_utterances:
            return
        _pending_utterances += 1
        _utt_q.put((_cancel_seq, pcm, provisional))


def _complete_utterance() -> None:
    global _pending_utterances
    with _pending_lock:
        if _pending_utterances <= 0:
            raise RuntimeError("utterance accounting underflow")
        _pending_utterances -= 1


def _pending_count() -> int:
    with _pending_lock:
        return _pending_utterances


def _make_endpointer() -> audio.Endpointer:
    # ponytail: VAD thresholds hardware-specific (Shure MV6 + EasyEffects) — retune in config.json
    return audio.Endpointer(
        silence_seconds=float(_config.get("silence_seconds", 0.8)),
        vad_start_level=float(_config.get("vad_start_level", 0.015)),
        vad_stop_level=float(_config.get("vad_stop_level", 0.008)),
        min_utterance_seconds=float(_config.get("min_utterance_seconds", 0.4)),
        preroll_seconds=float(_config.get("preroll_seconds", 0.3)),
        max_utterance_seconds=float(_config.get("dictation_max_seconds", 30)),
    )


def _caption(partial: str = "") -> str:
    text = " ".join(_draft)
    if partial:
        text = f"{text} {partial}".strip()
    return text if len(text) <= 160 else "…" + text[-159:]


def _decode_caption(pcm: bytes) -> tuple[str, str]:
    raw = stt.transcribe(pcm, dictation=True)
    text = inject.clean_dictation(raw)
    # Preserve paragraph breaks only when line-by-line cleanup agrees with delivery.
    lines = raw.splitlines()
    if len(lines) > 1:
        display = "\n".join(map(inject.clean_dictation, lines)).strip()
        if " ".join(display.split()) == text:
            return text, display
    return text, text


def _worker_loop() -> None:
    """One ordered decoder. Only an explicit stop may deliver the draft."""
    global _worker_busy, _preview, _decode_failed, _ribbon, _confirmed_ribbon
    while True:
        item = _utt_q.get()
        if item is None:
            break
        gen, pcm, provisional = item
        _worker_busy = True
        _refresh_listen_mode()
        try:
            text, display = _decode_caption(pcm)
        except Exception as exc:  # don't log audio or recognized text
            log.error("transcription failed (%s)", type(exc).__name__)
            text, display = None, ""
        with _drained:
            if gen == _cancel_seq:
                if text:
                    display = f"{_confirmed_ribbon} {display}".strip()
                    _ribbon = display if len(display) <= 8192 else "…" + display[-8191:]
                else:
                    _ribbon = _confirmed_ribbon
                if not provisional:
                    _confirmed_ribbon = _ribbon
                    if text is None:
                        _decode_failed = True
                    elif text:
                        _draft.append(text)
                _preview = _caption(text if provisional and text else "")
            del text, display
            _worker_busy = False
            _complete_utterance()
            _drained.notify_all()
            _refresh_listen_mode()


def _capture_loop(cap: audio.Capture, ep: audio.Endpointer) -> None:
    """Read PCM, endpoint by pause, enqueue utterances. Never blocks on STT."""
    global _in_speech
    max_min = float(_config.get("listen_max_minutes", 30))
    # A stalled PipeWire read must not defeat the listening time limit.
    timer = threading.Timer(max_min * 60, _auto_stop, args=(cap, None)) if max_min > 0 else None
    if timer:
        timer.start()
    empty_reads = 0
    next_preview = 0.0
    error = None
    try:
        while _listening.is_set() and cap is _capture:
            chunk = cap.read_chunk()
            if not _listening.is_set() or cap is not _capture:
                break
            if not chunk:
                # persistent EOF = capture process died; fail instead of spinning
                empty_reads += 1
                if empty_reads >= _EOF_GRACE_READS:
                    error = "capture stream ended unexpectedly"
                    break
                time.sleep(0.01)
                continue
            empty_reads = 0
            lvl = audio.rms_level(chunk)
            if cap is not _capture:
                break
            state.write_state(level=lvl)
            finished = ep.feed(lvl, chunk)
            if ep.in_speech != _in_speech:
                _in_speech = ep.in_speech
                next_preview = time.monotonic() + _PREVIEW_INTERVAL
                _refresh_listen_mode()
            if ep.in_speech and time.monotonic() >= next_preview:
                _enqueue_utterance(ep.preview(), source=cap, provisional=True)
                next_preview = time.monotonic() + _PREVIEW_INTERVAL
            for utt in finished:
                _enqueue_utterance(utt, source=cap)
    except Exception as e:  # noqa: BLE001
        log.exception("capture loop failed")
        error = f"capture error: {e}"
    finally:
        if timer:
            timer.cancel()
    if _listening.is_set() and cap is _capture:
        # Stop joins this thread, so hand off without taking the session lock here.
        threading.Thread(target=_auto_stop, args=(cap, error), name="wbv-auto-stop", daemon=True).start()


def _auto_stop(cap: audio.Capture, error: str | None) -> None:
    with _session_lock:
        if cap is _capture:
            dictate_stop(automatic=True, error=error)


def _stop_capture_hw() -> list[bytes]:
    """Stop pw-record + capture thread; return flushed utterances from endpointer."""
    global _capture, _capture_thread, _endpointer, _in_speech, _decode_failed
    _listening.clear()
    if _capture is not None:
        _capture.stop()
    thr = _capture_thread
    if thr is not None:
        thr.join(timeout=2.0)
    with _pending_lock:
        _capture = None
    _capture_thread = None
    ep = _endpointer
    _endpointer = None
    _in_speech = False
    if thr is not None and thr.is_alive():
        log.warning("capture thread did not stop; skipping unsafe flush")
        _decode_failed = True
        return []
    return ep.flush() if ep is not None else []


def _listen_busy_modes() -> frozenset[str]:
    return frozenset({"listening", "dictating", "transcribing", "finishing", "ready"})


def _focused_window() -> int | None:
    """Compare niri window IDs around the final decode; never refocus a window."""
    try:
        data = json.loads(subprocess.check_output(
            ["niri", "msg", "--json", "focused-window"], stderr=subprocess.DEVNULL, timeout=1
        ))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("id"), int):
        return data["id"]
    return None


def _model_unavailable_error() -> str:
    want = _config.get("model", "ggml-large-v3.bin")
    try:
        stt.resolve_model_path(want)
    except stt.ModelMissingError as e:
        return str(e)
    return f"model unloaded ({want}) — run: wbv model load"


def dictate_start(_args: dict | None = None) -> dict:
    global _capture, _capture_thread, _endpointer, _in_speech
    # IPC serves one thread per connection, so a double-tapped hotkey really does race
    # here. Without the lock both callers saw mode==idle and each spawned a pw-record,
    # leaving an orphan holding the mic open. Whole check-then-act must be atomic.
    with _session_lock:
        st = state.get_state()
        mode = st.get("mode")
        if mode == "ready":
            return {"ok": False, "error": "paste or discard the current draft first"}
        if mode in _listen_busy_modes() or _session_active():
            return {"mode": mode, "note": "already listening"}
        if mode == "meeting":
            return {"ok": False, "error": "meeting active — stop meeting first"}
        if not stt.is_model_loaded():
            return {"ok": False, "error": _model_unavailable_error()}

        ep = _make_endpointer()
        try:
            cap = audio.Capture()
            cap.start()
        except Exception as e:  # noqa: BLE001
            _set_error(f"failed to start capture: {e}")
            return {"ok": False, "error": str(e)}

        _endpointer = ep
        _capture = cap
        _in_speech = False
        _listening.set()
        state.write_state(mode="listening", error=None, level=0.0, last_text=st.get("last_text", ""))
        _capture_thread = threading.Thread(target=_capture_loop, args=(cap, ep), name="wbv-capture", daemon=True)
        _capture_thread.start()
        return {"mode": "listening"}


def _clear_draft() -> None:
    global _preview, _decode_failed, _ribbon, _confirmed_ribbon
    _draft.clear()
    _preview = _ribbon = _confirmed_ribbon = ""
    _decode_failed = False


def _wait_for_release(gen: int) -> str | None:
    """Called under _drained. Leave time for niri to process the physical release."""
    deadline = time.monotonic() + 3
    clear_since = None
    while gen == _cancel_seq and not _quit_event.is_set():
        try:
            held = inject.shortcut_held()
        except (OSError, ValueError):
            return "Cannot verify keyboard release. Draft kept; switch to Clipboard to copy it."
        now = time.monotonic()
        if held:
            clear_since = None
        elif clear_since is None:
            clear_since = now
        elif now - clear_since >= 0.05:
            return None
        if now >= deadline:
            return "Release Super, Space and other modifiers. Draft kept; press again to paste."
        _drained.wait(0.025)  # cancel can revoke the paste while a key is held
    return None


def dictate_stop(_args: dict | None = None, *, automatic: bool = False, error: str | None = None) -> dict:
    global _preview, _decode_failed, _ribbon
    with _drained:
        mode = state.get_state().get("mode")
        if mode == "finishing":
            return {"mode": mode, "note": "already finishing"}
        if not _session_active() and mode != "ready":
            return {"mode": mode, "note": "not listening"}
        gen = _cancel_seq
        with _mode_lock:
            _listening.clear()
            state.write_state(mode="finishing", level=0.0)
        method = str(_config.get("inject_method", "wtype"))
        guard = not automatic and method != "clipboard" and os.environ.get("NIRI_SOCKET")
        target = _focused_window() if guard else None
        for utt in _stop_capture_hw():
            _enqueue_utterance(utt)
        # Release the session lock while decoding so cancel can still revoke this paste.
        drained = _drained.wait_for(lambda: gen != _cancel_seq or not _pending_count(), timeout=60)
        if gen != _cancel_seq or _quit_event.is_set():
            return {"cancelled": True}
        _preview = _caption()
        _ribbon = _confirmed_ribbon
        delivered = {}
        if not drained:
            error = "Still transcribing. Check the draft before trying again."
        elif _decode_failed:
            error = "Some speech could not be transcribed. Check the draft before pasting."
            _decode_failed = False
        elif _draft and not automatic:
            if method in ("wtype", "ydotool"):
                error = _wait_for_release(gen)
                if gen != _cancel_seq or _quit_event.is_set():
                    return {"cancelled": True}
            if not error and guard and (target is None or _focused_window() != target):
                error = "Focus changed or unavailable. Focus the destination and try again."
            if not error:
                try:
                    inject.type_text(
                        " ".join(_draft), trailing_space=bool(_config.get("trailing_space", True)), method=method
                    )
                except Exception:  # never log a command containing the draft
                    error = "Could not insert or copy text. Draft retained; retry or discard."
                else:
                    delivered["last_text"] = _draft[-1]
                    _clear_draft()
        mode = "ready" if _draft or not drained else ("error" if error else "idle")
        state.write_state(mode=mode, level=0.0, error=error, **delivered)
        if error:
            log.error("%s", error)
            _notify(error)
            return {"ok": False, "error": error}
        return {"mode": mode}


def dictate_cancel(_args: dict | None = None) -> dict:
    global _cancel_seq
    with _drained:
        if state.get_state().get("mode") == "meeting":
            return {"ok": False, "error": "meeting active"}
        _stop_capture_hw()
        _cancel_seq += 1  # invalidate transcriptions the worker already dequeued
        _clear_draft()
        try:
            while True:
                item = _utt_q.get_nowait()
                if item is None:
                    _utt_q.put(None)
                    break
                _complete_utterance()
        except queue.Empty:
            pass
        _drained.notify_all()
        state.write_state(mode="idle", level=0.0, error=None)
        return {"mode": "idle", "cancelled": True}


def dictate_toggle(_args: dict | None = None) -> dict:
    # Never queue another mic start behind a slow injection holding the lock.
    if state.get_state().get("mode") == "finishing":
        return {"mode": "finishing"}
    # RLock: dictate_start/stop re-acquire it. Decide and act atomically so two
    # rapid toggles cannot both read "idle" and both start a capture.
    with _session_lock:
        st = state.get_state()
        mode = st.get("mode")
        if _session_active() or mode in _listen_busy_modes():
            return dictate_stop(_args)
        if mode == "meeting":
            return {"ok": False, "error": "meeting active"}
        return dictate_start(_args)


def _meeting_mod():
    """Lazy-import meeting module (agent B)."""
    # ponytail: lazy import so core daemon starts without meeting.py present
    import waylandbettervoice.meeting as m  # type: ignore
    return m


def _on_meeting_state(fields: dict) -> None:
    """Callback meeting module uses to push state updates."""
    state.write_state(**fields)


def meeting_start(_args: dict | None = None) -> dict:
    with _session_lock:
        st = state.get_state()
        if _session_active() or st.get("mode") in _listen_busy_modes():
            return {"ok": False, "error": "dictation active — stop first"}
        if not stt.is_model_loaded():
            return {"ok": False, "error": _model_unavailable_error()}
        try:
            mod = _meeting_mod()
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"meeting module unavailable: {e}"}
        try:
            result = mod.start(_config, _on_meeting_state)
            return result if isinstance(result, dict) else {"ok": True, "data": result}
        except Exception as e:  # noqa: BLE001
            log.exception("meeting.start failed")
            return {"ok": False, "error": str(e)}


def meeting_stop(_args: dict | None = None) -> dict:
    if state.get_state().get("mode") in _listen_busy_modes():
        return {"ok": False, "error": "dictation active"}
    try:
        mod = _meeting_mod()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"meeting module unavailable: {e}"}
    try:
        result = mod.stop()
    except Exception as e:  # noqa: BLE001
        log.exception("meeting.stop failed")
        _set_error(f"meeting stop failed: {e}")
        return {"ok": False, "error": str(e)}
    # The meeting's final callback already published idle/error. A new draft may have started since.
    return result


_meeting_copy_lock = threading.Lock()


def meeting_copy(_args: dict | None = None) -> dict:
    if not _meeting_copy_lock.acquire(blocking=False):
        return {"ok": False, "error": "Meeting copy already in progress"}
    try:
        copied = _meeting_mod().copy_new()
    except Exception:  # Never send clipboard exceptions through IPC or logs.
        return {"ok": False, "error": "Could not copy meeting speech to the clipboard"}
    finally:
        _meeting_copy_lock.release()
    if copied is None:
        return {"ok": False, "error": "No active meeting"}
    inject.notify_clipboard("Meeting speech copied to clipboard" if copied else "No new meeting speech yet")
    return {"ok": True}


def meeting_toggle(_args: dict | None = None) -> dict:
    try:
        mod = _meeting_mod()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"meeting module unavailable: {e}"}
    try:
        active = bool(mod.is_active())
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    if active:
        return meeting_stop(_args)
    return meeting_start(_args)


def cmd_status(_args: dict | None = None) -> dict:
    st = state.get_state()
    active = st.get("mode") in _listen_busy_modes()
    if _args and _args.get("ribbon") is True:
        st["preview"] = _ribbon if active else ""
        return ipc.ribbon_status(st)
    st["preview"] = _preview if active else ""
    return st


def cmd_load(_args: dict | None = None) -> dict:
    """Load the configured STT model while the daemon is idle."""
    with _session_lock:
        current = state.get_state()
        mode = current.get("mode")
        if _session_active() or mode in _listen_busy_modes() or mode == "meeting":
            return {"ok": False, "error": "stop dictation or meeting before loading the model"}
        if _pending_count() > 0:
            return {"ok": False, "error": "transcription still active — try again when idle"}
        if stt.is_model_loaded():
            return {"model_loaded": True, "note": "already loaded"}
        try:
            model = stt.load_model(_config)
            stt.install_model(model)
            del model
        except stt.ModelMissingError as e:
            message = str(e)
            log.error("%s", message)
            state.write_state(model_loaded=False, mode="error", error=message)
            _notify(message.splitlines()[0])
            return {"ok": False, "error": message}
        except Exception as e:  # noqa: BLE001
            message = f"model load failed: {e}"
            log.exception("model load failed")
            state.write_state(model_loaded=False, mode="error", error=message)
            _notify(message)
            return {"ok": False, "error": message}
        state.write_state(model_loaded=True, mode="idle", error=None)
        log.info("whisper model loaded")
        return {"model_loaded": True, "loaded": True}


def cmd_unload(_args: dict | None = None) -> dict:
    """Release the idle STT model's VRAM allocations."""
    with _session_lock:
        current = state.get_state()
        mode = current.get("mode")
        if _session_active() or mode in _listen_busy_modes() or mode == "meeting":
            return {"ok": False, "error": "stop dictation or meeting before unloading the model"}
        if _pending_count() > 0:
            return {"ok": False, "error": "transcription still active — try again when idle"}
        unloaded = stt.unload_model()
        if not unloaded:
            state.write_state(model_loaded=False)
            return {"model_loaded": False, "note": "already unloaded"}
        state.write_state(model_loaded=False, error=None)
        log.info("whisper model unloaded")
        return {"model_loaded": False, "unloaded": True}


def cmd_reload(_args: dict | None = None) -> dict:
    global _config
    _config = load_config()
    state.write_state(
        model=_config.get("model", "ggml-large-v3.bin"),
        inject_method=_config.get("inject_method", "wtype"),
    )
    return {
        "reloaded": True,
        "config": {
            k: _config[k]
            for k in (
                "model",
                "language",
                "n_threads",
                "beam_size",
                "silence_seconds",
                "vad_start_level",
                "vad_stop_level",
            )
            if k in _config
        },
    }


def cmd_quit(_args: dict | None = None) -> dict:
    with _session_lock:
        _quit_event.set()
        if _session_active():
            dictate_cancel()
        return {"quitting": True}


def _build_dispatch() -> dict:
    return {
        "dictate.toggle": dictate_toggle,
        "dictate.start": dictate_start,
        "dictate.stop": dictate_stop,
        "dictate.cancel": dictate_cancel,
        "meeting.toggle": meeting_toggle,
        "meeting.start": meeting_start,
        "meeting.stop": meeting_stop,
        "meeting.copy": meeting_copy,
        "status": cmd_status,
        "model.load": cmd_load,
        "model.unload": cmd_unload,
        "reload": cmd_reload,
        "quit": cmd_quit,
    }


def run() -> int:
    """Start daemon: mkdirs, load config+model, serve IPC until quit."""
    global _config, _server, _worker_thread
    _setup_logging()
    mkdirs()
    _config = load_config()
    log.info("waylandbettervoice daemon starting (socket=%s)", SOCKET_PATH)

    state.write_state(
        mode="idle",
        model=_config.get("model", "ggml-large-v3.bin"),
        model_loaded=False,
        inject_method=_config.get("inject_method", "wtype"),
        error=None,
        level=0.0,
        last_text="",
        meeting={"active": False, "file": None, "speakers": 0, "elapsed": 0},
    )

    cmd_load()  # failures stay visible in state; IPC still starts for status/retry/quit

    _worker_thread = threading.Thread(target=_worker_loop, name="wbv-stt-worker", daemon=True)
    _worker_thread.start()

    _server = ipc.Server(path=SOCKET_PATH, dispatch=_build_dispatch())
    _server.start()

    # systemd stop/logout sends SIGTERM. Default handling exits immediately and an
    # in-progress meeting loses its transcript (raw files only). Turn TERM/INT into
    # the normal shutdown path so the finally block can finalize the meeting.
    def _on_term(signum, _frame):
        log.info("signal %s — shutting down", signum)
        _quit_event.set()

    for _sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(_sig, _on_term)
        except (ValueError, OSError):  # not main thread / unsupported
            pass

    log.info("daemon ready")

    try:
        while not _quit_event.is_set():
            _quit_event.wait(0.5)
    except KeyboardInterrupt:
        log.info("KeyboardInterrupt — shutting down")
    finally:
        if _session_active():
            dictate_cancel()
        # Finalize an active meeting so transcript.md/json and mix.wav get written.
        try:
            _mod = sys.modules.get("waylandbettervoice.meeting")
            if _mod is not None and _mod.is_active():
                log.info("finalizing active meeting before shutdown")
                _mod.stop()
        except Exception:  # noqa: BLE001
            log.exception("meeting finalize on shutdown failed")
        # stop worker
        _utt_q.put(None)
        if _worker_thread is not None:
            _worker_thread.join(timeout=5.0)
            _worker_thread = None
        if _server is not None:
            _server.stop()
            _server = None
        try:
            STATE_PATH.unlink(missing_ok=True)
        except OSError as e:
            log.warning("could not remove stale state file %s: %s", STATE_PATH, e)
        log.info("daemon stopped")
    return 0
