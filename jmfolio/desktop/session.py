"""JM calls, component activation and session errors."""

from jmfolio.desktop.controller import Controller
from jmfolio.i18n import tr
from jmfolio.updates import components


class JMSession(Controller):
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
            return tr("The account request failed. Try logging in again.")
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
        future = self.app.jm_pool.submit(function, *args)
        self.app.jm_futures.add(future)
        return future

    def jm_idle(self):
        app = self.app
        for future in list(app.jm_futures):
            if future.done():
                app.jm_futures.discard(future)
        # A comic being read online keeps fetching pages with the component it was opened with.
        return not app.tasks.workers and not app.jm_futures and not app.pending_jm_reads and not app.online_volumes

    def try_new_component(self):
        """Use the downloaded JM component as soon as no JM task runs: a running download finishes with the
        one it started with. While logged in it waits, since a new component starts a new session."""
        app = self.app

        pending = app.component_update["pending"]
        if pending is None or app.JM.user:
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
