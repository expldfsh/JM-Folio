"""Background notifications, application updates and appearance."""

import threading
import tkinter as tk
from tkinter import messagebox, ttk

from jmfolio.app_paths import RELEASES_URL, VERSION
from jmfolio.desktop.constants import STATUS_COLORS, THEMES
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.links import open_web_page
from jmfolio.i18n import tr
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.ui import dialogs, theme
from jmfolio.ui.dialogs import WrapLabel
from jmfolio.updates import components, updater


class Footer(Controller):
    def say(self, text, kind="", *, notice=True):
        """Show a status with an optional outcome color. Direct writes to status use the usual text color."""
        app = self.app

        app.status_kind = kind
        app.status_popup = notice
        try:
            app.status.set(text)
        finally:
            app.status_popup = True

    def hide_status_notice(self):

        self.app.status_notice.place_forget()
        self.app.status_notice_timer = None

    def show_status(self, *_):

        app = self.app
        foreground = theme.color(STATUS_COLORS[app.status_kind]) if app.status_kind else ""
        app.status_kind = ""
        app.status_label.configure(foreground=foreground)
        if not app.status_popup:
            return
        if app.status_notice_timer is not None:
            app.root.after_cancel(app.status_notice_timer)
        if not app.status.get():
            self.hide_status_notice()
            return
        app.status_notice.configure(foreground=foreground, text=app.status.get())
        app.status_notice.place(relx=0.5, rely=0.5, anchor="center")
        app.status_notice.lift()
        app.status_notice_timer = app.root.after(2000, self.hide_status_notice)

    def check_for_updates(self):
        """Look for a newer version and download it in the background. Errors wait in the update window."""
        app = self.app
        if app.updates["busy"]:
            return
        app.updates.update(busy=True, error="", progress=None)
        result = {}
        # The JM component in use, or the one waiting to be used.
        waiting = app.component_update["pending"]
        current = max(
            (app.jm_component or {}).get("version") or app.jm_source.version() or "0",
            waiting[0]["version"] if waiting else "0",
            key=components.numbers,
        )

        def explain(error):
            return (
                str(error)
                if isinstance(error, (updater.UpdateError, OSError))
                else f"{type(error).__name__}: {error}"
            )

        def work():
            try:
                manifest = updater.check_list()
                found = updater.check(manifest=manifest)
                result["found"] = found
                ready = app.updates["ready"]
                if found and not (ready and ready["version"] == found["version"]):
                    app.updates["progress"] = (0, found["package"]["size"])
                    result["ready"] = updater.download(
                        found, lambda done, total: app.updates.__setitem__("progress", (done, total))
                    )
            except Exception as error:
                # A quiet check keeps the error for the update window instead of showing it.
                result["error"] = explain(error)
                return
            try:
                entry = updater.component_update(manifest, current)
                if entry:
                    result["component"] = (entry, updater.download_component(entry))
            except Exception as error:
                result["error"] = tr("Could not update the JM component: {error}", error=explain(error))

        worker = threading.Thread(target=work, daemon=True)
        worker.start()

        def finish():
            if worker.is_alive():
                self.show_update_state()
                app.root.after(250, finish)
                return
            app.updates.update(
                busy=False,
                progress=None,
                found=result.get("found"),
                checked="error" not in result,
                error=result.get("error", ""),
            )
            if result.get("ready"):
                app.updates["ready"] = result["ready"]
                self.say(
                    tr(
                        "JMFolio {version} is ready. It installs the next time JMFolio starts; Check for updates can restart now.",
                        version=app.updates["ready"]["version"],
                    ),
                    "ok",
                )
            if result.get("component"):
                app.component_update["pending"] = result["component"]
                if app.session.connected:
                    self.say(
                        tr(
                            "JM component {version} is ready. It will be used after disconnecting from JMComic or restarting.",
                            version=result["component"][0]["version"],
                        ),
                        "ok",
                    )
                app.session.try_new_component()
            self.show_update_state()

        app.root.after(250, finish)

    def show_update_state(self):
        app = self.app
        window = app.updates["window"]
        if window is None or not window.winfo_exists():
            return
        ready, bar = app.updates["ready"], app.updates["bar"]
        bar.configure(value=0, maximum=1)
        if app.updates["progress"]:
            done, total = app.updates["progress"]
            found = app.updates["found"] or {}
            bar.configure(maximum=max(total, 1), value=done)
            text = tr(
                "Downloading JMFolio {version}… {done} of {total} MB",
                version=found.get("version", "") or "",
                done=f"{done / 1048576:.1f}",
                total=f"{total / 1048576:.1f}",
            )
        elif app.updates["busy"]:
            text = tr("Checking for updates…")
        elif ready:
            text = tr(
                "JMFolio {version} is downloaded. Restart to update, or keep working: it installs the next time JMFolio starts.",
                version=ready["version"],
            )
        elif app.updates["error"]:
            text = tr("Could not check for updates: {error}", error=app.updates["error"])
        elif app.updates["checked"]:
            text = tr("JMFolio is up to date.")
        else:
            text = ""
        app.updates["text"].set(text)
        app.updates["component"].configure(text=app.session.jm_component_text())
        app.updates["restart"].configure(state="normal" if ready and not app.updates["busy"] else "disabled")
        app.updates["check"].configure(state="disabled" if app.updates["busy"] else "normal")

    def restart_to_update(self):
        app = self.app
        note = updater.pending()
        parent = app.updates["window"] or app.root
        if not note:
            return
        if app.import_running or app.switch_pending:
            messagebox.showinfo(
                tr("Check for updates"),
                tr("Wait for the current import to finish, then restart to update."),
                parent=parent,
            )
            return

        def restart():
            try:
                updater.install_after_exit(note)
            except (OSError, updater.UpdateError) as error:
                updater.discard()
                app.updates["ready"] = None
                messagebox.showerror(tr("Could not update"), str(error), parent=app.updates["window"] or app.root)
                self.show_update_state()
                return
            app.startup.request_close()

        app.progress.finish_tasks(restart)

    def open_updates(self):
        app = self.app
        reason = updater.why_not_updatable()
        if reason:
            if messagebox.askyesno(
                tr("Check for updates"),
                tr("{reason}\n\nOpen the releases page?", reason=reason),
                parent=app.root,
            ):
                open_web_page(app.root, RELEASES_URL)
            return
        if app.updates["window"] is not None and app.updates["window"].winfo_exists():
            app.updates["window"].lift()
            return
        window = app.updates["window"] = dialogs.Window(app.root)
        window.title(tr("Check for updates"))
        window.resizable(False, False)
        window.transient(app.root)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("Installed version: {version}", version=VERSION)).pack(anchor="w")
        app.updates["component"] = ttk.Label(frame, text=app.session.jm_component_text())
        app.updates["component"].pack(anchor="w")
        app.updates["text"] = tk.StringVar(master=window)
        WrapLabel(frame, 400, textvariable=app.updates["text"], justify="left").pack(anchor="w", pady=(8, 4))
        app.updates["bar"] = ttk.Progressbar(frame, length=400, mode="determinate")
        app.updates["bar"].pack(fill="x", pady=(0, 8))
        automatic = tk.BooleanVar(master=window, value=read_settings(app.library).get("check_updates", True))

        def remember():
            settings = read_settings(app.library)
            settings["check_updates"] = automatic.get()
            try:
                write_settings(app.library, settings)
            except OSError:
                pass

        ttk.Checkbutton(
            frame, text=tr("Check for updates when JMFolio starts"), variable=automatic, command=remember
        ).pack(anchor="w")
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        app.updates["restart"] = ttk.Button(buttons, text=tr("Restart and update"), command=self.restart_to_update)
        app.updates["restart"].pack(side="right")
        app.updates["check"] = ttk.Button(buttons, text=tr("Check again"), command=self.check_for_updates)
        hint(app.updates["restart"], why=lambda: tr("No newer version has been downloaded yet."))
        hint(app.updates["check"], why=lambda: tr("A check is running."))
        app.updates["check"].pack(side="right", padx=6)
        ttk.Button(buttons, text=tr("Releases page"), command=lambda: open_web_page(app.root, RELEASES_URL)).pack(
            side="left"
        )
        window.bind("<Escape>", lambda _: window.destroy())
        self.show_update_state()
        if not app.updates["busy"] and not app.updates["ready"]:
            self.check_for_updates()

    def arrange_footer(self, event):
        # Keep all controls accessible. Wrap only on resize, never in response to a task.
        app = self.app
        if app.closing:
            return
        controls = sum(w.winfo_reqwidth() for w in (app.update_button, app.language_box, app.theme_box)) + 36
        labels = sum(w.winfo_reqwidth() for w in (app.theme_label, app.language_label, app.version_label)) + 8
        room = event.width - controls - theme.px(275) - 12
        for label, control, gap in (
            (app.version_label, app.update_button, 0),
            (app.language_label, app.language_box, 4),
            (app.theme_label, app.theme_box, 4),
        ):
            if room < labels and label.winfo_manager():
                label.pack_forget()
            elif room >= labels and not label.winfo_manager():
                label.pack(side="right", after=control, padx=(0, gap))
        side = "top" if room < 0 else "left"
        if app.status_area.pack_info()["side"] != side:
            app.status_area.pack_configure(side=side)

    def change_theme(self, _=None):
        """Use the chosen appearance now and save it in the library."""
        app = self.app

        app.theme_setting = next(
            (name for name, label in THEMES.items() if tr(label) == app.theme_choice.get()),
            app.theme_setting,
        )
        app.theme_box.selection_clear()
        theme.apply(app.root, theme.resolve(app.theme_setting, app.root))
        try:
            write_settings(app.library, {**read_settings(app.library), "theme": app.theme_setting})
        except OSError as error:
            self.say(
                tr("The appearance could not be saved, so it lasts until JMFolio closes: {error}", error=error),
                "failed",
            )

    def follow_system(self, event):
        """With Follow system: when the window comes to the front, take the system's setting as it is now."""
        app = self.app
        if event.widget is app.root and app.theme_setting == "system":
            theme.apply(app.root, theme.resolve("system", app.root))

    def status_hint(self):
        """All of the status when its line is too short for it, and where the library is."""
        app = self.app
        whole = (
            app.status.get()
            if app.status_font.measure(app.status.get()) > app.status_label.winfo_width() - 16
            else ""
        )
        return "\n\n".join(part for part in (whole, str(app.library)) if part)
