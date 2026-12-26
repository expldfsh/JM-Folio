import ast
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from jmfolio import i18n
from jmfolio.desktop.constants import HEAD

# Texts the code passes to tr() through a variable.
DYNAMIC = (
    "Read",
    "Edit details…",
    "Verify and update details",
    "Manage files…",
    "Move to Recently Deleted",
    "JM number",
    "Title",
    "Author",
    "Status",
    "Date added",
    "Date updated",
    "Last read",
    "Partial",
    "All shown",
    "Full",
    "Newest",
    "Most liked",
    "Most viewed",
    "Most pictures",
    "Oldest first",
    "Recently updated",
    "Weekly picks",
    "Weekly series",
    "JM viewing history",
    "Tracked series",
    "Likes {count}",
    "Views {count}",
    "Comments {count}",
    "Follow system",
    "Light",
    "Dark",
    "List",
    "Cards",
    "Large icons",
    "Today's ranking",
    "This week's ranking",
    "This month's ranking",
    "Newest uploads",
    "The comics viewed most on JMComic today.",
    "The comics viewed most on JMComic this week.",
    "The comics viewed most on JMComic this month.",
    "The comics added to JMComic last.",
    "{count} running",
    "{count} waiting",
    "{count} failed",
    "{count} finished",
    "{count} canceled",
    "Succeeded",
    "Failed",
    "Date favorited",
)


def translated_texts():
    root = Path(__file__).resolve().parent.parent
    for name in (root / "jmfolio").rglob("*.py"):
        for node in ast.walk(ast.parse(name.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", None) == "tr"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                yield node.args[0].value
    yield from DYNAMIC


class TranslationTableTests(unittest.TestCase):
    def test_every_text_has_chinese_with_the_same_placeholders(self):
        placeholders = lambda text: sorted(re.findall(r"\{(\w+)\}", text))
        for text in set(translated_texts()):
            with self.subTest(text=text):
                self.assertIn(text, i18n.ZH)
                self.assertEqual(placeholders(i18n.ZH[text]), placeholders(text))

    def test_no_leftover_translations(self):
        self.assertEqual(set(i18n.ZH) - set(translated_texts()), set())

    def test_every_catalog_field_has_a_chinese_header(self):
        fields = HEAD
        self.assertEqual(sorted(fields), sorted(i18n.FIELD_ZH))
        self.assertEqual(len(set(i18n.FIELD_ZH.values())), len(i18n.FIELD_ZH))

    def test_headers_in_either_language_name_the_same_field(self):
        cases = {
            "JM number": "JM number",
            "车牌号": "JM number",
            "JM号": "JM number",
            " 封面 ": "Cover",
            "Cover": "Cover",
            "标签完整度": "Tag coverage",
            "My column": "My column",
            None: None,
            "  ": None,
        }
        for header, field in cases.items():
            with self.subTest(header=header):
                self.assertEqual(i18n.field_for_header(header), field)


class LanguageTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_missing_translation_falls_back_to_english(self):
        i18n.set_language("zh")
        self.assertEqual(i18n.tr("Not translated {count}", count=3), "Not translated 3")

    def test_a_placeholder_may_be_called_text(self):
        self.assertEqual(i18n.tr("Matches “{text}”", text="zzz"), "Matches “zzz”")

    def test_unknown_language_means_english(self):
        i18n.set_language("fr")
        self.assertEqual(i18n.language, "en")

    def test_field_names_follow_the_language(self):
        self.assertEqual(i18n.field_name("JM number"), "JM number")
        i18n.set_language("zh")
        self.assertEqual(i18n.field_name("JM number"), "车牌号")
        self.assertEqual(i18n.field_name("Unknown field"), "Unknown field")

    def test_environment_override(self):
        for value in ("zh", "en"):
            with patch.dict(os.environ, {"JMFOLIO_LANG": value}):
                self.assertEqual(i18n.system_language(), value)

    def test_locale_variables_on_linux(self):
        cases = (
            {"LANG": "zh_CN.UTF-8"},
            {"LANGUAGE": "zh_TW:en"},
            {"LANG": "en_US.UTF-8"},
            {"LANG": "C.UTF-8"},
            {},
        )
        expected = ("zh", "zh", "en", "en", "en")
        names = ("JMFOLIO_LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")
        for variables, language in zip(cases, expected):
            with (
                self.subTest(variables=variables),
                patch.object(i18n.sys, "platform", "linux"),
                patch.dict(os.environ, {name: "" for name in names}),
            ):
                os.environ.update(variables)
                self.assertEqual(i18n.system_language(), language)


if __name__ == "__main__":
    unittest.main()
