"""Offline GUI coverage for queue startup, completion and blocking errors."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, call, patch

import inscrawler.diagnostics.console as diagnostics_console
import inscrawler.downloads.checkpoints as downloads_checkpoints
import inscrawler.downloads.control as downloads_control
import inscrawler.downloads.models as downloads_models
import inscrawler.downloads.runtime as downloads_runtime
import inscrawler.downloads.service as downloads_service
import inscrawler.notifications.service as notifications_service
import inscrawler.paths as app_paths
import inscrawler.ui.console as ui_console
import inscrawler.ui.workers as ui_workers
import tests.test_main_window_minimum_height as window_fixture


class TaskStartValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        window_fixture.MainWindowMinimumHeightTests.setUpClass()

    def setUp(self):
        self.enterContext(
            patch.object(
                downloads_runtime, "runtime", downloads_runtime.DownloadRuntime()
            )
        )
        self.fixture = window_fixture.MainWindowMinimumHeightTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.window = self.fixture.window
        self.session_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(app_paths, "SESSION_DIR", self.session_dir))
        self.enterContext(patch.object(self.window, "save_settings"))
        self.warning = self.enterContext(patch.object(self.window, "_show_message_box"))
        self.patrol_targets = self.enterContext(
            patch.object(
                self.window, "_load_patrol_target_snapshot", return_value=["alice"]
            )
        )
        self.configure = self.enterContext(
            patch.object(
                downloads_service,
                "config_settings",
                wraps=downloads_service.config_settings,
            )
        )
        self.download_worker = self.enterContext(
            patch.object(ui_workers, "DownloadThread")
        )
        self.patrol_worker = self.enterContext(patch.object(ui_workers, "PatrolThread"))
        self.download_worker.return_value.isRunning.return_value = False
        self.patrol_worker.return_value.isRunning.return_value = False
        self.thread = self.enterContext(
            patch.object(notifications_service, "threading")
        ).Thread
        self.notify = self.enterContext(
            patch.object(
                notifications_service, "notify", wraps=notifications_service.notify
            )
        )
        self.shutdown = self.enterContext(
            patch.object(self.window, "_maybe_request_shutdown_after_queue")
        )
        self.enterContext(patch.object(ui_console, "_gui_log_callback", None))
        self.enterContext(patch.object(ui_console, "print"))
        self.enterContext(patch.object(diagnostics_console, "log_callback", None))
        for name in ("resume_downloads", "pause_downloads", "clear_stop_request"):
            self.enterContext(patch.object(downloads_control, name))
        self.window.username.clear()
        self.window.session_cookie.clear()
        self.window.save_path.setText(self.fixture.temp_tasks.name)

    def _queue_tasks(self):
        self.window.target.setEditText("alice")
        self.window.add_task()
        self.window.add_patrol_task()
        self.assertEqual(len(self.window.queue_items), 2)

    def _assert_not_started(self):
        self.download_worker.assert_not_called()
        self.patrol_worker.assert_not_called()
        self.configure.assert_not_called()
        self.notify.assert_not_called()
        self.shutdown.assert_not_called()
        self.assertTrue(
            all(entry["status"] == "pending" for entry in self.window.queue_items)
        )
        self.assertFalse(self.window.queue_running)
        self.assertFalse(self.window.queue_paused)
        self.assertIsNone(self.window.current_queue_index)

    def _finish_download(self):
        self.window.handle_task_complete(
            success=True,
            result={
                "status": downloads_models.status_code.SUCCESS,
                "scope_completed_count": 1,
                "downloaded_count": 0,
            },
        )

    def _start_queue(self, *rows):
        for name in rows:
            if name == "patrol":
                self.window.add_patrol_task()
            else:
                self.window.target.setEditText(name)
                self.window.add_task()
        self.window.username.setText("owner")
        self.window.session_cookie.setText("sessionid=test-cookie")
        self.window.start_download()

    def _start_limited_queue(self, *rows, limit):
        self.window.set_media_request_cap_enabled(limit is not None)
        self.window.media_request_cap_spin.setValue(limit or 1)
        self._start_queue(*rows)

    def _download_items(self, count):
        for _ in range(count):
            self.window.on_download_item_completed({})

    def _stop_download(self, downloaded_count):
        self.window.download_finished(
            {
                "status": downloads_models.status_code.STOPPED,
                "downloaded_count": downloaded_count,
                "scope_completed_count": 0,
            }
        )

    def _finish_patrol(self, *, success=True):
        account = self.window.active_patrol_entry["patrol_state"]["accounts"][0]
        account["state"] = "no_updates" if success else "failed"
        status = downloads_models.status_code
        with patch.object(downloads_checkpoints, "delete_patrol_resume_checkpoints"):
            self.window.on_patrol_finished(
                {"status": status.SUCCESS if success else status.FAILED}
            )

    def _assert_partial_completion(self):
        self.notify.assert_called_once_with(
            "普通下载 1/2 成功，1 个推迟", background=True, task=ANY
        )
        self.shutdown.assert_called_once_with()
        self.assertCountEqual(
            [
                entry["status"]
                for entry in self.window.queue_items
                if entry["task"]["task_kind"] == "download"
            ],
            ["completed", "pending"],
        )

    def test_earlier_failure_is_included_when_last_download_succeeds(self):
        self._start_queue("alice", "bob")
        self.window.download_error("file failed")
        self.assertEqual(ui_console.print.mock_calls.count(call("file failed")), 1)
        self.notify.assert_not_called()
        self._finish_download()
        self._assert_partial_completion()

    def test_last_download_failure_is_included_after_success(self):
        self._start_queue("alice", "bob")
        self._finish_download()
        self.notify.assert_not_called()
        self.window.download_error("file failed")
        self._assert_partial_completion()

    def test_patrol_between_downloads_preserves_the_earlier_failure(self):
        self._start_queue("alice", "patrol", "bob")
        self.window.download_error("file failed")
        self._finish_patrol()
        self.notify.assert_not_called()
        self._finish_download()
        self._assert_partial_completion()

    def test_summary_waits_for_final_patrol_and_counts_only_downloads(self):
        self._start_queue("alice", "bob", "patrol")
        self._finish_download()
        self.window.download_error("file failed")
        self.notify.assert_not_called()
        self._finish_patrol(success=False)
        self._assert_partial_completion()

    def test_summary_uses_last_download_recipient_even_when_patrol_runs_last(self):
        window = self.window
        window.webhook.setText("https://example.invalid/first")
        self._start_queue("alice", "bob", "patrol")
        window.webhook.setText("https://example.invalid/last")
        self._finish_download()
        window.webhook.setText("https://example.invalid/patrol")
        window.download_error("file failed")
        self.thread.assert_not_called()
        self._finish_patrol()

        self.thread.assert_called_once()
        with patch.object(notifications_service.requests, "post") as post:
            self.thread.call_args.kwargs["target"]()
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], "https://example.invalid/last")
        self.assertEqual(
            post.call_args.kwargs["json"]["content"], "普通下载 1/2 成功，1 个推迟"
        )

    def test_patrol_cannot_enable_or_disable_download_notifications(self):
        choice = self.window.notification
        for download, patrol in (("", "system"), ("system", "")):
            with self.subTest(download=download):
                self.thread.reset_mock()
                choice.setCurrentIndex(choice.findData(download))
                self._start_queue("alice")
                choice.setCurrentIndex(choice.findData(patrol))
                self.window.add_patrol_task()
                self._finish_download()
                self._finish_patrol()
                self.assertEqual(self.thread.call_count, int(bool(download)))

    def test_notification_settings_are_read_when_each_task_starts(self):
        window, choice = self.window, self.window.notification
        choice.setCurrentIndex(choice.findData("telegram"))
        self._queue_tasks()
        choice.setCurrentIndex(choice.findData("discord"))
        window.webhook.setText("https://example.invalid/new")
        window.username.setText("owner")
        window.session_cookie.setText("sessionid=test-cookie")
        with patch.object(notifications_service.requests, "post") as post:
            window.start_download()
            notifications_service.notify("downloaded")
            post.assert_called_once()
            self.assertEqual(post.call_args.args[0], "https://example.invalid/new")

            # An emptied field must not leave the previous recipient in use.
            post.reset_mock()
            window.webhook.clear()
            self._finish_download()
            self.patrol_worker.return_value.start.assert_called_once_with()
            notifications_service.notify("patrolled")
            post.assert_not_called()
        for worker in (self.download_worker, self.patrol_worker):
            self.assertEqual(worker.call_args.kwargs["translate"], window.tr)

    def test_patrol_only_round_does_not_repeat_previous_download_summary(self):
        self._start_queue("alice", "patrol")
        self._finish_download()
        self.notify.assert_not_called()
        self._finish_patrol()
        self.notify.assert_called_once_with(
            "普通下载 1/1 成功", background=True, task=ANY
        )
        self.notify.reset_mock()
        self._start_queue("patrol")
        self._finish_patrol()
        self.notify.assert_not_called()

    def test_edits_during_patrol_update_the_download_total(self):
        self._start_queue("patrol", "alice")
        with patch.object(self.window, "delete_task_file"):
            self.window._remove_queue_entry_at(1)
        for name in ("bob", "carol"):
            self.window.target.setEditText(name)
            self.window.add_task()
        self._finish_patrol(success=False)
        self._finish_download()
        self.window.download_error("file failed")
        self._assert_partial_completion()

    def test_download_limit_counts_items_from_interrupted_runs(self):
        status = downloads_models.status_code
        interruptions = {
            "stopped": lambda: self._stop_download(3),
            "failed": lambda: self.window.download_error("file failed"),
            "blocked": lambda: self.window.download_blocked(status.RATE_LIMITED, "429"),
        }
        for limit, remaining in ((5, 2), (None, None)):
            for name, interrupt in interruptions.items():
                with self.subTest(limit=limit, interruption=name):
                    self._start_limited_queue("alice", limit=limit)
                    entry = self.window.queue_items[self.window.current_queue_index]
                    worker = self.download_worker
                    self.assertEqual(
                        worker.call_args.kwargs["media_request_cap"], limit
                    )
                    self._download_items(3)
                    interrupt()
                    ui_console.print.reset_mock()

                    self.window.start_download()

                    self.assertEqual(
                        worker.call_args.kwargs["media_request_cap"], remaining
                    )
                    scope = "Scope: 1 page(s)"
                    if limit is not None:
                        scope += ", download limit 5 item(s), 2 remaining"
                    ui_console.print.assert_any_call(scope)
                    self._download_items(2)
                    self._finish_download()
                    task = self.window.queue_items[-1]["task"]
                    self.assertEqual(task["task_id"], entry["task"]["task_id"])
                    self.assertEqual(task["downloaded_count"], 5)

    def test_used_up_download_limit_completes_the_task(self):
        delete_cursor = self.enterContext(
            patch.object(downloads_checkpoints, "delete_task_resume_checkpoint")
        )
        self._start_limited_queue("alice", "bob", limit=5)
        alice, bob = self.window.queue_items

        # The stop arrived while the last allowed item was downloading.
        self._download_items(5)
        self._stop_download(5)

        self.assertEqual(alice["status"], "completed")
        self.assertEqual(bob["status"], "pending")

        # An unclean exit can leave a used-up task unfinished in its file.
        bob["task"]["downloaded_count"] = 5
        choice = self.window.notification
        choice.setCurrentIndex(choice.findData("system"))
        downloads_runtime.runtime.system_notification_callback = None
        self.window.start_download()
        self.assertEqual(downloads_runtime.runtime.notification_type, "system")
        self.assertIsNotNone(downloads_runtime.runtime.system_notification_callback)

        self.assertEqual(bob["status"], "completed")
        self.assertFalse(self.window.queue_running)
        self.download_worker.assert_called_once()
        ui_console.print.assert_any_call("Nothing left to download")
        self.assertEqual(
            [deleted.args for deleted in delete_cursor.call_args_list],
            [(entry["task"]["task_id"], "posts") for entry in (alice, bob)],
        )

    def test_feedback_pauses_downloads_without_claiming_login_expired(self):
        self._start_queue("alice", "bob")
        error = "Error opening reels page source: 400 Bad Request: feedback_required"
        self.window.download_blocked(
            downloads_models.status_code.AUTHORIZATION_REQUIRED, error
        )

        self.assertEqual(self.window._api_status_state, "feedback_required")
        self.assertEqual(self.warning.call_args.args[1], "Instagram 拒绝了请求")
        message = self.warning.call_args.args[2]
        self.assertIn(error, message)
        self.assertNotIn("需要身份验证", message)
        self.notify.assert_called_once_with(
            f"队列已暂停: Instagram 拒绝了请求\n\n{message}", background=True
        )
        self.assertFalse(self.window.queue_running)
        self.assertTrue(all(e["status"] == "pending" for e in self.window.queue_items))
        self.download_worker.assert_called_once()
        self.shutdown.assert_not_called()

    def test_login_challenge_still_requires_authentication(self):
        self._start_queue("alice", "bob")
        self.window.download_blocked(
            downloads_models.status_code.AUTHORIZATION_REQUIRED, "challenge_required"
        )

        self.assertEqual(self.window._api_status_state, "auth_required")
        title, message = self.warning.call_args.args[1:3]
        self.assertEqual(title, "需要身份验证")
        self.assertEqual(
            message, "challenge_required\n\n请核对用户名，或重新粘贴 Cookie。"
        )
        self.notify.assert_called_once_with(
            f"队列已暂停: {title}\n\n{message}", background=True
        )
        ui_console.print.assert_called_with("Queue paused: challenge_required")
        self.download_worker.assert_called_once()
        self.shutdown.assert_not_called()

    def test_feedback_during_patrol_preserves_the_blocking_pause(self):
        self.window.apply_ui_preferences("dark", "en", persist=False)
        self._start_queue("patrol", "bob")
        self.window.on_patrol_finished(
            {
                "status": downloads_models.status_code.AUTHORIZATION_REQUIRED,
                "message": "400 Bad Request: FEEDBACK_REQUIRED",
            }
        )

        self.assertEqual(self.window._api_status_state, "feedback_required")
        self.assertEqual(
            self.warning.call_args.args[1], "Instagram rejected the request"
        )
        self.assertIn("FEEDBACK_REQUIRED", self.warning.call_args.args[2])
        self.assertNotIn("Authentication required", self.warning.call_args.args[2])
        self.assertTrue(all(e["status"] == "pending" for e in self.window.queue_items))
        self.download_worker.assert_not_called()
        self.notify.assert_not_called()
        self.shutdown.assert_not_called()

    def _assert_download_then_patrol_start(self, cookie=""):
        patrol = self.window.queue_items[1]["task"]
        patrol.update(download_media_type="posts", page_limit=2)
        self.window.start_download()
        self.download_worker.return_value.start.assert_called_once_with()
        self.assertEqual(self.configure.call_args.kwargs["username_input"], "owner")
        self.assertEqual(
            self.configure.call_args.kwargs["session_cookie_input"], cookie
        )
        self._finish_download()
        self.patrol_worker.return_value.start.assert_called_once_with()
        ui_console.print.assert_called_with(
            "Auto patrol started: Posts, 2 page(s) to check, 1 account(s) remaining"
        )
        self.assertEqual(self.configure.call_args.kwargs["username_input"], "owner")
        self.assertEqual(
            self.configure.call_args.kwargs["session_cookie_input"], cookie
        )
        self.assertEqual(self.window.queue_items[0]["status"], "completed")
        self.assertEqual(self.window.queue_items[1]["status"], "running")
        self.warning.assert_not_called()

    def test_adding_both_task_types_does_not_require_login(self):
        self._queue_tasks()

        self.warning.assert_not_called()
        self._assert_not_started()
        for entry in self.window.queue_items:
            self.assertNotIn("login_username", entry["task"])
            self.assertTrue(
                Path(self.window._task_file_path(entry["task"]["task_id"])).is_file()
            )

    def test_adding_tasks_still_requires_download_or_patrol_targets(self):
        self.window.target.setEditText("")
        self.window.add_task()
        self.assertEqual(
            self.warning.call_args.args[2], self.window.tr("warning_target_required")
        )
        self.patrol_targets.return_value = []
        self.window.add_patrol_task()
        self.assertEqual(
            self.warning.call_args.args[2], self.window.tr("warning_no_patrol_targets")
        )
        self.assertEqual(self.window.queue_items, [])

    def test_starting_either_task_without_username_keeps_it_pending(self):
        self._queue_tasks()
        self.window.shutdown_after_queue = True
        for index in range(2):
            with self.subTest(
                task_kind=self.window.queue_items[index]["task"]["task_kind"]
            ):
                self.assertFalse(self.window.start_task_by_index(index))
                self.assertEqual(
                    self.warning.call_args.args[2],
                    self.window.tr("warning_username_required"),
                )
                self._assert_not_started()

    def test_starting_either_task_without_cookie_or_session_keeps_it_pending(self):
        self._queue_tasks()
        self.window.username.setText("owner")
        for index in range(2):
            with self.subTest(
                task_kind=self.window.queue_items[index]["task"]["task_kind"]
            ):
                self.assertFalse(self.window.start_task_by_index(index))
                self.assertEqual(
                    self.warning.call_args.args[2],
                    self.window.tr("warning_no_session"),
                )
                self._assert_not_started()

    def test_cookie_filled_after_queueing_is_used_by_both_workers(self):
        self._queue_tasks()
        self.window.username.setText("owner")
        self.window.session_cookie.setText("sessionid=test-cookie")

        self._assert_download_then_patrol_start("sessionid=test-cookie")

    def test_saved_session_allows_both_workers_without_cookie_input(self):
        self._queue_tasks()
        self.window.username.setText("owner")
        Path(self.session_dir, "owner").touch()

        self._assert_download_then_patrol_start()

    def test_username_corrected_after_queueing_is_used_by_both_workers(self):
        self.window.username.setText("wrong")
        self._queue_tasks()
        self.window.username.setText("owner")
        Path(self.session_dir, "owner").touch()

        self._assert_download_then_patrol_start()

    def test_automatic_next_task_checks_login_before_starting(self):
        self._queue_tasks()
        self.window.username.setText("owner")
        self.window.session_cookie.setText("sessionid=test-cookie")
        self.window.start_download()
        self.window.session_cookie.clear()

        self._finish_download()

        self.patrol_worker.assert_not_called()
        self.assertEqual(self.window.queue_items[1]["status"], "pending")
        self.assertFalse(self.window.queue_running)
        self.assertIsNone(self.window.current_queue_index)
        self.assertEqual(
            self.warning.call_args.args[2],
            self.window.tr("warning_no_session"),
        )
        self.notify.assert_not_called()
        self.shutdown.assert_not_called()

    def test_resume_between_tasks_checks_login_before_creating_a_worker(self):
        self._queue_tasks()
        self.window.queue_paused = True

        self.window.start_download()

        self._assert_not_started()
        self.assertEqual(
            self.warning.call_args.args[2], self.window.tr("warning_username_required")
        )

    def test_resuming_an_existing_worker_keeps_its_authenticated_session(self):
        self._queue_tasks()
        self.window.username.setText("owner")
        self.window.session_cookie.setText("sessionid=test-cookie")
        self.window.start_download()
        self.download_worker.return_value.isRunning.return_value = True
        self.window.pause_download_queue()
        self.configure.reset_mock()
        self.window.username.clear()
        self.window.session_cookie.clear()

        self.window.start_download()

        self.assertFalse(self.window.queue_paused)
        self.download_worker.assert_called_once()
        self.configure.assert_not_called()
        self.warning.assert_not_called()
