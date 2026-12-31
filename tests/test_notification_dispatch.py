"""Offline contracts for GUI notification dispatch and recipient snapshots."""

from __future__ import annotations

import threading
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

import inscrawler.downloads.control as downloads_control
import inscrawler.downloads.models as downloads_models
import inscrawler.downloads.runtime as downloads_runtime
import inscrawler.downloads.service as downloads_service
import inscrawler.notifications.service as notifications_service
import inscrawler.tasks.patrol as tasks_patrol
import inscrawler.ui.controllers.execution as ui_execution
import inscrawler.ui.i18n.text as ui_i18n_text
import inscrawler.ui.workers as ui_workers
import tests.test_shutdown_after_queue as queue_fixture


class NotificationDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_queue_end_and_pause_keep_gui_responsive_during_slow_notification(self):
        for outcome in ("success", "deferred", "auth"):
            with self.subTest(outcome=outcome):
                target, active, _ = (
                    queue_fixture.ShutdownAfterQueueQueueEndTests().make_target()
                )
                target.queue_items[:] = [active]
                target.queue_paused = False
                target.queue_list = Mock()
                active["task"].update(
                    notification="discord", webhook="https://example.invalid/old"
                )
                target.add_task_to_queue = lambda task, status, **_: (
                    target.queue_items.append({"task": task, "status": status})
                )
                target._maybe_request_shutdown_after_queue = Mock()
                release = threading.Event()
                finished = threading.Event()
                request_threads = []

                def slow_post(*args, **kwargs):
                    request_threads.append(threading.get_ident())
                    release.wait(1)
                    finished.set()
                    return Mock()

                def complete():
                    ui_execution.QueueExecutionController.handle_task_complete(
                        target,
                        success=outcome == "success",
                        blocking_failure=outcome == "auth",
                        error_msg="test failure",
                    )

                loop = QEventLoop()
                responsive = []

                def heartbeat():
                    responsive.append(not finished.is_set())
                    release.set()
                    loop.quit()

                with (
                    patch.object(
                        downloads_runtime.runtime, "notification_type", "discord"
                    ),
                    patch.object(
                        downloads_runtime.runtime,
                        "webhook",
                        "https://example.invalid/old",
                    ),
                    patch.object(
                        notifications_service.requests, "post", side_effect=slow_post
                    ),
                    patch.object(downloads_control, "resume_downloads"),
                ):
                    QTimer.singleShot(0, complete)
                    QTimer.singleShot(25, heartbeat)
                    try:
                        loop.exec()
                        self.assertEqual(responsive, [True])
                        self.assertTrue(finished.wait(2))
                        self.assertTrue(request_threads)
                        self.assertNotEqual(request_threads[0], threading.get_ident())
                    finally:
                        release.set()
                        finished.wait(2)

                if outcome == "auth":
                    target._maybe_request_shutdown_after_queue.assert_not_called()
                else:
                    target._maybe_request_shutdown_after_queue.assert_called_once_with()

    def test_finished_tasks_are_announced_in_the_interface_language(self):
        def translate(key, **values):
            return ui_i18n_text.UI_TEXT["zh"][key].format(**values)

        def finished(count):
            return {
                "status": downloads_models.status_code.SUCCESS,
                "downloaded_count": count,
            }

        def run_patrol(count):
            with patch.object(
                tasks_patrol, "patrol_targets_once", return_value=finished(count)
            ):
                ui_workers.PatrolThread(
                    ["alice"], "posts", 1, translate=translate
                ).run()

        with patch.object(notifications_service, "notify") as notify:
            with patch.object(
                downloads_service, "download_user_content", return_value=finished(3)
            ):
                ui_workers.DownloadThread(
                    "alice", "posts", 1, translate=translate
                ).run()
            notify.assert_called_once_with("下载完成: @alice Posts")

            notify.reset_mock()
            run_patrol(3)
            notify.assert_called_once_with("巡逻完成: 下载 3 个更新")

            notify.reset_mock()
            run_patrol(0)
            notify.assert_not_called()

    def test_background_delivery_keeps_dispatch_time_recipients(self):
        for channel in ("discord", "telegram", "system"):
            with self.subTest(channel=channel):
                callback = Mock()
                with (
                    patch.multiple(
                        downloads_runtime.runtime,
                        notification_type=channel,
                        webhook="https://example.invalid/old",
                        telegram_bot_token="old-token",
                        telegram_chat_id="old-chat",
                        system_notification_callback=callback,
                    ),
                    patch.object(notifications_service.threading, "Thread") as thread,
                    patch.object(notifications_service.requests, "post") as post,
                ):
                    notifications_service.notify("Queue completed", background=True)
                    send = thread.call_args.kwargs["target"]
                    self.assertTrue(thread.call_args.kwargs["daemon"])
                    thread.return_value.start.assert_called_once_with()
                    with patch.multiple(
                        downloads_runtime.runtime,
                        notification_type="",
                        webhook="https://example.invalid/new",
                        telegram_bot_token="new-token",
                        telegram_chat_id="new-chat",
                        system_notification_callback=Mock(),
                    ):
                        send()

                    if channel == "system":
                        callback.assert_called_once_with("Queue completed")
                        post.assert_not_called()
                    else:
                        post.assert_called_once()
                        if channel == "discord":
                            self.assertEqual(
                                post.call_args.args[0], "https://example.invalid/old"
                            )
                        else:
                            self.assertIn("old-token", post.call_args.args[0])
                            self.assertEqual(
                                post.call_args.kwargs["json"]["chat_id"], "old-chat"
                            )

    def test_disabled_notifications_do_not_start_a_thread(self):
        with (
            patch.object(downloads_runtime.runtime, "notification_type", ""),
            patch.object(notifications_service.threading, "Thread") as thread,
        ):
            notifications_service.notify("Queue completed", background=True)
        thread.assert_not_called()

    def test_a_channel_without_its_recipient_counts_as_off(self):
        recipients = {
            "webhook": "https://example.invalid/hook",
            "telegram_bot_token": "token",
            "telegram_chat_id": "chat",
        }
        for channel, missing in (
            ("discord", "webhook"),
            ("telegram", "telegram_bot_token"),
            ("telegram", "telegram_chat_id"),
        ):
            settings = {**recipients, "notification": channel, missing: ""}
            with (
                self.subTest(channel=channel, missing=missing),
                patch.object(notifications_service.threading, "Thread") as thread,
                patch.object(notifications_service.requests, "post") as post,
                patch.object(notifications_service.diagnostics_console, "print") as log,
            ):
                for background in (False, True):
                    notifications_service.notify(
                        "Queue completed", background=background, task=settings
                    )
                thread.assert_not_called()
                post.assert_not_called()
                log.assert_not_called()
