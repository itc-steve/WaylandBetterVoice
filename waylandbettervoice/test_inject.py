"""Synthetic dictation checks; never touch the real keyboard or clipboard."""
import subprocess
from unittest import TestCase
from unittest.mock import MagicMock, mock_open, patch

from waylandbettervoice import inject


class ClipboardTest(TestCase):
    def test_literal_clipboard(self):
        text = "Me: café\nSpeaker 1: 你好"
        with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
            inject.subprocess, "run"
        ) as run:
            inject.copy_clipboard(text)
            run.assert_called_once_with(
                ["wl-copy"], input=text.encode(), timeout=5, check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            run.side_effect = subprocess.TimeoutExpired("wl-copy", 5)
            with self.assertRaises(RuntimeError):
                inject.copy_clipboard(text)
            inject.notify_clipboard("Copied")  # Timeout must not undo delivery.


def test_shortcut_keys() -> None:
    """Only the guard mask matters; use synthetic device snapshots, never real input."""
    device = MagicMock()
    device.name = "event1"
    (device / "device/capabilities/key").read_text.return_value = "6000000000000000 200000000000000"
    with (
        patch.object(inject.Path, "glob", return_value=[device, device]) as devices,
        patch.object(inject, "open", mock_open()),
        patch.object(inject.fcntl, "ioctl") as snapshot,
    ):
        for code in (125, 126, 57, 29, 97, 42, 54, 56, 100):
            snapshot.side_effect = [bytes(16), (1 << code).to_bytes(16, "little")]
            assert inject.shortcut_held()
        snapshot.side_effect = None
        snapshot.return_value = (1 << 30).to_bytes(16, "little")
        assert not inject.shortcut_held()
        devices.return_value = []
        with TestCase().assertRaises(OSError):
            inject.shortcut_held()
    print("  shortcut release mask and multiple keyboards: ok")


def test_clean_delivery() -> None:
    clean = inject.clean_dictation
    assert clean(" Um , uh,\tHello \x1b world  !\n") == "Hello world!"
    assert clean("We, um, really really need it .") == "We, really really need it."
    assert clean("um, uh,") == ""
    for phrase in (
        "Um Kulthum, UM, uh-oh, num_uh, um.py, 1,024.50, v2.1",
        "https://example.org/um,uh?q=a.b&n=1 foo@um.org",
        "Um dia um café, um zehn Uhr. 你好，世界！",
    ):
        assert clean(phrase) == phrase

    check = TestCase()
    text = "synthetic private phrase"
    with patch.object(inject.shutil, "which", side_effect=lambda name: name), patch.object(
        inject.subprocess, "run"
    ) as run:
        for method, args in (
            ("wtype", ["-"]),
            ("ydotool", ["type", "--key-delay=1", "--key-hold=1", "--escape=0", "--file=-"]),
        ):
            literal = r"--help \n " + text * 10
            if method == "wtype":
                literal += " café 你好"
            inject.type_text(literal, method=method)
            assert run.call_args.args[0] == [method, *args]
            assert run.call_args.kwargs["input"] == (literal + " ").encode()
        run.reset_mock()
        draft = text * 6000
        inject.type_text(draft, trailing_space=False, method="ydotool")
        assert run.call_args_list[0].args[0] == ["wl-copy"]
        assert run.call_args_list[0].kwargs["input"] == draft.encode()

        run.side_effect = [subprocess.TimeoutExpired(["wtype", "--", text], 30), OSError(text)]
        with check.assertLogs(inject.log) as logs, check.assertRaises(RuntimeError) as error:
            inject.type_text(text)
        assert text not in str(logs.output) + str(error.exception)
        assert error.exception.__context__ is None

        run.reset_mock()
        run.side_effect = [None, OSError()]
        inject.type_text(text, method="clipboard")  # Notification failure is not delivery failure.
        assert [call.args[0][0] for call in run.call_args_list] == ["wl-copy", "notify-send"]

    with patch.object(inject.shutil, "which", return_value=None), check.assertRaises(RuntimeError):
        inject.type_text(text, method="clipboard")
    print("  clean dictation and delivery: ok")
