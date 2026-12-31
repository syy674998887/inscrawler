"""Headless contracts for the main window's vertical resize boundary."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import inscrawler.paths as app_paths

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QFont, QPalette, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QStyle,
    QStyleOptionGroupBox,
)
from shiboken6 import isValid

import inscrawler.config as config
import inscrawler.ui.console as ui_console
import inscrawler.ui.constants as ui_constants
import inscrawler.ui.controllers.desktop as ui_controllers_desktop
import inscrawler.ui.controllers.targets as ui_controllers_targets
import inscrawler.ui.dialogs.settings as ui_dialogs_settings
import inscrawler.ui.dialogs.targets as ui_dialogs_targets
import inscrawler.ui.main_window as ui_main_window
import inscrawler.ui.preferences as ui_preferences
import inscrawler.ui.preview.controller as ui_preview_controller
import inscrawler.ui.widgets.combo as ui_widgets_combo

LOAD_ENV_SETTINGS = ui_preferences.PreferencesController.load_env_settings


class _SettingsHarness(
    ui_preferences.PreferencesController, ui_controllers_targets.TargetController
):
    ui_language = "en"

    def __init__(self):
        self.boxes = []

    def _show_message_box(self, _icon, _title, message):
        self.boxes.append(message)


class EnvSettingsWriteTests(unittest.TestCase):
    def test_changed_settings_are_saved_as_text_and_logged_in_one_line(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app_paths, "ENV_FILE", str(Path(folder) / ".env")),
            patch.object(ui_console, "print") as log,
        ):
            Path(app_paths.ENV_FILE).write_text(
                "ui_theme=light\nsession_cookie=old\n", encoding="utf-8"
            )
            _SettingsHarness()._save_setting(
                ui_theme="light",
                session_cookie="",
                iphone_support=True,
                profile_picture_sync=False,
                video_preview_cache_mb=384,
            )
            log.assert_called_once_with(
                "Settings updated: Cookie (cleared), iPhone quality, "
                "Profile picture updates, Video thumbnail cache"
            )
            self.assertEqual(
                config._read_dotenv_file(app_paths.ENV_FILE),
                {
                    "ui_theme": "light",
                    "session_cookie": "",
                    "iphone_support": "true",
                    "profile_picture_sync": "false",
                    "video_preview_cache_mb": "384",
                },
            )

            log.reset_mock()
            _SettingsHarness()._save_setting(iphone_support=True)
            log.assert_not_called()

    def test_a_failed_save_is_logged_and_shown_once(self):
        harness = _SettingsHarness()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app_paths, "ENV_FILE", str(Path(folder) / ".env")),
            patch.object(harness, "_write_env_settings", side_effect=OSError("full")),
            patch.object(ui_console, "print") as log,
        ):
            harness._save_setting(debug_logging=True)

        log.assert_called_once_with("Failed to save settings: full")
        self.assertEqual(harness.boxes, ["Failed to save settings: full"])

    def test_appending_settings_preserves_unterminated_values_and_comments(self):
        for existing in (
            "username=alice",
            "# retained comment",
            "username=alice\n",
            "",
        ):
            with (
                self.subTest(existing=existing),
                tempfile.TemporaryDirectory() as folder,
            ):
                path = Path(folder) / ".env"
                path.write_text(existing, encoding="utf-8")
                with patch.object(app_paths, "ENV_FILE", str(path)):
                    ui_preferences.PreferencesController._write_env_settings(
                        None, {"ui_theme": "dark", "ui_language": "zh"}
                    )
                expected = {"ui_theme": "dark", "ui_language": "zh"}
                if existing.startswith("username="):
                    expected["username"] = "alice"
                self.assertEqual(config._read_dotenv_file(str(path)), expected)
                if existing.startswith("#"):
                    self.assertTrue(
                        path.read_text(encoding="utf-8").startswith(existing + "\n")
                    )


class MainWindowMinimumHeightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.original_app_stylesheet = self.app.styleSheet()
        self.original_app_palette = QPalette(self.app.palette())
        self.original_app_font = QFont(self.app.font())
        self.window = None
        self.temp_tasks = tempfile.TemporaryDirectory()
        patches = (
            patch.object(app_paths, "TASKS_DIR", self.temp_tasks.name),
            patch.object(
                ui_controllers_desktop.DesktopController,
                "_init_system_tray",
                lambda _self: None,
            ),
            patch.object(
                ui_preferences.PreferencesController,
                "load_env_settings",
                lambda _self: None,
            ),
            patch.object(
                ui_controllers_targets.TargetController,
                "load_target",
                lambda _self: None,
            ),
            patch.object(
                ui_preview_controller.PreviewController,
                "load_preview_history",
                lambda _self: None,
            ),
        )
        self.patchers = list(patches)
        for patcher in self.patchers:
            patcher.start()

        self.window = ui_main_window.GUI(capture_console=False)
        self.window.apply_ui_preferences("dark", "zh", persist=False)
        self.window.notification.setCurrentText("Discord")
        self.window.patrol_media_type.setCurrentIndex(
            self.window.patrol_media_type.findData("highlights")
        )
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window is not None:
            self.window._thumb_extractor.shutdown()
            self.window._image_thumb_extractor.shutdown()
            self.window.hide()
            self.window.deleteLater()
        # Run pending UI callbacks before deleting the window and restoring styles.
        self.app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        ui_console._console_log_callback = None
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temp_tasks.cleanup()
        self.app.setStyleSheet(self.original_app_stylesheet)
        self.app.setPalette(self.original_app_palette)
        self.app.setFont(self.original_app_font)
        self.app.processEvents()

    def _visible_section_padding(self, group):
        layout = group.layout()
        group.ensurePolished()
        layout.activate()
        self.app.processEvents()

        option = QStyleOptionGroupBox()
        group.initStyleOption(option)
        frame_rect = group.style().subControlRect(
            QStyle.ComplexControl.CC_GroupBox,
            option,
            QStyle.SubControl.SC_GroupBoxFrame,
            group,
        )
        visible_rects = []
        for index in range(layout.count()):
            widget = layout.itemAt(index).widget()
            if widget is not None and widget.isVisible():
                visible_rects.append(widget.geometry())

        self.assertTrue(visible_rects)
        content_left = min(rect.left() for rect in visible_rects)
        content_top = min(rect.top() for rect in visible_rects)
        content_right = max(rect.right() for rect in visible_rects)
        content_bottom = max(rect.bottom() for rect in visible_rects)
        return {
            "left": content_left - frame_rect.left(),
            "top": content_top - frame_rect.top(),
            "right": frame_rect.right() - content_right,
            "bottom": frame_rect.bottom() - content_bottom,
        }

    def test_minimum_resize_preserves_sections_buttons_gaps_and_queue_title(self):
        window = self.window
        window.resize(window.width(), 1)
        self.app.processEvents()

        self.assertEqual(window.height(), window.minimumHeight())
        self.assertGreaterEqual(
            window.minimumHeight(),
            window._calculated_minimum_window_height(),
        )

        for section in (
            window.login_group,
            window.task_group,
            window.patrol_group,
            window.download_group,
        ):
            self.assertEqual(section.height(), section.minimumHeight())
            self.assertEqual(section.height(), section.maximumHeight())

        self.assertGreater(window.queue_group.minimumHeight(), 0)
        self.assertEqual(
            window.queue_group.height(),
            window.queue_group.minimumHeight(),
        )

        expected_spacing = window.left_layout.spacing()
        adjacent_widgets = (
            (window.login_group, window.task_group),
            (window.task_group, window.add_task_btn),
            (window.add_task_btn, window.patrol_group),
            (window.patrol_group, window.patrol_targets_btn),
            (window.patrol_targets_btn, window.download_group),
            (window.download_group, window.queue_group),
            (window.queue_group, window.download_btn),
        )
        for upper, lower in adjacent_widgets:
            gap = lower.geometry().top() - (upper.geometry().bottom() + 1)
            self.assertGreaterEqual(gap, expected_spacing)

    def test_cookie_input_is_a_standard_single_line_field(self):
        self.assertIsInstance(self.window.session_cookie, QLineEdit)

    def test_patrol_target_rows_use_home_target_account_font(self):
        dialog = ui_dialogs_targets.PatrolTargetSelectionDialog(
            self.window,
            ["alice"],
            ["alice"],
        )
        try:
            expected_font = self.window.target.font()
            actual_font = dialog._target_list.font()
            self.assertEqual(actual_font.family(), expected_font.family())
            self.assertEqual(actual_font.pointSizeF(), expected_font.pointSizeF())
            self.assertEqual(actual_font.weight(), expected_font.weight())
            self.assertEqual(
                dialog._target_list.item(0).sizeHint().height(),
                self.window.target.POPUP_ITEM_HEIGHT,
            )
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_system_completion_notification_option_is_saved(self):
        self.assertGreaterEqual(self.window.notification.findText("系统通知"), 0)
        self.window.notification.setCurrentText("系统通知")
        with (
            patch.object(self.window, "_write_env_settings") as writer,
            patch.object(self.window, "_refresh_all_target_account_icons"),
            patch.object(os.path, "exists", return_value=False),
        ):
            self.window.save_settings()

        self.assertEqual(
            writer.call_args.args[0]["notification"],
            "system",
        )

    def test_system_completion_notification_option_is_loaded(self):
        with (
            patch.object(os.path, "exists", return_value=True),
            patch.object(
                config,
                "_read_dotenv_file",
                return_value={"notification": "system", "ui_language": "zh"},
            ),
        ):
            LOAD_ENV_SETTINGS(self.window)

        self.assertEqual(self.window.notification.currentText(), "系统通知")
        self.assertEqual(self.window.notification.currentData(), "system")

    def test_download_limit_defaults_to_one_for_all_media_types(self):
        window = self.window
        self.assertIsNone(window.build_task_from_ui("alice")["media_request_cap"])
        window.set_media_request_cap_enabled(True, persist=False)
        for index in range(window.type.count()):
            window.type.setCurrentIndex(index)
            with self.subTest(media_type=window.type.currentText()):
                task = window.build_task_from_ui("alice")
                self.assertEqual(task["media_request_cap"], 1)

        window.media_request_cap_spin.setValue(7)
        self.assertEqual(window.build_task_from_ui("alice")["media_request_cap"], 7)

    def test_download_preview_visibility_is_loaded(self):
        with (
            patch.object(os.path, "exists", return_value=True),
            patch.object(
                config,
                "_read_dotenv_file",
                return_value={"main_preview_visible": "false"},
            ),
        ):
            LOAD_ENV_SETTINGS(self.window)

        self.assertFalse(self.window._main_preview_thumbnails_visible)
        self.assertFalse(self.window.preview_visibility_button.isChecked())
        self.assertTrue(self.window.scroll.isHidden())

    def test_settings_file_is_created_in_a_new_data_home(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new-home" / ".env"
            with patch.object(app_paths, "ENV_FILE", str(path)):
                LOAD_ENV_SETTINGS(self.window)

            self.assertTrue(path.is_file())

    def test_closed_settings_release_combo_popups_and_registry_entries(self):
        original_combos = list(self.window._combo_boxes)
        popups = []

        def close_dialog(dialog):
            popups.extend(
                combo.popup_container()
                for combo in dialog.findChildren(ui_widgets_combo.AlignedComboBox)
            )
            QTimer.singleShot(0, dialog.reject)
            return dialog.exec()

        with patch.object(self.window, "_exec_centered_dialog", new=close_dialog):
            for _ in range(3):
                self.window.open_settings_dialog()

        self.assertTrue(popups)
        self.assertTrue(all(not isValid(popup) for popup in popups))
        self.assertEqual(self.window._combo_boxes, original_combos)

    def test_scrolling_over_a_closed_field_keeps_its_value_and_the_focus(self):
        def scroll(field, delta):
            center = field.rect().center()
            QApplication.sendEvent(
                field,
                QWheelEvent(
                    QPointF(center),
                    QPointF(field.mapToGlobal(center)),
                    QPoint(),
                    QPoint(0, delta),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                ),
            )

        self.window.target.addItems(["alice", "bob"])
        dialog = ui_dialogs_settings.SettingsDialog(self.window)
        kinds = (QComboBox, QAbstractSpinBox)
        fields = {
            name: field
            for owner in (self.window, dialog)
            for name, field in vars(owner).items()
            if isinstance(field, kinds)
        }
        # The dialog is a child of the window, so this finds the fields of both.
        found = [field for kind in kinds for field in self.window.findChildren(kind)]
        self.assertCountEqual(fields.values(), found)

        with patch.object(self.window, "_write_env_settings") as write:
            for name, field in fields.items():
                is_combo = isinstance(field, QComboBox)
                value = field.currentIndex if is_combo else field.value
                field.setEnabled(True)
                before = value()
                self.assertEqual(field.focusPolicy(), Qt.FocusPolicy.StrongFocus, name)
                for delta in (-120, 120):
                    with self.subTest(field=name, delta=delta):
                        scroll(field, delta)
                        self.assertEqual(value(), before)
        write.assert_not_called()

    def test_cookie_save_normalizes_pasted_line_breaks(self):
        self.window.session_cookie.setText(
            "\nsessionid=sid;\r\nds_user_id=42\ncsrftoken=csrf"
        )
        with (
            patch.object(self.window, "_write_env_settings") as writer,
            patch.object(self.window, "_refresh_all_target_account_icons"),
            patch.object(os.path, "exists", return_value=False),
        ):
            self.window.save_settings()

        saved_cookie = writer.call_args.args[0]["session_cookie"]
        self.assertEqual(
            saved_cookie,
            "sessionid=sid; ds_user_id=42; csrftoken=csrf",
        )
        self.assertNotIn("\r", saved_cookie)
        self.assertNotIn("\n", saved_cookie)

    def test_home_sections_have_the_same_equal_four_side_padding(self):
        sections = (
            ("login", self.window.login_group),
            ("task", self.window.task_group),
            ("patrol", self.window.patrol_group),
            ("download", self.window.download_group),
            ("queue", self.window.queue_group),
            ("thread_status", self.window.thread_status_group),
            ("preview", self.window.preview_group),
        )
        expected_padding = ui_constants.HOME_SECTION_CONTENT_PADDING + 1

        for theme in ("dark", "light"):
            for language in ("zh", "en"):
                self.window.apply_ui_preferences(
                    theme,
                    language,
                    persist=False,
                )
                self.app.processEvents()
                for name, group in sections:
                    with self.subTest(
                        theme=theme,
                        language=language,
                        section=name,
                    ):
                        margins = group.layout().contentsMargins()
                        self.assertEqual(
                            (
                                margins.left(),
                                margins.top(),
                                margins.right(),
                                margins.bottom(),
                            ),
                            ui_constants.HOME_SECTION_LAYOUT_MARGINS,
                        )
                        padding = self._visible_section_padding(group)
                        self.assertEqual(
                            len(set(padding.values())),
                            1,
                            f"{name} visible padding differs: {padding}",
                        )
                        side_padding = padding["top"]
                        self.assertEqual(
                            side_padding,
                            expected_padding,
                            f"{name} visible padding differs: {padding}",
                        )

    def test_create_task_section_keeps_equal_padding_when_controls_change(self):
        group = self.window.task_group
        expected_padding = ui_constants.HOME_SECTION_CONTENT_PADDING + 1

        for theme in ("dark", "light"):
            for language in ("zh", "en"):
                self.window.apply_ui_preferences(
                    theme,
                    language,
                    persist=False,
                )
                for media_type in ("Posts", "Stories"):
                    self.window.type.setCurrentText(media_type)
                    for limit_enabled in (False, True):
                        with self.subTest(
                            theme=theme,
                            language=language,
                            media_type=media_type,
                            limit_enabled=limit_enabled,
                        ):
                            self.window.set_media_request_cap_enabled(
                                limit_enabled,
                                persist=False,
                            )
                            padding = self._visible_section_padding(group)
                            self.assertEqual(
                                len(set(padding.values())),
                                1,
                                f"Download Task visible padding differs: {padding}",
                            )
                            side_padding = padding["top"]
                            self.assertEqual(side_padding, expected_padding)


if __name__ == "__main__":
    unittest.main()
