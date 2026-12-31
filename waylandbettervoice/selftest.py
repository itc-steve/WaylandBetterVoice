"""Assert-based selftest — no framework. `python -m waylandbettervoice.selftest`."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path


def test_config_merge() -> None:
    from waylandbettervoice import config as cfg

    # defaults present
    assert cfg.DEFAULTS["model"] == "ggml-large-v3.bin"
    assert cfg.DEFAULTS["language"] == "en"
    assert cfg.DEFAULTS["trailing_space"] is True
    assert cfg.SOCKET_PATH.name == "wbv.sock"
    assert cfg.STATE_PATH.name == "state.json"

    # merge: write a temp config, point CONFIG_PATH at it
    orig = cfg.CONFIG_PATH
    try:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.json"
            p.write_text(json.dumps({"n_threads": 3, "model": "ggml-small.bin"}), encoding="utf-8")
            cfg.CONFIG_PATH = p
            loaded = cfg.load_config()
            assert loaded["n_threads"] == 3
            assert loaded["model"] == "ggml-small.bin"
            # untouched keys keep defaults
            assert loaded["language"] == "en"
            assert loaded["beam_size"] == 5
            assert loaded["dictation_max_seconds"] == 30
            assert loaded["silence_seconds"] == 0.8
            assert loaded["listen_max_minutes"] == 30
            assert loaded["vad_start_level"] == 0.015
            assert loaded["preroll_seconds"] == 0.3
    finally:
        cfg.CONFIG_PATH = orig
    print("  config merge: ok")


def test_state_atomic() -> None:
    from waylandbettervoice import state as st

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "state.json"
        # reset module state-ish by writing known fields
        out = st.write_state(path=path, mode="idle", level=0.0, model_loaded=True, inject_method="ydotool", last_text="hi")
        assert path.is_file()
        assert not path.with_suffix(".tmp").exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["mode"] == "idle"
        assert data["model_loaded"] is True
        assert data["inject_method"] == "ydotool"
        assert data["last_text"] == "hi"
        assert "since" in data

        # level throttle: many rapid level-only updates should not always rewrite
        # (we only assert final level is stored + file still valid JSON)
        for i in range(20):
            st.write_state(path=path, level=i / 20.0)
        data2 = json.loads(path.read_text(encoding="utf-8"))
        assert 0.0 <= data2["level"] <= 1.0
        assert data2["mode"] == "idle"

        from unittest.mock import patch
        with patch.object(st.os, "replace", side_effect=OSError(28, "test full disk")), patch.object(st.log, "warning") as warn:
            st.write_state(path=path, mode="finishing")
            st.write_state(path=path, mode="ready")
            assert st.get_state()["mode"] == "ready" and warn.call_count == 1
        st.write_state(path=path, mode="idle")
        assert not path.with_suffix(".tmp").exists() and not st._write_failed
    print("  state atomic: ok")


def test_rms_level() -> None:
    import numpy as np
    from waylandbettervoice.audio import rms_level

    assert rms_level(b"") == 0.0
    silence = np.zeros(320, dtype=np.int16).tobytes()
    assert rms_level(silence) == 0.0
    loud = (np.ones(320, dtype=np.int16) * 16000).tobytes()
    lvl = rms_level(loud)
    assert 0.0 < lvl <= 1.0
    # full scale ~1.0
    full = (np.ones(320, dtype=np.int16) * 32767).tobytes()
    assert abs(rms_level(full) - 1.0) < 0.01
    print("  rms_level: ok")


def test_ipc_roundtrip() -> None:
    from waylandbettervoice.ipc import Server, send

    with tempfile.TemporaryDirectory() as td:
        sock = Path(td) / "test.sock"
        seen = {}

        def echo(args: dict) -> dict:
            seen["args"] = args
            return {"echo": args.get("x", None), "pong": True}

        def boom(args: dict) -> dict:
            raise RuntimeError("deliberate")

        srv = Server(path=sock, dispatch={
            "echo": echo,
            "boom": boom,
            "slow": lambda _a: (time.sleep(0.1) or {}),
            "status": lambda a: {"mode": "idle"},
        })
        srv.start()
        try:
            # give thread a moment
            for _ in range(50):
                if sock.exists():
                    break
                time.sleep(0.01)
            assert sock.exists(), "socket not created"
            # mode bits
            mode = os.stat(sock).st_mode & 0o777
            assert mode == 0o600, f"expected 0600 got {oct(mode)}"

            resp = send("echo", {"x": 42}, path=sock)
            assert resp["ok"] is True
            assert resp["data"]["echo"] == 42
            assert resp["data"]["pong"] is True
            assert seen["args"]["x"] == 42

            resp2 = send("status", path=sock)
            assert resp2["ok"] is True
            assert resp2["data"]["mode"] == "idle"

            resp3 = send("nope", path=sock)
            assert resp3["ok"] is False
            assert "unknown" in (resp3.get("error") or "")

            resp4 = send("boom", path=sock)
            assert resp4["ok"] is False
            assert "deliberate" in (resp4.get("error") or "")

            try:
                send("slow", path=sock, timeout=0.01)
                raise AssertionError("expected timeout")
            except TimeoutError as e:
                assert "timed out" in str(e)
        finally:
            srv.stop()

        # missing socket → clear ConnectionError
        try:
            send("status", path=sock)
            raise AssertionError("expected ConnectionError for missing socket")
        except ConnectionError as e:
            assert "daemon not running" in str(e)
    print("  ipc roundtrip: ok")


def _fake_chunk(level_rms: float) -> bytes:
    """Synthetic 20 ms int16 mono frame at approx RMS level (0..1)."""
    import numpy as np
    from waylandbettervoice.audio import CHUNK_BYTES

    n = CHUNK_BYTES // 2
    amp = int(max(0.0, min(1.0, level_rms)) * 32767)
    return (np.ones(n, dtype=np.int16) * amp).tobytes()


def test_endpointer_two_utterances() -> None:
    """silence → speech → silence → speech → silence yields exactly 2 utterances."""
    from waylandbettervoice.audio import CHUNK_BYTES, Endpointer, FRAME_SECONDS

    ep = Endpointer(
        silence_seconds=0.2,  # 10 frames
        vad_start_level=0.015,
        vad_stop_level=0.008,
        min_utterance_seconds=0.1,
        preroll_seconds=0.06,  # 3 frames
        max_utterance_seconds=30.0,
        start_hang_seconds=0.06,  # 3 frames
    )
    loud = _fake_chunk(0.05)
    quiet = _fake_chunk(0.0)
    assert len(loud) == CHUNK_BYTES

    outs: list[bytes] = []

    def feed_n(chunk: bytes, n: int, rms: float) -> None:
        for _ in range(n):
            outs.extend(ep.feed(rms, chunk))

    # lead-in silence
    feed_n(quiet, 10, 0.0)
    assert outs == []
    assert ep.in_speech is False

    # utterance 1: speech then silence to endpoint
    feed_n(loud, 20, 0.05)  # 400 ms speech (+ hang)
    assert ep.in_speech is True
    feed_n(quiet, 10, 0.0)  # 200 ms silence → end
    assert len(outs) == 1
    assert ep.in_speech is False

    # gap silence
    feed_n(quiet, 5, 0.0)
    assert len(outs) == 1

    # utterance 2
    feed_n(loud, 15, 0.05)
    assert ep.in_speech is True
    feed_n(quiet, 10, 0.0)
    assert len(outs) == 2
    assert ep.in_speech is False

    # each utterance includes preroll + speech; must be longer than min
    min_bytes = int(0.1 * 16000) * 2
    for i, utt in enumerate(outs):
        assert len(utt) >= min_bytes, f"utt {i} too short: {len(utt)}"
        # boundaries: multiple of frame size
        assert len(utt) % CHUNK_BYTES == 0

    # duration sanity: utt1 ~ preroll(if any before hang) + hang + speech + trailing silence frames
    # at least the 20 speech frames worth
    assert len(outs[0]) >= 20 * CHUNK_BYTES
    assert len(outs[1]) >= 15 * CHUNK_BYTES

    # flush idle → nothing
    assert ep.flush() == []
    print("  endpointer two utterances: ok")


def test_endpointer_short_blip_discarded() -> None:
    """Speech shorter than min_utterance_seconds is dropped."""
    from waylandbettervoice.audio import CHUNK_BYTES, Endpointer

    ep = Endpointer(
        silence_seconds=0.1,  # 5 frames
        vad_start_level=0.015,
        vad_stop_level=0.008,
        min_utterance_seconds=0.4,  # 20 frames
        preroll_seconds=0.04,
        max_utterance_seconds=30.0,
        start_hang_seconds=0.04,  # 2 frames
    )
    loud = _fake_chunk(0.05)
    quiet = _fake_chunk(0.0)
    outs: list[bytes] = []
    for _ in range(3):
        outs.extend(ep.feed(0.0, quiet))
    # 2 hang + 2 more speech frames = ~80 ms total speech body — under 0.4 s even with preroll
    for _ in range(4):
        outs.extend(ep.feed(0.05, loud))
    assert ep.in_speech is True
    for _ in range(5):
        outs.extend(ep.feed(0.0, quiet))
    assert outs == [], f"expected no utterances, got {len(outs)} lens={[len(o) for o in outs]}"
    assert ep.in_speech is False

    # now a long enough one must pass
    for _ in range(25):
        outs.extend(ep.feed(0.05, loud))
    for _ in range(5):
        outs.extend(ep.feed(0.0, quiet))
    assert len(outs) == 1
    assert len(outs[0]) % CHUNK_BYTES == 0
    print("  endpointer short blip: ok")


def test_endpointer_flush_in_progress() -> None:
    """flush() emits in-progress utterance when long enough."""
    from waylandbettervoice.audio import Endpointer

    ep = Endpointer(
        silence_seconds=2.0,
        vad_start_level=0.015,
        vad_stop_level=0.008,
        min_utterance_seconds=0.1,
        preroll_seconds=0.04,
        max_utterance_seconds=30.0,
        start_hang_seconds=0.04,
    )
    loud = _fake_chunk(0.05)
    for _ in range(15):
        assert ep.feed(0.05, loud) == []
    assert ep.in_speech is True
    flushed = ep.flush()
    assert len(flushed) == 1
    assert ep.in_speech is False
    # second flush empty
    assert ep.flush() == []
    print("  endpointer flush: ok")


def test_known_models_table() -> None:
    from waylandbettervoice.models import KNOWN_MODELS, resolve_known, short_name_for

    names = {m.name for m in KNOWN_MODELS}
    for required in ("tiny.en", "base.en", "small.en", "medium.en", "large-v3"):
        assert required in names, f"missing {required} in KNOWN_MODELS"
    for m in KNOWN_MODELS:
        assert m.size > 0
        assert m.filename.startswith("ggml-") and m.filename.endswith(".bin")
        assert resolve_known(m.name).filename == m.filename
        assert resolve_known(m.filename).name == m.name
    assert short_name_for("ggml-large-v3.bin") == "large-v3"
    print("  known models table: ok")


def test_model_download_atomic_part() -> None:
    """Fake download via local file:// — .part never left as final, atomic replace."""
    import io
    from waylandbettervoice import models as M

    # tiny.en catalog entry — forge a body of exact expected size
    m = M.resolve_known("tiny.en")
    body = b"W" * m.size

    with tempfile.TemporaryDirectory() as td:
        src_dir = Path(td) / "src"
        dest_dir = Path(td) / "dest"
        src_dir.mkdir()
        dest_dir.mkdir()
        src = src_dir / m.filename
        src.write_bytes(body)

        class _Resp:
            def __init__(self, data: bytes):
                self._data = data
                self._pos = 0
                self.headers = {"Content-Length": str(len(data))}

            def read(self, n: int = -1) -> bytes:
                if self._pos >= len(self._data):
                    return b""
                if n < 0:
                    chunk = self._data[self._pos :]
                    self._pos = len(self._data)
                    return chunk
                chunk = self._data[self._pos : self._pos + n]
                self._pos += len(chunk)
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(url: str):
            assert m.filename in url
            return _Resp(body)

        sink = io.StringIO()
        out = M.download(
            "tiny.en",
            directory=dest_dir,
            base_url="file:///fake",
            opener=opener,
            progress_stream=sink,
        )
        assert out == dest_dir / m.filename
        assert out.is_file()
        assert out.stat().st_size == m.size
        assert out.read_bytes() == body
        # no leftover .part
        assert not (dest_dir / (m.filename + ".part")).exists()
        # second call skips (no overwrite)
        out2 = M.download(
            "tiny.en",
            directory=dest_dir,
            base_url="file:///fake",
            opener=opener,
            progress_stream=sink,
        )
        assert out2 == out

        # interrupted mid-write leaves no final file and cleans .part
        dest2 = Path(td) / "dest2"
        dest2.mkdir()

        class _BoomResp(_Resp):
            def read(self, n: int = -1) -> bytes:
                raise KeyboardInterrupt

        try:
            M.download(
                "tiny.en",
                directory=dest2,
                base_url="file:///fake",
                opener=lambda url: _BoomResp(body),
                progress_stream=sink,
            )
            raise AssertionError("expected KeyboardInterrupt")
        except KeyboardInterrupt:
            pass
        assert not (dest2 / m.filename).exists()
        assert not (dest2 / (m.filename + ".part")).exists()
    print("  model download atomic: ok")


def test_xdg_path_resolution() -> None:
    """DATA/CONFIG honour XDG_* env; runtime under XDG_RUNTIME_DIR."""
    import importlib
    import waylandbettervoice.config as cfg

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        data = base / "data"
        conf = base / "conf"
        run = base / "run"
        env = {
            "XDG_DATA_HOME": str(data),
            "XDG_CONFIG_HOME": str(conf),
            "XDG_RUNTIME_DIR": str(run),
        }
        old = {k: os.environ.get(k) for k in env}
        try:
            os.environ.update(env)
            importlib.reload(cfg)
            assert cfg.DATA_DIR == data / "waylandbettervoice"
            assert cfg.MODEL_DIR == data / "waylandbettervoice" / "models"
            assert cfg.CONFIG_PATH == conf / "waylandbettervoice" / "config.json"
            assert cfg.VOCABULARY_PATH == conf / "waylandbettervoice" / "vocabulary.txt"
            assert cfg.RUNTIME_DIR == run / "waylandbettervoice"
            assert cfg.SOCKET_PATH == run / "waylandbettervoice" / "wbv.sock"
            assert cfg.LOG_PATH == data / "waylandbettervoice" / "wbv.log"
            cfg.mkdirs()
            assert cfg.MODEL_DIR.is_dir()
            assert cfg.SPEAKER_MODEL_DIR.is_dir()
            assert cfg.MEETING_DIR.is_dir()
            assert cfg.CONFIG_DIR.is_dir()
            assert cfg.RUNTIME_DIR.is_dir()
            for private_dir in (cfg.RUNTIME_DIR, cfg.DATA_DIR, cfg.MODEL_DIR, cfg.MEETING_DIR, cfg.CONFIG_DIR):
                assert os.stat(private_dir).st_mode & 0o777 == 0o700, private_dir
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            importlib.reload(cfg)
    print("  xdg path resolution: ok")


def test_model_missing_error_message() -> None:
    """stt.resolve_model_path names the exact download command."""
    import importlib
    import waylandbettervoice.config as cfg
    from waylandbettervoice import stt

    with tempfile.TemporaryDirectory() as td:
        data = Path(td) / "data"
        old = os.environ.get("XDG_DATA_HOME")
        try:
            os.environ["XDG_DATA_HOME"] = str(data)
            importlib.reload(cfg)
            importlib.reload(stt)
            try:
                stt.resolve_model_path("ggml-large-v3.bin")
                raise AssertionError("expected ModelMissingError")
            except stt.ModelMissingError as e:
                msg = str(e)
                assert "wbv model download large-v3" in msg, msg
                assert "ggml-large-v3.bin" in msg
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old
            importlib.reload(cfg)
            importlib.reload(stt)
    print("  model missing error: ok")



def test_hf_token_resolution_order() -> None:
    """explicit arg > HF_TOKEN > HUGGING_FACE_HUB_TOKEN > cli login token file."""
    import tempfile
    from waylandbettervoice import models as M

    saved = {k: os.environ.get(k) for k in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_HOME")}
    try:
        for k in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
            os.environ.pop(k, None)
        home = tempfile.mkdtemp()
        os.environ["HF_HOME"] = home

        assert M.read_token() is None, "no token anywhere should give None"
        assert M.read_token("  ") is None, "whitespace-only token must be ignored"
        assert M.read_token("explicit") == "explicit"

        os.environ["HF_TOKEN"] = "env"
        assert M.read_token() == "env"
        assert M.read_token("explicit") == "explicit", "explicit must beat env"

        del os.environ["HF_TOKEN"]
        os.environ["HUGGING_FACE_HUB_TOKEN"] = "hub"
        assert M.read_token() == "hub"

        del os.environ["HUGGING_FACE_HUB_TOKEN"]
        Path(home, "token").write_text("fromfile\n", encoding="utf-8")
        assert M.read_token() == "fromfile", "should read huggingface-cli token file"
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("  hf token resolution order: ok")


def test_hf_token_not_leaked_on_redirect() -> None:
    """HF redirects downloads to a CDN; the token must not follow it there."""
    import urllib.request
    from waylandbettervoice import models as M

    handler = M._TokenSafeRedirectHandler()
    req = urllib.request.Request("https://huggingface.co/r/resolve/main/f.bin")
    req.add_header("Authorization", "Bearer SECRET")

    class _FP:
        def read(self, *a):
            return b""

        def close(self):
            pass

    def auth_of(r):
        if r is None:
            return None
        return {k.lower(): v for k, v in r.headers.items()}.get("authorization")

    same = handler.redirect_request(req, _FP(), 302, "Found", {}, "https://huggingface.co/other.bin")
    assert auth_of(same) == "Bearer SECRET", "token should survive same-host redirect"

    for foreign in (
        "https://cdn-lfs-us-1.hf.co/repos/a/b.bin",
        "https://evil.example.com/steal",
    ):
        away = handler.redirect_request(req, _FP(), 302, "Found", {}, foreign)
        assert auth_of(away) is None, f"token leaked to {foreign}"
    print("  hf token not leaked on redirect: ok")


def test_injection_never_types_control_keys() -> None:
    """Dictation is literal single-line text, never Enter/Tab/Escape/Backspace."""
    import subprocess
    from unittest.mock import patch
    from waylandbettervoice import inject

    cases = [
        ("hello", "hello"),
        ("first\nsecond\r\nthird\rfourth\tlast\n", "first second third fourth last"),
        ("  repeated   spaces  ", "repeated spaces"),
        ("one\v two\fthree\u0085four\u2028five\u2029six", "one two three four five six"),
        ("safe\x00\x08\x1b\x7f\x80 text", "safe text"),
        (r"--flag C:\new\test \n \t \x0a", r"--flag C:\new\test \n \t \x0a"),
        (None, ""),
        ("", ""),
        (" \r\n\t\x00\x08\x1b\x7f", ""),
    ]
    for method in ("wtype", "ydotool", "clipboard"):
        for trailing_space in (False, True):
            for text, expected in cases:
                with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
                    inject.subprocess, "run"
                ) as run:
                    inject.type_text(text, trailing_space=trailing_space, method=method)
                if not expected:
                    run.assert_not_called()
                    continue
                expected += " " if trailing_space else ""
                if method == "clipboard":
                    assert run.call_args_list[0].args[0] == ["wl-copy"]
                    assert run.call_args_list[0].kwargs["input"] == expected.encode()
                else:
                    argv = run.call_args.args[0]
                    assert run.call_args.kwargs["input"] == expected.encode()
                    if method == "ydotool":
                        assert "--escape=0" in argv, "ydotool must not decode literal \\n as Enter"
                        assert "--key-delay=1" in argv and "--key-hold=1" in argv
                    assert run.call_count == 1

    # ydotool's byte-indexed ASCII map cannot safely type UTF-8. Preserve it via clipboard.
    with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
        inject.subprocess, "run"
    ) as run:
        inject.type_text("Café — it's fine.", method="ydotool")
    assert run.call_args_list[0].args[0] == ["wl-copy"]
    assert run.call_args_list[0].kwargs["input"] == "Café — it's fine. ".encode()

    with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
        inject.subprocess, "run"
    ) as run:
        inject.type_text("Café — it's fine.", trailing_space=False, method="wtype")
    assert run.call_args.args[0] == ["wtype", "-"]
    assert run.call_args.kwargs["input"] == "Café — it's fine.".encode()

    for method in ("wtype", "ydotool"):
        for failure in (subprocess.CalledProcessError(1, method), subprocess.TimeoutExpired(method, 30), OSError()):
            with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
                inject.subprocess, "run", side_effect=[failure, None, None]
            ) as run:
                inject.type_text("first\nsecond\tlast\n", method=method)
            assert run.call_args_list[1].args[0] == ["wl-copy"]
            assert run.call_args_list[1].kwargs["input"] == b"first second last "
    print("  literal single-line injection: ok")


def test_inject_mode_command_persists_and_reloads() -> None:
    """CLI mode switch preserves config and reloads a running daemon."""
    import contextlib
    import io
    from unittest.mock import call, patch
    from waylandbettervoice import config as cfg
    from waylandbettervoice.__main__ import main as cli_main

    original_config_path = cfg.CONFIG_PATH
    original_state_path = cfg.STATE_PATH
    try:
        with tempfile.TemporaryDirectory() as td:
            cfg.CONFIG_PATH = Path(td) / "config.json"
            cfg.STATE_PATH = Path(td) / "state.json"
            cfg.save_config({"n_threads": 3, "inject_method": "wtype"})

            cfg.STATE_PATH.write_text("{}", encoding="utf-8")
            with patch("waylandbettervoice.__main__.ipc.send", side_effect=[{"ok": True}, {"ok": True}]) as send, contextlib.redirect_stdout(io.StringIO()):
                assert cli_main(["inject", "ydotool"]) == 0
            assert send.call_args_list == [call("status"), call("reload")]
            saved = json.loads(cfg.CONFIG_PATH.read_text(encoding="utf-8"))
            assert saved["inject_method"] == "ydotool"
            assert saved["n_threads"] == 3

            cfg.STATE_PATH.unlink()
            with patch("waylandbettervoice.__main__.ipc.send") as send, contextlib.redirect_stdout(io.StringIO()):
                assert cli_main(["inject", "clipboard"]) == 0
            send.assert_not_called()
            assert json.loads(cfg.CONFIG_PATH.read_text(encoding="utf-8"))["inject_method"] == "clipboard"

            cfg.save_config({"inject_method": "wtype"})
            cfg.STATE_PATH.write_text("{}", encoding="utf-8")
            with patch("waylandbettervoice.__main__.ipc.send", side_effect=ConnectionError), contextlib.redirect_stderr(io.StringIO()):
                assert cli_main(["inject", "ydotool"]) == 1
            assert json.loads(cfg.CONFIG_PATH.read_text(encoding="utf-8"))["inject_method"] == "wtype"

            broken = '{"n_threads": 3,'
            cfg.CONFIG_PATH.write_text(broken, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                assert cli_main(["inject", "ydotool"]) == 1
            assert cfg.CONFIG_PATH.read_text(encoding="utf-8") == broken

            cfg.STATE_PATH.unlink()
            cfg.CONFIG_PATH.write_text("{}", encoding="utf-8")
            with patch("waylandbettervoice.config.save_config", side_effect=OSError("read-only")), contextlib.redirect_stderr(io.StringIO()):
                assert cli_main(["inject", "ydotool"]) == 1
    finally:
        cfg.CONFIG_PATH = original_config_path
        cfg.STATE_PATH = original_state_path
    print("  inject mode command: ok")


def test_dictation_vocabulary() -> None:
    """Edits apply at the next pause; meetings never inherit a dictation prompt."""
    from unittest.mock import patch
    from waylandbettervoice import meeting, stt

    pcm = _fake_chunk(0.05)
    with tempfile.TemporaryDirectory() as td, patch.object(
        stt, "VOCABULARY_PATH", Path(td) / "vocabulary.txt"
    ), patch.object(stt, "_model") as model, patch.object(stt.log, "warning") as warning:
        model.transcribe.return_value = []
        path = stt.VOCABULARY_PATH
        stt.transcribe(pcm, dictation=True)
        path.write_text("\ufeff # Tools\n niri \n\nC#\nniri\nCafé Linux\n", encoding="utf-8")
        stt.transcribe(pcm, dictation=True)
        meeting._transcribe(pcm)
        path.write_text("PipeWire\n", encoding="utf-8")
        stt.transcribe(pcm, dictation=True)
        path.unlink()
        stt.transcribe(pcm, dictation=True)
        assert [c.kwargs["initial_prompt"] for c in model.transcribe.call_args_list] == [
            "", "niri, C#, Café Linux.", "", "PipeWire.", ""
        ]
        warning.assert_not_called()
        for data in (b"\n# empty", b"\xff", b"a\0b", b"a" * 4097):
            path.write_bytes(data)
            assert stt._vocabulary_prompt() == ""
        assert warning.call_count == 3
    print("  dictation vocabulary: ok")


def test_stt_unload_waits_for_transcription() -> None:
    """Unload waits for active inference, then drops the model's final reference."""
    import weakref
    from waylandbettervoice import stt

    started = threading.Event()
    release = threading.Event()

    class Segment:
        text = "hello"

    class FakeModel:
        def transcribe(self, _audio, *, initial_prompt):
            assert initial_prompt == ""
            started.set()
            assert release.wait(2)
            return [Segment()]

    stt.unload_model()
    model = FakeModel()
    released = weakref.ref(model)
    stt.install_model(model)
    model = None
    result: list[str] = []
    transcriber = threading.Thread(target=lambda: result.append(stt.transcribe(b"\0\0" * 320)))
    transcriber.start()
    assert started.wait(2)
    unloader = threading.Thread(target=stt.unload_model)
    unloader.start()
    time.sleep(0.05)
    assert unloader.is_alive(), "unload must wait for inference lock"
    release.set()
    transcriber.join(2)
    unloader.join(2)
    assert result == ["hello"]
    assert released() is None
    assert stt.is_model_loaded() is False
    print("  stt synchronized unload: ok")


def test_daemon_unload_releases_idle_model() -> None:
    """Idle unload drops daemon model reference and publishes unloaded state."""
    import weakref
    from unittest.mock import patch
    from waylandbettervoice import daemon, stt

    class FakeModel:
        pass

    stt.unload_model()
    try:
        model = FakeModel()
        released = weakref.ref(model)
        stt.install_model(model)
        model = None
        with patch.object(daemon.state, "get_state", return_value={"mode": "listening"}):
            blocked = daemon.cmd_unload()
        assert blocked.get("ok") is False
        assert stt.is_model_loaded() is True
        assert released() is not None

        daemon._enqueue_utterance(_fake_chunk(0.05))
        dequeued = daemon._utt_q.get_nowait()
        assert dequeued
        with patch.object(daemon.state, "get_state", return_value={"mode": "idle"}):
            handoff = daemon.cmd_unload()
        assert handoff.get("ok") is False, "dequeued work must still block unload"
        daemon._complete_utterance()

        with patch.object(daemon.state, "get_state", return_value={"mode": "idle"}), patch.object(
            daemon.state, "write_state"
        ) as write_state:
            result = daemon.cmd_unload()
        assert result == {"model_loaded": False, "unloaded": True}
        assert stt.is_model_loaded() is False
        assert released() is None
        write_state.assert_called_once_with(model_loaded=False, error=None)

        with patch.object(daemon.state, "get_state", return_value={"mode": "idle"}), patch.object(
            stt, "resolve_model_path", return_value=Path("/model.bin")
        ):
            unavailable = daemon.dictate_start()
        assert "wbv model load" in unavailable["error"]
        assert "download" not in unavailable["error"]

        daemon._utt_q.put(None)
        with patch.object(daemon, "_stop_capture_hw", return_value=[]), patch.object(
            daemon.state, "write_state"
        ):
            daemon.dictate_cancel()
        assert daemon._utt_q.get_nowait() is None, "cancel must preserve the shutdown sentinel"
    finally:
        stt.unload_model()
    print("  daemon model unload: ok")


def test_daemon_load_installs_configured_model() -> None:
    """Idle load installs the configured model and publishes ready state."""
    from unittest.mock import patch
    from waylandbettervoice import daemon, stt

    class FakeModel:
        pass

    stt.unload_model()
    try:
        with patch.object(daemon.state, "get_state", return_value={"mode": "listening"}), patch.object(
            stt, "load_model", return_value=FakeModel()
        ) as load:
            blocked = daemon.cmd_load()
        assert blocked.get("ok") is False
        load.assert_not_called()

        model = FakeModel()
        with patch.object(daemon.state, "get_state", return_value={"mode": "idle"}), patch.object(
            stt, "load_model", return_value=model
        ) as load, patch.object(daemon.state, "write_state") as write_state:
            result = daemon.cmd_load()
        assert result == {"model_loaded": True, "loaded": True}
        assert stt.is_model_loaded() is True
        load.assert_called_once_with(daemon._config)
        write_state.assert_called_once_with(model_loaded=True, mode="idle", error=None)
    finally:
        stt.unload_model()
    print("  daemon model load: ok")


def test_model_lifecycle_cli_dispatch() -> None:
    """CLI model load/unload reach their daemon IPC handlers."""
    import contextlib
    import io
    from unittest.mock import patch
    from waylandbettervoice import daemon
    from waylandbettervoice.__main__ import main as cli_main

    dispatch = daemon._build_dispatch()
    assert dispatch["model.load"] is daemon.cmd_load
    assert dispatch["model.unload"] is daemon.cmd_unload
    for action in ("load", "unload"):
        with patch("waylandbettervoice.__main__.ipc.send", return_value={"ok": True}) as send, contextlib.redirect_stdout(
            io.StringIO()
        ):
            assert cli_main(["model", action]) == 0
        send.assert_called_once_with(f"model.{action}", {}, timeout=180.0)
    print("  model lifecycle CLI dispatch: ok")


def test_capture_eof_sets_persistent_error() -> None:
    """A dead pw-record stream must stop listening and leave a visible error."""
    from unittest.mock import patch
    from waylandbettervoice import daemon

    class EndedCapture:
        stopped = False

        def read_chunk(self):
            return b""

        def stop(self):
            self.stopped = True

    capture = EndedCapture()
    original_config = daemon._config
    daemon._capture = capture
    daemon._endpointer = daemon.audio.Endpointer()
    daemon._config = {"listen_max_minutes": 0, "notify_on_error": False}
    daemon._listening.set()
    try:
        with patch.object(daemon.time, "sleep"), patch.object(daemon.state, "write_state") as write_state, patch.object(
            daemon.threading, "Thread"
        ) as thread:
            daemon._capture_loop(capture, daemon._endpointer)
            work = thread.call_args.kwargs
            work["target"](*work["args"])
        assert capture.stopped is True
        assert daemon._listening.is_set() is False
        write_state.assert_called_with(mode="error", error="capture stream ended unexpectedly", level=0.0)
    finally:
        daemon._capture = None
        daemon._endpointer = None
        daemon._config = original_config
        daemon._listening.clear()
    print("  capture EOF error: ok")


def test_dictate_cancel_drops_active_transcription() -> None:
    """Cancel must suppress text already dequeued by the transcription worker."""
    from unittest.mock import patch
    from waylandbettervoice import daemon

    started = threading.Event()
    release = threading.Event()

    def transcribe(_pcm, *, dictation):
        assert dictation is True
        started.set()
        assert release.wait(2)
        return "must not type"

    worker = threading.Thread(target=daemon._worker_loop, daemon=True)
    with patch.object(daemon.stt, "transcribe", side_effect=transcribe), patch.object(
        daemon.inject, "type_text"
    ) as type_text, patch.object(daemon, "_stop_capture_hw", return_value=[]), patch.object(
        daemon.state, "write_state"
    ):
        daemon._enqueue_utterance(_fake_chunk(0.05))
        worker.start()
        assert started.wait(2)
        daemon.dictate_cancel()
        release.set()
        daemon._utt_q.put(None)
        worker.join(2)

    assert not worker.is_alive()
    type_text.assert_not_called()
    assert daemon._pending_count() == 0
    print("  dictate cancel active transcription: ok")


def test_ribbon_status() -> None:
    import io
    from contextlib import redirect_stdout
    from unittest.mock import patch
    from waylandbettervoice import __main__ as cli, daemon as d

    with patch.object(d.stt, "transcribe", return_value="First.\n\nUm, next."):
        text, display = d._decode_caption(b"")
        assert " ".join(display.split()) == text == "First. Um, next."
    data = {"mode": "ready", "last_text": "private", "model": "/private/model.bin",
            "error": "/private/error", "meeting": {"file": "/private/file", "elapsed": 8}}
    with patch.object(d.state, "get_state", side_effect=data.copy), patch.object(d, "_ribbon", "語\n\n🎙"):
        ribbon = d.cmd_status({"ribbon": True})
        assert "private" not in json.dumps(ribbon)
        assert ribbon["preview"] == "語\n\n🎙" and ribbon["meeting"] == {"elapsed": 8}
        for mode in ("idle", "error", "meeting"):
            data["mode"] = mode
            assert d.cmd_status({"ribbon": True})["preview"] == ""
    data.update(mode="ready", preview=ribbon["preview"])
    with patch.object(cli.ipc, "send", return_value={"ok": True, "data": data}) as send:
        with redirect_stdout(io.StringIO()) as out:
            assert cli.main(["status", "--json", "--ribbon"]) == 0
        send.assert_called_once_with("status", {"ribbon": True})
        assert out.getvalue() == json.dumps(ribbon, ensure_ascii=False, separators=(",", ":")) + "\n"
        with redirect_stdout(io.StringIO()) as out:
            assert cli.main(["status", "--json"]) == 0
        send.assert_called_with("status")
        assert json.loads(out.getvalue()) == data
    print("  ribbon IPC privacy and JSON: ok")


def test_dictation_draft() -> None:
    """Drive the real capture, worker, IPC status and toggle flow with synthetic frames."""
    import itertools
    import queue
    from unittest.mock import patch
    from waylandbettervoice import daemon as d

    frames = queue.Queue()
    speech, silence = _fake_chunk(0.05), _fake_chunk(0)
    worker = threading.Thread(target=d._worker_loop, daemon=True)
    with (
        tempfile.TemporaryDirectory() as td,
        patch.object(d.state, "STATE_PATH", Path(td) / "state.json"),
        patch.object(d.state, "_state", dict(d.state._DEFAULT_STATE)),
        patch.object(d, "_config", {"notify_on_error": False}),
        patch.dict(os.environ, {"NIRI_SOCKET": "test"}),
        patch.object(d, "_focused_window", return_value=5) as focus,
        patch.object(d.audio, "Capture") as capture,
        patch.object(d.stt, "is_model_loaded", return_value=True),
        patch.object(d.stt, "transcribe") as decode,
        patch.object(d.inject, "shortcut_held", return_value=False) as keys,
        patch.object(d.inject, "type_text") as deliver,
    ):
        capture.return_value.read_chunk.side_effect = lambda: frames.get(timeout=3)
        capture.return_value.stop.side_effect = lambda: frames.put(b"")
        worker.start()

        def wait_caption(text):
            with d._drained:
                assert d._drained.wait_for(lambda: d.cmd_status()["preview"] == text, timeout=2), d.cmd_status()

        def ribbon():
            return d.cmd_status({"ribbon": True})["preview"]

        try:
            decode.side_effect = ["Um, provisional", "Um, First .", "Second!"]
            with patch.object(d, "_PREVIEW_INTERVAL", 0):
                assert d.dictate_toggle()["mode"] == "listening"
                for _ in range(20):
                    frames.put(speech)
                wait_caption("provisional")
                for _ in range(40):
                    frames.put(silence)
                wait_caption("First.")
                assert ribbon() == "First."
            assert "First" not in d.state.STATE_PATH.read_text()
            deliver.assert_not_called()
            focus.assert_not_called()  # no target is captured at start or pause
            for _ in range(20):
                frames.put(speech)
            deadline = time.monotonic() + 2
            while not d._endpointer.preview() and time.monotonic() < deadline:
                time.sleep(0.005)
            def check_target():
                assert not d._listening.is_set() and d.cmd_status()["mode"] == "finishing"
                return 5

            during_delivery = []

            def duplicate_toggle(*args, **kwargs):
                thread = threading.Thread(target=lambda: during_delivery.append(d.dictate_toggle()))
                thread.start()
                thread.join(1)

            focus.side_effect = check_target
            keys.side_effect = itertools.chain([True, False, True], itertools.repeat(False))
            deliver.side_effect = duplicate_toggle
            assert d.dictate_toggle()["mode"] == "idle"  # flush the final phrase
            assert during_delivery == [{"mode": "finishing"}]
            assert keys.call_count >= 5  # a brief release followed by a re-press must not type
            keys.side_effect = None
            deliver.assert_called_once_with("First. Second!", trailing_space=True, method="wtype")
            deliver.side_effect = None
            assert d.cmd_status()["preview"] == ribbon() == "" and not d._draft
            assert focus.call_count == 2
            assert d.dictate_stop()["mode"] == "idle" and deliver.call_count == 1

            deliver.reset_mock()
            decode.side_effect = None
            decode.return_value = "語" * 8190 + "\n\n🎙🎙"
            d._config["listen_max_minutes"] = 0.003
            assert d.dictate_start()["mode"] == "listening"
            with d._drained:
                d._enqueue_utterance(speech, source=object())  # stale reader from an earlier session
                assert d._pending_count() == 0
                d._enqueue_utterance(speech)
            wait_caption("…" + "語" * 156 + " 🎙🎙")
            assert ribbon() == "…" + decode.return_value[-8191:]
            deadline = time.monotonic() + 2
            while d.cmd_status()["mode"] != "ready" and time.monotonic() < deadline:
                time.sleep(0.005)  # the cap must work even with no more incoming frames
            assert d.cmd_status()["mode"] == "ready" and not d._listening.is_set()
            assert ribbon() == "…" + decode.return_value[-8191:]
            d._config["listen_max_minutes"] = 0
            assert not d.meeting_start()["ok"] and not d.dictate_start()["ok"]
            d._config["inject_method"] = "ydotool"
            keys.side_effect = PermissionError()
            assert not d.dictate_toggle()["ok"] and d.cmd_status()["mode"] == "ready"
            keys.side_effect = None
            keys.return_value = True
            with patch.object(d.time, "monotonic", side_effect=[0, 4]):
                assert not d.dictate_toggle()["ok"] and d.cmd_status()["mode"] == "ready"
            deliver.assert_not_called()
            keys.return_value = False
            focus.side_effect = [5, 6]
            assert not d.dictate_toggle()["ok"]  # focus changed during the decode
            deliver.assert_not_called()
            focus.side_effect = None
            deliver.side_effect = RuntimeError("both methods failed")
            assert not d.dictate_toggle()["ok"] and d.cmd_status()["mode"] == "ready"
            deliver.side_effect = None
            assert d.dictate_toggle()["mode"] == "idle"
            assert deliver.call_args.args[0] == "語" * 8190 + " 🎙🎙"
            assert not ribbon()

            deliver.reset_mock()
            holding = threading.Event()
            keys.side_effect = lambda: holding.set() or True
            d.dictate_start()
            decode.return_value = "語" * 160
            d._enqueue_utterance(speech)
            wait_caption(decode.return_value)
            for partial in ("temporary", "replacement"):
                decode.return_value = partial
                d._enqueue_utterance(speech, provisional=True)
                with d._drained:
                    assert d._drained.wait_for(lambda: not d._pending_count(), timeout=2)
                assert ribbon() == "語" * 160 + " " + partial
            stop = threading.Thread(target=d.dictate_toggle)
            stop.start()
            assert holding.wait(2)
            d.dictate_cancel()
            stop.join(2)
            assert not stop.is_alive() and not d._draft and not ribbon()
            assert not d._ribbon and not d._confirmed_ribbon
            deliver.assert_not_called()
            keys.side_effect = None
            decode.return_value = "Keep until cancelled"
            d.dictate_start()
            d._enqueue_utterance(speech)
            wait_caption(decode.return_value)
            started, release = threading.Event(), threading.Event()

            def blocked(*args, **kwargs):
                started.set()
                assert release.wait(2)
                return "discard too"

            decode.side_effect = blocked
            d._enqueue_utterance(speech)
            assert started.wait(2)
            stop = threading.Thread(target=d.dictate_toggle)
            stop.start()
            deadline = time.monotonic() + 2
            while d.cmd_status()["mode"] != "finishing" and time.monotonic() < deadline:
                time.sleep(0.005)
            assert d.dictate_toggle()["mode"] == "finishing"
            d.dictate_cancel()
            stop.join(2)
            release.set()
            assert not stop.is_alive() and not d._draft and d.cmd_status()["preview"] == ""
        finally:
            d.dictate_cancel()
            d._utt_q.put(None)
            worker.join(3)
        assert not worker.is_alive() and not d._pending_count()
        deliver.assert_not_called()
    print("  provisional captions, buffered stop, focus, retry and cancel: ok")


def test_meeting_copy() -> None:
    from io import StringIO
    from unittest.mock import patch
    from waylandbettervoice import __main__ as cli, daemon, inject, meeting

    copy = daemon._build_dispatch()["meeting.copy"]
    started, release = threading.Event(), threading.Event()

    def slow_copy(text):
        started.set()
        if not release.wait(3):
            raise TimeoutError

    def segment(start, text, speaker="Me"):
        return dict(start=start, end=start + 1, text=text, speaker=speaker,
                    source="mic" if speaker == "Me" else "system")

    with (
        tempfile.TemporaryDirectory() as td,
        patch.object(meeting.config, "MEETING_DIR", Path(td)),
        patch.object(meeting, "_Diarizer"), patch.object(meeting.audio, "Capture"),
        patch.object(meeting, "_session", None), patch.object(meeting.stt, "transcribe") as decode,
        patch.object(inject, "copy_clipboard") as deliver,
        patch.object(inject, "notify_clipboard") as notify,
        patch.object(daemon.state, "write_state") as publish,
    ):
        assert not copy({})["ok"]
        session = meeting._session = meeting._Meeting({}, lambda fields: None)
        try:
            assert copy({}) == {"ok": True} and "No new" in notify.call_args.args[0]
            deliver.assert_not_called()
            session.segments.extend([segment(12, "你好", "Speaker 1"), segment(0, "café")])
            session._write_transcript()
            saved = {p: p.read_bytes() for p in session.directory.glob("transcript.*")}
            deliver.side_effect = slow_copy
            results = []
            worker = threading.Thread(target=lambda: results.append(copy({})))
            worker.start()
            assert started.wait(1) and not copy({})["ok"]
            with meeting._lock:
                session.segments.append(segment(6, "late", "Speaker 1"))
            release.set()
            worker.join(1)
            assert results == [{"ok": True}] and "copied" in notify.call_args.args[0]
            deliver.assert_called_once_with("Me: café\nSpeaker 1: 你好")
            assert all(p.read_bytes() == data for p, data in saved.items())
            deliver.side_effect = OSError("late")
            notify.reset_mock()
            with (
                patch.object(cli.ipc, "send", side_effect=lambda cmd, args, timeout: copy(args)),
                patch.object(sys, "stdout", StringIO()) as out,
                patch.object(sys, "stderr", StringIO()) as err,
            ):
                assert cli.main(["meeting", "copy"]) == 1 and not out.getvalue()
                assert err.getvalue() == "Could not copy meeting speech to the clipboard\n"
            notify.assert_not_called()  # The widget reports nonzero exits.
            session.segments.append(segment(12, "again", "Speaker 1"))
            deliver.side_effect = None
            with patch.object(cli.ipc, "send", side_effect=lambda cmd, args, timeout: copy(args)) as send, \
                    patch.object(sys, "stdout", StringIO()) as out:
                assert cli.main(["meeting", "copy"]) == 0 and not out.getvalue()
                send.assert_called_once_with("meeting.copy", {}, timeout=15.0)
            deliver.assert_called_with("Speaker 1: late again")
            assert copy({})["ok"] and deliver.call_count == 3
            assert "late" not in str(notify.call_args_list)
            session.stop_event.set()
            assert not copy({})["ok"] and deliver.call_count == 3
            session.stop_event.clear()
            session.segments.append(segment(24, "last"))
            started.clear()
            release.clear()
            deliver.side_effect = slow_copy
            worker = threading.Thread(target=lambda: results.append(copy({})))
            worker.start()
            assert started.wait(1)
            meeting.stop()
            session = meeting._session = meeting._Meeting({}, lambda fields: None)
            release.set()
            worker.join(1)
            assert results[-1]["ok"] and not worker.is_alive()
            session.segments.append(segment(0, "fresh"))
            deliver.side_effect = None
            assert copy({})["ok"]
            deliver.assert_called_with("Me: fresh")
            decode.assert_not_called()
            publish.assert_not_called()
        finally:
            release.set()
            meeting.stop()
    print("  incremental meeting copy, retry, stop and reset: ok")


def test_meeting_capture_end_finalizes_session() -> None:
    """Capture EOF must finalize files and clear the active meeting session."""
    from unittest.mock import patch
    from waylandbettervoice import meeting

    class EndedCapture:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

        def read_chunk(self):
            return b""

        def stop(self):
            pass

    class NoDiarizer:
        speakers = 0

        def __init__(self, _settings):
            pass

    states = []
    with tempfile.TemporaryDirectory() as td, patch.object(
        meeting.config, "MEETING_DIR", Path(td)
    ), patch.object(meeting.audio, "Capture", EndedCapture), patch.object(
        meeting, "_Diarizer", NoDiarizer
    ):
        meeting.start({}, states.append)
        try:
            deadline = time.monotonic() + 2
            while meeting.is_active() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert meeting.is_active() is False, "capture EOF left a zombie meeting"
            directories = list(Path(td).iterdir())
            assert len(directories) == 1
            assert (directories[0] / "mix.wav").is_file()
            assert not list(directories[0].glob(".*.raw"))
            assert states[-1]["mode"] == "idle"
            assert states[-1]["meeting"]["active"] is False
        finally:
            meeting.stop()
    failed_states = []
    with tempfile.TemporaryDirectory() as td, patch.object(
        meeting.config, "MEETING_DIR", Path(td)
    ), patch.object(meeting.audio, "Capture", EndedCapture), patch.object(
        meeting, "_Diarizer", NoDiarizer
    ), patch.object(meeting._Meeting, "_write_mix", side_effect=ValueError("bad pcm")):
        meeting.start({}, failed_states.append)
        try:
            deadline = time.monotonic() + 2
            while meeting.is_active() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert meeting.is_active() is False, "failed finalization left a zombie meeting"
            assert failed_states[-1]["mode"] == "error"
            assert "bad pcm" in failed_states[-1]["error"]
        finally:
            meeting.stop()
    print("  meeting capture end finalization: ok")


def test_meeting_start_failure_does_not_deadlock() -> None:
    """Failed capture startup cleans up and returns instead of self-deadlocking."""
    from unittest.mock import patch
    from waylandbettervoice import meeting

    class FailedMeeting:
        def __init__(self, _settings, _on_state):
            self.worker_acquired_lock = threading.Event()
            self.worker = threading.Thread(target=self._worker, daemon=True)

        def _worker(self):
            with meeting._lock:
                self.worker_acquired_lock.set()

        def start(self):
            self.worker.start()
            assert self.worker_acquired_lock.wait(0.2), "startup worker blocked on meeting lock"
            raise RuntimeError("capture unavailable")

        def stop(self):
            self.worker.join()

    finished = threading.Event()

    def fail_start():
        try:
            meeting.start({}, lambda _state: None)
        except RuntimeError:
            pass
        finally:
            finished.set()

    with patch.object(meeting, "_Meeting", FailedMeeting):
        thread = threading.Thread(target=fail_start, daemon=True)
        thread.start()
        assert finished.wait(1), "meeting.start deadlocked during failure cleanup"
        thread.join()
    assert meeting.is_active() is False
    print("  meeting start failure cleanup: ok")


def test_meeting_capture_targets_playback_stream() -> None:
    """Record sink carrying app audio, not unrelated running hardware; request raw PCM."""
    from unittest.mock import patch
    from waylandbettervoice import audio

    sinks = [
        {"index": 1, "name": "alsa_output.unrelated", "state": "RUNNING"},
        {"index": 2, "name": "easyeffects_sink", "state": "RUNNING"},
    ]
    inputs = [{"sink": 2}]

    def output(command, **_kwargs):
        if command[-1] == "sinks":
            return json.dumps(sinks)
        if command[-1] == "sink-inputs":
            return json.dumps(inputs)
        raise AssertionError(command)

    with patch.object(audio.subprocess, "check_output", side_effect=output):
        assert audio._sink_with_inputs() == "easyeffects_sink"

    inputs.clear()
    sinks[1]["state"] = "SUSPENDED"
    with patch.object(audio.subprocess, "check_output", side_effect=output):
        assert audio._sink_with_inputs() == "easyeffects_sink"

    class Process:
        stdout = None
        stderr = None

    with patch.object(audio, "resolve_default_source", return_value="mic"), patch.object(
        audio.subprocess, "Popen", return_value=Process()
    ) as popen:
        audio.Capture().start()
    assert "--raw" in popen.call_args.args[0]
    print("  meeting capture target/raw PCM: ok")


def main() -> int:
    from waylandbettervoice.test_inject import test_clean_delivery, test_shortcut_keys

    print("waylandbettervoice selftest")
    tests = [
        test_config_merge,
        test_state_atomic,
        test_rms_level,
        test_ipc_roundtrip,
        test_endpointer_two_utterances,
        test_endpointer_short_blip_discarded,
        test_endpointer_flush_in_progress,
        test_known_models_table,
        test_model_download_atomic_part,
        test_xdg_path_resolution,
        test_model_missing_error_message,
        test_hf_token_resolution_order,
        test_hf_token_not_leaked_on_redirect,
        test_injection_never_types_control_keys,
        test_shortcut_keys,
        test_clean_delivery,
        test_inject_mode_command_persists_and_reloads,
        test_dictation_vocabulary,
        test_stt_unload_waits_for_transcription,
        test_daemon_unload_releases_idle_model,
        test_daemon_load_installs_configured_model,
        test_model_lifecycle_cli_dispatch,
        test_capture_eof_sets_persistent_error,
        test_dictate_cancel_drops_active_transcription,
        test_ribbon_status,
        test_dictation_draft,
        test_meeting_copy,
        test_meeting_capture_end_finalizes_session,
        test_meeting_start_failure_does_not_deadlock,
        test_meeting_capture_targets_playback_stream,
    ]
    failed = 0
    for t in tests:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  FAIL {t.__name__}: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
    if failed:
        print(f"FAILED ({failed}/{len(tests)})")
        return 1
    print(f"ALL PASS ({len(tests)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
