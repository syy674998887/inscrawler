"""Exercise local launch arbitration without opening the user's data directory."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QWidget

import inscrawler.app as launcher
from inscrawler.ui.controllers.desktop import DesktopController
from inscrawler.ui.instance import SingleInstance


class _Window(DesktopController, QWidget):
    pass


class SingleInstanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _guard(self):
        guard = SingleInstance(self.directory)
        self.addCleanup(guard.close)
        return guard

    def _run_child(self, code):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, str(self.directory)],
            env=dict(
                os.environ,
                QT_QPA_PLATFORM="offscreen",
                INSCRAWLER_HOME=str(self.directory),
            ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_second_process_activates_hidden_and_minimized_window_without_loading_tasks(
        self,
    ):
        primary = self._guard()
        self.assertTrue(primary.start())
        window = _Window()
        self.addCleanup(window.close)
        app = Mock()

        def exercise():
            for hide in (window.hide, window.showMinimized):
                hide()
                self.app.processEvents()
                spy = QSignalSpy(primary.activation_requested)
                self._run_child("""
import sys
from pathlib import Path
from unittest.mock import patch
import inscrawler.app as launcher

directory = Path(sys.argv[1])
with (
    patch.object(launcher.ui_instance, 'instance_directory', return_value=directory),
    patch.object(launcher.ui_main_window, 'GUI', side_effect=AssertionError('duplicate GUI')),
    patch.object(launcher.ui_qt.QMessageBox, 'critical', side_effect=AssertionError('unexpected error')),
):
    launcher.main()
""")
                if not spy.count():
                    self.assertTrue(spy.wait(2000))
                self.assertEqual(spy.count(), 1)
                self.assertTrue(window.isVisible())
                self.assertFalse(window.isMinimized())
            return 0

        app.exec.side_effect = exercise
        with patch.object(launcher.ui_main_window, "GUI", return_value=window):
            self.assertEqual(launcher._run_window(app, primary), 0)
        primary.close()
        self.assertTrue(self._guard().start())

    def test_crashed_owner_does_not_block_restart(self):
        self._run_child("""
import os, sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from inscrawler.ui.instance import SingleInstance

app = QCoreApplication([])
guard = SingleInstance(Path(sys.argv[1]))
assert guard.start()
os._exit(0)
""")
        self.assertTrue(self._guard().start())

    def test_unavailable_listener_releases_lock_without_starting_an_unprotected_gui(
        self,
    ):
        guard = self._guard()
        with patch.object(guard._server, "listen", return_value=False):
            with self.assertRaises(OSError):
                guard.start()
        self.assertTrue(self._guard().start())

    def test_window_construction_failure_releases_the_lock(self):
        with (
            patch.object(launcher.ui_qt, "QApplication", return_value=Mock()),
            patch.object(
                launcher.ui_instance, "instance_directory", return_value=self.directory
            ),
            patch.object(
                launcher.ui_main_window, "GUI", side_effect=RuntimeError("startup")
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "startup"):
                launcher.main()
        self.assertTrue(self._guard().start())
