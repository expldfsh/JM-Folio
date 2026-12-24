"""JM calls, component activation and session errors."""

from threading import Event
from tkinter import messagebox

from jmfolio.desktop.controller import Controller
from jmfolio.i18n import tr
from jmfolio.jm.routes import service_hosts
from jmfolio.library.library_store import read_session, read_settings, write_settings
from jmfolio.ui import dialogs
from jmfolio.updates import components


class JMSession(Controller):
    def __init__(self, app):
        super().__init__(app)
        # Permission belongs to this window only. A cookie, a successful diagnostic and
        # an R2 connection are never permission to contact JMComic.
        self.connected = False
        self.connecting = False
        self.error = ""
        self.preferred = self.last = self.applied = ""
        self.results = ()
        self.stopped = Event()

    def load_routes(self, settings):
        """These are hints, never domains to add to the component's list."""
        def host(key):
            return next(iter(service_hosts([settings.get(key)])), "")

        self.preferred = host("jm_preferred_route")
        self.last = host("jm_last_route")

    def prefer(self, host):
        if host and host not in self.app.jm_source.route_hosts():
            raise ValueError(tr("This route is no longer listed. Check the routes again."))
        settings = read_settings(self.app.library)
        if host:
            settings["jm_preferred_route"] = host
        else:
            settings.pop("jm_preferred_route", None)
        write_settings(self.app.library, settings)
        self.preferred = host
        self.app.browser.show_connection()

    def remember_route(self):
        routes = self.app.JM.routes
        if not routes.service or routes.service not in routes.order or routes.service == self.last:
            return
        self.last = routes.service
        try:
            settings = read_settings(self.app.library)
            write_settings(self.app.library, {**settings, "jm_last_route": self.last})
        except OSError:
            # A read-only library must not prevent the user from reading online.
            pass

    def connect(self, then=None):
        """Explore and its Retry button use the same prompt as action-specific connections."""
        self.request(tr("Continue to JMComic"), "", then)

    def request(self, action, reason, then, *, full=False):
        """Ask once per connection, before reading a saved login or making any JM request."""
        app = self.app
        if app.switch_pending or app.tasks.stopping:
            return
        if self.connected:
            if then is not None:
                then()
            return
        if self.connecting:
            app.footer.say(tr("JMComic is still connecting. Try this action again once connected."))
            return

        warning = tr(
            "JMComic may contain adult content (18+). Continue only if you are at least 18 and local law allows access."
        )
        if reason:
            warning += "\n\n" + reason
        if dialogs.confirm_action(app.root, tr("18+ content warning"), warning, action, neutral=True):
            self._start_connection(then, full=full)

    def _start_connection(self, then, *, full=False):
        app = self.app
        self.connecting, self.error = True, ""
        self.results = ()
        self.stopped = stopped = Event()
        self.applied = preferred = self.preferred
        last = self.last
        app.account.update_login_button()
        app.browser.show_connection()
        app.footer.say(tr("Checking JM service routes…"), notice=False)

        saved = read_session(app.library)
        guest = app.jm_source.Source()

        def work():
            # Probe as a guest. Account recovery runs once, never when starting offline.
            guest.connect(preferred, last, full=full, stopped=stopped)
            if stopped.is_set():
                raise app.jm_source.Cancelled()
            return app.account.restore_login(guest, saved)

        future = app.jm_pool.submit(work)
        app.jm_futures.add(future)

        def finish():
            if stopped.is_set() or app.closing:
                app.jm_futures.discard(future)
                return
            if not future.done() or app.switch_pending or app.tasks.stopping:
                app.root.after(100, finish)
                return
            app.jm_futures.discard(future)
            self.connecting = False
            self.results = guest.routes.results
            try:
                session, warning = future.result()
            except Exception as exc:
                self.error = self.jm_message(exc) or tr("Could not connect to JMComic")
                if self.results and all(item.error for item in self.results):
                    self.error = tr(
                        "None of the {count} JM routes responded correctly. Check your network or open Route settings to retry.",
                        count=len(self.results),
                    )
                app.account.update_login_button()
                app.browser.show_connection()
                app.footer.say(tr("Could not connect to JMComic"), "failed", notice=False)
                if not app.browser.online_tab() and app.route_panel.window is None:
                    messagebox.showwarning(tr("Could not connect to JMComic"), self.error, parent=app.root)
                return
            if saved and read_session(app.library) != saved:
                # A late reply must not undo a logout.
                session, warning = guest, ""
            if preferred not in guest.routes.order:
                self.applied = ""
            self.connected = True
            app.account.use_jm_session(session)
            self.remember_route()
            if session.user:
                app.account.keep_session(session)
            elif warning and saved:
                app.login_button.configure(
                    text=tr("Log in again…"), command=lambda: app.account.log_in(username=saved["username"])
                )
            app.browser.show_connection()
            app.footer.say(warning or tr("Connected to JMComic"), "stopped" if warning else "ok")
            if then is not None:
                then()
            elif app.browser.online_tab():
                app.search_box.focus_set()

        app.root.after(100, finish)

    def disconnect(self):
        app = self.app
        if not self.connected:
            return
        if app.online_opening:
            app.footer.say(tr("A JMComic reader is opening. Close it before disconnecting."), "stopped")
            return
        if app.online_volumes:
            messagebox.showinfo(
                tr("Disconnect from JMComic"), tr("Close the JMComic readers before disconnecting."), parent=app.root
            )
            return
        if any(
            t["kind"] in ("download", "verify")
            and not t.get("screenshots only")
            and t["state"] in ("waiting", "running", "cancelling")
            for t in app.tasks.rows.values()
        ):
            messagebox.showinfo(
                tr("Disconnect from JMComic"),
                tr("JM downloads or checks are still active. Wait for them to finish or cancel them in the task list."),
                parent=app.root,
            )
            app.task_list.show()
            return
        self.stopped.set()
        app.route_panel.check = None
        self.remember_route()
        self.connected = False
        self.results = ()
        self.applied = ""
        for future in app.jm_futures:
            future.cancel()
        for comments in app.comment_windows.values():
            comments.close()
        app.comment_windows.clear()
        app.connection.clear()
        app.connection.update(catalog="", pages="", time="")
        app.account.use_jm_session(app.jm_source.Source())
        app.browser.show_connection()
        app.footer.say(tr("Disconnected from JMComic. Saved login settings have not changed."), "ok")
        self.try_new_component()

    def jm_message(self, error):
        """What to tell the user about an error from JMComic."""
        app = self.app
        if isinstance(error, app.jm_source.NotFound):
            return (
                tr("JMComic has no comic with this JM number, or this account may not see it.")
                if app.JM.user
                else tr("JMComic has no comic with this JM number, or only logged-in accounts can see it.")
            )
        if isinstance(error, app.jm_source.LoginFailed):
            return tr("The account name or password was not accepted.")
        if isinstance(error, app.jm_source.LoggedOut):
            # Most often the saved login has run out: logging in again is what helps.
            return tr("Your JM login expired. Log in again before continuing.")
        if isinstance(error, app.jm_source.NoPages):
            return tr("JMComic returned an empty page list. Try again in a moment.")
        if isinstance(error, app.jm_source.Cancelled):
            return tr("Canceled")
        if isinstance(error, app.jm_source.Incomplete):
            return tr("Some pages could not be downloaded. Try again later.")
        if isinstance(error, app.jm_source.Unreachable):
            return tr("Could not reach the site. Check the network and try again.")
        if isinstance(error, app.jm_source.Unavailable):
            return tr("JM features need the jmcomic package, which could not be loaded: {reason}", reason=error)
        return str(error)

    def jm_call(self, function, *args):
        if not self.connected:
            raise RuntimeError("JMComic request without a connection")
        future = self.app.jm_pool.submit(function, *args)
        self.app.jm_futures.add(future)
        return future

    def jm_idle(self):
        app = self.app
        for future in list(app.jm_futures):
            if future.done():
                app.jm_futures.discard(future)
        # A comic being read online keeps fetching pages with the component it was opened with.
        return not app.tasks.workers and not app.jm_futures and not self.connecting and not app.online_volumes

    def try_new_component(self):
        """Wait for disconnection. Replacing the component would discard the active routes and login."""
        app = self.app

        pending = app.component_update["pending"]
        if pending is None or self.connected or app.JM.user:
            return
        if not self.jm_idle():
            if not app.component_update["waiting"]:
                app.component_update["waiting"] = True

                def again():
                    app.component_update["waiting"] = False
                    self.try_new_component()

                app.root.after(1000, again)
            return
        app.component_update["pending"] = None
        entry, folder = pending
        app.jm_source, app.jm_component = components.switch(
            folder, {"version": entry["version"], "interface": entry["interface"]}, app.jm_component
        )
        app.JM = app.jm_source.Source()
        if app.jm_component is not None and app.jm_component.get("folder") == str(folder):
            app.footer.say(tr("JMFolio now uses JM component {version}", version=entry["version"]), "ok")
        else:
            app.footer.say(
                tr(
                    "JM component {version} did not load, so JMFolio keeps the one it had.",
                    version=entry["version"],
                ),
                "failed",
            )

    def jm_component_text(self):
        if self.app.jm_component:
            return tr("JM component: {version}", version=self.app.jm_component["version"])
        return tr("JM component: {version} (built in)", version=self.app.jm_source.version() or "—")
