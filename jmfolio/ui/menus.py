"""Menus that JMFolio draws itself, in the colors of the appearance in use.

On Windows the system draws Tk's menus: the menu bar cannot change its color, and an open menu keeps a
light frame around it whatever colors it is given. There, a row in the window stands in for the menu bar
and Popup shows the entries of a tk.Menu in a small window of its own. The tk.Menu still holds the
entries, their states and their commands, so the program sets them as before; on macOS and Linux, where
Tk's menus take the colors or belong to the system, the same tk.Menu is shown as it is.

This module has no translated text.
"""
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

from jmfolio.ui import theme
from jmfolio.ui.dialogs import screen_at, wrap

# Whether JMFolio draws the menus.
OWN = sys.platform == "win32"


class Popup:
    """The entries of menu in a borderless window at x, y on the screen, until one is chosen or the menu is
    left: by Escape, by a click anywhere else, or by going to another program.

    The pointer and the keyboard work as in a system menu: the entry under the pointer is marked, Up and
    Down move the mark over the entries that can be chosen, Return chooses. With bar, Left and Right open
    its neighboring menus and the pointer opens the menu of the bar's entry it moves over.
    """

    def __init__(self, menu, x, y, closed=None, bar=None, *, descriptions=()):
        self.menu, self.closed, self.bar = menu, closed, bar
        self.rows, self.active = {}, None
        # The keys go back there when the menu closes.
        try:
            self.previous = menu.focus_get()
        except (KeyError, tk.TclError):
            self.previous = None
        window = self.window = tk.Toplevel(menu.winfo_toplevel())
        window.wm_overrideredirect(True)
        window.wm_withdraw()
        back, text = theme.color("menu"), theme.color("text")
        window.configure(background=theme.color("menu_border"))
        body = tk.Frame(window, background=back)
        body.pack(padx=1, pady=1)
        font = tkfont.nametofont("TkMenuFont")
        last = menu.index("end")
        entries = [index for index in range(0 if last is None else last + 1) if menu.type(index) != "tearoff"]
        marks = any(menu.type(index) in ("checkbutton", "radiobutton") for index in entries)
        for index in entries:
            kind = menu.type(index)
            if kind == "separator":
                tk.Frame(body, height=1, background=theme.color("menu_border")).pack(fill="x", pady=4)
                continue
            enabled = str(menu.entrycget(index, "state")) != "disabled" and kind != "cascade"
            row = tk.Frame(body, background=back)
            row.pack(fill="x")
            parts = [row]
            if marks:
                mark = tk.Label(row, text="✓" if self.ticked(index, kind) else "", width=2, font=font, background=back,
                                foreground=text if enabled else theme.color("disabledfg"))
                mark.pack(side="left", padx=(6, 0))
                parts.append(mark)
            caption = row
            if descriptions:
                caption = tk.Frame(row, background=back, padx=theme.px(12), pady=theme.px(8))
                caption.pack(fill="x")
                parts.append(caption)
            label = tk.Label(caption, text=str(menu.entrycget(index, "label")), anchor="w",
                             font="TkHeadingFont" if descriptions else font, background=back,
                             foreground=text if enabled else theme.color("disabledfg"),
                             padx=0 if descriptions or marks else 12, pady=theme.px(2) if descriptions else 5)
            if descriptions:
                label.pack(anchor="w")
            else:
                label.pack(side="left", fill="x", expand=True, padx=(0, 12))
            parts.append(label)
            if descriptions:
                width = theme.px(300)
                description = tk.Label(caption, text=wrap(descriptions[index], font, width), font=font, justify="left",
                                       wraplength=width, padx=0, pady=0, background=back, foreground=theme.color("muted"))
                description.pack(anchor="w")
                description.idle_color = "muted"
                parts.append(description)
            shortcut = str(menu.entrycget(index, "accelerator"))
            if shortcut:
                keys = tk.Label(row, text=shortcut, anchor="e", font=font, background=back,
                                foreground=theme.color("muted") if enabled else theme.color("disabledfg"))
                keys.pack(side="right", padx=(12, 12))
                parts.append(keys)
            self.rows[index] = (parts, enabled)
            for part in parts:
                part.bind("<Enter>", lambda _, index=index: self.mark(index))
                part.bind("<ButtonRelease-1>", lambda _, index=index: self.choose(index))
        body.bind("<Leave>", lambda _: self.mark(None))
        window.update_idletasks()
        wide, high = max(window.winfo_reqwidth(), 160), window.winfo_reqheight()
        # Below the place asked for and to its right; above it or moved left where the screen it is on ends.
        left, top, right, bottom = screen_at(window, x, y)
        x = max(left, min(x, right - wide))
        if y + high > bottom:
            y = max(top, y - high)
        window.wm_geometry(f"{wide}x{high}+{x}+{y}")
        body.pack_configure(fill="both", expand=True)
        for keys, action in (("<Escape>", self.close), ("<Up>", lambda: self.step(-1)), ("<Down>", lambda: self.step(1)),
                             ("<Home>", lambda: self.step(1, None)), ("<End>", lambda: self.step(-1, None)),
                             ("<Return>", lambda: self.choose(self.active)), ("<space>", lambda: self.choose(self.active)),
                             ("<Left>", lambda: self.turn(-1)), ("<Right>", lambda: self.turn(1))):
            window.bind(keys, lambda _, action=action: (action(), "break")[1])
        window.bind("<ButtonPress>", self.pressed)
        window.bind("<Motion>", self.moved)
        window.bind("<FocusOut>", lambda event: self.close() if event.widget is window else None)
        window.bind("<Map>", self.mapped)
        try:
            window.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        window.wm_deiconify()
        window.lift()

    def ticked(self, index, kind):
        """Whether a check or radio entry is the one its variable has."""
        try:
            value = self.menu.getvar(str(self.menu.entrycget(index, "variable")))
            return str(value) == str(self.menu.entrycget(index, "onvalue" if kind == "checkbutton" else "value"))
        except tk.TclError:
            return False

    def mapped(self, event):
        if event.widget is not self.window:
            return
        # Clicks on JMFolio's other windows come here while the menu is open, and so do the keys.
        try:
            self.window.grab_set()
        except tk.TclError:
            pass
        self.window.focus_set()

    def open(self):
        return self.window is not None

    def inside(self, event):
        window = self.window
        return (0 <= event.x_root - window.winfo_rootx() < window.winfo_width()
                and 0 <= event.y_root - window.winfo_rooty() < window.winfo_height())

    def pressed(self, event):
        """A press outside the menu closes it; on another entry of the bar it opens that menu instead."""
        if self.window is None or self.inside(event):
            return
        bar, other = self.bar, None
        if bar is not None:
            other = bar.entry_at(event.x_root, event.y_root)
            if other == bar.shown:
                other = None
        self.close()
        if other is not None:
            bar.open(other)

    def moved(self, event):
        if self.window is None or self.bar is None or self.inside(event):
            return
        other = self.bar.entry_at(event.x_root, event.y_root)
        if other is not None and other != self.bar.shown:
            self.bar.open(other)

    def mark(self, index):
        """Show index as the entry that would be chosen; None for no entry. One that is disabled is not marked."""
        if index is not None and not self.rows.get(index, (None, False))[1]:
            index = None
        if index == self.active:
            return
        for each, selected in ((self.active, False), (index, True)):
            if each is None:
                continue
            for part in self.rows[each][0]:
                part.configure(background=theme.color("selectbg" if selected else "menu"))
                if isinstance(part, tk.Label):
                    part.configure(foreground=theme.color("selectfg" if selected else getattr(part, "idle_color", "text")))
        self.active = index

    def step(self, amount, start=0):
        """Move the mark by amount over the entries that can be chosen, around the ends. With start None it
        goes to the first one in that direction."""
        usable = [index for index, (_, enabled) in self.rows.items() if enabled]
        if not usable:
            return
        if start is None or self.active not in usable:
            self.mark(usable[0 if amount > 0 else -1])
        else:
            self.mark(usable[(usable.index(self.active) + amount) % len(usable)])

    def turn(self, amount):
        if self.bar is not None:
            self.bar.step(amount)

    def choose(self, index):
        """Close the menu and run the entry's command, as a click or Return on it does."""
        if index is None or not self.rows.get(index, (None, False))[1]:
            return
        menu = self.menu
        self.close()
        # After the menu is gone: the command may open a dialog of its own.
        menu.after_idle(lambda: menu.invoke(index))

    def close(self):
        """Take the menu away and give the keys back to where they were."""
        if self.window is None:
            return
        window, self.window = self.window, None
        try:
            window.grab_release()
            # Before the window goes: a window that is destroyed while it has the keys takes them from JMFolio,
            # and the next menu, opened right after this one, would get none.
            if self.previous is not None and self.previous.winfo_exists():
                self.previous.focus_set()
            window.destroy()
        except tk.TclError:
            pass
        if self.closed is not None:
            self.closed()


class MenuBar(ttk.Frame):
    """A row of menu names at the top of a window, in place of the system's menu bar. A click on a name opens
    its menu; so do Return, Space and Down on a name that Tab has reached."""

    def __init__(self, master):
        super().__init__(master)
        self.entries, self.popup, self.shown = [], None, None
        style = ttk.Style(master)
        style.configure("Bar.TLabel", padding=(10, 4))
        # The name under the pointer, the one whose menu is open, and the one the keys are on.
        style.map("Bar.TLabel", background=[("pressed", theme.color("lighter")), ("active", theme.color("lighter")),
                                            ("focus", theme.color("lighter"))])

    def add(self, text, menu):
        label = ttk.Label(self, text=text, style="Bar.TLabel", takefocus=True)
        label.pack(side="left")
        index = len(self.entries)
        self.entries.append((label, menu))
        label.bind("<ButtonPress-1>", lambda _: self.open(index))
        for keys in ("<Return>", "<space>", "<Down>"):
            label.bind(keys, lambda _: (self.open(index).step(1, None), "break")[1])
        label.bind("<Enter>", lambda _: label.state(["active"]))
        label.bind("<Leave>", lambda _: label.state(["!active"]))
        return label

    def entry_at(self, x, y):
        """The index of the entry at a place on the screen, or None."""
        for index, (label, _) in enumerate(self.entries):
            if (0 <= x - label.winfo_rootx() < label.winfo_width()
                    and 0 <= y - label.winfo_rooty() < label.winfo_height()):
                return index
        return None

    def open(self, index):
        """Show the menu of entry index below its name; any other one closes."""
        if self.popup is not None:
            self.popup.close()
        label, menu = self.entries[index]
        label.state(["pressed"])
        self.shown = index
        self.popup = Popup(menu, label.winfo_rootx(), label.winfo_rooty() + label.winfo_height(), closed=self.closed, bar=self)
        return self.popup

    def closed(self):
        if self.shown is not None:
            self.entries[self.shown][0].state(["!pressed", "!active"])
        self.popup = self.shown = None

    def step(self, amount):
        if self.shown is not None and len(self.entries) > 1:
            self.open((self.shown + amount) % len(self.entries)).step(1, None)


def popup(menu, x, y):
    """Show menu at x, y on the screen, as for a right click: drawn by JMFolio where it draws the menus, else
    by Tk."""
    if OWN:
        return Popup(menu, x, y)
    try:
        menu.tk_popup(x, y)
    finally:
        menu.grab_release()
    return None
