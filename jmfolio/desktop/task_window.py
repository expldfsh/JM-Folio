"""The optional task list and its retry, cancel and pause controls."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from jmfolio.desktop.constants import RESULTS
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.progress import task_item, task_operation
from jmfolio.desktop.selection import offer
from jmfolio.desktop.table import Checkboxes, trade_column_widths
from jmfolio.i18n import tr
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.ui import dialogs, task_feedback, theme
from jmfolio.ui.dialogs import WrapLabel


class TaskList:
    """The window that lists every task: what runs, what waits and what failed, with what can be done about
    each. It stays open beside the main window; closing it stops nothing."""

    UNFINISHED = ("waiting", "running", "cancelling", "failed")
    ORDER = {"running": 0, "cancelling": 0, "failed": 1, "waiting": 2}

    def __init__(self, app):
        self.app = app
        self.window = None
        theme.listeners.append(self.colors)

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def colors(self):
        """The colors of how tasks ended, for the rows and for the word below the list, in the appearance in use."""
        if not self.open():
            return
        for role in ("success", "warning", "error"):
            self.table.tag_configure(role, foreground=theme.color(role))
            self.detail.tag_configure(role, foreground=theme.color(role), font=self.result_font)

    def build(self):
        app = self.app
        window = self.window = dialogs.Window(app.root)
        window.title(tr("Task list"))
        window.transient(app.root)
        dialogs.fit_saved_window(
            window,
            app.root,
            read_settings(app.library).get("task_window"),
            (theme.px(760), theme.px(470)),
            (theme.px(600), theme.px(340)),
        )
        window.protocol("WM_DELETE_WINDOW", self.close)
        # Packed from the bottom first, so a short window shrinks the list and keeps the buttons.
        actions = ttk.Frame(window, padding=(12, 0, 12, 12))
        actions.pack(side="bottom", fill="x")
        detail = ttk.Frame(window, padding=(12, 0, 12, 8))
        detail.pack(side="bottom", fill="x")
        summary = ttk.Frame(window, padding=(12, 0, 12, 6))
        summary.pack(side="bottom", fill="x")
        # Shown only while a download runs, and only while waiting tasks are paused.
        self.progress = ttk.Frame(window, padding=(12, 0, 12, 6))
        self.banner = ttk.Frame(window, padding=(12, 10, 12, 0))
        self.frame = frame = ttk.Frame(window, padding=(12, 12, 12, 8))
        frame.pack(fill="both", expand=True)
        # The boxes come first on screen; they are the last column, so the other values keep their places.
        table = self.table = ttk.Treeview(
            frame,
            columns=("operation", "item", "status", "check"),
            show="headings",
            selectmode="extended",
            displaycolumns=("check", "operation", "item", "status"),
        )
        for column, label, width, narrowest in (
            ("operation", tr("Task"), 120, 80),
            ("item", tr("Comic or file"), 230, 120),
            ("status", tr("Status"), 320, 160),
        ):
            table.heading(column, text=label)
            table.column(column, width=width, minwidth=narrowest, stretch=column != "operation")
        self.boxes = Checkboxes(table)
        trade_column_widths(table, fixed=("check",))
        scrollbar = ttk.Scrollbar(frame, command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        self.empty = ttk.Label(frame, text=tr("No tasks yet."), style="Empty.TLabel", padding=12)
        table.bind("<<TreeviewSelect>>", self.selected, add="+")
        table.bind("<Double-1>", self.go)
        table.bind("<Delete>", lambda _: self.remove_selected())
        # A status is often longer than its column: all of it shows while the pointer rests on it.
        dialogs.CellTips(table)
        self.paused = tk.StringVar(master=window)
        ttk.Button(self.banner, text=tr("Try again"), command=app.tasks.retry_failed).pack(side="right")
        # For checks that wait: go on without JMComic.
        self.screenshots_button = ttk.Button(
            self.banner, text=tr("Verify from screenshots only"), command=app.tasks.screenshots_only
        )
        WrapLabel(
            self.banner, 420, textvariable=self.paused, foreground=theme.color("error"), justify="left"
        ).pack(side="left")
        self.running = tk.StringVar(master=window)
        ttk.Label(self.progress, textvariable=self.running).pack(side="left")
        self.bar = task_feedback.ProgressBar(self.progress)
        self.bar.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.counts = tk.StringVar(master=window)
        ttk.Label(summary, textvariable=self.counts).pack(side="left")
        self.only_open = tk.BooleanVar(master=window, value=False)
        ttk.Checkbutton(
            summary, text=tr("Only unfinished and failed"), variable=self.only_open, command=self.refresh
        ).pack(side="right")
        # The reason or the result of the selected task, as text that can be copied.
        self.detail = tk.Text(
            detail,
            height=3,
            wrap="word",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            font="TkDefaultFont",
            background=app.style.lookup("TFrame", "background"),
            takefocus=False,
            state="disabled",
        )
        self.detail.pack(fill="x")
        self.detail.bind("<Button-1>", lambda _: self.detail.focus_set(), add="+")
        self.result_font = tkfont.nametofont("TkDefaultFont").copy()
        self.result_font.configure(weight="bold")
        self.choices = ttk.Frame(detail)
        self.choices.pack(fill="x", pady=(4, 0))
        self.choice_buttons = [ttk.Button(self.choices) for _ in range(3)]
        self.cancel_button = ttk.Button(actions, text=tr("Cancel selected"), command=self.cancel_selected)
        self.cancel_button.pack(side="left")
        self.retry_button = ttk.Button(actions, text=tr("Retry selected"), command=self.retry_selected)
        self.retry_button.pack(side="left", padx=6)
        # Any task that is over can leave the list, also one that failed.
        self.remove_button = ttk.Button(actions, text=tr("Remove selected"), command=self.remove_selected)
        self.remove_button.pack(side="left", padx=(0, 6))
        self.clear_button = ttk.Button(actions, text=tr("Clear finished"), command=app.tasks.clear_finished)
        hint(self.cancel_button, why=lambda: tr("Tick a task that is running or waiting first."))
        hint(self.retry_button, why=lambda: tr("Tick a task that failed or was canceled first."))
        hint(
            self.remove_button,
            why=lambda: tr("Tick a task that is over first: one that finished, failed or was canceled."),
        )
        hint(self.clear_button, why=lambda: tr("No task has finished or been canceled yet."))
        for button in self.choice_buttons:
            hint(button, why=app.help_text.waiting_reason)
        self.clear_button.pack(side="left")
        ttk.Button(actions, text=tr("Close"), command=self.close).pack(side="right")
        window.bind("<Escape>", lambda _: self.close())
        self.shown_detail = None
        self.colors()

    def remember(self):
        """Save on close and before a library switch, not on every mouse movement."""
        if not self.open():
            return
        try:
            window = self.window
            if not window.winfo_viewable() or window.state() != "normal":
                return
            if self.app.WINDOWING == "x11" and window.tk.getboolean(window.attributes("-zoomed")):
                return
            bounds = dict(
                x=window.winfo_x(), y=window.winfo_y(), width=window.winfo_width(), height=window.winfo_height()
            )
            settings = read_settings(self.app.library)
            if settings.get("task_window") != bounds:
                write_settings(self.app.library, {**settings, "task_window": bounds})
        except (OSError, tk.TclError):
            pass

    def close(self):
        if self.open():
            self.remember()
            self.window.destroy()
        self.window = None

    def show(self, task=None):
        """Only an explicit request opens or raises the window. Task updates call refresh()."""
        if not self.open():
            self.build()
        self.window.deiconify()
        self.window.lift()
        if task is not None and task["state"] not in self.UNFINISHED:
            self.only_open.set(False)
        self.refresh()
        if task is not None and self.table.exists(self.row(task)):
            row = self.row(task)
            self.table.selection_set(row)
            self.table.focus(row)
            self.table.see(row)
        self.table.focus_set()

    @staticmethod
    def row(task):
        return f"task{task['id']}"

    def listed(self):
        """The tasks to show: the running and the failed first, then the waiting, then the rest."""
        shown = [
            task
            for task in self.app.tasks.rows.values()
            if not self.only_open.get() or task["state"] in self.UNFINISHED
        ]
        return sorted(shown, key=lambda task: (self.ORDER.get(task["state"], 3), task["id"]))

    def chosen(self):
        return [
            self.app.tasks.rows[number]
            for number in (int(row[4:]) for row in self.table.selection())
            if number in self.app.tasks.rows
        ]

    def refresh(self):
        app = self.app
        if not self.open():
            return
        table = self.table
        wanted = self.listed()
        positions = {t["id"]: i for kind in app.tasks.KINDS for i, t in enumerate(app.tasks.waiting(kind), 1)}
        rows = [self.row(task) for task in wanted]
        for row in set(table.get_children()) - set(rows):
            table.delete(row)
        added = False
        for row, task in zip(rows, wanted):
            values = (task_operation(task), task_item(task), app.progress.task_status(task, positions))
            # A task that is over has the color of how it ended; a ticked row has the colors of the selection.
            mark = (RESULTS[task["state"]][1],) if task["state"] in RESULTS else ()
            if not table.exists(row):
                table.insert("", "end", iid=row, values=values, tags=mark)
                added = True
                continue
            if tuple(table.item(row, "values"))[:3] != values:
                for column, value in zip(("operation", "item", "status"), values):
                    table.set(row, column, value)
            if tuple(table.item(row, "tags")) != mark:
                table.item(row, tags=mark)
        if list(table.get_children()) != rows:
            table.set_children("", *rows)
        if added:
            self.boxes.fill()
        else:
            self.boxes.mark_heading()
        if rows:
            self.empty.place_forget()
        else:
            self.empty.place(in_=table, relx=0.5, rely=0.45, anchor="center")
        counts = app.progress.task_counts()
        self.counts.set(
            " · ".join(
                tr(text, count=counts[state])
                for state, text in (
                    ("running", "{count} running"),
                    ("waiting", "{count} waiting"),
                    ("failed", "{count} failed"),
                    ("done", "{count} finished"),
                    ("cancelled", "{count} canceled"),
                )
                if counts[state]
            )
        )
        running = next(
            (
                t
                for t in app.tasks.running.values()
                if t
                and t["state"] == "running"
                and t.get("report")
                and (
                    t["kind"] == "cloud"
                    or t["report"]["step"] in ("details", "chapter", "pages", "packing", "upload")
                )
            ),
            None,
        )
        self.bar.show(running)
        if running is not None:
            self.running.set(
                f"{running['key']} · {task_feedback.with_percent(running, app.progress.task_status(running))}"
            )
            if not self.progress.winfo_manager():
                self.progress.pack(side="bottom", fill="x", before=self.frame)
        else:
            self.progress.pack_forget()
        held = [
            task
            for kind in ("download", "verify")
            for task in app.tasks.waiting(kind)
            if not task["screenshots only"]
        ]
        if app.tasks.paused and held:
            self.paused.set(tr("Waiting tasks do not start: {reason}", reason=app.tasks.paused))
            if not self.banner.winfo_manager():
                self.banner.pack(side="top", fill="x", before=self.frame)
            if any(task["kind"] == "verify" for task in held):
                self.screenshots_button.pack(side="right", padx=6)
            else:
                self.screenshots_button.pack_forget()
        else:
            self.banner.pack_forget()
        self.selected()

    def selected(self, _=None):
        """Show the selected task's reason or result with its actions, and say which buttons apply."""
        app = self.app
        chosen = self.chosen()
        text, choices = "", []
        if len(chosen) == 1:
            text, choices = (
                app.progress.task_explanation(chosen[0]),
                app.progress.task_choices(chosen[0]),
            )
        elif chosen:
            text = tr("{count} tasks selected", count=len(chosen))
        if text != self.shown_detail:
            self.shown_detail = text
            self.detail.configure(state="normal")
            self.detail.delete("1.0", "end")
            self.detail.insert("end", text)
            if len(chosen) == 1 and chosen[0]["state"] in RESULTS:
                # The second line is the status: its first word says how the task ended, in its color.
                word, role = RESULTS[chosen[0]["state"]]
                self.detail.tag_add(role, "2.0", f"2.{len(tr(word))}")
            self.detail.configure(state="disabled")
        offer(self.choices, self.choice_buttons, choices, across=True)
        for button, (label, _) in zip(self.choice_buttons, choices):
            button.configure(
                state="disabled"
                if label not in (tr("Cancel this download"), tr("Test connection…"))
                and (app.switch_pending or app.tasks.stopping)
                else "normal"
            )
        self.cancel_button.configure(
            state="normal" if any(task["state"] in ("waiting", "running") for task in chosen) else "disabled"
        )
        self.retry_button.configure(
            state="normal"
            if any(self.can_retry(task) for task in chosen) and not (app.switch_pending or app.tasks.stopping)
            else "disabled"
        )
        self.remove_button.configure(
            state="normal" if any(task["state"] in RESULTS for task in chosen) else "disabled"
        )
        self.clear_button.configure(
            state="normal"
            if any(task["state"] in ("done", "cancelled") for task in app.tasks.rows.values())
            else "disabled"
        )

    @staticmethod
    def can_retry(task):
        return task["state"] in ("failed", "cancelled") and (
            task["kind"] != "problem" or task["retry"] is not None
        )

    def cancel_selected(self):
        for task in self.chosen():
            if task["state"] in ("waiting", "running"):
                self.app.tasks.cancel(task)

    def retry_selected(self):
        for task in self.chosen():
            if self.can_retry(task):
                self.app.tasks.retry(task)

    def remove_selected(self):
        """Take the ticked tasks that are over off the list."""
        self.app.tasks.remove(self.chosen())

    def go(self, event):
        """A double click on a task goes to its comic in the main list."""
        app = self.app
        row = self.table.identify_row(event.y)
        task = app.tasks.rows.get(int(row[4:])) if row else None
        key = task["key"] if task else None
        if not key or self.table.column(self.table.identify_column(event.x), "id") == "check":
            return
        if app.catalog.in_library(key):
            app.catalog.go_to_library(key)
        elif app.browser.online_tab() and app.tree.exists("jm:" + key[2:]):
            app.tree.selection_set("jm:" + key[2:])
            app.tree.see("jm:" + key[2:])
        app.root.lift()
