"""Completions and user-initiated operations on the current JM session."""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from jmfolio.desktop.controller import Controller
from jmfolio.i18n import tr
from jmfolio.ui import dialogs, theme


class JMTools(Controller):
    def __init__(self, app):
        super().__init__(app)
        self.pending = set()
        self.windows = set()

    def reset(self):
        for window in list(self.windows):
            if window.winfo_exists():
                window.destroy()
        self.windows.clear()

    def panel(self, title, explanation):
        window = dialogs.Window(self.app.root)
        window.title(title)
        window.transient(self.app.root)
        window.bind("<Escape>", lambda _: window.destroy())
        self.windows.add(window)
        window.bind("<Destroy>", lambda e: self.windows.discard(window) if e.widget is window else None, add="+")
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=explanation, wraplength=theme.px(440), justify="left").pack(anchor="w", pady=(0, 10))
        return window, frame

    def call(self, key, work, done, *, owner=None, writing=False, message=None, favorite_number=None):
        """No Tk calls off-thread. Ignore a completion after the session changes."""
        app, source = self.app, self.app.JM
        if not app.session.connected or app.closing:
            return
        identity = (source, key)
        if identity in self.pending:
            app.footer.say(tr("This JM request is already in progress."), "stopped")
            return
        self.pending.add(identity)
        app.footer.say(message or tr("Reading from JMComic…"), "")
        future = app.session.jm_call(work, source)

        def finish():
            if not future.done():
                app.root.after(100, finish)
                return
            self.pending.discard(identity)
            app.jm_futures.discard(future)
            if source is not app.JM or not app.session.connected or app.closing:
                return
            visible = owner is None or owner.winfo_exists()
            if not visible and not writing:
                app.footer.say("", "")
                return
            try:
                result = future.result()
            except Exception as exc:
                if isinstance(exc, app.jm_source.FavoriteMoveFailed):
                    reason = tr("JM saved the favorite. Check its folder and use Move if needed.")
                    info = app.explore_results["details"].get(favorite_number)
                    if info is not None:
                        info["favorite"] = True
                    self.invalidate()
                elif isinstance(exc, app.jm_source.FolderNotEmpty):
                    reason = tr("This JM folder still contains comics. Move them out before deleting it.")
                elif isinstance(exc, app.jm_source.LoggedOut):
                    reason = tr("Your JM login expired. Log in again before continuing.")
                elif writing:
                    reason = tr("JM did not confirm the change. Refresh and check the result before trying again.")
                else:
                    reason = app.session.jm_message(exc)
                app.footer.say(reason, "failed")
                if visible and favorite_number and isinstance(exc, app.jm_source.FavoriteMoveFailed):
                    if (messagebox.askyesno(tr("Move to another JM folder…"),
                                            reason + "\n\n" + tr("Open the folder list to move it now?"),
                                            parent=owner or app.root)
                            and app.JM is source and app.session.connected):
                        self.folders(favorite_number, moving=True)
                elif visible:
                    messagebox.showwarning(tr("JMComic account") if writing else tr("Explore JMComic"),
                                           reason, parent=owner or app.root)
                return
            app.footer.say(tr("JM request completed."), "ok")
            if visible or writing:
                done(result)

        app.root.after(80, finish)

    def require_account(self, then):
        if not self.app.session.connected:
            self.app.session.request(tr("Connect to JMComic"), tr("This action uses your JM account."),
                                     lambda: self.require_account(then))
        elif not self.app.JM.user:
            self.app.account.log_in(then)
        else:
            then()

    def invalidate(self):
        app = self.app
        app.favorite_kept.clear()
        app.favorite_view.update(run=app.favorite_view["run"] + 1, all=False)
        app.favorite_results.update(busy=False, browse="", index={})
        if app.search_mode.get() == "favorites":
            app.browser.show_favorites(reload_page=1)

    def change(self, action, *args, after=None):
        app = self.app
        if not app.JM.user or not app.session.connected:
            return
        def saved(result):
            if action in ("favorite", "unfavorite", "like"):
                info = app.explore_results["details"].get(args[0])
                if info is not None:
                    if action == "like":
                        info["liked"] = True
                    else:
                        info["favorite"] = action == "favorite"
            if action in ("favorite", "move", "unfavorite") or action.startswith("folder-"):
                if action == "folder-delete" and app.favorite_view["folder"] == args[0]:
                    app.favorite_view["folder"] = "0"
                self.invalidate()
            if action in ("track", "forget"):
                affected = "tracking" if action == "track" else "history"
                if app.search_mode.get() == "jm" and app.jm_results["browse"] == affected:
                    app.browser.browse_jm(affected, again=True)
            app.footer.say(tr("JM confirmed the change."), "ok")
            if after:
                after(result)
        self.call("write", lambda source: source.change(action, *args), saved, writing=True,
                  message=tr("Sending the change to JM…"),
                  favorite_number=args[0] if action == "favorite" else None)

    def confirm(self, title, detail, action, *args, after=None):
        source = self.app.JM
        if messagebox.askokcancel(title, detail, parent=self.app.root) and self.app.JM is source:
            self.change(action, *args, after=after)

    def folders(self, number=None, moving=False):
        self.call("folders", lambda source: source.favorites()[2],
                  lambda rows: self.folder_panel(rows, number, moving),
                  message=tr("Loading JM favorite folders…"))

    def folder_panel(self, rows, number, moving):
        title = (tr("Manage JM folders…") if not number else
                 tr("Move to another JM folder…") if moving else
                 tr("Save to JM favorites…"))
        win, box = self.panel(title, (f"JM{number} · " if number else "") +
                              tr("Changes apply to your JM account. Your local library stays unchanged."))
        rows = [(k, name) for k, name in rows if k != "0"]
        if number and not moving:
            rows.insert(0, ("0", tr("Default JM favorites")))
        if rows:
            combo = ttk.Combobox(box, values=[name for _, name in rows], state="readonly", width=36)
            combo.current(0)
            combo.pack(fill="x", pady=(0, 8))
        else:
            ttk.Label(box, text=tr("Create a folder first.")).pack(anchor="w")
        actions = ttk.Frame(box)
        actions.pack(fill="x", pady=(6, 0))

        def button(label, command):
            ttk.Button(actions, text=label, command=command).pack(side="left", padx=(0, 6))

        def edit(action):
            folder, name = rows[combo.current()] if rows else ("", "")
            if action == "folder-delete":
                if not messagebox.askokcancel(title, tr("Delete the empty JM folder “{name}”? Move its comics first.", name=name), parent=win):
                    return
                args = (folder,)
            elif action in ("move", "favorite"):
                args = (number, folder)
            else:
                label = simpledialog.askstring(title, tr("JM folder name"), parent=win,
                                               initialvalue=name if action == "folder-rename" else "")
                if not label or not label.strip():
                    return
                args = (folder, label.strip()) if action == "folder-rename" else (label.strip(),)
            if not win.winfo_exists():
                return
            win.destroy()
            refresh = (lambda _: self.folders(number, moving)) if action.startswith("folder-") else None
            self.change(action, *args, after=refresh)

        if number and rows:
            button(tr("Move here") if moving else tr("Save to this folder"),
                   lambda: edit("move" if moving else "favorite"))
        if not number and rows:
            button(tr("Rename…"), lambda: edit("folder-rename"))
            button(tr("Delete empty folder…"), lambda: edit("folder-delete"))
        button(tr("New folder…"), lambda: edit("folder-new"))

    def comic_menu(self, number):
        app = self.app
        if not app.JM.user:
            self.require_account(lambda: self.comic_menu(number))
            return
        win, box = self.panel(tr("JM account actions…"),
                              tr("JM{number} · Changes apply to the JM account {user}.", number=number, user=app.JM.user))

        def option(text, work):
            def select():
                win.destroy()
                work()
            ttk.Button(box, text=text, command=select).pack(fill="x", pady=2)

        info = app.jm_results["details"].get(number) or {}
        favorite = (app.search_mode.get() == "favorites" or info.get("favorite")
                    or number in app.favorite_results.get("index", {}))
        if not favorite:
            option(tr("Save to JM favorites…"), lambda: self.folders(number))
        if favorite:
            option(tr("Move to another JM folder…"), lambda: self.folders(number, moving=True))
            option(tr("Remove from JM favorites…"), lambda: self.confirm(
                tr("Remove from JM favorites…"), tr("Remove JM{number} from your JM favorites? Your local files will be kept.", number=number),
                "unfavorite", number))
        if info.get("liked"):
            ttk.Label(box, text=tr("Already liked on JM")).pack(anchor="w", pady=4)
        else:
            option(tr("Like on JM…"), lambda: self.confirm(
                tr("Like on JM…"), tr("Like JM{number} with your JM account?", number=number),
                "like", number))
        if info.get("series_id") not in (None, "0") or app.jm_results["browse"] == "tracking":
            option(tr("Check or change series tracking…"), lambda: self.tracking(number))
        if app.jm_results["browse"] == "history":
            option(tr("Remove from JM history…"), lambda: self.confirm(
                tr("Remove from JM history…"), tr("Remove JM{number} from JM history? Your reading position will be kept.", number=number),
                "forget", number))

    def tracking(self, number):
        def show(tracked):
            title = tr("Stop tracking this series") if tracked else tr("Track this series on JM")
            self.confirm(title, tr("JM{number} · {action}?", number=number, action=title),
                         "track", number, not tracked)
        self.call("tracked", lambda source: source.tracked(number), show)
