"""Single selection and reading paths without opening a real library or contacting JM/R2."""
import ast
from collections import Counter
from dataclasses import replace
import datetime
import json
from pathlib import Path
import sqlite3
import tempfile
import tkinter as tk
from types import SimpleNamespace
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch

from jmfolio.ui import dialogs
from jmfolio import i18n
from jmfolio.jm import jm_source
from jmfolio.cloud import r2_library
from jmfolio.library.library_files import comic_day, restore, trash_comic, trash_file, trash_items
from jmfolio.library.library_store import SCHEMA, library_file, open_catalog
from jmfolio.library.tags import NONE, split_tags
from jmfolio.ui import theme
from jmfolio.ui import toolbar
from jmfolio.ui.library_panel import LibraryPanel, Selection, choose_deletion, choose_editions, edition_choices


CATALOG = Selection("JM123", True, frozenset(), frozenset())


def handlers(names, **context):
    # Importing folio opens a library. Run just the handlers against the fixture.
    file = Path(__file__).resolve().parents[1] / "jmfolio" / "desktop" / "app.py"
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

    def test_one_sided_difference_only_describes_actual_changes(self):
        extra = replace(CATALOG, local=frozenset({"a", "b"}), remote=frozenset({"a"}),
                        connection="r2", verified=True, writable=True)
        cloud, local = edition_choices(extra)
        self.assertEqual(cloud[2], "Move 1 edition to Recently Deleted.")
        self.assertEqual(local[2], "Upload 1 edition.")
        cloud, local = edition_choices(replace(extra, remote=extra.local, local=extra.remote))
        self.assertEqual(cloud[2], "Download 1 edition.")
        self.assertEqual(local[2], "Permanently delete 1 edition from the cloud for everyone.")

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


class CatalogTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("en")
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.stamp = "2026-01-12T00:23:45.456789+00:00"
        for key, tags in (("JM1", "A"), ("JM2", "A, B"), ("JM3", "A, Hidden"), ("JM4", "C")):
            self.db.execute("INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?)",
                            (key, json.dumps({"Tags": tags}), self.stamp, self.stamp))
        self.db.execute("INSERT INTO editions(id,hash,pages,read_at) VALUES('JM1','a','[]',?)", (self.stamp,))

    def test_only_the_addition_time_in_details_includes_seconds(self):
        tree = Mock()
        tree.selection.return_value = ("JM1",)
        app = handlers({"detail", "local_date", "selected_keys", "current"}, db=self.db, tree=tree,
                       datetime=datetime, result_selected=Mock(), show_panel=Mock(), set_actions=Mock(),
                       single_panel=Mock(), book=lambda key: {}, readable_editions=lambda key: [],
                       availability={"hashes": {}}, cloud=SimpleNamespace(books={}), tr=i18n.tr,
                       details=Mock(), show_info=Mock())
        app["detail"]()
        moment = datetime.datetime.fromisoformat(self.stamp).astimezone()
        self.assertEqual(app["details"].set.call_args.args[0].splitlines(), [
            f"Added on {moment:%Y-%m-%d %H:%M:%S}", f"Details last changed on {moment:%Y-%m-%d}",
            f"Last read on {moment:%Y-%m-%d}"])

    def test_filters_count_alternatives_and_never_include_hidden_books(self):
        tree = Mock()
        tree.get_children.side_effect = lambda: tuple(app["sort_data"])
        tree.selection.return_value = ()
        query, location, status = Mock(), Mock(), Mock()
        query.get.return_value = location.get.return_value = status.get.return_value = ""
        cloud = SimpleNamespace(identifier="r2", verified=True, books={
            "JM4": {"editions": {"b": {}}}, "JM5": {"editions": {"c": {}}, "meta": {"Tags": "A"}}})
        app = handlers({"refresh", "selected_keys", "column_counts", "cloud_location", "row_status"},
                       tree=tree, query=query, online_tab=lambda: False, db=self.db, cloud=cloud, json=json,
                       r2_library=r2_library, availability={"hashes": {"JM1": {"a"}}}, readable=lambda: {"JM1": True},
                       tasks=Mock(), cloud_task_status=lambda key: "", location_filter=location, status_filter=status,
                       filter_rows={}, Counter=Counter, tr=i18n.tr, split_tags=split_tags, NO_TAGS=NONE,
                       hidden_tags={"hidden": "Hidden"}, tag_filter={}, tag_counts={}, hidden_counts={},
                       sort_data={}, comic_day=comic_day, sort_catalog=Mock(), list_boxes=Mock(),
                       detail=Mock(), show_empty_state=Mock(), tag_panel=Mock())
        app["refresh"](announce=False)
        self.assertEqual(app["column_counts"](location), {"Local only": 1, "Cloud only": 2, "Catalog only": 1})
        app["tag_panel"].fill.assert_called_with(excluded=1)
        query.get.return_value = "JM3"
        app["hidden_tags"]["a"] = "A"
        app["refresh"](announce=False)
        self.assertEqual(app["hidden_counts"], {"a": 1, "hidden": 1})
        app["tag_panel"].fill.assert_called_with(excluded=1)
        del app["hidden_tags"]["a"]
        query.get.return_value = ""
        location.get.return_value = "Cloud only"
        app["tag_filter"]["a"] = "A"
        app["refresh"](announce=False)
        self.assertEqual(tree.get_children(), ("JM5",))
        app["tag_panel"].fill.assert_called_with(excluded=0)
        self.assertEqual(app["column_counts"](status), {"Ready": 1})
        self.assertEqual(app["tag_counts"], {"a": ["A", 1]})
        status.get.return_value = "Ready"
        query.get.return_value = "JM1"
        app["refresh"](announce=False)
        self.assertFalse(tree.get_children())
        self.assertEqual(app["column_counts"](location), {"Cloud only": 0, "Local only": 1})
        query.get.return_value = ""
        cloud.verified = False
        location.get.return_value = status.get.return_value = ""
        app["refresh"](announce=False)
        self.assertEqual(app["column_counts"](location), {"Local · cloud unverified": 1, "Cloud unverified": 2})

    def test_empty_library_explains_a_hidden_match_before_offering_to_clear_other_filters(self):
        app = handlers({"show_empty_state"}, tree=Mock(), search_mode=Mock(), query=Mock(),
                       location_filter=Mock(), status_filter=Mock(), tag_filter={"a": "A"},
                       hidden_tags={"hidden": "Hidden"}, hidden_counts={"hidden": 1},
                       empty_label=Mock(), jm_hint=Mock(), tag_panel=Mock(), list_area=Mock(), tr=i18n.tr)
        app["tree"].get_children.return_value = ()
        app["search_mode"].get.return_value = "library"
        app["location_filter"].get.return_value = "Catalog only"
        app["show_empty_state"]()
        self.assertIn("Hidden", app["empty_label"].configure.call_args.kwargs["text"])
        app["jm_hint"].configure.call_args.kwargs["command"]()
        app["tag_panel"].show.assert_called_once_with(hidden_only=True)


class DeletionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Path(tmp.name)
        self.db = open_catalog(self.library, create=True)
        self.addCleanup(self.db.close)
        self.key = "JM123"
        home = self.library / "Books" / self.key
        home.mkdir()
        self.zip = home / "copy.zip"
        self.zip.write_bytes(b"test")
        self.cover = home / "cover.jpg"
        self.cover.write_bytes(b"cover")
        with self.db:
            self.db.execute("INSERT INTO books(id,cover) VALUES(?,?)", (self.key, "Books/JM123/cover.jpg"))
            self.db.execute("INSERT INTO editions(id,hash,path,pages,position) VALUES(?,?,?,?,?)",
                            (self.key, "a" * 64, "Books/JM123/copy.zip", '["1","2"]', 1))
        cloud = SimpleNamespace(identifier="r2", verified=True, store=Mock(), writable=True, pending=False,
                                books={self.key: {"editions": {"b" * 64: {}}, "etag": "old"}}, updated=Mock())
        self.tasks = Mock(stopping=False)
        self.tasks.cloud_job.return_value = {}
        self.tasks.pending.return_value = False
        root = Mock()
        root.grab_current.return_value = None
        self.choose = Mock()
        self.ui = handlers({"delete_selection", "delete_entry", "selection_for", "readable_editions", "has_edition",
                            "trash_one", "delete_cloud_editions"}, selected_keys=lambda: [self.key], root=root, cloud=cloud,
                           current=lambda: self.key, readers={}, tasks=self.tasks, db=self.db, library=self.library,
                           library_transfer=lambda key: None, library_file=library_file,
                           book=lambda key: {}, ocr_reviews={}, tr=i18n.tr, Selection=Selection, trash_file=trash_file,
                           trash_comic=trash_comic, choose_deletion=self.choose, confirm_cloud_deletion=Mock(return_value=True),
                           import_running=False, switch_pending=False, messagebox=Mock(), refresh=Mock(), say=Mock(),
                           jm_source=jm_source, sqlite3=sqlite3)

    def test_remove_only_files_keeps_cover_and_restores_progress(self):
        self.choose.return_value = {"files"}
        self.assertEqual(self.ui["delete_selection"](), "break")
        self.assertFalse(self.zip.exists())
        self.assertTrue(self.cover.exists())
        self.assertTrue(self.ui["selection_for"](self.key).listed)
        self.tasks.cloud_job.assert_not_called()
        item, = trash_items(self.library)
        restore(self.db, self.library, item["path"])
        self.assertTrue(self.zip.exists())
        self.assertEqual(self.ui["selection_for"](self.key).position, 1)

    def test_combined_deletion_retries_only_the_cloud_step(self):
        self.choose.return_value = {"entry", "cloud"}
        self.ui["delete_selection"]()
        self.assertFalse(self.zip.exists())
        self.assertFalse(self.ui["selection_for"](self.key).listed)
        self.assertEqual(len(trash_items(self.library)), 1)
        key, _, work, done, failed = self.tasks.cloud_job.call_args.args
        failed(OSError("offline"))
        self.assertIn("did not finish", self.ui["say"].call_args.args[0])
        retry = self.tasks.cloud_job.return_value["confirm_retry"]
        self.assertTrue(retry())
        self.ui["confirm_cloud_deletion"].assert_called_once()
        cloud = self.ui["cloud"]
        cloud.store.remove.return_value = {"deleted": True}
        done(work(cloud.store, self.library, Mock(), Mock()))
        cloud.store.remove.assert_called_once_with(key, cloud.books[key])
        cloud.updated.assert_called_once_with(key, {"deleted": True})
        self.assertEqual(len(trash_items(self.library)), 1)

    def test_cloud_only_deletion_keeps_local_zip_and_will_not_retry_after_remote_change(self):
        self.choose.return_value = {"cloud"}
        self.ui["delete_selection"]()
        self.assertTrue(self.zip.exists())
        self.ui["cloud"].books[self.key] = {"editions": {}, "etag": "other"}
        self.assertFalse(self.tasks.cloud_job.return_value["confirm_retry"]())

    def test_changed_selection_or_open_file_cannot_start_deletion(self):
        self.choose.return_value = {"files", "cloud"}
        self.ui["readers"][(self.key, "a" * 64)] = object()
        self.ui["delete_selection"]()
        self.ui["readers"].clear()

        def changed(*args):
            self.ui["cloud"].verified = False
            return {"entry", "cloud"}

        self.choose.side_effect = changed
        self.ui["delete_selection"]()
        self.assertTrue(self.zip.exists())
        self.tasks.cloud_job.assert_not_called()

    def test_local_failure_stops_permanent_deletion(self):
        self.choose.return_value = {"files", "cloud"}
        self.ui["trash_file"] = Mock(side_effect=OSError("disk full"))
        self.ui["delete_selection"]()
        self.tasks.problem.assert_called_once()
        self.tasks.cloud_job.assert_not_called()
        self.assertTrue(self.zip.exists())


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

    def test_all_locations_clears_only_location_in_a_real_tk_menu(self):
        button = toolbar.button(self.root, "Filter", Mock())
        menu = button.menu
        location, status = tk.StringVar(self.root), tk.StringVar(self.root, "Ready")
        apply = Mock()
        app = handlers({"column_counts", "clear_column_filters"},
                       location_filter=location, status_filter=status, Counter=Counter,
                       filter_rows={"JM1": ("Local only", "Ready")}, apply_column_filters=apply)
        columns = [(location, app["column_counts"](location), "Location", "All locations")]
        with patch.object(toolbar.menus, "popup"):
            toolbar.filters(button, columns, "Tags", Mock(), apply, app["clear_column_filters"])
        menu.invoke("Local only")
        self.assertEqual(location.get(), "Local only")
        menu.invoke("All locations")
        self.assertEqual((location.get(), status.get()), ("", "Ready"))
        self.assertEqual(apply.call_count, 2)

    def test_display_uses_internal_keys_and_allows_reversing_the_current_order(self):
        button = toolbar.button(self.root, "View", Mock())
        view = tk.StringVar(self.root, "tiles")
        view_changed, sort_changed = Mock(), Mock()
        with patch.object(toolbar.menus, "popup"), patch.object(toolbar, "_fits", return_value=True):
            toolbar.display(button, {"tiles": "Large icons", "list": "List"}, view, view_changed,
                            {"added": "Date added"}, "added", sort_changed, direction=" ▼")
        button.menu.invoke("List")
        view_changed.assert_called_once_with("list")
        button.menu.invoke("Date added ▼")
        sort_changed.assert_called_once_with("added")

    def test_reset_preserves_saved_exclusions(self):
        included, hidden = {"a": "A"}, {"b": "B"}
        app = handlers({"clear_filters", "clear_column_filters", "filter_count"}, tag_filter=included,
                       hidden_tags=hidden, location_filter=tk.StringVar(self.root, "Cloud only"),
                       status_filter=tk.StringVar(self.root, "Ready"), apply_column_filters=Mock())
        self.assertEqual(app["filter_count"](), 3)
        app["clear_filters"]()
        self.assertEqual((app["filter_count"](), hidden), (0, {"b": "B"}))
        app["apply_column_filters"].assert_called_once()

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
        self.assertTrue(panel.bar.winfo_manager())
        self.assertFalse(panel.buttons["download"].winfo_manager())
        panel.show(replace(CATALOG, transfer="waiting"), progress="Queued", choices=[("Cancel", actions["download"])])
        self.assertFalse(panel.bar.winfo_manager())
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
