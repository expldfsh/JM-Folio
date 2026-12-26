"""Connection preferences and explicit JM diagnostics. Opening this panel is offline."""
import datetime
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk

from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.i18n import tr
from jmfolio.ui import dialogs, theme


def latency(ms):
    return tr("{ms} ms", ms=ms) if ms is not None else "—"


def check_services(source, key, temp_dir, stopped, *, retest):
    """Worker. A diagnostic uses the current connection, never starts another login."""
    out = {}
    if retest and not stopped.is_set():
        source.test_routes(stopped)
    if not stopped.is_set():
        try:
            out["catalog"] = source.test_catalog()
        except Exception as error:
            out["catalog error"] = error
    if key and not stopped.is_set():
        try:
            with tempfile.TemporaryDirectory(prefix="jm-test-", dir=temp_dir) as folder:
                source.test_images(key[2:], Path(folder))
            out["pages"] = True
        except Exception as error:
            out["pages error"] = error
    return out


class RoutePanel(Controller):
    def __init__(self, app):
        super().__init__(app)
        self.selector = self.window = self.check = None
        self.poll_job = None
        self.hosts = ()
        self.key = None

    def build_selector(self, panel, wrap):
        row = ttk.Frame(panel)
        row.pack(pady=(theme.px(12), theme.px(4)))
        ttk.Label(row, text=tr("Service route")).pack(side="left", padx=(0, 8))
        self.selector = ttk.Combobox(row, width=22, state="readonly")
        self.selector.pack(side="left")
        self.selector.bind("<<ComboboxSelected>>", self.select)
        self.settings = ttk.Button(row, text=tr("Route settings…"), command=self.show)
        self.settings.pack(side="left", padx=(8, 0))
        hint(self.settings, tr("View response times, check the connection or choose a preferred route."))
        dialogs.WrapLabel(
            panel, wrap, justify="center", style="Empty.TLabel",
            text=tr("Automatic uses a working route on this network. If a preferred route fails, another is tried."),
        ).pack()

    def select(self, _):
        index = self.selector.current()
        if 0 <= index <= len(self.hosts):
            self.save(self.hosts[index - 1] if index else "")

    def save(self, host):
        try:
            self.app.session.prefer(host)
        except (ValueError, OSError) as error:
            messagebox.showerror(tr("Could not save the changes"), str(error), parent=self.window or self.app.root)
        self.refresh()

    def name(self, host):
        if host in self.hosts:
            return tr("Route {number}", number=self.hosts.index(host) + 1)
        if host:
            return tr("Saved route (unverified)")
        return tr("Automatic (recommended)")

    def refresh(self):
        """Refresh visible state only. Do not construct a client or contact JM here."""
        if self.selector is None and self.window is None:
            return
        session = self.app.session
        self.hosts = tuple(sorted(self.app.jm_source.route_hosts()))
        if self.selector is not None:
            labels = [self.name("")] + [self.name(h) for h in self.hosts]
            if session.preferred and session.preferred not in self.hosts:
                labels.append(self.name(session.preferred))
            self.selector.configure(values=labels, state="disabled" if session.connecting else "readonly")
            self.selector.current(labels.index(self.name(session.preferred)))
        if self.window is not None:
            self.render()
        if session.connected and self.poll_job is None:
            self.watch()
        elif not session.connected and self.poll_job is not None:
            self.app.root.after_cancel(self.poll_job)
            self.poll_job = None

    def show(self):
        app = self.app
        if self.window is not None:
            self.window.lift()
            return
        selection = app.tree.selection()
        self.key = app.catalog.current() or (
            "JM" + selection[0][3:] if len(selection) == 1 and selection[0].startswith("jm:") else None
        )
        win = self.window = dialogs.Window(app.root)
        win.title(tr("JM connection and routes"))
        win.transient(app.root)
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(win, padding=theme.px(16))
        frame.pack(fill="both", expand=True)
        self.summary = dialogs.WrapLabel(frame, 550, font="TkHeadingFont")
        self.summary.pack(anchor="w")
        self.services = dialogs.WrapLabel(frame, 550, justify="left")
        self.services.pack(anchor="w", pady=(4, 8))

        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(theme.px(10), 0))
        ttk.Button(buttons, text=tr("Close"), command=self.close).pack(side="right")
        self.run_button = ttk.Button(buttons, command=self.run, style="Read.TButton")
        self.run_button.pack(side="left")
        self.when = ttk.Label(buttons, foreground=theme.color("muted"))
        self.when.pack(side="left", padx=8)

        self.note = dialogs.WrapLabel(frame, 550, justify="left", foreground=theme.color("muted"))
        self.note.pack(side="bottom", anchor="w")
        actions = ttk.Frame(frame)
        actions.pack(side="bottom", fill="x", pady=theme.px(8))
        self.choose = ttk.Button(actions, text=tr("Prefer selected route"), command=self.prefer_selected)
        self.choose.pack(side="left")
        self.reset = ttk.Button(actions, text=tr("Use automatic selection"), command=lambda: self.save(""))
        self.reset.pack(side="left", padx=8)
        hint(self.choose, tr("Try this route first on the next connection. Other routes remain available."))
        hint(self.reset, tr("Remove the preference and let JMFolio choose a working route."))

        self.detail = dialogs.WrapLabel(frame, 550, justify="left")
        self.detail.pack(side="bottom", anchor="w", pady=(theme.px(6), 0))
        area = ttk.Frame(frame)
        area.pack(fill="both", expand=True)
        table = self.table = ttk.Treeview(
            area, columns=("route", "usage", "status", "time"), show="headings", selectmode="browse", height=5,
        )
        scroll = ttk.Scrollbar(area, command=table.yview)
        scroll.pack(side="right", fill="y")
        table.configure(yscrollcommand=scroll.set)
        for col, label, width in (
            ("route", tr("Service route"), 130), ("usage", tr("Route use"), 130),
            ("status", tr("Status"), 155), ("time", tr("Response time"), 125),
        ):
            table.heading(col, text=label, anchor="w")
            table.column(col, width=theme.px(width), anchor="w")
        table.pack(fill="both", expand=True)
        table.bind("<<TreeviewSelect>>", self.details)
        self.refresh()

    def close(self, _=None):
        if self.window is not None:
            self.window.destroy()
            self.window = None

    def details(self, _=None):
        if self.window is None:
            return
        selected = self.table.selection()
        host = selected[0] if selected else ""
        self.detail.set(tr("Selected server: {host}", host=host) if host else tr("Select a route to see its server."))
        session = self.app.session
        enabled = host in self.hosts and host != session.preferred and not session.connecting
        self.choose.configure(state="normal" if enabled else "disabled")
        self.reset.configure(state="normal" if session.preferred and not session.connecting else "disabled")

    def prefer_selected(self):
        selected = self.table.selection()
        if selected:
            self.save(selected[0])

    def render(self):
        app = self.app
        session, routes = app.session, app.JM.routes
        active = routes.service if session.connected else ""
        preferred = session.preferred
        busy = session.connecting or self.check is not None
        status = tr("JM connected") if session.connected else tr("JM disconnected")
        if session.connecting:
            status = tr("Checking JM service routes…")
        elif session.error:
            status = tr("JM connection failed")
        self.summary.set(tr("{state} · Next connection: {route}", state=status, route=self.name(preferred)))
        catalog = app.connection["catalog"] or (self.name(active) if active else tr("Not tested"))
        pages = app.connection["pages"] if self.key and self.key == app.connection.get("key") else ""
        if routes.image_failed:
            pages = tr("Image loading failed. Select a comic and test again.")
        elif routes.image and (not pages or app.connection.get("image_ok")):
            pages = tr("{host} · {time}", host=routes.image, time=latency(routes.image_ms))
        if not pages:
            pages = tr("Not tested") if self.key else tr("Not tested · select one comic to test its images")
        self.services.set(session.error or f"{tr('Catalog service')}    {catalog}\n{tr('Comic images')}    {pages}")

        results = {result.host: result for result in session.results}
        for host in self.table.get_children():
            if host not in self.hosts:
                self.table.delete(host)
        for index, host in enumerate(self.hosts):
            item = results.get(host)
            use = tr("In use") if host == active else "—"
            if host == preferred:
                use = tr("In use · Preferred") if host == active else tr("Preferred")
            label = tr("Not tested")
            if item and item.error:
                label = tr("Timed out") if item.error == "timeout" else tr("Failed")
            elif item and item.ms is not None:
                label = tr("Slow") if item.ms >= 1000 else tr("Available")
            values = (self.name(host), use, label, latency(item.ms if item else None))
            if self.table.exists(host):
                self.table.item(host, values=values)
            else:
                self.table.insert("", index, iid=host, values=values)
        self.details()
        self.note.set(
            tr("The choice applies next time you connect. Testing also checks the first image of {key}.", key=self.key)
            if self.key else tr("The choice applies next time you connect. Select a comic before opening this window to test images.")
        )
        self.when.configure(text=tr("Last test: {time}", time=app.connection["time"]) if app.connection["time"] else "")
        self.run_button.configure(
            text=tr("Testing…") if busy else tr("Check routes again") if session.connected else tr("Connect and test"),
            state="disabled" if busy else "normal",
        )

    def watch(self):
        # Display failovers observed by actual reads. This timer never starts a request.
        source = self.app.JM

        def current():
            routes = source.routes
            return routes.service, routes.image, routes.image_ms, routes.image_failed

        previous = current()

        def tick():
            self.poll_job = None
            if self.app.closing or not self.app.session.connected:
                return
            changed = current()
            if source is not self.app.JM or previous[0] != changed[0]:
                self.app.session.remember_route()
                self.app.browser.show_connection()
            else:
                if self.window is not None and previous != changed:
                    self.render()
                self.watch()

        self.poll_job = self.app.root.after(800, tick)

    def run(self):
        app = self.app
        if self.check is not None or app.session.connecting:
            return
        if not app.session.connected:
            win = self.window
            app.session.request(
                tr("Connect and test"), tr("Test the JMComic catalog and, if selected, this comic’s images."),
                lambda: self.start_test(False) if self.window is win else None, full=True,
            )
            return
        self.start_test(True)

    def start_test(self, retest):
        app = self.app
        source, key, stopped = app.JM, self.key, app.session.stopped
        future = self.check = app.session.jm_call(
            lambda: check_services(source, key, app.temp_dir, stopped, retest=retest)
        )
        self.refresh()

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if self.check is not future:
                return
            self.check = None
            if stopped.is_set() or source is not app.JM or app.closing:
                self.refresh()
                return
            try:
                out = future.result()
            except Exception as error:
                out = {"catalog error": error}
            app.session.results = source.routes.results
            catalog = (tr("The catalog is reachable") if "catalog" in out
                       else app.session.jm_message(out["catalog error"]))
            pages = ""
            if key:
                if "pages" in out:
                    pages = tr("Images of {key} can be loaded", key=key)
                elif "pages error" in out:
                    pages = app.session.jm_message(out["pages error"])
            app.connection.update(catalog=catalog, pages=pages, key=key, image_ok="pages" in out,
                                  time=datetime.datetime.now().strftime("%H:%M:%S"))
            app.session.remember_route()
            app.browser.show_connection()

        app.root.after(150, finish)
