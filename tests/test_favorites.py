"""Exercise the Favorites tab's callbacks without starting Tk or opening a user's library."""

import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from desktop_support import patch_for_test

from jmfolio.desktop.app import Application
from jmfolio.jm import jm_source
from jmfolio.library.library_store import read_session, write_session


def comic(number):
    return {"number": number, "title": "Book " + number, "author": "A", "category": ""}


class FavoritesTests(unittest.TestCase):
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
        self.ui = Application()
        self.ui.session.connected = True
        self.ui.jm_source = jm_source
        self.ui.JM = self.session
        self.ui.library = self.library
        self.ui.session.jm_call = self.request
        self.ui.jm_futures = set()
        self.ui.favorite_kept = {}
        self.ui.favorite_view = dict(run=0, folder="0", order="added", folders=[], all=False)
        self.ui.root = root
        self.ui.search_mode = mode
        self.ui.tasks = tasks
        self.ui.browser.near_the_end = Mock()
        self.ui.browser.online_tab = lambda: True
        self.ui.connection = {}
        self.ui.session.jm_message = str
        self.ui.selection.forget_covers = Mock()
        self.ui.account.update_login_button = Mock()
        self.ui.account_window = Mock()
        self.ui.comment_windows = {}
        self.ui.browse_kept = {}
        self.ui.footer.say = Mock()
        self.ui.session.try_new_component = Mock()
        self.ui.query = Mock()
        self.ui.tree = Mock()
        self.ui.browser.update_search_button = Mock()
        self.ui.catalog.show_empty_state = Mock()
        self.ui.catalog.detail = Mock()
        self.ui.folder_label = Mock()
        self.ui.folder_box = Mock()
        self.ui.favorite_text = Mock()
        self.ui.favorite_refresh = Mock()
        self.ui.favorite_more = Mock()
        self.ui.favorite_relogin = Mock()
        self.ui.result_state = Mock()
        self.mock_offer = patch_for_test(self, "jmfolio.desktop.selection.offer", Mock())
        self.ui.browser.result_status = str
        self.ui.remote.cloud_location = str
        self.ui.cloud = SimpleNamespace(books={})
        self.ui.catalog.in_library = lambda key: False
        self.ui.catalog.readable = dict
        self.ui.result_actions = None
        self.ui.result_choices = []
        self.ui.progress.library_transfer = lambda key: None
        self.ui.selection.show_result_transfer = Mock()
        self.ui.query.get.return_value = ""
        self.ui.tree.get_children.return_value = ()
        self.ui.favorite_relogin.winfo_manager.return_value = ""
        self.ui.browser.new_jm_results()
        self.ui.jm_results = self.results = self.ui.favorite_results
        self.page = ([comic("41"), comic("42")], 4, [])

    @staticmethod
    def account(name, number):
        session = jm_source.Source()
        session.restore_session(dict(username=name, user_id=number, cookies={"AVS": "session-" + number}))
        session.favorites = Mock()
        return session

    def request(self, work):
        future = Future()
        self.requests.append((future, work, self.ui.JM))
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
        self.ui.browser.show_favorites()
        self.finish_page(self.page)
        table = self.ui.tree
        table.get_children.return_value = ("jm:41", "jm:42")
        table.selection.return_value = ("jm:42",)
        self.ui.browser.favorite_action()
        self.assertTrue(self.ui.favorite_view["all"])
        self.finish_page(jm_source.LoggedOut())
        self.assertFalse(self.ui.favorite_view["all"])
        self.ui.browser.more_favorites()
        self.assertFalse(self.requests)
        self.assertTrue(self.results["login"])
        self.ui.favorite_relogin.pack.assert_called_once()
        self.ui.browser.show_favorites(reload_page=1)
        self.ui.browser.show_favorites(reload_page=1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.results["items"], self.page[0])
        self.finish_page(jm_source.LoggedOut())
        table.delete.assert_not_called()  # The selected row stayed in the actual list's rendering path.
        self.assertEqual(
            (self.results["page"], self.results["total"], self.results["items"]), (1, 4, self.page[0])
        )
        for item in self.results["items"]:
            self.ui.selection.update_result_actions(item["number"])
            actions = dict(self.mock_offer.call_args.args[2])
            actions["Download and add"]()
        self.assertEqual([c.args[0] for c in self.ui.tasks.download.call_args_list], [["JM41"], ["JM42"]])
        self.assertIs(self.ui.JM, self.session)
        self.assertEqual(read_session(self.library), self.session.session_data())
        self.ui.browser.show_favorites(reload_page=1)
        self.finish_page(([comic("99")], 1, []))
        self.assertEqual(self.results["items"], [comic("99")])
        self.assertFalse(self.results["login"])

    def test_reauthentication_retries_the_failed_page_and_other_accounts_get_fresh_lists(self):
        self.ui.browser.show_favorites()
        self.finish_page(self.page)
        self.ui.browser.favorite_action()
        self.finish_page(jm_source.LoggedOut())
        renewed = self.account("reader", "7")
        self.ui.account.use_jm_session(renewed)
        self.assertEqual(self.ui.favorite_results["items"], self.page[0])
        self.finish_page(([comic("43")], 3, []))
        renewed.favorites.assert_called_once_with(2, "added", "0")
        self.ui.account.use_jm_session(self.account("another reader", "8"))
        self.assertEqual(self.ui.favorite_results["items"], [])
        self.assertEqual(self.ui.favorite_kept, {})
        self.ui.search_mode.get.return_value = "library"
        self.ui.account.log_out()
        self.assertIsNone(read_session(self.library))

    def test_late_page_cannot_replace_another_folders_results(self):
        self.ui.browser.show_favorites()
        self.ui.favorite_view["folder"] = "9"
        self.ui.browser.show_favorites()
        self.finish_page(jm_source.LoggedOut())
        self.assertTrue(self.results["busy"])
        self.assertFalse(self.results["login"])
        self.finish_page(self.page)
        self.assertEqual(set(self.ui.favorite_kept), {("9", "added")})
        self.assertEqual(self.results["items"], self.page[0])

    def test_first_page_can_recover_without_signing_in_or_saving_a_one_time_login(self):
        write_session(self.library, None)
        self.ui.browser.show_favorites()
        self.finish_page(jm_source.LoggedOut())
        self.assertTrue(self.results["login"])
        self.ui.browser.show_favorites(reload_page=1)
        self.finish_page(jm_source.Unreachable())
        self.assertFalse(self.results["login"])
        self.ui.browser.show_favorites(reload_page=1)
        self.finish_page(self.page)
        self.assertEqual(self.session.favorites.call_count, 3)
        self.assertEqual(self.results["items"], self.page[0])
        self.assertIsNone(read_session(self.library))
