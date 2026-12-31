"""Finished workers are disconnected and forgotten before the next task starts."""

import os
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMetaMethod, QThread, Signal
from PySide6.QtWidgets import QApplication

import inscrawler.downloads.control as downloads_control
import inscrawler.ui.controllers.execution as ui_controllers_execution
import inscrawler.ui.controllers.patrol as ui_controllers_patrol
import inscrawler.ui.workers as ui_workers


class ThreadSignalCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_exit_waits_until_the_started_file_is_saved(self):
        class Worker(QThread):
            saved = False

            def run(self):
                for _ in range(400):
                    if downloads_control.is_stop_requested():
                        self.msleep(150)
                        self.saved = True
                        return
                    self.msleep(5)

        self.addCleanup(downloads_control.clear_stop_request)
        worker = Worker()
        self.addCleanup(worker.wait)
        worker.start()

        ui_workers.stop_worker(worker)

        self.assertTrue(worker.saved)

    def test_release_disconnects_exactly_the_connected_signals(self):
        for worker, log_connected in (
            (ui_workers.DownloadThread("alice", "posts", 1), False),
            (ui_workers.DownloadThread("alice", "posts", 1), True),
            (ui_workers.PatrolThread(["alice"], "posts", 1), False),
            (ui_workers.PatrolThread(["alice"], "posts", 1), True),
        ):
            with self.subTest(
                worker=type(worker).__name__, log_connected=log_connected
            ):
                signals = {
                    name: getattr(worker, name)
                    for name, value in vars(type(worker)).items()
                    if isinstance(value, Signal)
                }
                worker._gui_log_signal_connected = log_connected
                for name, signal in signals.items():
                    if name != "log_signal" or log_connected:
                        signal.connect(lambda *_args: None)

                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    ui_workers.release_worker(worker)

                self.assertEqual(caught, [])
                for name, signal in signals.items():
                    method = QMetaMethod.fromSignal(signal)
                    self.assertFalse(worker.isSignalConnected(method), name)

    def test_cleanup_releases_and_forgets_the_worker(self):
        for attribute, cleanup in (
            (
                "download_thread",
                ui_controllers_execution.QueueExecutionController._shutdown_download_thread,
            ),
            (
                "patrol_thread",
                ui_controllers_patrol.PatrolController._cleanup_patrol_thread,
            ),
        ):
            with (
                self.subTest(attribute=attribute),
                patch.object(ui_workers, "release_worker") as release,
            ):
                worker = object()
                target = SimpleNamespace(
                    _clear_thread_pipeline_current_file=Mock(),
                    _refresh_thread_pipeline=Mock(),
                    **{attribute: worker},
                )

                cleanup(target)

                release.assert_called_once_with(worker)
                self.assertIsNone(getattr(target, attribute))


if __name__ == "__main__":
    unittest.main()
