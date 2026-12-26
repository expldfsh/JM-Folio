"""Threaded comments, replies and navigation."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from jmfolio.desktop.constants import STATUS_COLORS
from jmfolio.desktop.help_text import hint
from jmfolio.i18n import tr
from jmfolio.ui import dialogs, menus, theme
from jmfolio.ui.dialogs import WrapLabel


class CommentsWindow:
    """The comments on one JM comic as JMComic has them, newest first, each with its replies. A page of ten is read
    when the list ends less than a screenful below what is seen, one request at a time. Read only: the text can be
    selected and copied. A comment its writer marked as giving the story away shows when clicked. What was read
    stays for the run, until Refresh reads it anew."""

    def __init__(self, app, number, title):
        self.app = app
        self.number, self.title = str(number), title
        self.window = None
        self.check = self.popup = None
        # The comments that give the story away which were clicked to show, by id, and the ones still hidden in the
        # text, by their tag, with their words.
        self.revealed, self.hidden = set(), {}
        self.reset()

    def reset(self):
        """Nothing read yet."""
        self.comments, self.ids, self.total, self.page = [], set(), None, 0
        self.busy, self.problem, self.ended, self.shown = False, "", False, 0

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def more_to_read(self):
        """Whether the site has comments not read yet: until a page brings none that is new, or as many as the
        site counts have come."""
        return not self.ended and (self.total is None or len(self.comments) < self.total)

    def show(self):
        """Open the window, or bring it to the front. The first page is read if nothing has been."""
        if not self.open():
            self.build()
        if not self.comments and not self.ended and not self.busy:
            self.read()
        self.fill()
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()

    def close(self):
        if self.open():
            self.window.destroy()
        self.window = None

    def build(self):
        app = self.app
        window = self.window = dialogs.Window(app.root)
        window.title(tr("Comments · {key} {title}", key="JM" + self.number, title=self.title[:60]).strip())
        window.geometry(f"{theme.px(560)}x{theme.px(640)}")
        window.minsize(theme.px(360), theme.px(280))
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _: self.close())
        self.shown, self.hidden = 0, {}
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self.summary = tk.StringVar(master=window)
        ttk.Label(top, textvariable=self.summary).pack(side="left")
        self.refresh_button = ttk.Button(top, text=tr("Refresh"), command=self.refresh)
        self.refresh_button.pack(side="right")
        ttk.Button(top, text=tr("Post a comment…"), command=self.compose).pack(side="right", padx=6)
        hint(
            self.refresh_button,
            tr("Read the comments from JMComic again, from the newest."),
            lambda: tr("Reading comments from JMComic…"),
        )
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x")
        self.state_text = tk.StringVar(master=window)
        self.state_label = WrapLabel(bottom, 330, textvariable=self.state_text, justify="left")
        self.state_label.pack(side="left")
        ttk.Button(bottom, text=tr("Close"), command=self.close).pack(side="right")
        self.retry_button = ttk.Button(bottom, text=tr("Try again"), command=self.read)
        area = ttk.Frame(frame)
        area.pack(fill="both", expand=True, pady=8)
        text = self.text = tk.Text(
            area,
            wrap="word",
            width=1,
            height=1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=4,
            spacing2=2,
            font="TkDefaultFont",
            takefocus=False,
            state="disabled",
        )
        self.bar = ttk.Scrollbar(area, command=text.yview)
        text.configure(yscrollcommand=self.scrolled)
        self.bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        self.bold = tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold")
        text.tag_configure("name", font=self.bold)
        # A comment's first line stands apart from the comment above; a reply's less, and replies are set in.
        text.tag_configure("first", spacing1=theme.px(14))
        text.tag_configure("reply-first", spacing1=theme.px(8))
        text.tag_configure("reply", lmargin1=theme.px(24), lmargin2=theme.px(24))
        self.colors()
        text.tag_bind("spoiler", "<Enter>", lambda _: text.configure(cursor="hand2"))
        text.tag_bind("spoiler", "<Leave>", lambda _: text.configure(cursor="xterm"))
        text.tag_bind("spoiler", "<ButtonRelease-1>", self.reveal)
        text.tag_bind("action", "<Enter>", lambda _: text.configure(cursor="hand2"))
        text.tag_bind("action", "<Leave>", lambda _: text.configure(cursor="xterm"))
        text.tag_bind("action", "<ButtonRelease-1>", self.interact)
        self.actions = {}
        menu = tk.Menu(text, tearoff=False)
        menu.add_command(label=tr("Copy"), command=lambda: text.event_generate("<<Copy>>"))
        menu.add_command(label=tr("Select all"), command=self.select_all)

        def context(event):
            text.focus_set()
            menu.entryconfigure(0, state="normal" if text.tag_ranges("sel") else "disabled")
            self.popup = menus.popup(menu, event.x_root, event.y_root)
            return "break"

        # Tk gives a read-only text the focus on a click on Windows only; without it the selection does not show.
        text.bind("<Button-1>", lambda _: text.focus_set(), add="+")
        for key_event in (f"<{app.MOD}-a>", f"<{app.MOD}-A>"):
            text.bind(key_event, self.select_all)
        for button_event in ("<Button-3>",) + (
            ("<Button-2>", "<Control-Button-1>") if app.WINDOWING == "aqua" else ()
        ):
            text.bind(button_event, context)

    def colors(self):
        """The colors of parts of the text, which are not options of the widget, in the palette in use."""
        self.text.tag_configure("action", foreground=theme.color("accent"), underline=True)
        self.text.tag_configure("meta", foreground=theme.color("muted"))
        self.text.tag_configure("spoiler", foreground=theme.color("accent"), underline=True)

    def select_all(self, _=None):
        self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def read(self):
        """Read the next page from the site in the background."""
        app = self.app
        if self.busy or not app.session.connected:
            return
        session, page = app.JM, self.page + 1
        self.busy, self.problem = True, ""
        self.fill()
        future = app.session.jm_call(session.comments, self.number, page)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            self.busy = False
            if session is not app.JM or future.cancelled():
                return
            try:
                comments, total = future.result()
            except Exception as error:
                self.problem = app.session.jm_message(error)
            else:
                self.page = page
                if total is not None:
                    self.total = total
                # A comment posted meanwhile moves the others to the next page: what came already comes once.
                fresh = [each for each in comments if not each["id"] or each["id"] not in self.ids]
                self.ids.update(each["id"] for each in fresh)
                self.comments += fresh
                self.ended = not fresh
            self.fill()

        app.root.after(150, finish)

    def refresh(self):
        """Read the comments anew, from the newest."""
        if not self.busy:
            self.reset()
            self.read()

    def add(self, comment, reply=False):
        """Put comment, and its replies after it, at the end of the text."""
        text, margin = self.text, (("reply",) if reply else ())
        text.insert("end", comment["name"] or "—", ("name", "reply-first" if reply else "first") + margin)
        meta = " · ".join(
            each
            for each in (comment["day"], tr("Likes {count}", count=comment["likes"]) if comment["likes"] else "")
            if each
        )
        if meta:
            text.insert("end", "   " + meta, ("meta",) + margin)
        if comment["id"]:
            for action, label in (("reply", tr("Reply")), ("delete", tr("Delete my comment"))):
                if action == "delete" and not comment.get("own"):
                    continue
                tag = action + ":" + str(len(self.actions))
                self.actions[tag] = (action, comment)
                text.insert("end", "   ", margin)
                text.insert("end", label, ("action", tag) + margin)
        text.insert("end", "\n", margin)
        key = comment["id"] or str(id(comment))
        words = comment["text"] or tr("(no text)")
        if comment["spoiler"] and key not in self.revealed:
            tag = "spoiler:" + key
            self.hidden[tag] = (words, margin)
            text.insert(
                "end", tr("This comment gives the story away. Click to show it."), ("spoiler", tag) + margin
            )
        else:
            text.insert("end", words, margin)
        text.insert("end", "\n", margin)
        for each in comment["replies"]:
            self.add(each, True)

    def interact(self, event):
        for tag in self.text.tag_names(f"@{event.x},{event.y}"):
            if tag not in self.actions:
                continue
            action, comment = self.actions[tag]
            if action == "reply":
                self.compose(comment)
            elif comment.get("own") and self.app.JM.user:
                self.app.jm_tools.confirm(tr("Delete my comment"),
                    tr("Delete your public comment on JM{number}? This cannot be undone.", number=self.number),
                    "delete-comment", comment["id"], self.number, after=self.sent)
            return "break"

    def sent(self, _):
        if self.open():
            if self.busy:
                self.window.after(150, self.sent, None)
            else:
                self.refresh()
        else:
            self.reset()

    def compose(self, parent=None):
        tools = self.app.jm_tools
        if not self.app.JM.user:
            tools.require_account(lambda: self.compose(parent))
            return
        title = (tr("Reply to {name}", name=parent["name"]) if parent else tr("Post a comment…"))
        win, frame = tools.panel(title, tr("Posting publicly as {user} on JM{number}.", user=self.app.JM.user, number=self.number))
        editor = tk.Text(frame, width=46, height=6, wrap="word", font="TkDefaultFont",
                         fg=theme.color("text"), bg=theme.color("window"), insertbackground=theme.color("text"))
        editor.pack(fill="both", expand=True)
        editor.focus_set()
        def submit():
            body = editor.get("1.0", "end-1c").strip()
            if not body:
                editor.focus_set()
                return
            def posted(result):
                if win.winfo_exists():
                    win.destroy()
                self.sent(result)
            tools.change("comment", self.number, body, parent["id"] if parent else None, after=posted)
        ttk.Button(frame, text=tr("Post publicly to JM"), command=submit).pack(side="right", pady=(8, 0))
        ttk.Button(frame, text=tr("Cancel"), command=win.destroy).pack(side="left", pady=(8, 0))

    def reveal(self, event):
        """Show the comment whose notice was clicked; not at the end of dragging a selection over it."""
        if self.text.tag_ranges("sel"):
            return
        tag = next(
            (each for each in self.text.tag_names(f"@{event.x},{event.y}") if each.startswith("spoiler:")), None
        )
        if tag not in self.hidden:
            return
        words, margin = self.hidden.pop(tag)
        start, end = (str(index) for index in self.text.tag_ranges(tag)[:2])
        self.text.configure(state="normal", cursor="xterm")
        self.text.delete(start, end)
        self.text.insert(start, words, margin)
        self.text.configure(state="disabled")
        self.revealed.add(tag[len("spoiler:") :])

    def fill(self):
        """Show what has been read that the text does not show yet, and how far the reading is."""
        if not self.open():
            return
        text = self.text
        text.configure(state="normal")
        if self.shown == 0:
            text.delete("1.0", "end")
            self.hidden = {}
            self.actions.clear()
        for comment in self.comments[self.shown :]:
            self.add(comment)
        self.shown = len(self.comments)
        text.configure(state="disabled")
        count = len(self.comments)
        if not count:
            self.summary.set("")
        elif self.total is not None and count < self.total:
            self.summary.set(tr("{total} comments, {shown} shown", total=self.total, shown=count))
        else:
            self.summary.set(tr("{count} comments", count=max(count, self.total or 0)))
        kind = ""
        if self.busy:
            state = tr("Reading comments from JMComic…")
        elif self.problem:
            state, kind = tr("Could not read the comments: {reason}", reason=self.problem), "failed"
        elif self.more_to_read():
            state = tr("Scroll down for more.")
        else:
            state = tr("That is every comment.") if count else tr("No one has commented on this comic yet.")
        self.state_text.set(state)
        self.state_label.configure(foreground=theme.color(STATUS_COLORS[kind]) if kind else "")
        if self.problem and not self.busy:
            self.retry_button.pack(side="right", padx=(0, 6))
        else:
            self.retry_button.pack_forget()
        self.refresh_button.configure(state="disabled" if self.busy else "normal")
        self.near_the_end()

    def scrolled(self, first, last):
        self.bar.set(first, last)
        self.near_the_end()

    def near_the_end(self):
        """Look in a moment whether the next page is needed: when the text was scrolled or grew, and when a page
        has arrived."""
        if self.check is None and self.open():
            self.check = self.window.after(150, self.more)

    def more(self):
        """Read the next page when the list ends less than a screenful below what is seen. Not after a page failed:
        Try again reads it."""
        self.check = None
        if not self.open() or self.busy or self.problem or not self.more_to_read():
            return
        first, last = self.text.yview()
        if 1 - last < last - first:
            self.read()
