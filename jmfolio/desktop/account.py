"""JM authentication, persisted sessions and connectivity."""

import datetime
import shutil
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from jmfolio.desktop.controller import Controller
from jmfolio.i18n import (
    tr,
)
from jmfolio.jm.jm_login import JMLoginCredentials
from jmfolio.library.library_store import (
    read_session,
    write_session,
)
from jmfolio.ui import dialogs
from jmfolio.ui.dialogs import WrapLabel


class Account(Controller):
    def update_login_button(self):
        """The login button says whether an account is logged in, and My favorites is a tab while one is. Without
        an account the tab goes, and Explore JMComic takes its place if it was on screen."""
        app = self.app
        if not app.session.connected:
            app.login_button.configure(
                text=tr("Connecting to JMComic…") if app.session.connecting else tr("JM disconnected · Open Explore"),
                state="disabled" if app.session.connecting else "normal",
                command=app.browser.open_explore,
            )
        else:
            app.login_button.configure(
                text=tr("JM account ({name})", name=app.JM.user) if app.JM.user else tr("Log in to JMComic…"),
                state="normal",
                command=self.log_in,
            )
        app.favorites_tab.configure(state="normal")
        app.root.after_idle(app.window.arrange_header)
        if app.JM.user:
            if not app.favorites_tab.winfo_manager():
                app.favorites_tab.pack(side="left")
        else:
            app.favorites_tab.pack_forget()
            if app.search_mode.get() == "favorites":
                app.search_mode.set("jm")
                app.browser.set_search_mode()

    def use_jm_session(self, session):
        app = self.app
        previous_id = app.JM.session_data().get("user_id")
        same_account = previous_id and previous_id == session.session_data().get("user_id")
        retry_page = app.favorite_results.get("retry_page") if same_account else None
        app.JM = session
        app.browser.new_jm_results()
        app.jm_results = app.favorite_results if app.search_mode.get() == "favorites" else app.explore_results
        # Another account may see other covers.
        app.selection.forget_covers()
        # Another account may be shown other lists, and has favorites and folders of its own.
        app.browse_kept.clear()
        if not same_account:
            app.favorite_kept.clear()
            app.favorite_view.update(folder="0", folders=[])
        app.favorite_view.update(run=app.favorite_view["run"] + 1, all=False)
        self.update_login_button()
        app.account_window.session_changed()
        if app.search_mode.get() == "jm":
            app.browser.show_jm_results()
        elif app.search_mode.get() == "favorites":
            app.browser.show_favorites(reload_page=retry_page)

    def log_out(self):
        """Log out of JMComic: the login of this session, and the one kept in the library. Returns whether it was done."""
        app = self.app
        try:
            write_session(app.library, None)
        except OSError as error:
            messagebox.showerror(tr("Could not save the changes"), str(error), parent=app.root)
            return False
        app.JM.logout()
        self.use_jm_session(app.jm_source.Source())
        app.footer.say(tr("Logged out of JMComic"), "ok")
        # A JM component that waited for the login to end.
        app.session.try_new_component()
        return True

    def log_in(self, then=None, *, again=False, username=""):
        """Offer the remembered login. Only submitting the form starts a JM login and its pending action."""
        app = self.app
        if not app.session.connected:
            app.session.request(
                tr("Connect and log in"), tr("Connect to JMComic to use your account."),
                lambda: self.log_in(then, again=again, username=username),
            )
            return
        if app.JM.user and not again:
            if then is None:
                app.account_window.show()
            else:
                then()
            return
        window = dialogs.Window(app.root)
        window.title(tr("Log in to JMComic"))
        window.resizable(False, False)
        window.transient(app.root)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        status = WrapLabel(frame, 340, justify="left")

        def show_error(message):
            status.set(message)
            status.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))

        credentials = saved = None
        try:
            credentials = JMLoginCredentials(app.library)
            saved = credentials.read()
        except Exception:
            show_error(tr("Could not read the saved login."))
        account = username or (saved[0] if saved else "")
        if again and app.JM.user:
            account = app.JM.user
        ttk.Label(frame, text=tr("Account")).grid(row=0, column=0, sticky="w", pady=4)
        name = ttk.Entry(frame, width=32)
        name.grid(row=0, column=1, pady=4)
        name.insert(0, account)
        ttk.Label(frame, text=tr("Password")).grid(row=1, column=0, sticky="w", pady=4, padx=(0, 8))
        password = ttk.Entry(frame, width=32, show="•")
        password.grid(row=1, column=1, pady=4)
        autofilled = bool(saved and account == saved[0])
        if autofilled:
            password.insert(0, saved[1])

            def change_account(new_name):
                if new_name != account:
                    if saved and password.get() == saved[1]:
                        password.delete(0, "end")
                    name.configure(validate="none")
                return True

            name.configure(validate="key", validatecommand=(name.register(change_account), "%P"))
        remember = tk.BooleanVar(master=window, value=not again or read_session(app.library) is not None)
        keep = ttk.Checkbutton(frame, text=tr("Keep me logged in"), variable=remember)
        keep.grid(row=2, column=0, columnspan=2, sticky="w")
        remember_credentials = tk.BooleanVar(master=window, value=autofilled)

        def toggle_credentials():
            nonlocal saved
            if remember_credentials.get() or not saved or saved[0] != account:
                return
            try:
                credentials.forget()
            except Exception:
                remember_credentials.set(True)
                show_error(tr("Could not remove the saved login files."))
            else:
                if password.get() == saved[1]:
                    password.delete(0, "end")
                saved = None
                status.grid_remove()

        save_login = ttk.Checkbutton(
            frame,
            text=tr("Remember account and password"),
            variable=remember_credentials,
            command=toggle_credentials,
        )
        save_login.grid(row=3, column=0, columnspan=2, sticky="w")
        if credentials is None:
            save_login.configure(state="disabled")
        buttons = ttk.Frame(frame)
        WrapLabel(
            frame, 340,
            text=tr("A saved session is checked only when you connect. Remembering your password lets JMFolio fill it in and retry an expired login once."),
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))

        def set_pending(pending):
            state = "disabled" if pending else "normal"
            for widget in (name, password, keep, submit_button):
                widget.configure(state=state)
            submit_button.configure(text=tr("Logging in…") if pending else tr("Log in"))
            if credentials is not None:
                save_login.configure(state=state)

        def submit(_=None):
            if submit_button.instate(["disabled"]):
                return
            user, secret = name.get().strip(), password.get()
            if not user or not secret:
                show_error(tr("Enter the account name and the password."))
                return
            status.grid_remove()
            set_pending(True)
            previous = app.JM
            candidate = app.jm_source.Source()
            future = app.session.jm_call(candidate.login, user, secret)

            def finish():
                if not future.done():
                    app.root.after(100, finish)
                    return
                app.jm_futures.discard(future)
                if not window.winfo_exists():
                    return
                if app.JM is not previous:
                    show_error(tr("Enter the account name and the password."))
                    set_pending(False)
                    return
                try:
                    future.result()
                except Exception as error:
                    show_error(app.session.jm_message(error))
                    set_pending(False)
                    return
                try:
                    write_session(app.library, candidate.session_data() if remember.get() else None)
                except (OSError, ValueError) as error:
                    messagebox.showwarning(
                        tr("Keep me logged in"),
                        tr("Logged in for this session only. {reason}", reason=error),
                        parent=window,
                    )
                if remember_credentials.get() and saved != (user, secret):
                    try:
                        credentials.save(user, secret)
                    except Exception:
                        messagebox.showwarning(
                            tr("Remember account and password"),
                            tr("Logged in, but the login files could not be saved in this library."),
                            parent=window,
                        )
                window.destroy()
                repeat_search = (app.search_mode.get() == "jm" and app.jm_results["text"]
                                 and app.query.get().strip() == app.jm_results["text"])
                self.use_jm_session(candidate)
                app.footer.say(tr("Logged in to JMComic as {name}", name=user), "ok")
                if repeat_search:
                    app.browser.run_jm_search()
                if then is not None:
                    then()

            app.root.after(100, finish)

        submit_button = ttk.Button(buttons, text=tr("Log in"), command=submit)
        submit_button.pack(side="right")
        ttk.Button(buttons, text=tr("Cancel"), command=window.destroy).pack(side="right", padx=(0, 6))
        window.bind("<Return>", submit)
        window.bind("<Escape>", lambda _: window.destroy())
        if autofilled:
            submit_button.focus_set()
        else:
            (password if account else name).focus_set()
        try:
            window.grab_set()
        except tk.TclError:
            pass

    def restore_login(self, guest, saved):
        """Worker for an explicit connection. Never send a password on a network error."""
        app = self.app
        if not saved:
            return guest, ""
        session = app.jm_source.Source()
        session.restore_session(saved)
        try:
            session.account()
        except app.jm_source.LoggedOut:
            pass
        except Exception:
            return guest, tr("Could not check your JM login. Your session was kept.")
        else:
            return session, ""
        try:
            pair = JMLoginCredentials(app.library).read()
        except (OSError, ValueError, ImportError):
            return guest, tr("Could not read the saved login.")
        if pair and pair[0] == saved["username"]:
            candidate = app.jm_source.Source()
            try:
                candidate.login(*pair)
            except Exception as error:
                return guest, app.session.jm_message(error)
            data = candidate.session_data()
            if data.get("username") == saved["username"] and (
                not saved["user_id"] or data.get("user_id") == saved["user_id"]
            ):
                return candidate, ""
        return guest, tr("Your JM login expired. Log in again.")

    def test_connection(self):
        """Test the catalog service, and with one comic selected the pages of that comic, separately."""
        app = self.app
        selection = app.tree.selection()
        key = app.catalog.current() or (
            "JM" + selection[0][3:] if len(selection) == 1 and selection[0].startswith("jm:") else None
        )
        window = dialogs.Window(app.root)
        window.title(tr("Test connection"))
        window.resizable(False, False)
        window.transient(app.root)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        catalog = tk.StringVar(master=window, value=app.connection["catalog"] or tr("Not tested"))
        pages = tk.StringVar(master=window, value=app.connection["pages"] or tr("Not tested"))
        when = tk.StringVar(
            master=window,
            value=tr("Last test: {time}", time=app.connection["time"]) if app.connection["time"] else "",
        )
        for row, (label, value) in enumerate(((tr("Catalog service"), catalog), (tr("Comic images"), pages))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="nw", pady=4, padx=(0, 12))
            WrapLabel(frame, 320, textvariable=value, justify="left").grid(row=row, column=1, sticky="w", pady=4)
        ttk.Label(frame, textvariable=when).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        def run():
            if not app.session.connected:
                app.session.request(
                    tr("Connect and test"), tr("Test the JMComic catalog and, if selected, this comic’s images."),
                    lambda: run() if window.winfo_exists() else None,
                )
                return
            button.configure(state="disabled")
            catalog.set(tr("Testing…"))
            pages.set(tr("Testing…") if key else tr("Not tested · select one comic to test its images"))
            folder = Path(tempfile.mkdtemp(prefix="jm-test-", dir=app.temp_dir))
            session = app.JM

            def work():
                out = {}
                try:
                    out["catalog"] = session.test_catalog()
                except Exception as error:
                    out["catalog error"] = error
                if key and session is app.JM:
                    try:
                        out["pages"] = session.test_images(key[2:], folder)
                    except Exception as error:
                        out["pages error"] = error
                return out

            future = app.session.jm_call(work)

            def finish():
                if not future.done():
                    app.root.after(150, finish)
                    return
                shutil.rmtree(folder, ignore_errors=True)
                app.jm_futures.discard(future)
                if session is not app.JM:
                    if window.winfo_exists():
                        window.destroy()
                    return
                out = future.result()
                app.connection["catalog"] = (
                    tr("The catalog is reachable")
                    if "catalog" in out
                    else app.session.jm_message(out["catalog error"])
                )
                if key:
                    app.connection["pages"] = (
                        tr("Images of {key} can be loaded", key=key)
                        if "pages" in out
                        else app.session.jm_message(out["pages error"])
                    )
                app.connection["time"] = datetime.datetime.now().strftime("%H:%M:%S")
                if window.winfo_exists():
                    catalog.set(app.connection["catalog"])
                    pages.set(
                        app.connection["pages"] if key else tr("Not tested · select one comic to test its images")
                    )
                    when.set(tr("Last test: {time}", time=app.connection["time"]))
                    button.configure(state="normal")

            app.root.after(150, finish)

        button = ttk.Button(
            frame, text=tr("Test this comic's connection") if key else tr("Test connection"), command=run
        )
        button.grid(row=3, column=1, sticky="e", pady=(12, 0))
        window.bind("<Escape>", lambda _: window.destroy())

    def keep_session(self, session):
        """Save renewed cookies or a recovered account number for the current kept session."""
        saved = read_session(self.app.library)
        data = session.session_data()
        if (
            session is self.app.JM
            and saved
            and saved["username"] == data.get("username")
            and (not saved["user_id"] or saved["user_id"] == data.get("user_id"))
            and data.get("cookies")
            and saved != data
        ):
            try:
                write_session(self.app.library, data)
            except (OSError, ValueError):
                # The kept login stays as it was; it is checked when the user next connects.
                pass
