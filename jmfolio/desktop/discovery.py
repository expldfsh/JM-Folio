"""Explicit JM discovery, account lists and query controls."""

from datetime import date
import tkinter as tk
from tkinter import messagebox, ttk

from jmfolio.desktop.constants import BROWSE_LABELS
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.metadata import canon
from jmfolio.i18n import tr
from jmfolio.ui import theme


def chooser(parent, title, entries, current=""):
    row = ttk.Frame(parent)
    row.pack(fill="x", pady=4)
    ttk.Label(row, text=title, width=14).pack(side="left")
    box = ttk.Combobox(row, state="readonly", width=26)
    box.pack(side="left", fill="x", expand=True)

    def populate(values, selected=""):
        box.keys_list = [k for k, _ in values]
        box.configure(values=[v for _, v in values])
        if values:
            box.current(box.keys_list.index(selected) if selected in box.keys_list else 0)
        else:
            box.set("")
    box.update_values = populate
    box.value = lambda: box.keys_list[box.current()] if box.current() >= 0 else ""
    populate(entries, current)
    return box


class Discovery(Controller):
    def __init__(self, app):
        super().__init__(app)
        self.filters = {}
        self.labels = {}

    def build(self, host):
        controls = []

        def group(label, options):
            button = ttk.Menubutton(host, text=label)
            menu = tk.Menu(button, tearoff=False)
            button.configure(menu=menu)
            for item, command in options:
                menu.add_command(label=item, command=command)
            controls.append(button)

        def button(label, command):
            controls.append(ttk.Button(host, text=label, command=command, width=0))

        def pick(kind):
            return tr(BROWSE_LABELS[kind]), lambda: self.show(kind)
        group(tr("Latest"), [pick("latest"), pick("updates")])
        group(tr("Rankings"), [pick(k) for k in ("day", "week", "month")])
        button(tr("Weekly picks…"), lambda: self.choose("weekly", self.weekly))
        button(tr("Series…"), self.serial)
        group(tr("Categories & tags"), [
            (tr("Browse categories…"), lambda: self.categories(True)),
            (tr("Trending tags…"), lambda: self.tags(False))])
        button(tr("Random picks"), lambda: self.show("random"))

        # Use a second row before a narrow window or large fonts hide the rightmost controls.
        columns = 0

        def arrange(event=None):
            nonlocal columns
            widths = [widget.winfo_reqwidth() + 5 for widget in controls]
            available = event.width if event else sum(widths)
            count = next(n for n in (len(controls), 3, 2, 1)
                         if n == 1 or sum(max(widths[i::n]) for i in range(n)) <= available)
            if count == columns:
                return
            columns = count
            for index, widget in enumerate(controls):
                row, col = divmod(index, count)
                widget.grid(row=row, column=col, sticky="ew", padx=(0, 4), pady=1)
        arrange()
        host.bind("<Configure>", arrange)

    def show(self, kind, options=None, caption=""):
        app = self.app
        if not app.session.connected:
            return
        if app.explore_results["busy"]:
            app.footer.say(tr("A search is running. Wait for it to finish."), "stopped")
            return
        app.search_mode.set("jm")
        app.query.set("")
        app.browser.set_search_mode()
        app.browser.browse_jm(kind, again=True, options=options, caption=caption)

    def choose(self, kind, callback):
        self.app.jm_tools.call(kind, lambda source: source.choices(kind), callback)

    def serial(self):
        win, frame = self.app.jm_tools.panel(tr("Series…"),
            tr("Browse completed series or choose a weekday for ongoing updates."))
        days = [tr("Mon"), tr("Tue"), tr("Wed"), tr("Thu"), tr("Fri"), tr("Sat"), tr("Sun")]
        which = chooser(frame, tr("Schedule"), [("0", tr("Completed"))] +
                        [(str(i + 1), name) for i, name in enumerate(days)])
        series = chooser(frame, tr("Type"), [("all", tr("All")), ("manga", tr("Manga")),
                                                   ("hanman", tr("Manhwa"))])

        def apply():
            self.show("serial", dict(date=which.value(), ser_type=series.value()), which.get() + " · " + series.get())
            win.destroy()
        ttk.Button(frame, text=tr("Browse series"), command=apply).pack(anchor="e", pady=(8, 0))

    def weekly(self, choices):
        win, frame = self.app.jm_tools.panel(tr("Weekly picks…"),
            tr("Choose a week and a section to see JM’s selections."))
        weeks = [(row["id"], row["title"] or row["time"]) for row in choices.get("categories", [])]
        kinds = [(row["id"], row["title"]) for row in choices.get("type", [])]
        week = chooser(frame, tr("Issue"), weeks or [("", tr("Current week"))])
        group = chooser(frame, tr("Section"), kinds or [("manga", tr("Manga")), ("another", tr("Other"))])

        def apply():
            self.show("weekly", dict(category_id=week.value() or None, week_type=group.value()),
                      week.get() + " · " + group.get())
            win.destroy()
        ttk.Button(frame, text=tr("Show picks"), command=apply).pack(anchor="e", pady=(8, 0))

    def categories(self, browse=False):
        self.choose("categories", lambda rows: self.filters_panel(rows, browse))

    def filters_panel(self, rows, browse):
        title = tr("Browse categories…") if browse else tr("Search filters…")
        win, frame = self.app.jm_tools.panel(title, tr("Select a category to see its subcategories.")
                   if browse else tr("These filters apply to keyword searches on JM. A JM number opens a single work."))
        any_value = [("", tr("All"))]
        active = {} if browse else self.filters
        category = chooser(frame, tr("Category"), any_value + [(k, name) for k, name, _ in rows], active.get("category"))
        sub = chooser(frame, tr("Subcategory"), any_value)
        def update_sub(event=None):
            subs = next((values for k, _, values in rows if k == category.value()), [])
            sub.update_values(any_value + subs, active.get("sub_category") if event is None else "")
            sub.configure(state="readonly" if subs else "disabled")
        update_sub()
        category.bind("<<ComboboxSelected>>", update_sub)
        inputs = {"category": category, "sub_category": sub}
        if not rows:
            ttk.Label(frame, text=tr("JM did not return a category list.")).pack(anchor="w")
        if not browse:
            years = [(str(y), str(y)) for y in range(date.today().year, 1989, -1)]
            inputs["year"] = chooser(frame, tr("Year"), any_value + years, active.get("year"))
            inputs["month"] = chooser(frame, tr("Month"), any_value +
                                      [(str(m), str(m)) for m in range(1, 13)], active.get("month"))

        def apply():
            values = {k: box.value() for k, box in inputs.items() if box.value()}
            labels = {k: inputs[k].get() for k in values}
            if browse:
                values.setdefault("category", "0")
                self.show("category", values, " · ".join(labels.values()))
            else:
                self.filters, self.labels = values, labels
                self.apply_search()
            win.destroy()
        ttk.Button(frame, text=tr("Browse categories") if browse else tr("Apply filters"),
                   command=apply).pack(anchor="e", pady=(8, 0))

    def clear(self, key=None):
        for k in list(self.filters):
            if key is None or key == k or (key == "category" and k == "sub_category"):
                self.filters.pop(k)
                self.labels.pop(k, None)
        self.apply_search()

    def parameters(self):
        params = dict(self.filters)
        for key in ("category", "sub_category"):
            if key in params:
                params[key + "_label"] = self.labels[key]
        return params

    def apply_search(self):
        self.chips()
        app = self.app
        words = app.query.get().strip()
        if app.search_mode.get() == "jm" and words and not canon(words):
            app.browser.run_jm_search()

    def chips(self):
        app = self.app
        row = app.jm_chips
        row.pack_forget()
        for child in row.winfo_children():
            child.destroy()
        if app.search_mode.get() != "jm" or not self.filters or not app.session.connected:
            return
        row.pack(fill="x", after=app.search_row, pady=(0, 4))
        ttk.Label(row, text=tr("Keyword filters")).pack(side="left", padx=(0, 6))
        for key, label in self.labels.items():
            if key in ("year", "month"):
                label = (tr("Year") if key == "year" else tr("Month")) + " " + label
            ttk.Button(row, text=label + " ×", style="Chip.TButton", command=lambda k=key: self.clear(k)).pack(side="left", padx=2)
        ttk.Button(row, text=tr("Clear filters"), command=self.clear).pack(side="left", padx=(6, 0))

    def tags(self, saved):
        self.choose("tags" if saved else "hot", lambda tags: self.tag_panel(tags, saved))

    def tag_panel(self, tags, saved):
        app = self.app
        win, frame = app.jm_tools.panel(tr("Favorite JM tags") if saved else tr("Trending tags…"),
            tr("Double-click a tag to search JM. Tag favorites belong to your JM account."))
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        names = tk.Listbox(body, height=13, width=42, exportselection=False, bg=theme.color("window"),
                           fg=theme.color("text"), highlightthickness=0)
        scroll = ttk.Scrollbar(body, command=names.yview)
        names.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        names.pack(fill="both", expand=True)
        for tag in tags:
            names.insert("end", tag)
        if tags:
            names.selection_set(0)
        else:
            ttk.Label(frame, text=tr("No tags here yet.")).pack(anchor="w")

        def act(action):
            if not names.curselection():
                return
            tag = names.get(names.curselection()[0])
            win.destroy()
            if action == "search":
                app.account_window.close()
                app.browser.search_jm_for(tag)
            else:
                app.jm_tools.require_account(lambda: app.jm_tools.confirm(
                    tr("Favorite JM tags"), tr("Remove “{tag}” from your JM tags?", tag=tag)
                    if saved else tr("Save “{tag}” to your JM tags?", tag=tag),
                    action, tag, after=lambda _: self.tags(saved)))

        def add():
            from tkinter import simpledialog
            name = simpledialog.askstring(tr("Favorite JM tags"), tr("Enter one tag to save to JM."), parent=win)
            if name and name.strip() and "," not in name and win.winfo_exists():
                win.destroy()
                app.jm_tools.change("tag-add", name.strip(), after=lambda _: self.tags(True))

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(8, 0))
        names.bind("<Double-1>", lambda _: act("search"))
        if saved:
            ttk.Button(actions, text=tr("Add tag…"), command=add).pack(side="left")
        if tags:
            ttk.Button(actions, text=tr("Search JMComic"), command=lambda: act("search")).pack(side="left", padx=4)
            ttk.Button(actions, text=tr("Remove tag…") if saved else tr("Save tag to JM…"),
                       command=lambda: act("tag-remove" if saved else "tag-add")).pack(side="left")
