"""Live library tag filters. Tag rows stay in place until an explicit sort."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from jmfolio.ui import dialogs
from jmfolio.ui import theme
from jmfolio.ui.card_view import clip
from jmfolio.i18n import tr
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.library.tags import NONE
from jmfolio.ui.theme import color, px


def tag_label(key, spelling=""):
    return tr("(no tags)") if key == NONE else spelling or key


class RowTip(dialogs.Tooltip):
    def place(self):
        return self.widget.winfo_pointerx() + 12, self.widget.winfo_pointery() + 18


class TagTable(ttk.Frame):
    """Paint only the visible rows. Focus, inclusion and hiding are three distinct states."""

    def __init__(self, parent, options, select, hide, sort):
        super().__init__(parent)
        self.options, self.select, self.hide = options, select, hide
        self.font = tkfont.nametofont("TkDefaultFont")
        self.bold = self.font.copy()
        self.bold.configure(weight="bold")
        self.height = max(px(34), self.bold.metrics("linespace") + px(10))
        self.keys = []
        self.hidden_only = False
        self.current = self.hover = self.pressed = None
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        self.headings = []
        for i, (text, role) in enumerate(((tr("Include"), "accent"), (tr("Tag"), "text"),
                                         (tr("Comics"), "text"), (tr("Hide"), "error"))):
            label = tk.Label(self, text=text, font=self.bold, background=color("lighter"), foreground=color(role),
                             padx=px(8), pady=px(7), anchor="w" if i == 1 else "center")
            label.grid(row=0, column=i, sticky="nsew")
            self.headings.append(label)
            if i != 1:
                width = self.bold.measure(text + (" ▼" if i == 2 else "")) + px(24)
                self.columnconfigure(i, minsize=max(px(64), width))
            if i in (1, 2):
                label.configure(cursor="hand2", takefocus=True, highlightthickness=1,
                                highlightcolor=color("focus"), highlightbackground=color("lighter"))
                for key in ("<Button-1>", "<Return>", "<space>"):
                    label.bind(key, lambda _, by_name=i == 1: sort(by_name))
        dialogs.Tooltip(self.headings[1], tr("Sort by tag name."))
        dialogs.Tooltip(self.headings[2], tr("Sort by the current number of matching books."))
        self.canvas = c = tk.Canvas(self, width=1, height=1, highlightthickness=0, borderwidth=0,
                                    background=color("window"), takefocus=True, yscrollincrement=1)
        c.grid(row=1, column=0, columnspan=4, sticky="nsew")
        self.bar = ttk.Scrollbar(self, command=c.yview)
        self.bar.grid(row=1, column=4, sticky="ns")
        c.configure(yscrollcommand=self.scrolled)
        self.tip = RowTip(c, self.help)
        self.headings[1].bind("<Configure>", self.draw)
        c.bind("<Configure>", self.layout)
        c.bind("<Motion>", self.motion)
        c.bind("<Leave>", self.leave, add="+")
        c.bind("<ButtonPress-1>", self.press, add="+")
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<FocusIn>", self.draw)
        c.bind("<FocusOut>", self.draw)
        c.bind("<MouseWheel>", self.wheel)
        if tk.TkVersion >= 9:
            c.bind("<TouchpadScroll>", self.touchpad)
        elif c.tk.call("tk", "windowingsystem") == "x11":
            c.bind("<Button-4>", lambda _: self.scroll(-3 * self.height))
            c.bind("<Button-5>", lambda _: self.scroll(3 * self.height))
        for key in ("Up", "Down", "Home", "End", "Prior", "Next"):
            c.bind(f"<{key}>", self.move)
        for key in ("<space>", "<Return>"):
            c.bind(key, lambda _: self.activate(self.current))
        c.bind("<Shift-space>", lambda _: self.activate(self.current, hide=True))

    def set_headings(self, hidden_only, by_name):
        include, tag, count, _ = self.headings
        if self.hidden_only != hidden_only:
            self.hidden_only = hidden_only
            if hidden_only:
                include.grid_remove()
                tag.grid_configure(column=0, columnspan=2)
            else:
                include.grid()
                tag.grid_configure(column=1, columnspan=1)
        title = tr("Hidden tags") if hidden_only else tr("Tag")
        tag.configure(text=title + (" ▲" if by_name else ""))
        # Counts update in place. Don't claim a descending order after it has changed.
        descending = not by_name and all(b == NONE or self.options.count(a) >= self.options.count(b)
                                         for a, b in zip(self.keys, self.keys[1:]))
        count.configure(text=tr("Comics") + (" ▼" if descending else ""))

    def set_rows(self, keys, empty_text, reset, hidden_only, by_name):
        self.empty_text = empty_text
        if reset or not keys:
            self.current = keys[0] if keys else None
        elif self.current not in keys:
            index = self.keys.index(self.current) if self.keys else 0
            self.current = keys[min(index, len(keys) - 1)]
        if reset or keys != self.keys:
            self.leave()
            self.keys = keys
            self.layout()
            if reset:
                self.canvas.yview_moveto(0)
        self.set_headings(hidden_only, by_name)
        self.draw()

    def layout(self, _=None):
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), len(self.keys) * self.height))
        self.draw()

    def scrolled(self, first, last):
        self.bar.set(first, last)
        self.leave()
        self.draw()

    def scroll(self, pixels):
        self.canvas.yview_scroll(pixels, "units")
        return "break"

    def wheel(self, event):
        mac = tk.TkVersion < 9 and self.tk.call("tk", "windowingsystem") == "aqua"
        return self.scroll(round(-event.delta * self.height * (1 if mac else 3 / 120)))

    def touchpad(self, event):
        try:
            _, dy = self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", event.delta))
            return self.scroll(round(-float(dy) * float(self.tk.call("tk", "scaling")) * 0.75))
        except (tk.TclError, ValueError):
            return "break"

    def cell(self, event):
        index = int(self.canvas.canvasy(event.y) // self.height)
        if not 0 <= index < len(self.keys) or not 0 <= event.x < self.canvas.winfo_width():
            return None
        column = "hide" if event.x >= self.headings[3].winfo_x() else (
            "count" if event.x >= self.headings[2].winfo_x() else "include")
        return self.keys[index], column

    def motion(self, event):
        cell = self.cell(event)
        if cell == self.hover:
            return
        self.hover = cell
        self.tip.schedule()
        self.canvas.configure(cursor="hand2" if cell and self.enabled(*cell) else "")
        self.draw()

    def leave(self, _=None):
        self.tip.hide()
        if self.hover is not None:
            self.hover = None
            self.canvas.configure(cursor="")
            self.draw()

    def enabled(self, key, column):
        return key != NONE if column == "hide" else column == "include" and key not in self.options.hidden

    def help(self):
        if not self.hover:
            return ""
        key, column = self.hover
        hidden = key in self.options.hidden
        label = tag_label(key, self.options.names[key])
        if column == "count":
            return (tr("Books excluded by this tag.") if hidden else
                    tr("Books that match the current filters and also have this tag."))
        if column == "hide":
            if key == NONE:
                return tr("Books without tags cannot be hidden here.")
            return (tr("Unhide “{tag}”", tag=label) if hidden else
                    tr("Hide “{tag}” in the library and supported JM keyword searches. This setting is saved.", tag=label))
        if hidden:
            return tr("Uncheck Hide before including “{tag}”.", tag=label)
        return (tr("Remove “{tag}” from this filter", tag=label) if key in self.options.included else
                tr("Include “{tag}” in this filter", tag=label))

    def press(self, event):
        self.pressed = self.cell(event)
        if self.pressed:
            self.current = self.pressed[0]
            self.canvas.focus_set()
            self.draw()

    def release(self, event):
        cell, self.pressed = self.pressed, None
        if cell and cell == self.cell(event):
            self.hover = cell
            if self.enabled(*cell):
                self.activate(cell[0], cell[1] == "hide")
            else:
                self.tip.schedule()

    def activate(self, key, hide=False):
        if key is not None and self.enabled(key, "hide" if hide else "include"):
            self.tip.hide()
            (self.hide if hide else self.select)(key, self.options.names[key])
        return "break"

    def move(self, event):
        if self.keys:
            c, h = self.canvas, self.height
            page = max(1, c.winfo_height() // h)
            step = {"Up": -1, "Down": 1, "Home": -len(self.keys), "End": len(self.keys),
                    "Prior": -page, "Next": page}[event.keysym]
            index = max(0, min(len(self.keys) - 1, self.keys.index(self.current) + step))
            self.current = self.keys[index]
            top = c.canvasy(0)
            if index * h < top:
                c.yview_moveto(index / len(self.keys))
            elif (index + 1) * h > top + c.winfo_height():
                c.yview_moveto(((index + 1) * h - c.winfo_height()) / (len(self.keys) * h))
            self.draw()
        return "break"

    def checkbox(self, x, y, role):
        r = px(7)
        self.canvas.create_rectangle(x - r, y - r, x + r, y + r, outline=color(role or "muted"),
                                     fill=color(role) if role else "")
        if role:
            self.canvas.create_line(x - .6 * r, y, x - .15 * r, y + .45 * r, x + .65 * r, y - .5 * r,
                                    fill=color("window"), width=px(2), joinstyle="round")

    def draw(self, _=None):
        c, h = self.canvas, self.height
        c.delete("all")
        width = c.winfo_width()
        if not self.keys:
            c.create_text(width // 2, c.winfo_height() // 2, text=getattr(self, "empty_text", ""),
                          font=self.font, fill=color("muted"))
            return
        first = max(0, int(c.canvasy(0) // h))
        last = min(len(self.keys), int(c.canvasy(c.winfo_height()) // h) + 1)
        left = 0 if self.hidden_only else self.headings[0].winfo_width()
        count_x, right = (label.winfo_x() for label in self.headings[2:])
        focused = str(c.tk.call("focus")) == str(c)
        for index in range(first, last):
            key = self.keys[index]
            top, y = index * h, index * h + h // 2
            selected, hidden = key in self.options.included, key in self.options.hidden
            count = self.options.count(key)
            if self.hover and self.hover[0] == key:
                c.create_rectangle(0, top, width, top + h, outline="", fill=color("lighter"))
            if focused and self.current == key:
                c.create_rectangle(1, top + 1, width - 1, top + h - 1, outline=color("focus"))
            if not hidden and not self.hidden_only:
                self.checkbox(left // 2, y, "accent" if selected else None)
            if key != NONE:
                self.checkbox((right + width) // 2, y, "error" if hidden else None)
            font = self.bold if selected else self.font
            label = clip(tag_label(key, self.options.names[key]), font, count_x - left - px(12))
            role = "accent" if selected else "muted" if hidden or not count else "text"
            c.create_text(left + px(8), y, anchor="w", text=label, font=font, fill=color(role))
            c.create_text(right - px(15), y, anchor="e", text=str(count), font=self.font, fill=color(role))


class SelectedTags(ttk.Frame):
    """One reserved line, with a bounded, scrollable expansion for a long selection."""

    def __init__(self, parent, remove, hidden=False):
        super().__init__(parent)
        self.remove = remove
        self.hidden = hidden
        self.placeholder = ""
        self.order = ()
        self.impact = {}
        self.buttons = {}
        self.labels = {}
        self.font = tkfont.nametofont("TkDefaultFont")
        self.expanded = False
        self.more = ttk.Button(self, text=" ×", command=self.expand, style="Chip.TButton")
        self.extra = self.more.winfo_reqwidth()
        self.line = self.more.winfo_reqheight() + px(4)
        self.canvas = tk.Canvas(self, width=1, height=self.line, background=color("frame"),
                                highlightthickness=0, borderwidth=0, yscrollincrement=self.line)
        self.bar = ttk.Scrollbar(self, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(fill="both", expand=True)
        self.bind("<Configure>", self.layout)
        self.bind_wheel(self.canvas)

    def bind_wheel(self, widget):
        widget.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        if tk.TkVersion < 9 and self.tk.call("tk", "windowingsystem") == "x11":
            widget.bind("<Button-4>", lambda _: self.canvas.yview_scroll(-1, "units"))
            widget.bind("<Button-5>", lambda _: self.canvas.yview_scroll(1, "units"))

    def update_tags(self, selected, placeholder, hidden_counts):
        # A saved exclusion can be years old. Surface tags that account for
        # missing matches first, newest first within each group. Only the
        # summary changes order, never the table under the pointer.
        order = tuple(reversed(selected))
        impact = {}
        if hidden_counts:
            impact = {key: tr(" · {count} hidden", count=n) for key, n in hidden_counts.items() if n}
            order = tuple(sorted(order, key=lambda key: key not in impact))
        if order == self.order and placeholder == self.placeholder and impact == self.impact:
            return
        self.order, self.placeholder, self.impact = order, placeholder, impact
        added = selected.keys() - self.buttons.keys()
        for key in self.buttons.keys() - selected.keys():
            self.buttons.pop(key).destroy()
            del self.labels[key]
        for key, spelling in selected.items():
            if key not in self.buttons:
                label = tag_label(key, spelling)
                style = "Hidden.Chip.TButton" if self.hidden else "Included.Chip.TButton"
                button = ttk.Button(self.canvas, text=label + " ×", style=style,
                                    command=lambda key=key: self.remove(key))
                dialogs.Tooltip(button, tr("Unhide “{tag}”", tag=label) if self.hidden else
                                tr("Remove “{tag}” from this filter", tag=label))
                self.bind_wheel(button)
                self.buttons[key] = button
                self.labels[key] = label
        if added:
            self.canvas.yview_moveto(0)
        self.layout()

    def expand(self):
        self.expanded = not self.expanded
        self.layout()

    def layout(self, _=None):
        width = self.winfo_width()
        if width <= 1:
            return
        c, gap = self.canvas, px(5)
        c.delete("all")
        self.bar.place_forget()
        self.more.place_forget()
        total = sum(self.font.measure(label + self.impact.get(key, "")) + self.extra + gap
                    for key, label in self.labels.items())
        overflow = len(self.buttons) > 1 and total > width + gap
        if not overflow:
            self.expanded = False
        if overflow:
            self.more.configure(text=tr("Collapse") if self.expanded else tr("{count} more", count=len(self.buttons)))
            self.more.place(relx=1, y=0, anchor="ne")
            self.more.lift()
            width -= self.more.winfo_reqwidth() + gap
        if self.expanded:
            self.bar.place(relx=1, y=self.line, anchor="ne", height=2 * self.line)
        x = y = 0
        for i, key in enumerate(self.order):
            button = self.buttons[key]
            suffix = self.impact.get(key, "")
            label = clip(self.labels[key], self.font, width - self.extra - self.font.measure(suffix))
            button.configure(text=label + suffix + " ×")
            w = min(width, button.winfo_reqwidth())
            if x and x + w > width:
                if not self.expanded:
                    self.more.configure(text=tr("{count} more", count=len(self.buttons) - i))
                    break
                x, y = 0, y + self.line
            c.create_window(x, y, anchor="nw", window=button, width=w)
            x += w + gap
        if not self.buttons:
            c.create_text(0, self.line // 2, anchor="w", text=self.placeholder,
                          fill=color("muted"), font="TkDefaultFont")
        height = 3 * self.line if self.expanded else self.line
        c.configure(height=height, scrollregion=(0, 0, width, max(height, y + self.line)))
        if not self.expanded:
            c.yview_moveto(0)


class TagGroup(ttk.Frame):
    """Keep a group's count, scope, clear action and removable tags together."""

    def __init__(self, parent, remove, clear, *, hidden=False):
        super().__init__(parent)
        self.hidden = hidden
        self.columnconfigure(1, weight=1)
        self.title = ttk.Label(self, font="TkHeadingFont", foreground=color("error" if hidden else "accent"))
        self.title.grid(row=0, column=0, sticky="w")
        note = tr("Library and JM keyword searches · Saved") if hidden else tr("Match all · This session")
        self.note = ttk.Label(self, text=note, foreground=color("muted"))
        self.note.grid(row=0, column=1, sticky="w", padx=px(9))
        self.clear = ttk.Button(self, text=tr("Unhide all…") if hidden else tr("Clear included"),
                                style="Chip.TButton", command=clear)
        # Showing the group action after the first click must not move the table.
        self.rowconfigure(0, minsize=self.clear.winfo_reqheight())
        self.chips = SelectedTags(self, remove, hidden)
        self.chips.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(px(4), 0))

    def update_tags(self, tags, hidden_only, hidden_counts=None):
        self.title.configure(text=tr("Hidden ({count})", count=len(tags)) if self.hidden else
                             tr("Included ({count})", count=len(tags)))
        if tags:
            self.clear.grid(row=0, column=2, sticky="e")
        else:
            self.clear.grid_remove()
        if hidden_only:
            placeholder = (tr("No hidden tags.") if self.hidden else
                           tr("Turn off Hidden only to include a tag."))
        else:
            placeholder = (tr("Check Hide on the right to hide books with that tag.") if self.hidden else
                           tr("Click a tag name or its left box to include it."))
        self.chips.update_tags(tags, placeholder, hidden_counts)

    def min_width(self):
        return sum(w.winfo_reqwidth() for w in (self.title, self.note, self.clear)) + px(42)


class TagPanel:
    """A nonmodal filter window. The catalog owns the filters and refreshes their counts."""

    def __init__(self, root, library, options, matches, select, hide, clear, clear_hidden, natural, hint):
        self.root, self.library, self.options = root, library, options
        self.matches, self.select, self.hide, self.clear = matches, select, hide, clear
        self.clear_hidden = clear_hidden
        self.natural, self.hint = natural, hint
        self.excluded = 0
        self.window = None
        self.by_name = False
        theme.listeners.append(self.recolor)

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def show(self, *, hidden_only=False):
        if self.open():
            if hidden_only != self.hidden_only:
                self.switch()
            self.window.lift()
            self.entry.focus_set()
            return
        self.options.names.clear()
        self.hidden_only = hidden_only
        self.views = {}
        window = self.window = dialogs.Window(self.root)
        window.withdraw()
        window.title(tr("Filter by tags"))
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _: self.close())
        frame = ttk.Frame(window, padding=px(14))
        frame.pack(fill="both", expand=True)

        actions = ttk.Frame(frame)
        actions.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(actions, text=tr("Close"), width=8, command=self.close).pack(side="right")
        self.summary = ttk.Label(actions, font="TkHeadingFont")
        self.summary.pack(side="left")

        self.included = TagGroup(frame, self.select, self.clear)
        self.included.pack(fill="x")
        self.hint(self.included.clear, tr("Remove all included tags. Hidden tags stay hidden."))
        self.hidden = TagGroup(frame, self.hide, self.confirm_unhide, hidden=True)
        self.hidden.pack(fill="x", pady=(px(8), 0))
        self.hint(self.hidden.clear, tr("Unhide all tags in this library. Keep included tags."))

        search = ttk.Frame(frame)
        search.pack(fill="x", pady=px(10))
        self.only = tk.BooleanVar(master=window, value=hidden_only)
        self.hidden_button = ttk.Checkbutton(search, text=tr("Hidden only"), variable=self.only, command=self.switch)
        self.hidden_button.pack(side="right", padx=(px(10), 0))
        self.find = tk.StringVar(master=window)
        self.entry = ttk.Entry(search, textvariable=self.find, style="Search.TEntry")
        self.entry.pack(side="left", fill="x", expand=True)
        dialogs.set_placeholder(self.entry, self.find, tr("Search tags…"))
        self.clear_search = ttk.Button(search, text="×", width=2, command=self.reset_search, style="Chip.TButton")
        self.hint(self.clear_search, tr("Clear the tag search."))
        self.table = TagTable(frame, self.options, self.select, self.hide, self.sort)
        self.table.pack(fill="both", expand=True)
        self.entry.bind("<Down>", lambda _: self.table.canvas.focus_set())
        self.find.trace_add("write", self.search)
        self.fill(reorder=True, reset=True)
        # Measure the translated controls before showing the window. The expanded
        # tag strip must leave at least two rows even at the smallest zoom.
        window.update_idletasks()
        min_width = max(px(380), max(self.included.min_width(), self.hidden.min_width()) + px(28),
                        actions.winfo_reqwidth() + px(46))
        min_height = frame.winfo_reqheight() + 2 * (self.included.chips.line + self.hidden.chips.line + self.table.height)
        dialogs.fit_saved_window(window, self.root, read_settings(self.library).get("tag_window"),
                                 (px(490), px(590)), (min_width, max(px(400), min_height)))
        window.deiconify()
        self.entry.focus_set()

    def remember(self):
        if not self.open():
            return
        window = self.window
        try:
            if not window.winfo_viewable() or window.state() != "normal":
                return
            if window.tk.call("tk", "windowingsystem") == "x11" and window.tk.getboolean(window.attributes("-zoomed")):
                return
            bounds = dict(x=window.winfo_x(), y=window.winfo_y(), width=window.winfo_width(), height=window.winfo_height())
            settings = read_settings(self.library)
            if settings.get("tag_window") != bounds:
                write_settings(self.library, {**settings, "tag_window": bounds})
        except (OSError, tk.TclError):
            pass

    def close(self):
        if self.open():
            self.remember()
            self.window.destroy()
            self.views.clear()
        self.window = None
        self.options.names.clear()

    def recolor(self):
        if self.open():
            self.included.chips.layout()
            self.hidden.chips.layout()
            self.table.draw()

    def confirm_unhide(self):
        count = len(self.options.hidden)
        if count and dialogs.confirm_action(
                self.window, tr("Unhide all tags"),
                tr("Remove all hidden tags ({count}) from this library’s settings? Included tags will stay selected.",
                   count=count), tr("Unhide all")):
            self.clear_hidden()

    def reset_search(self):
        self.find.set("")
        self.entry.focus_set()

    def search(self, *_):
        if self.find.get():
            self.clear_search.pack(side="right", before=self.entry, padx=(px(5), 0))
        else:
            self.clear_search.pack_forget()
        self.fill(reset=True)

    def switch(self):
        # Keep separate orders so sorting a few exclusions never moves the row
        # that was under the pointer in the full list.
        c = self.table.canvas
        self.views[self.hidden_only] = (self.find.get(), c.canvasy(0), self.table.current,
                                        self.by_name, self.options.names)
        self.hidden_only = not self.hidden_only
        self.only.set(self.hidden_only)
        if self.hidden_only in self.views:
            text, top, current, self.by_name, self.options.names = self.views.pop(self.hidden_only)
        else:
            text, top, current = "", 0, None
            self.options.names = self.options.names.copy()
        self.find.set(text)
        if current in self.table.keys:
            self.table.current = current
        c.yview_moveto(top / max(1, len(self.table.keys) * self.table.height))
        self.table.draw()

    def sort(self, by_name):
        self.by_name = by_name
        self.fill(reorder=True, reset=True)

    def fill(self, *, reorder=False, reset=False, excluded=None):
        if excluded is not None:
            self.excluded = excluded
        if not self.open():
            return
        options = self.options
        options.update()
        if reorder:
            options.sort(self.by_name, self.natural)
        keys = options.matching(self.find.get(), self.hidden_only, tag_label(NONE))
        empty = (tr("No tags match this search.") if self.find.get() else
                 tr("No hidden tags.") if self.hidden_only else tr("No tags to show."))
        self.table.set_rows(keys, empty, reset, self.hidden_only, self.by_name)
        self.summary.configure(text=tr("Showing {matches} · {excluded} hidden by tags",
                                       matches=self.matches(), excluded=self.excluded) if self.excluded else
                               tr("Matching books {matches}", matches=self.matches()))
        self.included.update_tags(options.included, self.hidden_only)
        self.hidden.update_tags(options.hidden, self.hidden_only, options.hidden_counts)
        self.window.title(tr("Hidden tags") if self.hidden_only else tr("Filter by tags"))
