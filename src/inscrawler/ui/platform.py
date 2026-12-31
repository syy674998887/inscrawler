"""Windows shutdown execution and shared secondary-window setup."""

from __future__ import annotations

import subprocess

import inscrawler.ui.qt as ui_qt


def _system_shutdown_command():
    # The app provides the cancellable 60-second countdown before this request.
    return [
        "shutdown",
        "/s",
        "/f",
        "/t",
        "0",
    ]


def _run_system_shutdown_command(command):
    kwargs = {
        "capture_output": True,
        "text": True,
        "timeout": 10,
    }
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if creationflags:
        kwargs["creationflags"] = creationflags
    return subprocess.run(command, **kwargs)


def _setup_secondary_window(window, *, fixed_size=False):
    """Give a dialog a title bar with only its title and a close button."""
    flags = (
        ui_qt.Qt.WindowType.Dialog
        | ui_qt.Qt.WindowType.CustomizeWindowHint
        | ui_qt.Qt.WindowType.WindowTitleHint
        | ui_qt.Qt.WindowType.WindowCloseButtonHint
    )
    if fixed_size:
        flags |= ui_qt.Qt.WindowType.MSWindowsFixedSizeDialogHint
    window.setWindowFlags(flags)
    # Omitting setWindowIcon() would inherit the owner/application icon. An
    # explicit null icon removes both the native title-bar icon and its slot.
    window.setWindowIcon(ui_qt.QIcon())
