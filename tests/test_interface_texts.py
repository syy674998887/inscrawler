"""Interface texts: complete in both languages, in use, and one word per concept."""

from __future__ import annotations

import os
import re
import string
import unittest
from pathlib import Path

from tests.source_contracts import ui_source

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

import inscrawler.app
import inscrawler.tasks.schema as tasks_schema
import inscrawler.ui.controllers.status as ui_controllers_status
import inscrawler.ui.i18n.standard as ui_i18n_standard
import inscrawler.ui.i18n.text as ui_i18n_text

TEXTS = ui_i18n_text.UI_TEXT

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
READMES = {
    language: (_PROJECT_ROOT / name).read_text(encoding="utf-8")
    for language, name in (("en", "README.md"), ("zh", "README.zh-CN.md"))
}

# Rejected wording and the word the interface uses for the same concept.
REPLACED_WORDS = {
    "en": {
        "sign in": "log in",
        "session": "login",
        "configuration": "settings",
        "directory": "folder",
        "enable": "turn on",
        "detect": "check",
        "scan": "check",
        "carousel": "post",
        "target user": "target account",
    },
    "zh": {
        "：": ":",
        "载入": "加载",
        "检测": "检查",
        "勾选": "选择",
        "创建": "添加",
        "移除": "删除",
        "启用": "开启",
        "禁用": "关闭",
        "账户": "账号",
        "目录": "文件夹",
        "配置": "设置",
        "相册": "轮播帖",
        "逻辑媒体": "条目",
        "媒体对象": "条目",
    },
}


def _placeholders(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class InterfaceTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_both_languages_have_the_same_texts_and_values(self):
        self.assertEqual(list(TEXTS["en"]), list(TEXTS["zh"]))
        for key in TEXTS["en"]:
            with self.subTest(key=key):
                self.assertEqual(
                    _placeholders(TEXTS["en"][key]), _placeholders(TEXTS["zh"][key])
                )

    def test_every_text_is_used_and_none_is_repeated(self):
        blocking = {
            *ui_controllers_status._BLOCKING_PANEL_STATUS.values(),
            "feedback_required",
        }
        # These keys are built from a state name.
        built = {f"patrol_state_{name}" for name in tasks_schema._PATROL_ACCOUNT_STATES}
        built |= {f"{name}_message" for name in blocking}
        source = ui_source() + Path(inscrawler.app.__file__).read_text(encoding="utf-8")
        # The text table itself contains every key once per language.
        unused = [
            key
            for key in TEXTS["en"]
            if key not in built and source.count(f'"{key}"') <= len(TEXTS)
        ]
        self.assertEqual(unused, [])

        pairs = list(zip(TEXTS["en"].values(), TEXTS["zh"].values()))
        repeated = {pair for pair in pairs if pairs.count(pair) > 1}
        self.assertEqual(repeated, set())

    def test_one_word_is_used_per_concept(self):
        for language, words in REPLACED_WORDS.items():
            texts = {**TEXTS[language], "README": READMES[language]}
            for key, text in texts.items():
                for rejected, preferred in words.items():
                    with self.subTest(key=key, use=preferred):
                        self.assertNotIn(rejected, text.lower())

    def test_readme_labels_match_the_interface(self):
        quoted = {"en": r"\*\*(.+?)\*\*", "zh": "「(.+?)」"}
        for language, pattern in quoted.items():
            with self.subTest(language=language):
                labels = {text.rstrip(":") for text in TEXTS[language].values()}
                named = set(re.findall(pattern, READMES[language]))
                self.assertEqual(named - labels - {"English"}, set())

    def test_blocking_failures_show_the_original_reason(self):
        for language, texts in TEXTS.items():

            def translate(key, texts=texts, **values):
                return texts[key].format(**values)

            for status in ui_controllers_status._BLOCKING_PANEL_STATUS:
                with self.subTest(language=language, status=status):
                    panel, title, message = ui_controllers_status._blocking_notice(
                        translate, status, "original reason"
                    )
                    self.assertEqual(title, texts[f"status_{panel}"])
                    self.assertTrue(message.startswith("original reason\n\n"))

    def test_standard_buttons_follow_the_interface_language(self):
        self.addCleanup(ui_i18n_standard.set_qt_language, "en")
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        for language, expected in (
            ("zh", ["是(&Y)", "否(&N)"]),
            ("en", ["&Yes", "&No"]),
        ):
            with self.subTest(language=language):
                ui_i18n_standard.set_qt_language(language)
                box = QMessageBox()
                box.setStandardButtons(yes | no)
                self.assertEqual(
                    [box.button(yes).text(), box.button(no).text()], expected
                )


if __name__ == "__main__":
    unittest.main()
