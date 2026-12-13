"""Single selection and reading paths without opening a real library or contacting JM/R2."""
import ast
from dataclasses import replace
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock

import dialogs
import i18n
import theme
from library_panel import Selection


CATALOG = Selection("JM123", True, frozenset(), frozenset())


def handlers(names, **context):
    # Importing folio opens a library. Run just the handlers against the fixture.
    file = Path(__file__).resolve().parents[1] / "folio.py"
    tree = ast.parse(file.read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(tree, str(file), "exec"), context)
    return context


class ReadingTests(unittest.TestCase):
    def test_prompt_priorities(self):
        cloud = replace(CATALOG, connection="r2", verified=True, remote=frozenset({"zip"}))
        for selection, title in ((CATALOG, "Not downloaded"), (cloud, "Cloud only"),
                                 (replace(cloud, verified=False), "Cloud unverified"),
                                 (replace(cloud, missing=True), "Local file missing"),
                                 (replace(cloud, transfer="waiting"), "Waiting to download"),
                                 (replace(cloud, transfer="running"), "Downloading…")):
            self.assertEqual(selection.online_prompt()[0], title)

    def setUp(self):
        self.ui = handlers({"open_selected", "read", "offer_online"}, root=Mock(), dialogs=Mock(),
                           current=lambda: "JM123", selection_for=lambda *args: CATALOG,
                           tree=Mock(), readable=dict, readable_editions=Mock(return_value=[]),
                           import_running=False, switch_pending=False, read_online=Mock(), tr=i18n.tr,
                           ask_number=Mock(return_value=2), edition_label=lambda p, h: p, json=json, readers={},
                           library=Mock(), library_file=Mock(), LibraryVolume=Mock(), open_reader=Mock(),
                           online_positions={})
        self.ui["tree"].selection.return_value = ("JM123",)

    def test_activation_asks_once_and_explicit_action_is_direct(self):
        ask = self.ui["dialogs"].confirm_action
        ask.return_value = False
        self.ui["open_selected"]()
        self.ui["read_online"].assert_not_called()
        self.ui["read"]()
        self.ui["read_online"].assert_called_once_with("123")
        ask.assert_called_once()
        ask.return_value = True
        self.ui["open_selected"]()
        self.assertEqual(self.ui["read_online"].call_count, 2)
        self.ui["tree"].selection.return_value = ("jm:123",)
        self.ui["open_selected"]()
        self.assertEqual(ask.call_count, 2)

    def test_local_edition_choice_and_independent_positions(self):
        editions = [("a", "one.zip", '["1","2"]', 1), ("b", "two.zip", '["1"]', 0)]
        self.ui["readable_editions"].return_value = editions
        self.ui["open_selected"]()
        self.assertIn("Continue · page 2", self.ui["ask_number"].call_args.args[2])
        self.assertEqual(self.ui["LibraryVolume"].call_args.args[1], "b")
        self.ui["read_online"].assert_not_called()
        self.ui["dialogs"].confirm_action.assert_not_called()


class PanelWidgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        self.addCleanup(i18n.set_language, "en")
        theme.name = "light"
        self.addCleanup(setattr, theme, "name", "light")
        theme.start(self.root)
        self.root.update()

    def test_keyboard_defaults_and_escape(self):
        for primary, key, expected in [(True, "<Return>", True), (True, "<Escape>", False),
                                       (False, "<Return>", False)]:
            def respond():
                window = self.root.grab_current()
                window.event_generate(key)
            self.root.after(40, respond)
            # A broken key binding should fail the test without blocking the rest of the suite.
            timeout = self.root.after(1500, lambda: self.root.grab_current().destroy())
            self.assertEqual(dialogs.confirm_action(self.root, "Title", "Body", "Action", primary=primary), expected)
            self.root.after_cancel(timeout)
