"""Single selection and reading paths without opening a real library or contacting JM/R2."""
import ast
from dataclasses import replace
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch

import dialogs
import i18n
import theme
from library_panel import LibraryPanel, Selection, choose_deletion, choose_editions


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


class LayoutTests(unittest.TestCase):
    def test_compact_layout_tracks_real_editions(self):
        self.assertEqual(CATALOG.rows(), [("read",), ("download", "import"), ("comments", "update"), ("manage", "delete")])
        saved = replace(CATALOG, local=frozenset({"a"}), position=31)
        self.assertEqual(saved.rows(), [("read",), ("comments", "update"), ("manage", "delete")])
        self.assertEqual(saved.read_label, "Continue · page 32")
        self.assertEqual(replace(saved, local=frozenset({"a", "b"})).read_label, "Read")
        self.assertEqual(CATALOG.read_label, "Read online")
        self.assertIn(("review",), replace(saved, reviews=1).rows())
        self.assertEqual(replace(CATALOG, transfer="running").rows(pending=True),
                         [("read",), ("transfer",), ("comments", "update")])
        self.assertEqual(replace(CATALOG, transfer="done").rows(), CATALOG.rows())

    def test_cloud_actions_depend_on_confirmation_and_permissions(self):
        local = replace(CATALOG, local=frozenset({"a"}), connection="r2", verified=True, writable=True)
        self.assertIn(("upload",), local.rows())
        self.assertNotIn(("upload",), replace(local, verified=False).rows())
        self.assertNotIn(("upload",), replace(local, writable=False).rows())
        matched = replace(local, remote=local.local)
        self.assertEqual(matched.rows(), replace(local, connection="", verified=False).rows())
        self.assertIn(("compare",), replace(matched, remote=frozenset({"b"})).rows())
        cloud = replace(matched, local=frozenset(), listed=False)
        self.assertIn(("save",), cloud.rows())
        self.assertIn(("import", "delete"), cloud.rows())
        for unavailable in (replace(cloud, verified=False), replace(cloud, writable=False)):
            self.assertFalse(any("delete" in row for row in unavailable.rows()))
            self.assertTrue(unavailable.cloud_block)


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
        self.root.focus_force()
        self.root.update()

    def test_keyboard_defaults_and_escape(self):
        for primary, key, expected in [(True, "<Return>", True), (True, "<Escape>", False),
                                       (False, "<Return>", False)]:
            def respond():
                window = self.root.grab_current()
                window.focus_force()
                window.event_generate(key)
            self.root.after(40, respond)
            # A broken key binding should fail the test without blocking the rest of the suite.
            timeout = self.root.after(1500, lambda: self.root.grab_current().destroy())
            self.assertEqual(dialogs.confirm_action(self.root, "Title", "Body", "Action", primary=primary), expected)
            self.root.after_cancel(timeout)

    def panel(self):
        actions = {name: Mock() for name in ("read", "download", "save", "import", "upload", "compare", "comments",
                                             "manage", "delete", "edit", "verify", "review")}
        panel = LibraryPanel(self.root, actions, 320)
        self.root.geometry("330x400")
        panel.pack(fill="x")
        panel.show(CATALOG)
        self.root.update()
        return panel, actions

    def test_changing_selection_reuses_buttons_and_removes_stale_controls(self):
        panel, actions = self.panel()
        self.assertEqual(len(panel.grid_slaves()), 7)
        self.assertGreater(panel.buttons["read"].winfo_height(), panel.buttons["comments"].winfo_height())
        self.assertEqual(panel.buttons["delete"].grid_info()["column"], 1)
        panel.show(replace(CATALOG, transfer="running"), progress="1 / 7", choices=[("Cancel", actions["download"])])
        self.assertTrue(panel.transfer.winfo_manager())
        self.assertFalse(panel.buttons["download"].winfo_manager())
        panel.show(replace(CATALOG, local=frozenset({"a"}), position=2))
        self.assertFalse(panel.status.winfo_manager())
        self.assertEqual(len(panel.grid_slaves()), 5)
        self.assertEqual(panel.buttons["read"].cget("text"), "Continue · page 3")

    def test_details_menu_is_keyboard_accessible_and_closes_before_invocation(self):
        panel, actions = self.panel()
        panel.buttons["update"].invoke()
        self.root.update()
        menu = self.root.grab_current()
        self.assertIsNotNone(menu)
        menu.focus_force()
        menu.event_generate("<Home>")
        menu.event_generate("<Down>")
        menu.event_generate("<Return>")
        self.root.update()
        self.assertIsNone(self.root.grab_current())
        actions["verify"].assert_called_once_with()
        actions["edit"].assert_not_called()

    def test_only_entry_skips_picker_and_explains_remaining_cloud_copy(self):
        with patch.object(dialogs, "confirm_action", return_value=True) as confirm:
            self.assertEqual(choose_deletion(self.root, CATALOG, "Book"), {"entry"})
            confirm.assert_called_once()
            self.assertNotIn("cloud", confirm.call_args.args[2])
            remote = replace(CATALOG, remote=frozenset({"one"}), connection="r2", verified=True)
            self.assertEqual(choose_deletion(self.root, remote, "Book"), {"entry"})
            self.assertIn("still appear", confirm.call_args.args[2])
            self.assertIn("read-only", confirm.call_args.args[2])
            cloud = replace(remote, listed=False)
            confirm.reset_mock()
            self.assertFalse(choose_deletion(self.root, cloud, "Book"))
            confirm.assert_not_called()
            self.assertEqual(choose_deletion(self.root, replace(cloud, writable=True), "Book"), {"cloud"})
            self.assertIn("cannot be undone", confirm.call_args.args[2])

    def test_deletion_scopes_start_empty_and_cloud_confirmation_can_cancel_everything(self):
        both = replace(CATALOG, local=frozenset({"a"}), remote=frozenset({"b"}), connection="r2",
                       verified=True, writable=True)
        states = []

        def select():
            dialog = self.root.grab_current()
            frame, = dialog.winfo_children()
            checks = [c for c in frame.winfo_children() if isinstance(c, ttk.Checkbutton)]
            buttons = next(c for c in frame.winfo_children() if isinstance(c, ttk.Frame))
            confirm = buttons.winfo_children()[-1]
            warning = next(c for c in frame.winfo_children() if isinstance(c, dialogs.WrapLabel)
                           and "still appear" in c.cget("text"))
            def inspect():
                states.append(([c.instate(["selected"]) for c in checks], confirm.instate(["disabled"]),
                               bool(warning.winfo_manager())))
            inspect()
            checks[0].invoke()
            checks[1].invoke()
            inspect()
            checks[2].invoke()
            inspect()
            confirm.invoke()

        with patch.object(dialogs, "confirm_action", return_value=False) as confirm:
            self.root.after(40, select)
            timeout = self.root.after(2000, lambda: self.root.grab_current().destroy())
            self.assertFalse(choose_deletion(self.root, both, "Book"))
            self.root.after_cancel(timeout)
            confirm.assert_called_once()
        self.assertEqual(states, [([False, False, False], True, False), ([False, True, False], False, True),
                                  ([False, True, True], False, False)])

    def test_read_only_version_choice_never_offers_writing_to_cloud(self):
        different = replace(CATALOG, local=frozenset({"a"}), remote=frozenset({"b","c"}), connection="r2",
                            verified=True, writable=False)
        labels = []
        def dismiss():
            dialog = self.root.grab_current()
            labels.extend(c.cget("text") for c in dialog.winfo_children()[0].winfo_children())
            dialog.destroy()
        self.root.after(40, dismiss)
        self.assertIsNone(choose_editions(self.root, different))
        self.assertIn("Use cloud editions", labels)
        self.assertNotIn("Use local editions", labels)
        self.assertTrue(any("Download 2" in text and "Move 1" in text for text in labels))
