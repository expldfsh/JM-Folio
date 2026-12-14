"""Exercise remembered logins using temporary libraries and fictional accounts."""

import gc
import os
import shutil
import tkinter as tk
import unittest
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk
from unittest.mock import Mock, patch

from desktop_support import patch_for_test

from jmfolio.desktop.app import Application
from jmfolio.jm import jm_source
from jmfolio.jm.jm_login import JMLoginCredentials
from jmfolio.library.library_secret import MAX_FILE
from jmfolio.library.library_store import read_session, write_session


class IsolatedLoginTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.library = self.base / "library"
        self.library.mkdir()


class CredentialsTests(IsolatedLoginTests):
    def test_files_travel_with_library_and_forget_removes_both(self):
        saved = JMLoginCredentials(self.library)
        self.assertIsNone(saved.read())
        saved.forget()
        self.assertEqual(list(self.library.iterdir()), [])
        pair = ("测试读者", 'example "password"')
        saved.save(*pair)
        self.assertEqual({p.name for p in self.library.iterdir()}, {".jm-login.enc", ".jm-login.key"})
        first = saved.secret.file.read_bytes()
        for value in pair:
            self.assertNotIn(value.encode(), first)
        self.assertEqual(len(saved.secret.key_file.read_bytes()), 32)
        if os.name == "posix":
            self.assertEqual(saved.secret.key_file.stat().st_mode & 0o077, 0)
        saved.save(*pair)
        self.assertNotEqual(first, saved.secret.file.read_bytes())
        write_session(self.library, {"username": pair[0], "cookies": {"AVS": "example-session"}})
        write_session(self.library, None)
        self.assertIsNone(read_session(self.library))
        copied = JMLoginCredentials(shutil.copytree(self.library, self.base / "copied library"))
        self.assertEqual(copied.read(), pair)
        copied.forget()
        self.assertEqual(saved.read(), pair)
        moved = JMLoginCredentials(self.library.rename(self.base / "moved library"))
        self.assertEqual(moved.read(), pair)
        moved.forget()
        moved.forget()
        self.assertEqual(list(moved.folder.iterdir()), [])

    def test_missing_key_or_damaged_file_never_falls_back_outside_the_library(self):
        saved = JMLoginCredentials(self.library)
        saved.save("reader", "test secret")
        raw = saved.secret.file.read_bytes()
        for damaged in (raw[:-1], raw[:-1] + bytes([raw[-1] ^ 1]), b"plaintext", bytes(MAX_FILE + 1)):
            saved.secret.file.write_bytes(damaged)
            with self.assertRaises(ValueError):
                saved.read()
        saved.secret.file.write_bytes(raw)
        saved.secret.key_file.unlink()
        with self.assertRaises(FileNotFoundError):
            saved.read()
        saved.secret.key_file.write_bytes(b"broken")
        saved.save("new reader", "replacement")
        self.assertEqual(saved.read(), ("new reader", "replacement"))

    def test_unwritable_library_does_not_fall_back_to_another_folder(self):
        saved = JMLoginCredentials(self.library)
        with patch("jmfolio.library.library_secret.atomic", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                saved.save("reader", "password")
        self.assertEqual(list(self.library.iterdir()), [])
        self.assertEqual(list(self.base.iterdir()), [self.library])

    def test_failed_first_write_removes_its_staged_key(self):
        from jmfolio.library.library_store import atomic

        saved = JMLoginCredentials(self.library)

        def fail_on_ciphertext(path, data):
            if path == saved.secret.file:
                raise OSError("disk full")
            atomic(path, data)

        with patch("jmfolio.library.library_secret.atomic", side_effect=fail_on_ciphertext):
            with self.assertRaises(OSError):
                saved.save("reader", "password")
        self.assertEqual(list(self.library.iterdir()), [])


class StartupLoginTests(IsolatedLoginTests):
    def setUp(self):
        super().setUp()
        self.saved = dict(username="reader", user_id="7", cookies={"AVS": "old"})
        self.fresh = {**self.saved, "cookies": {"AVS": "new"}}
        write_session(self.library, self.saved)
        self.credentials = JMLoginCredentials(self.library)
        self.session = jm_source.Source()
        self.session.restore_session(self.saved)
        self.session.account = Mock(side_effect=jm_source.LoggedOut())
        self.pending = []
        self.ui = Application()
        self.ui.JM = self.session
        self.ui.jm_source = jm_source
        self.ui.library = self.library
        self.ui.root = Mock()
        self.ui.window.arrange_header = Mock()
        self.ui.login_button = Mock()
        self.ui.favorites_tab = Mock()
        self.ui.account.log_in = Mock()
        self.ui.search_mode = Mock()
        self.ui.footer.say = Mock()
        self.ui.account.use_jm_session = self.activate
        self.ui.account.run_jm_probe = lambda work, done: self.pending.append((work, done))
        login = patch.object(
            jm_source.Source,
            "login",
            autospec=True,
            side_effect=lambda candidate, user, password: candidate.restore_session(self.fresh),
        )
        self.login = login.start()
        self.addCleanup(login.stop)

    def activate(self, session):
        self.ui.JM = session
        self.ui.account.update_login_button()

    def finish_request(self):
        work, done = self.pending.pop(0)
        try:
            work()
        except Exception as error:
            done(error)
        else:
            done(None)

    def test_remembered_password_alone_does_not_sign_in_after_logout(self):
        self.credentials.save("reader", "demo")
        write_session(self.library, None)
        self.session.logout()
        self.ui.account.check_saved_login()
        self.assertFalse(self.pending)

    def test_valid_session_saves_renewed_cookie_without_reading_password(self):
        self.session.account.side_effect = lambda: self.session.restore_session(self.fresh)
        with patch.object(JMLoginCredentials, "read") as read:
            self.ui.account.check_saved_login()
            self.finish_request()
            read.assert_not_called()
        self.assertEqual(read_session(self.library), self.fresh)
        self.assertIs(self.ui.JM, self.session)
        self.assertFalse(self.pending)

    def test_network_failure_keeps_the_session_without_submitting_a_password(self):
        self.credentials.save("reader", "demo")
        self.session.account.side_effect = jm_source.Unreachable()
        self.ui.account.check_saved_login()
        self.finish_request()
        self.assertIs(self.ui.JM, self.session)
        self.assertEqual(read_session(self.library), self.saved)
        self.assertFalse(self.pending)

    def test_expiry_reauthenticates_once_and_saves_the_new_session(self):
        self.credentials.save("reader", "demo")
        self.ui.account.check_saved_login()
        self.finish_request()
        self.ui.favorites_tab.configure.assert_called_once_with(state="disabled")
        self.finish_request()
        self.login.assert_called_once_with(self.ui.JM, "reader", "demo")
        self.assertIsNot(self.ui.JM, self.session)
        self.assertEqual(read_session(self.library), self.fresh)
        self.ui.favorites_tab.configure.assert_called_with(state="normal")
        self.assertFalse(self.pending)

    def test_missing_mismatched_or_unreadable_password_offers_the_original_account(self):
        for user in (None, "other", "reader"):
            with self.subTest(user=user):
                self.ui.JM = self.session
                if user:
                    self.credentials.save(user, "demo")
                if user == "reader":
                    self.credentials.secret.key_file.unlink()
                self.ui.account.check_saved_login()
                self.finish_request()
                self.assertFalse(self.pending)
                self.assertIsNone(self.ui.JM.user)
                self.ui.login_button.configure.call_args.kwargs["command"]()
                self.ui.account.log_in.assert_called_with(username="reader")
        self.login.assert_not_called()

    def test_rejected_password_does_not_loop_or_overwrite_the_saved_credentials(self):
        self.credentials.save("reader", "demo")
        self.login.side_effect = jm_source.LoginFailed()
        self.ui.account.check_saved_login()
        self.finish_request()
        self.finish_request()
        self.login.assert_called_once()
        self.assertFalse(self.pending)
        self.assertIsNone(self.ui.JM.user)
        self.assertEqual(self.credentials.read(), ("reader", "demo"))

    def test_late_login_cannot_restore_a_session_after_logout(self):
        self.credentials.save("reader", "demo")
        self.ui.account.check_saved_login()
        self.finish_request()
        work, done = self.pending.pop()
        work()
        write_session(self.library, None)
        self.activate(jm_source.Source())
        done(None)
        self.assertIsNone(self.ui.JM.user)
        self.assertIsNone(read_session(self.library))


class LoginDialogTests(IsolatedLoginTests):
    @classmethod
    def tearDownClass(cls):
        # Dispose of Tk variables on the main thread before the network tests start their workers.
        gc.collect()

    def setUp(self):
        super().setUp()
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.result = Future()
        self.result.set_result(None)

        def request(login, user, password):
            login.__self__.restore_session({"username": user, "cookies": {"AVS": "demo"}, "user_id": "7"})
            return self.result

        self.request = Mock(side_effect=request)
        self.root.after = lambda delay, callback: callback()
        self.ui = Application()
        self.ui.root = self.root
        self.mock_messagebox = patch_for_test(self, "jmfolio.desktop.account.messagebox", Mock())
        self.ui.session.jm_message = str
        self.ui.JM = jm_source.Source()
        self.ui.jm_source = jm_source
        self.ui.session.jm_call = self.request
        self.ui.jm_futures = set()
        self.ui.library = self.library
        self.ui.search_mode = Mock()
        self.ui.footer.say = Mock()
        self.ui.session.try_new_component = Mock()
        self.ui.account.use_jm_session = lambda session: setattr(self.ui, "JM", session)
        self.addCleanup(vars(self.ui).clear)

    def open_form(self, again=False):
        self.ui.account.log_in(again=again)
        self.window = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))

        def children(parent):
            for child in parent.winfo_children():
                yield child
                yield from children(child)

        widgets = list(children(self.window))
        self.name, self.password = [w for w in widgets if isinstance(w, ttk.Entry)]
        buttons = {w.cget("text"): w for w in widgets if isinstance(w, (ttk.Button, ttk.Checkbutton))}
        self.login = buttons["Log in"]
        self.remember = buttons["Remember account and password"]
        self.keep = buttons["Keep me logged in"]

    def test_idle_dialog_is_compact_and_a_failed_login_can_be_retried(self):
        self.open_form()
        frame = self.name.master

        def labels():
            return {w.cget("text") for w in frame.grid_slaves() if isinstance(w, ttk.Label)}

        self.assertEqual(labels(), {"Account", "Password"})
        self.assertEqual({b.cget("text") for b in self.login.master.pack_slaves()}, {"Log in", "Cancel"})
        self.assertFalse(any(getattr(w, "hint", None) for w in frame.grid_slaves()))

        self.login.invoke()
        self.assertIn("Enter the account name and the password.", labels())
        self.request.assert_not_called()
        self.name.insert(0, "reader")
        self.password.insert(0, "demo pass")
        self.result = Future()
        self.root.after = Mock()
        self.login.invoke()
        self.assertEqual(labels(), {"Account", "Password"})
        self.assertEqual(self.login.cget("text"), "Logging in…")
        self.assertTrue(self.login.instate(["disabled"]))
        self.result.set_exception(jm_source.LoginFailed("Login failed"))
        self.root.after.call_args.args[1]()
        self.assertIn("Login failed", labels())
        self.assertEqual(self.login.cget("text"), "Log in")
        self.assertFalse(self.login.instate(["disabled"]))

    def test_one_click_after_logout_and_expiry_and_forget_without_signing_in(self):
        self.open_form()
        self.assertFalse(self.remember.instate(["selected"]))
        self.name.insert(0, "reader")
        self.password.insert(0, "demo pass")
        self.keep.invoke()
        self.remember.invoke()
        self.login.invoke()
        self.assertIsNone(read_session(self.library))
        self.ui.account.log_out()
        self.open_form()
        self.assertEqual((self.name.get(), self.password.get()), ("reader", "demo pass"))
        self.assertTrue(self.password.cget("show"))
        self.assertEqual(self.request.call_count, 1)
        self.login.invoke()
        self.assertEqual(self.request.call_args.args[1:], ("reader", "demo pass"))
        self.open_form(again=True)
        self.assertEqual((self.name.get(), self.password.get()), ("reader", "demo pass"))
        self.remember.invoke()
        self.window.destroy()
        self.ui.account.log_out()
        self.open_form()
        self.assertEqual((self.name.get(), self.password.get()), ("", ""))
        self.assertEqual(self.request.call_count, 2)

    def test_failed_account_change_preserves_saved_login_and_leaves_the_form_ready_to_retry(self):
        saved = JMLoginCredentials(self.library)
        saved.save("previous", "old demo pass")
        self.open_form()
        self.name.delete(0, "end")
        self.name.insert(0, "new account")
        self.assertEqual(self.password.get(), "")
        self.password.insert(0, "new demo pass")
        self.result = Future()
        self.result.set_exception(jm_source.LoginFailed())
        self.login.invoke()
        self.assertEqual(saved.read(), ("previous", "old demo pass"))
        self.assertEqual(self.password.get(), "new demo pass")
        self.assertFalse(self.login.instate(["disabled"]))
        self.result = Future()
        self.result.set_result(None)
        self.login.invoke()
        self.assertEqual(saved.read(), ("new account", "new demo pass"))

    def test_login_with_remember_unchecked_creates_no_login_file_or_key(self):
        self.open_form()
        self.name.insert(0, "manual reader")
        self.password.insert(0, "example")
        self.login.invoke()
        self.assertEqual(self.ui.JM.user, "manual reader")
        self.assertIsNotNone(read_session(self.library))
        self.assertFalse((self.library / ".jm-login.enc").exists() or (self.library / ".jm-login.key").exists())

    def test_damaged_file_can_be_replaced_by_a_successful_manual_login(self):
        saved = JMLoginCredentials(self.library)
        saved.save("previous", "old demo password")
        encrypted = self.library / ".jm-login.enc"
        encrypted.write_bytes(b"corrupt")
        self.open_form()
        self.assertEqual((self.name.get(), self.password.get()), ("", ""))
        self.assertFalse(self.remember.instate(["disabled"]))
        self.name.insert(0, "reader")
        self.password.insert(0, "demo pass")
        self.remember.invoke()
        self.login.invoke()
        self.assertEqual(self.ui.JM.user, "reader")
        self.assertIsNotNone(read_session(self.library))
        self.assertEqual(saved.read(), ("reader", "demo pass"))

    def test_relogin_for_another_account_starts_blank_and_a_file_write_error_still_allows_login(self):
        saved = JMLoginCredentials(self.library)
        saved.save("first reader", "first demo pass")
        self.ui.JM.restore_session({"username": "second reader", "cookies": {"AVS": "expired"}, "user_id": "8"})
        self.open_form(again=True)
        self.assertEqual((self.name.get(), self.password.get()), ("second reader", ""))
        self.assertFalse(self.remember.instate(["selected"]))
        self.password.insert(0, "second demo pass")
        self.remember.invoke()
        with patch("jmfolio.library.library_secret.atomic", side_effect=OSError("read only")):
            self.login.invoke()
        self.mock_messagebox.showwarning.assert_called_once()
        self.assertEqual(self.ui.JM.session_data()["cookies"], {"AVS": "demo"})
        self.assertEqual(saved.read(), ("first reader", "first demo pass"))
