"""Startup, library update scope and menu behavior without a real account or user library."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from jmfolio import app_paths, i18n
from jmfolio.desktop import bootstrap
from jmfolio.desktop.viewer import bind_reader_keys
from jmfolio.desktop.app import Application, activate
from jmfolio.ui import theme

ROOT = Path(__file__).resolve().parents[1]


class ReaderKeyTests(unittest.TestCase):
    def test_arrows_move_one_page_and_leave_both_page_fields_and_chapter_picker_alone(self):
        keys, calls = {}, []
        window = SimpleNamespace(bind=keys.__setitem__)
        inputs = [object(), object(), object()]
        bind_reader_keys(window, inputs, calls.append, Mock(), Mock(), lambda d: calls.append(10 * d))
        for field in inputs:
            for callback in keys.values():
                self.assertIsNone(callback(SimpleNamespace(widget=field)))
        self.assertEqual(calls, [])
        for key in ("<Left>", "<Up>", "<Down>", "<Down>", "<Right>", "<Prior>", "<Next>"):
            keys[key](SimpleNamespace(widget=window))
        self.assertEqual(calls, [-1, -1, 1, 1, 1, -10, 10])


class StartupTests(unittest.TestCase):
    def test_launch_and_library_switch_leave_jm_idle(self):
        for switching in (False, True):
            with self.subTest(switching=switching):
                app = Mock(SELF_TEST=False, SELF_TEST_CHILD=False, SWITCH_CHILD=switching, AFTER_UPDATE=False,
                           WINDOWING="win32")
                activate(app, {"check_updates": False})
                app.account.update_login_button.assert_called_once_with()
                app.account.check_saved_login.assert_not_called()
                app.account.check_jm_connection.assert_not_called()
                app.session.connect.assert_not_called()
                app.jm_pool.submit.assert_not_called()
                app.root.after.assert_not_called()

    def test_source_assets_and_pointer_still_belong_to_the_checkout(self):
        self.assertEqual(app_paths.resource_dir(), ROOT)
        self.assertEqual(app_paths.program_dir(), ROOT)
        self.assertEqual(app_paths.pointer_file(), ROOT / ".folio-library")
        self.assertTrue((ROOT / "assets" / "JMFolio-128.png").is_file())

    def test_importing_the_entry_point_and_controllers_does_not_open_a_library(self):
        script = """
from unittest.mock import patch
with patch("tkinter.Tk", side_effect=AssertionError("unexpected Tk start")), \\
     patch("jmfolio.library.library_store.open_catalog", side_effect=AssertionError("opened catalog")):
    import folio
    from jmfolio.desktop.app import Application
    first, second = Application(), Application()
    assert first.filters is not second.filters
    assert first.filters.app is first
"""
        subprocess.run([sys.executable, "-c", script], cwd=ROOT, check=True, timeout=60)

    def test_bundled_windows_tcl_restores_cwd_and_environment_even_on_error(self):
        original = Path.cwd()
        with tempfile.TemporaryDirectory() as temp:
            program = Path(temp).resolve()
            resources = program / "_internal"
            scripts = resources / "_tcl_data"
            scripts.mkdir(parents=True)
            (scripts / "init.tcl").touch()

            def fake_tk():
                self.assertEqual(Path.cwd(), program)
                self.assertEqual(os.environ["TCL_LIBRARY"], "_internal/_tcl_data")
                raise RuntimeError("no display")

            with (
                patch.object(bootstrap, "FROZEN", True),
                patch.object(sys, "platform", "win32"),
                patch.object(bootstrap, "program_dir", return_value=program),
                patch.object(bootstrap, "resource_dir", return_value=resources),
                patch.dict(os.environ, TCL_LIBRARY="original"),
                patch("tkinter.Tk", side_effect=fake_tk),
            ):
                with self.assertRaisesRegex(RuntimeError, "no display"):
                    bootstrap.create_root()
                self.assertEqual(Path.cwd(), original)
                self.assertEqual(os.environ["TCL_LIBRARY"], "original")


class WindowCloseTests(unittest.TestCase):
    def setUp(self):
        self.app = app = Application()
        app.root = Mock()
        app.SELF_TEST = True
        app.self_test_status = 0
        app.import_running = False
        app.tasks = SimpleNamespace(stopping=False, rows={})
        app.search_row = Mock()
        app.order_controls = Mock()
        app.filter_controls = Mock()

    def test_search_controls_wrap_on_a_narrow_row(self):
        app = self.app
        app.search_row.winfo_width.return_value = 100
        app.order_controls.winfo_reqwidth.return_value = 70
        app.filter_controls.winfo_reqwidth.return_value = 75
        app.order_controls.pack_info.return_value = {"side": "right"}
        app.window.arrange_search()
        app.order_controls.pack_configure.assert_called_once()
        self.assertEqual(app.order_controls.pack_configure.call_args.kwargs["side"], "bottom")

    def test_resize_between_child_destructions_does_not_measure_missing_controls(self):
        app = self.app
        # Deliver the callback inside destroy(), independent of hidden-window event handling.
        app.root.destroy.side_effect = app.window.arrange_search
        app.startup.request_close()
        app.root.destroy.assert_called_once_with()
        app.search_row.winfo_width.assert_not_called()
        app.order_controls.winfo_reqwidth.assert_not_called()
        app.filter_controls.winfo_reqwidth.assert_not_called()

    def test_callback_error_during_close_fails_self_test_without_destroying_twice(self):
        app = self.app

        def fail_during_close():
            app.root.destroy.side_effect = None
            app.startup.report_callback_error(RuntimeError, RuntimeError("test callback"), None)

        app.root.destroy.side_effect = fail_during_close
        with tempfile.TemporaryDirectory() as tmp, patch("sys.stderr"):
            app.ERROR_LOG = Path(tmp) / "errors.log"
            app.startup.request_close()
            self.assertIn("test callback", app.ERROR_LOG.read_text(encoding="utf-8"))
        self.assertEqual(app.self_test_status, 1)
        app.root.destroy.assert_called_once_with()


class ConnectionStatusTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.language)
        i18n.set_language("zh")
        self.app = app = Application()
        app.search_mode = Mock()
        app.search_mode.get.return_value = "library"
        app.jm_status = Mock()
        app.disconnect_button = Mock()
        app.jm_chips = Mock()
        app.jm_chips.winfo_children.return_value = []
        app.connect_page = Mock()
        app.connect_page.winfo_manager.return_value = ""
        app.JM = Mock(user=None)

    def check_status(self, text, role):
        self.app.browser.show_connection()
        status = self.app.jm_status.configure.call_args.kwargs
        self.assertIn(text, status["text"])
        self.assertEqual(status["foreground"], theme.color(role))

    def test_connection_state_and_disconnect_button_follow_the_session_across_tabs(self):
        app = self.app
        app.session.connected = True
        for tab in ("jm", "favorites", "library"):
            with self.subTest(tab=tab):
                app.search_mode.get.return_value = tab
                app.disconnect_button.reset_mock()
                self.check_status("JM 已连接", "success")
                app.disconnect_button.pack.assert_called_once()
                app.disconnect_button.pack_forget.assert_not_called()
        self.assertIn("访客", app.browser.connection_hint())
        app.JM.user = "reader"
        self.assertIn("reader", app.browser.connection_hint())
        app.session.connected = False
        self.check_status("JM 未连接", "muted")
        app.disconnect_button.pack_forget.assert_called_once()
        app.search_mode.set.assert_not_called()
        app.connect_page.pack.assert_not_called()

    def test_library_shows_progress_and_failure_without_opening_explore(self):
        app = self.app
        self.check_status("JM 未连接", "muted")
        app.session.connecting = True
        self.check_status("JM 连接中", "warning")
        app.session.connecting = False
        app.session.error = "example error"
        self.check_status("JM 连接失败", "error")
        self.assertEqual(app.browser.connection_hint(), app.session.error)
        app.disconnect_button.pack.assert_not_called()
        app.connect_page.pack.assert_not_called()


class LibraryUpdateTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.language)
        i18n.set_language("en")
        self.app = app = Application()
        app.session.connected = True
        app.root = Mock()
        app.root.grab_current.return_value = None
        app.db = Mock()
        app.db.execute.return_value = [("JM1",), ("JM2",)]
        app.catalog.selected_keys = lambda: ["JM1"]
        app.cloud = SimpleNamespace(identifier="bucket", books={"JM2": {}, "JM3": {}}, writable=True)
        app.tasks = Mock()
        app.switch_pending = False

    @patch("jmfolio.desktop.review.dialogs.confirm_action", return_value=True)
    def test_offline_whole_check_has_one_prompt_and_waits_for_connection(self, ask):
        self.app.session.connected = False
        self.app.tasks.stopping = False
        self.app.session._start_connection = Mock()
        self.app.review.verify_selected(whole=True, fresh=True)
        ask.assert_called_once()
        self.assertIn("3 comics", ask.call_args.args[2])
        self.assertIn("shared cloud", ask.call_args.args[2])
        self.assertEqual(ask.call_args.args[3], "Connect and check")
        self.app.tasks.verify.assert_not_called()
        self.app.session.connected = True
        self.assertIn("18+", ask.call_args.args[2])
        self.app.session._start_connection.call_args.args[0]()
        self.app.tasks.verify.assert_called_once_with(["JM1", "JM2", "JM3"], whole=True, local_only=False)

    @patch("jmfolio.desktop.review.dialogs.confirm_action")
    def test_check_covers_hidden_books_deduplicates_and_needs_confirmation(self, ask):
        ask.return_value = False
        self.app.review.verify_selected(whole=True, fresh=True)
        self.app.tasks.verify.assert_not_called()
        prompt = ask.call_args.args[2]
        for word in ("3 comics", "hidden", "ZIP", "Recently Deleted", "shared cloud"):
            self.assertIn(word, prompt)
        ask.return_value = True
        self.app.review.verify_selected(whole=True, fresh=True)
        self.app.tasks.verify.assert_called_once_with(["JM1", "JM2", "JM3"], whole=True, local_only=False)

    @patch("jmfolio.desktop.review.dialogs.confirm_action", return_value=True)
    def test_local_fallback_does_not_include_remote_books(self, ask):
        self.app.review.verify_selected(whole=True, local_only=True)
        self.assertIn("2 local comics", ask.call_args.args[2])
        self.assertNotIn("shared cloud", ask.call_args.args[2])
        self.app.tasks.verify.assert_called_once_with(["JM1", "JM2"], whole=True, local_only=True)

    @patch("jmfolio.desktop.review.dialogs.confirm_action", return_value=False)
    def test_read_only_cloud_does_not_warn_about_writing(self, ask):
        self.app.cloud.writable = False
        self.app.review.verify_selected(whole=True, fresh=True)
        self.assertNotIn("shared cloud", ask.call_args.args[2])
        self.app.tasks.verify.assert_not_called()
