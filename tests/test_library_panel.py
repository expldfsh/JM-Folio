"""Single selection and reading paths without opening a real library or contacting JM/R2."""

import datetime
import json
import sqlite3
import tempfile
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_support import patch_for_test

from jmfolio import i18n
from jmfolio.desktop.app import Application
from jmfolio.jm import jm_source
from jmfolio.library.library_files import (
    restore,
    trash_items,
)
from jmfolio.library.library_store import SCHEMA, open_catalog
from jmfolio.ui import dialogs, theme, toolbar
from jmfolio.ui.library_panel import (
    LibraryPanel,
    Selection,
    choose_deletion,
    choose_editions,
    edition_choices,
)

CATALOG = Selection("JM123", True, frozenset(), frozenset())


class ReadingTests(unittest.TestCase):
    def test_prompt_priorities(self):
        cloud = replace(CATALOG, connection="r2", verified=True, remote=frozenset({"zip"}))
        for selection, title in (
            (CATALOG, "Not downloaded"),
            (cloud, "Cloud only"),
            (replace(cloud, verified=False), "Cloud unverified"),
            (replace(cloud, missing=True), "Local file missing"),
            (replace(cloud, transfer="waiting"), "Waiting to download"),
            (replace(cloud, transfer="running"), "Downloading…"),
        ):
            self.assertEqual(selection.online_prompt()[0], title)

    def setUp(self):
        self.ui = Application()
        self.ui.root = Mock()
        self.mock_dialogs = patch_for_test(self, "jmfolio.desktop.reading.dialogs", Mock())
        self.ui.catalog.current = lambda: "JM123"
        self.ui.catalog.selection_for = lambda *args: CATALOG
        self.ui.tree = Mock()
        self.ui.catalog.readable = dict
        self.ui.catalog.readable_editions = Mock(return_value=[])
        self.ui.import_running = False
        self.ui.switch_pending = False
        self.ui.session.connected = True
        self.ui.reading.read_online = Mock()
        self.mock_ask_number = patch_for_test(self, "jmfolio.desktop.reading.ask_number", Mock(return_value=2))
        self.mock_edition_label = patch_for_test(self, "jmfolio.desktop.reading.edition_label", lambda p, h: p)
        self.ui.readers = {}
        self.ui.library = Mock()
        self.mock_library_file = patch_for_test(self, "jmfolio.desktop.reading.library_file", Mock())
        self.mock_LibraryVolume = patch_for_test(self, "jmfolio.desktop.reading.LibraryVolume", Mock())
        self.ui.viewer.open_reader = Mock()
        self.ui.online_positions = {}
        self.ui.tree.selection.return_value = ("JM123",)

    def prepare_online(self):
        del self.ui.reading.read_online
        self.ui.status = Mock()
        self.ui.tasks = Mock(stopping=False)
        self.ui.online_opening = set()
        self.ui.cloud = Mock(identifier="r2")
        self.ui.JM = Mock()
        self.ui.session.jm_call = Mock()

    def test_online_button_prefers_r2_without_connecting_to_jm(self):
        self.prepare_online()
        self.ui.session.connected = False
        self.ui.session.request = Mock()
        self.ui.remote.receive_cloud = Mock()
        self.ui.reading.read()
        key, found, _, _, alive = self.ui.cloud.resolve_online.call_args.args
        self.assertEqual(key, "JM123")
        self.assertTrue(alive())
        self.assertIn("R2", self.ui.status.set.call_args.args[0])
        doc = {"editions": {"one": {}}}
        found(doc)
        self.ui.remote.receive_cloud.assert_called_once_with(key, doc, reading=True)
        self.ui.session.request.assert_not_called()
        self.mock_dialogs.confirm_action.assert_not_called()

    @patch("jmfolio.desktop.reading.OnlineVolume")
    def test_online_button_opens_jm_reader_directly_when_r2_has_no_copy(self, volume):
        self.prepare_online()
        app = self.ui
        app.jm_futures = set()
        app.reading.read()
        _, _, missing, _, _ = app.cloud.resolve_online.call_args.args
        app.session.jm_call.assert_not_called()
        missing()
        self.mock_dialogs.confirm_action.assert_not_called()
        app.session.jm_call.assert_called_once()
        self.assertIn("JMComic", app.status.set.call_args.args[0])
        future = app.session.jm_call.return_value
        future.result.return_value = (Mock(), [12])
        app.root.after.call_args.args[1]()
        app.viewer.open_reader.assert_called_once_with(volume.return_value)

    @patch("jmfolio.desktop.session.dialogs.confirm_action", return_value=False)
    def test_disconnected_cloud_miss_only_asks_for_the_jm_connection(self, confirm):
        self.prepare_online()
        self.ui.session.connected = False
        self.ui.session._start_connection = Mock()
        self.ui.reading.read()
        _, _, missing, _, _ = self.ui.cloud.resolve_online.call_args.args
        missing()
        self.mock_dialogs.confirm_action.assert_not_called()
        confirm.assert_called_once()
        self.assertIn("18+", confirm.call_args.args[2])
        self.assertIn("JM123", confirm.call_args.args[2])
        self.ui.session._start_connection.assert_not_called()
        self.ui.session.jm_call.assert_not_called()

    def test_double_click_confirms_online_reading_only_once_on_a_cloud_miss(self):
        self.prepare_online()
        self.ui.reading.read_jm_online = Mock()
        self.mock_dialogs.confirm_action.return_value = True
        self.ui.reading.open_selected()
        _, _, missing, _, _ = self.ui.cloud.resolve_online.call_args.args
        missing()
        self.mock_dialogs.confirm_action.assert_called_once()
        self.ui.reading.read_jm_online.assert_called_once_with("123")

    @patch("jmfolio.desktop.remote.r2_ui.choose_action", return_value=None)
    def test_r2_error_still_offers_retry_without_contacting_jm(self, choose):
        self.prepare_online()
        self.ui.reading.read()
        _, _, _, failed, _ = self.ui.cloud.resolve_online.call_args.args
        failed(OSError("offline"))
        choose.assert_called_once()
        self.assertEqual([key for key, label in choose.call_args.args[2]], ["retry", "jm"])
        self.ui.session.jm_call.assert_not_called()

    def test_activation_asks_once_and_explicit_action_is_direct(self):
        ask = self.mock_dialogs.confirm_action
        ask.return_value = False
        self.ui.reading.open_selected()
        self.ui.reading.read_online.assert_not_called()
        self.ui.reading.read()
        self.ui.reading.read_online.assert_called_once_with("123")
        ask.assert_called_once()
        ask.return_value = True
        self.ui.reading.open_selected()
        self.assertEqual(self.ui.reading.read_online.call_count, 2)
        self.ui.tree.selection.return_value = ("jm:123",)
        self.ui.reading.open_selected()
        self.assertEqual(ask.call_count, 2)

    def test_local_edition_choice_and_independent_positions(self):
        editions = [("a", "one.zip", '["1","2"]', 1), ("b", "two.zip", '["1"]', 0)]
        self.ui.catalog.readable_editions.return_value = editions
        self.ui.reading.open_selected()
        self.assertIn("Continue · page 2", self.mock_ask_number.call_args.args[2])
        self.assertEqual(self.mock_LibraryVolume.call_args.args[2], "b")
        self.ui.reading.read_online.assert_not_called()
        self.mock_dialogs.confirm_action.assert_not_called()


class RandomPickTests(unittest.TestCase):
    def setUp(self):
        self.app = app = Application()
        app.tree = Mock()
        app.tree.get_children.return_value = ("JM1", "JM2", "JM3")
        app.tree.selection.return_value = ()
        app.tree.set.return_value = "After Hours"
        app.search_mode = Mock()
        app.search_mode.get.return_value = "library"
        app.cards = Mock()
        app.footer.say = Mock()
        app.reading = Mock()
        app.viewer = Mock()
        app.session = Mock()

    @patch("jmfolio.desktop.catalog.random.choice", side_effect=lambda rows: rows[-1])
    def test_pick_selects_focuses_and_reveals_another_result_without_opening_it(self, choose):
        app = self.app
        app.tree.selection.return_value = ("JM2",)
        app.catalog.pick_random()
        self.assertEqual(tuple(choose.call_args.args[0]), ("JM1", "JM3"))
        app.tree.selection_set.assert_called_once_with("JM3")
        app.tree.focus.assert_called_once_with("JM3")
        app.tree.see.assert_called_once_with("JM3")
        self.assertEqual(app.cards.anchor, "JM3")
        self.assertIn("After Hours", app.footer.say.call_args.args[0])
        self.assertIn("3", app.footer.say.call_args.args[0])
        self.assertFalse(app.reading.mock_calls or app.viewer.mock_calls or app.session.mock_calls)

    def test_a_single_result_can_be_picked_again(self):
        app = self.app
        app.tree.get_children.return_value = app.tree.selection.return_value = ("JM1",)
        app.catalog.pick_random()
        app.tree.selection_set.assert_called_once_with("JM1")
        app.tree.see.assert_called_once_with("JM1")

    def test_empty_library_and_online_tabs_do_not_pick_anything(self):
        app = self.app
        for tab, rows in (("library", ()), ("jm", ("jm:1",)), ("favorites", ("jm:2",))):
            app.search_mode.get.return_value = tab
            app.tree.get_children.return_value = rows
            app.catalog.pick_random()
        app.tree.selection_set.assert_not_called()

    def test_hint_counts_the_visible_comics_and_explains_the_scope(self):
        app = self.app
        app.query = Mock()
        app.query.get.return_value = ""
        app.filters.filter_count = Mock(return_value=0)
        app.hidden_tags = {}
        app.sort_data = dict.fromkeys(app.tree.get_children())
        self.assertIn("3 comics in your library", app.catalog.random_hint())
        app.hidden_tags = {"c": "C"}
        del app.sort_data["JM3"]
        self.assertIn("2 matching comics", app.catalog.random_hint())
        app.sort_data.clear()
        self.assertEqual(app.catalog.random_hint(), "")


class LayoutTests(unittest.TestCase):
    def test_compact_layout_tracks_real_editions(self):
        self.assertEqual(
            CATALOG.rows(), [("read",), ("download", "import"), ("comments", "update"), ("manage", "delete")]
        )
        saved = replace(CATALOG, local=frozenset({"a"}), position=31)
        self.assertEqual(saved.rows(), [("read",), ("comments", "update"), ("manage", "delete")])
        self.assertEqual(saved.read_label, "Continue · page 32")
        self.assertEqual(replace(saved, local=frozenset({"a", "b"})).read_label, "Read")
        self.assertEqual(CATALOG.read_label, "Read online")
        self.assertIn(("review",), replace(saved, reviews=1).rows())
        self.assertEqual(
            replace(CATALOG, transfer="running").rows(pending=True),
            [("read",), ("transfer",), ("comments", "update")],
        )
        self.assertEqual(replace(CATALOG, transfer="done").rows(), CATALOG.rows())

    def test_one_sided_difference_only_describes_actual_changes(self):
        extra = replace(
            CATALOG,
            local=frozenset({"a", "b"}),
            remote=frozenset({"a"}),
            connection="r2",
            verified=True,
            writable=True,
        )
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
            self.db.execute(
                "INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?)",
                (key, json.dumps({"Tags": tags}), self.stamp, self.stamp),
            )
        self.db.execute("INSERT INTO editions(id,hash,pages,read_at) VALUES('JM1','a','[]',?)", (self.stamp,))

    def test_only_the_addition_time_in_details_includes_seconds(self):
        tree = Mock()
        tree.selection.return_value = ("JM1",)
        app = Application()
        app.db = self.db
        app.tree = tree
        app.selection.result_selected = Mock()
        app.selection.show_panel = Mock()
        app.window.set_actions = Mock()
        app.single_panel = Mock()
        app.catalog.book = lambda key: {}
        app.catalog.readable_editions = lambda key: []
        app.availability = {"hashes": {}}
        app.cloud = SimpleNamespace(books={})
        app.details = Mock()
        app.selection.show_info = Mock()
        app.catalog.detail()
        moment = datetime.datetime.fromisoformat(self.stamp).astimezone()
        self.assertEqual(
            app.details.set.call_args.args[0].splitlines(),
            [
                f"Added on {moment:%Y-%m-%d %H:%M:%S}",
                f"Details last changed on {moment:%Y-%m-%d}",
                f"Last read on {moment:%Y-%m-%d}",
            ],
        )

    def test_filters_count_alternatives_and_never_include_hidden_books(self):
        tree = Mock()
        tree.get_children.side_effect = lambda: tuple(app.sort_data)
        tree.selection.return_value = ()
        query, location, status = Mock(), Mock(), Mock()
        query.get.return_value = location.get.return_value = status.get.return_value = ""
        cloud = SimpleNamespace(
            identifier="r2",
            verified=True,
            books={"JM4": {"editions": {"b": {}}}, "JM5": {"editions": {"c": {}}, "meta": {"Tags": "A"}}},
        )
        app = Application()
        app.tree = tree
        app.query = query
        app.browser.online_tab = lambda: False
        app.db = self.db
        app.cloud = cloud
        app.availability = {"hashes": {"JM1": {"a"}}}
        app.catalog.readable = lambda: {"JM1": True}
        app.tasks = Mock()
        app.progress.cloud_task_status = lambda key: ""
        app.location_filter = location
        app.status_filter = status
        app.filter_rows = {}
        app.hidden_tags = {"hidden": "Hidden"}
        app.tag_filter = {}
        app.tag_counts = {}
        app.hidden_counts = {}
        app.sort_data = {}
        app.catalog.sort_catalog = Mock()
        app.list_boxes = Mock()
        app.random_button = Mock()
        app.cards = Mock()
        app.footer.say = Mock()
        app.catalog.detail = Mock()
        app.catalog.show_empty_state = Mock()
        app.tag_panel = Mock()
        app.catalog.refresh(announce=False)
        self.assertEqual(
            app.filters.column_counts(location), {"Local only": 1, "Cloud only": 2, "Catalog only": 1}
        )
        app.tag_panel.fill.assert_called_with(excluded=1)
        query.get.return_value = "JM3"
        app.hidden_tags["a"] = "A"
        app.catalog.refresh(announce=False)
        self.assertEqual(app.hidden_counts, {"a": 1, "hidden": 1})
        app.tag_panel.fill.assert_called_with(excluded=1)
        del app.hidden_tags["a"]
        query.get.return_value = ""
        location.get.return_value = "Cloud only"
        app.tag_filter["a"] = "A"
        app.catalog.refresh(announce=False)
        self.assertEqual(tree.get_children(), ("JM5",))
        app.random_button.configure.assert_called_with(state="normal")
        app.catalog.pick_random()
        tree.selection_set.assert_called_once_with("JM5")
        self.assertEqual(app.tag_filter, {"a": "A"})
        self.assertEqual(location.get(), "Cloud only")
        app.tag_panel.fill.assert_called_with(excluded=0)
        self.assertEqual(app.filters.column_counts(status), {"Ready": 1})
        self.assertEqual(app.tag_counts, {"a": ["A", 1]})
        status.get.return_value = "Ready"
        query.get.return_value = "JM1"
        app.catalog.refresh(announce=False)
        self.assertFalse(tree.get_children())
        app.random_button.configure.assert_called_with(state="disabled")
        app.catalog.pick_random()
        self.assertEqual(tree.selection_set.call_count, 1)
        self.assertEqual(app.filters.column_counts(location), {"Cloud only": 0, "Local only": 1})
        query.get.return_value = ""
        cloud.verified = False
        location.get.return_value = status.get.return_value = ""
        app.catalog.refresh(announce=False)
        self.assertEqual(
            app.filters.column_counts(location), {"Local · cloud unverified": 1, "Cloud unverified": 2}
        )

    def test_empty_library_explains_a_hidden_match_before_offering_to_clear_other_filters(self):
        app = Application()
        app.tree = Mock()
        app.search_mode = Mock()
        app.query = Mock()
        app.location_filter = Mock()
        app.status_filter = Mock()
        app.tag_filter = {"a": "A"}
        app.hidden_tags = {"hidden": "Hidden"}
        app.hidden_counts = {"hidden": 1}
        app.empty_label = Mock()
        app.jm_hint = Mock()
        app.tag_panel = Mock()
        app.catalog.list_area = Mock()
        app.tree.get_children.return_value = ()
        app.search_mode.get.return_value = "library"
        app.location_filter.get.return_value = "Catalog only"
        app.catalog.show_empty_state()
        self.assertIn("Hidden", app.empty_label.configure.call_args.kwargs["text"])
        app.jm_hint.configure.call_args.kwargs["command"]()
        app.tag_panel.show.assert_called_once_with(hidden_only=True)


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
            self.db.execute(
                "INSERT INTO editions(id,hash,path,pages,position) VALUES(?,?,?,?,?)",
                (self.key, "a" * 64, "Books/JM123/copy.zip", '["1","2"]', 1),
            )
        cloud = SimpleNamespace(
            identifier="r2",
            verified=True,
            store=Mock(),
            writable=True,
            pending=False,
            books={self.key: {"editions": {"b" * 64: {}}, "etag": "old"}},
            updated=Mock(),
        )
        self.tasks = Mock(stopping=False)
        self.tasks.cloud_job.return_value = {}
        self.tasks.pending.return_value = False
        root = Mock()
        root.grab_current.return_value = None
        self.choose = Mock()
        self.ui = Application()
        self.ui.catalog.selected_keys = lambda: [self.key]
        self.ui.root = root
        self.ui.cloud = cloud
        self.ui.catalog.current = lambda: self.key
        self.ui.readers = {}
        self.ui.tasks = self.tasks
        self.ui.db = self.db
        self.ui.library = self.library
        self.ui.progress.library_transfer = lambda key: None
        self.ui.catalog.book = lambda key: {}
        self.ui.ocr_reviews = {}
        self.mock_choose_deletion = patch_for_test(self, "jmfolio.desktop.files.choose_deletion", self.choose)
        self.mock_confirm_cloud_deletion = patch_for_test(
            self, "jmfolio.desktop.files.confirm_cloud_deletion", Mock(return_value=True)
        )
        self.ui.import_running = False
        self.ui.switch_pending = False
        self.mock_messagebox = patch_for_test(self, "jmfolio.desktop.files.messagebox", Mock())
        self.ui.catalog.refresh = Mock()
        self.ui.footer.say = Mock()
        self.ui.jm_source = jm_source

    def test_remove_only_files_keeps_cover_and_restores_progress(self):
        self.choose.return_value = {"files"}
        self.assertEqual(self.ui.files.delete_selection(), "break")
        self.assertFalse(self.zip.exists())
        self.assertTrue(self.cover.exists())
        self.assertTrue(self.ui.catalog.selection_for(self.key).listed)
        self.tasks.cloud_job.assert_not_called()
        (item,) = trash_items(self.library)
        restore(self.db, self.library, item["path"])
        self.assertTrue(self.zip.exists())
        self.assertEqual(self.ui.catalog.selection_for(self.key).position, 1)

    def test_combined_deletion_retries_only_the_cloud_step(self):
        self.choose.return_value = {"entry", "cloud"}
        self.ui.files.delete_selection()
        self.assertFalse(self.zip.exists())
        self.assertFalse(self.ui.catalog.selection_for(self.key).listed)
        self.assertEqual(len(trash_items(self.library)), 1)
        key, _, work, done, failed = self.tasks.cloud_job.call_args.args
        failed(OSError("offline"))
        self.assertIn("did not finish", self.ui.footer.say.call_args.args[0])
        retry = self.tasks.cloud_job.return_value["confirm_retry"]
        self.assertTrue(retry())
        self.mock_confirm_cloud_deletion.assert_called_once()
        cloud = self.ui.cloud
        cloud.store.remove.return_value = {"deleted": True}
        done(work(cloud.store, self.library, Mock(), Mock()))
        cloud.store.remove.assert_called_once_with(key, cloud.books[key])
        cloud.updated.assert_called_once_with(key, {"deleted": True})
        self.assertEqual(len(trash_items(self.library)), 1)

    def test_cloud_only_deletion_keeps_local_zip_and_will_not_retry_after_remote_change(self):
        self.choose.return_value = {"cloud"}
        self.ui.files.delete_selection()
        self.assertTrue(self.zip.exists())
        self.ui.cloud.books[self.key] = {"editions": {}, "etag": "other"}
        self.assertFalse(self.tasks.cloud_job.return_value["confirm_retry"]())

    def test_changed_selection_or_open_file_cannot_start_deletion(self):
        self.choose.return_value = {"files", "cloud"}
        self.ui.readers[(self.key, "a" * 64)] = object()
        self.ui.files.delete_selection()
        self.ui.readers.clear()

        def changed(*args):
            self.ui.cloud.verified = False
            return {"entry", "cloud"}

        self.choose.side_effect = changed
        self.ui.files.delete_selection()
        self.assertTrue(self.zip.exists())
        self.tasks.cloud_job.assert_not_called()

    def test_local_failure_stops_permanent_deletion(self):
        self.choose.return_value = {"files", "cloud"}
        self.mock_trash_file = patch_for_test(
            self, "jmfolio.desktop.files.trash_file", Mock(side_effect=OSError("disk full"))
        )
        self.ui.files.delete_selection()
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
        for primary, key, expected in [
            (True, "<Return>", True),
            (True, "<Escape>", False),
            (False, "<Return>", False),
        ]:

            def respond():
                window = self.root.grab_current()
                window.focus_force()
                window.event_generate(key)

            self.root.after(40, respond)
            # A broken key binding should fail the test without blocking the rest of the suite.
            timeout = self.root.after(1500, lambda: self.root.grab_current().destroy())
            self.assertEqual(
                dialogs.confirm_action(self.root, "Title", "Body", "Action", primary=primary), expected
            )
            self.root.after_cancel(timeout)

    def test_all_locations_clears_only_location_in_a_real_tk_menu(self):
        button = toolbar.button(self.root, "Filter", Mock())
        menu = button.menu
        location, status = tk.StringVar(self.root), tk.StringVar(self.root, "Ready")
        apply = Mock()
        app = Application()
        app.location_filter = location
        app.status_filter = status
        app.filter_rows = {"JM1": ("Local only", "Ready")}
        app.filters.apply_column_filters = apply
        columns = [(location, app.filters.column_counts(location), "Location", "All locations")]
        with patch.object(toolbar.menus, "popup"):
            toolbar.filters(button, columns, "Tags", Mock(), apply, app.filters.clear_column_filters)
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
            toolbar.display(
                button,
                {"tiles": "Large icons", "list": "List"},
                view,
                view_changed,
                {"added": "Date added"},
                "added",
                sort_changed,
                direction=" ▼",
            )
        button.menu.invoke("List")
        view_changed.assert_called_once_with("list")
        button.menu.invoke("Date added ▼")
        sort_changed.assert_called_once_with("added")

    def test_reset_preserves_saved_exclusions(self):
        included, hidden = {"a": "A"}, {"b": "B"}
        app = Application()
        app.tag_filter = included
        app.hidden_tags = hidden
        app.location_filter = tk.StringVar(self.root, "Cloud only")
        app.status_filter = tk.StringVar(self.root, "Ready")
        app.filters.apply_column_filters = Mock()
        self.assertEqual(app.filters.filter_count(), 3)
        app.filters.clear_filters()
        self.assertEqual((app.filters.filter_count(), hidden), (0, {"b": "B"}))
        app.filters.apply_column_filters.assert_called_once()

    def panel(self):
        actions = {
            name: Mock()
            for name in (
                "read",
                "download",
                "save",
                "import",
                "upload",
                "compare",
                "comments",
                "manage",
                "delete",
                "edit",
                "verify",
                "review",
            )
        }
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
        panel.show(
            replace(CATALOG, transfer="running"), progress="1 / 7", choices=[("Cancel", actions["download"])]
        )
        self.assertTrue(panel.transfer.winfo_manager())
        self.assertTrue(panel.bar.winfo_manager())
        self.assertFalse(panel.buttons["download"].winfo_manager())
        panel.show(
            replace(CATALOG, transfer="waiting"), progress="Queued", choices=[("Cancel", actions["download"])]
        )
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
        both = replace(
            CATALOG, local=frozenset({"a"}), remote=frozenset({"b"}), connection="r2", verified=True, writable=True
        )
        states = []

        def select():
            dialog = self.root.grab_current()
            (frame,) = dialog.winfo_children()
            checks = [c for c in frame.winfo_children() if isinstance(c, ttk.Checkbutton)]
            buttons = next(c for c in frame.winfo_children() if isinstance(c, ttk.Frame))
            confirm = buttons.winfo_children()[-1]
            warning = next(
                c
                for c in frame.winfo_children()
                if isinstance(c, dialogs.WrapLabel) and "still appear" in c.cget("text")
            )

            def inspect():
                states.append(
                    (
                        [c.instate(["selected"]) for c in checks],
                        confirm.instate(["disabled"]),
                        bool(warning.winfo_manager()),
                    )
                )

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
        self.assertEqual(
            states,
            [
                ([False, False, False], True, False),
                ([False, True, False], False, True),
                ([False, True, True], False, False),
            ],
        )

    def test_read_only_version_choice_never_offers_writing_to_cloud(self):
        different = replace(
            CATALOG,
            local=frozenset({"a"}),
            remote=frozenset({"b", "c"}),
            connection="r2",
            verified=True,
            writable=False,
        )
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
