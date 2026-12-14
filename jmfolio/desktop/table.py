"""Treeview model shared by list and card views and checkbox interactions."""

import tkinter as tk
from tkinter import ttk

from jmfolio.desktop.constants import CHECKED, UNCHECKED
from jmfolio.ui import theme


def trade_column_widths(table, fixed=()):
    """Dragging a divider in table's heading trades width between the two columns beside it.

    ttk's own dragging takes the width from the stretching columns, wherever they are, and cannot move
    the right edge of a column that stretches. No column gets narrower than its minwidth, and the
    columns named in fixed keep their width.
    """
    drag = {}

    def narrowest(column):
        return int(table.column(column, "minwidth"))

    def press(event):
        drag.clear()
        if table.identify_region(event.x, event.y) != "separator":
            return None
        left = table.identify_column(event.x)
        right = f"#{int(left[1:]) + 1}"
        try:
            widths = table.column(left, "width"), table.column(right, "width")
        except tk.TclError:
            # The right edge of the last column: there is no neighbor to trade with.
            return "break"
        if table.column(left, "id") in fixed or table.column(right, "id") in fixed:
            return "break"
        drag.update(left=left, right=right, x=event.x, widths=widths)
        return "break"

    def motion(event):
        if not drag:
            return None
        total = sum(drag["widths"])
        low = narrowest(drag["left"])
        high = max(total - narrowest(drag["right"]), low)
        width = min(max(drag["widths"][0] + event.x - drag["x"], low), high)
        table.column(drag["left"], width=width)
        table.column(drag["right"], width=total - width)
        return "break"

    def release(event):
        if not drag:
            return None
        drag.clear()
        return "break"

    table.bind("<ButtonPress-1>", press, add="+")
    table.bind("<B1-Motion>", motion, add="+")
    table.bind("<ButtonRelease-1>", release, add="+")


class Catalog(ttk.Treeview):
    """The table of the list. In the card views it is not on screen, yet it still holds the rows, their order
    and the selection, so whatever fills and sorts the list works on it as before. watcher, the one that
    shows the rows meanwhile, hears of every change through its changed() and is asked to see() a row."""

    watcher = None

    def note(self):
        if self.watcher is not None:
            self.watcher.changed()

    def insert(self, parent, index, iid=None, **options):
        row = super().insert(parent, index, iid, **options)
        self.note()
        return row

    def delete(self, *rows):
        super().delete(*rows)
        self.note()

    def set(self, row, column=None, value=None):
        result = super().set(row, column, value)
        if value is not None:
            self.note()
        return result

    def item(self, row, option=None, **options):
        result = super().item(row, option, **options)
        if options:
            self.note()
        return result

    def set_children(self, row, *children):
        super().set_children(row, *children)
        self.note()

    def see(self, row):
        super().see(row)
        if self.watcher is not None:
            self.watcher.see(row)


class Checkboxes:
    """A column of boxes that shows which rows of a table are selected.

    A click on a box switches that row alone, and the box in the heading selects every row or none.
    Ticking a row and selecting it are the same thing, so Ctrl, Shift and the keyboard still work.
    """

    def __init__(self, table, column="check"):
        self.table, self.column = table, column
        self.marked = set()
        table.heading(column, text=UNCHECKED, command=self.toggle_all)
        table.column(column, width=theme.px(34), minwidth=theme.px(34), stretch=False, anchor="center")
        table.bind("<ButtonPress-1>", self.pressed, add="+")
        table.bind("<<TreeviewSelect>>", self.sync, add="+")

    def shown(self):
        display = tuple(self.table["displaycolumns"])
        return display == ("#all",) or self.column in display

    def fill(self):
        """Give every row its box: after rows were added, or when the column appears."""
        if not self.shown():
            return
        selected = set(self.table.selection())
        for row in self.table.get_children():
            self.table.set(row, self.column, CHECKED if row in selected else UNCHECKED)
        self.marked = selected
        self.mark_heading()

    def sync(self, _=None):
        """After the selection changed: only the rows that changed are touched."""
        if not self.shown():
            return
        selected = set(self.table.selection())
        for row in selected - self.marked:
            self.table.set(row, self.column, CHECKED)
        for row in self.marked - selected:
            if self.table.exists(row):
                self.table.set(row, self.column, UNCHECKED)
        self.marked = selected
        self.mark_heading()

    def mark_heading(self):
        rows = self.table.get_children()
        self.table.heading(
            self.column, text=CHECKED if rows and len(self.table.selection()) == len(rows) else UNCHECKED
        )

    def toggle_all(self):
        rows = self.table.get_children()
        if rows and len(self.table.selection()) == len(rows):
            self.table.selection_remove(*rows)
        elif rows:
            self.table.selection_set(rows)

    def pressed(self, event):
        """While the boxes show, a click anywhere on a row ticks or unticks that row alone. With Shift or
        Control the table selects in its own way, a range or one more row; a box does not care about them."""
        if not self.shown() or self.table.identify_region(event.x, event.y) != "cell":
            return None
        row = self.table.identify_row(event.y)
        on_box = self.table.column(self.table.identify_column(event.x), "id") == self.column
        if not row or (not on_box and event.state & 0x0005):
            return None
        self.table.selection_toggle(row)
        self.table.focus(row)
        self.table.focus_set()
        return "break"
