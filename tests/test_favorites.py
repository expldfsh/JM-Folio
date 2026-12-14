"""Exercise the Favorites tab's callbacks without starting Tk or opening a user's library."""
import ast
from concurrent.futures import Future
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from jmfolio.jm import jm_source
from jmfolio.library.library_store import read_session, write_session


def comic(number):
    return {"number": number, "title": "Book " + number, "author": "A", "category": ""}


class FavoritesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # folio.py builds the desktop at import time. Run its actual handlers with a controlled event loop.
        file = Path(__file__).resolve().parents[1] / "jmfolio" / "desktop" / "app.py"
        tree = ast.parse(file.read_text(encoding="utf-8"))
        names = {"empty_jm_results", "new_jm_results", "in_use", "show_favorites", "load_favorites", "favorite_action",
                 "more_favorites", "load_results", "show_jm_results", "show_favorite_bar", "update_result_actions",
                 "download_choices_for", "use_jm_session", "keep_session", "log_out"}
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        cls.handlers = compile(tree, str(file), "exec")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name)
        self.session = self.account("reader", "7")
        write_session(self.library, self.session.session_data())
        self.requests, self.callbacks = [], []
        root, mode, tasks = Mock(), Mock(), Mock()
        root.after.side_effect = lambda delay, callback: self.callbacks.append(callback)
        mode.get.return_value = "favorites"
        tasks.of.return_value = None
        self.ui = dict(jm_source=jm_source, JM=self.session, library=self.library, jm_call=self.request, jm_futures=set(),
                       favorite_kept={}, favorite_view=dict(run=0, folder="0", order="added", folders=[], all=False),
                       root=root, search_mode=mode, tasks=tasks, FAVORITES_PAUSE=300, near_the_end=Mock(),
                       online_tab=lambda: True, connection={}, tr=lambda text, **args: text.format(**args), jm_message=str,
                       forget_covers=Mock(), update_login_button=Mock(), account_window=Mock(), browse_kept={},
                       read_session=read_session, write_session=write_session, say=Mock(), try_new_component=Mock())
        for name in ("query", "tree", "update_search_button", "show_empty_state", "detail", "folder_label", "folder_box",
                     "favorite_text", "favorite_refresh", "favorite_more", "favorite_relogin", "result_state", "offer"):
            self.ui[name] = Mock()
        self.ui.update(result_status=str, cloud_location=str, cloud=SimpleNamespace(books={}), in_library=lambda key: False,
                       readable=dict, result_actions=None, result_choices=[], library_transfer=lambda key: None,
                       show_result_transfer=Mock())
        self.ui["query"].get.return_value = ""
        self.ui["tree"].get_children.return_value = ()
        self.ui["favorite_relogin"].winfo_manager.return_value = ""
        exec(self.handlers, self.ui)
        self.ui["new_jm_results"]()
        self.ui["jm_results"] = self.results = self.ui["favorite_results"]
        self.page = ([comic("41"), comic("42")], 4, [])

    @staticmethod
    def account(name, number):
        session = jm_source.Source()
        session.restore_session(dict(username=name, user_id=number, cookies={"AVS": "session-" + number}))
        session.favorites = Mock()
        return session

    def request(self, work):
        future = Future()
        self.requests.append((future, work, self.ui["JM"]))
        return future

    def finish_page(self, response):
        future, work, session = self.requests.pop(0)
        session.favorites.side_effect = response if isinstance(response, Exception) else None
        session.favorites.return_value = response
        try:
            future.set_result(work())
        except Exception as error:
            future.set_exception(error)
        self.callbacks.pop(0)()

    def test_load_all_then_refused_refresh_keeps_loaded_numbers_downloadable(self):
        self.ui["show_favorites"]()
        self.finish_page(self.page)
        table = self.ui["tree"]
        table.get_children.return_value = ("jm:41", "jm:42")
        table.selection.return_value = ("jm:42",)
        self.ui["favorite_action"]()
        self.assertTrue(self.ui["favorite_view"]["all"])
        self.finish_page(jm_source.LoggedOut())
        self.assertFalse(self.ui["favorite_view"]["all"])
        self.ui["more_favorites"]()
        self.assertFalse(self.requests)
        self.assertTrue(self.results["login"])
        self.ui["favorite_relogin"].pack.assert_called_once()
        self.ui["show_favorites"](reload_page=1)
        self.ui["show_favorites"](reload_page=1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.results["items"], self.page[0])
        self.finish_page(jm_source.LoggedOut())
        table.delete.assert_not_called()  # The selected row stayed in the actual list's rendering path.
        self.assertEqual((self.results["page"], self.results["total"], self.results["items"]), (1, 4, self.page[0]))
        for item in self.results["items"]:
            self.ui["update_result_actions"](item["number"])
            actions = dict(self.ui["offer"].call_args.args[2])
            actions["Download and add"]()
        self.assertEqual([c.args[0] for c in self.ui["tasks"].download.call_args_list], [["JM41"], ["JM42"]])
        self.assertIs(self.ui["JM"], self.session)
        self.assertEqual(read_session(self.library), self.session.session_data())
        self.ui["show_favorites"](reload_page=1)
        self.finish_page(([comic("99")], 1, []))
        self.assertEqual(self.results["items"], [comic("99")])
        self.assertFalse(self.results["login"])

    def test_reauthentication_retries_the_failed_page_and_other_accounts_get_fresh_lists(self):
        self.ui["show_favorites"]()
        self.finish_page(self.page)
        self.ui["favorite_action"]()
        self.finish_page(jm_source.LoggedOut())
        renewed = self.account("reader", "7")
        self.ui["use_jm_session"](renewed)
        self.assertEqual(self.ui["favorite_results"]["items"], self.page[0])
        self.finish_page(([comic("43")], 3, []))
        renewed.favorites.assert_called_once_with(2, "added", "0")
        self.ui["use_jm_session"](self.account("another reader", "8"))
        self.assertEqual(self.ui["favorite_results"]["items"], [])
        self.assertEqual(self.ui["favorite_kept"], {})
        self.ui["search_mode"].get.return_value = "library"
        self.ui["log_out"]()
        self.assertIsNone(read_session(self.library))

    def test_late_page_cannot_replace_another_folders_results(self):
        self.ui["show_favorites"]()
        self.ui["favorite_view"]["folder"] = "9"
        self.ui["show_favorites"]()
        self.finish_page(jm_source.LoggedOut())
        self.assertTrue(self.results["busy"])
        self.assertFalse(self.results["login"])
        self.finish_page(self.page)
        self.assertEqual(set(self.ui["favorite_kept"]), {("9", "added")})
        self.assertEqual(self.results["items"], self.page[0])

    def test_first_page_can_recover_without_signing_in_or_saving_a_one_time_login(self):
        write_session(self.library, None)
        self.ui["show_favorites"]()
        self.finish_page(jm_source.LoggedOut())
        self.assertTrue(self.results["login"])
        self.ui["show_favorites"](reload_page=1)
        self.finish_page(jm_source.Unreachable())
        self.assertFalse(self.results["login"])
        self.ui["show_favorites"](reload_page=1)
        self.finish_page(self.page)
        self.assertEqual(self.session.favorites.call_count, 3)
        self.assertEqual(self.results["items"], self.page[0])
        self.assertIsNone(read_session(self.library))
