"""Create the Qt application, configure its identity, and open the main window."""

from __future__ import annotations

import os
import sys

import inscrawler.paths as app_paths
import inscrawler.ui.i18n.standard as ui_i18n_standard
import inscrawler.ui.i18n.text as ui_i18n_text
import inscrawler.ui.instance as ui_instance
import inscrawler.ui.main_window as ui_main_window
import inscrawler.ui.qt as ui_qt


def main():
    app = ui_qt.QApplication(sys.argv)
    app_font = app.font()
    app_font.setPointSize(11)
    app.setFont(app_font)
    app.setApplicationName("inscrawler")
    app.setOrganizationName("inscrawler")
    try:
        instance = ui_instance.SingleInstance(ui_instance.instance_directory())
        if not instance.start():
            return
    except OSError as error:
        language = ui_qt.QLocale.system().name().split("_")[0]
        text = ui_i18n_text.UI_TEXT.get(language, ui_i18n_text.UI_TEXT["en"])
        ui_i18n_standard.set_qt_language(language)
        ui_qt.QMessageBox.critical(
            None,
            app.applicationName(),
            text["instance_start_failed"].format(error=error),
        )
        sys.exit(1)

    try:
        sys.exit(_run_window(app, instance))
    finally:
        instance.close()


def _run_window(app, instance):
    if os.path.exists(app_paths.ICON_FILE):
        app.setWindowIcon(ui_qt.QIcon(app_paths.ICON_FILE))

    # 设置应用图标和样式
    app.setStyle("Fusion")

    window = ui_main_window.GUI(capture_console=True)
    instance.activation_requested.connect(window.show_from_tray)
    window.show()

    return app.exec()
