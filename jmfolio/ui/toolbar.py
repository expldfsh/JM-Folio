"""Small, keyboard-accessible menus for the main window. Rebuild choices at open time."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from PIL import Image, ImageDraw, ImageTk

from jmfolio.ui import menus, theme
from jmfolio.ui.dialogs import screen_at
from jmfolio.i18n import tr


def button(parent, title, show):
    control = ttk.Button(parent, text=title + " ▾", width=0, command=lambda: show(control))
    control.menu = tk.Menu(control, tearoff=False)
    control.bind("<Down>", lambda _: control.invoke())
    return control


def random_button(parent, pick):
    """Draw a five-pip die so the button also works with fonts missing dice symbols."""
    control = ttk.Button(parent, text=tr("Pick at random"), width=0, compound="left", command=pick)

    def die(role):
        image = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2, 2, 61, 61), radius=12, fill=theme.color(role))
        for x, y in ((16, 16), (47, 16), (32, 32), (16, 47), (47, 47)):
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(0, 0, 0, 0))
        return ImageTk.PhotoImage(image.resize((theme.px(16),) * 2, Image.Resampling.LANCZOS), master=control)

    def recolor():
        control.icons = (die("accent"), die("disabledfg"))
        control.configure(image=(control.icons[0], "disabled", control.icons[1]))

    recolor()
    theme.listeners.append(recolor)
    return control


def _position(control):
    return control.winfo_rootx(), control.winfo_rooty() + control.winfo_height()


def _fits(control, rows):
    """Use shorter menus on small displays or at high zoom."""
    _, top, _, bottom = screen_at(control, *_position(control))
    line = tkfont.nametofont("TkMenuFont").metrics("linespace")
    return (line + 14) * rows + 32 < bottom - top


def actions(control, choices):
    menu = control.menu
    menu.delete(0, "end")
    descriptions = []
    for label, command, description in choices:
        menu.add_command(label=label, command=command, state="normal" if command else "disabled")
        descriptions.append(description)
    return menus.Popup(menu, *_position(control), descriptions=descriptions)


def filter_label(count):
    return (tr("Filter ({count})", count=count) if count else tr("Filter")) + " ▾"


def _column(menu, variable, counts, all_label, apply, clear):
    # Tcl treats an empty radiobutton value as its label. Use an explicit clear command.
    menu.add_command(label=all_label, accelerator=str(sum(counts.values())), command=lambda: clear(variable))
    for label, count in sorted(counts.items()):
        menu.add_radiobutton(label=label, variable=variable, value=label, accelerator=str(count), command=apply)


def filters(control, columns, tags, show_tags, apply, clear, reset=None):
    """Offer both sets of counts at once. Never reset saved exclusions here."""
    menu = control.menu
    menu.delete(0, "end")
    menu.add_command(label=tags + "…", command=show_tags)
    compact = not _fits(control, sum(len(counts) for _, counts, _, _ in columns) + 6)

    def one(variable, counts, all_label):
        menu.delete(0, "end")
        _column(menu, variable, counts, all_label, apply, clear)
        menus.popup(menu, *_position(control))

    for variable, counts, title, all_label in columns:
        menu.add_separator()
        if compact:
            menu.add_command(label=title + "…", accelerator=variable.get(),
                             command=lambda v=variable, c=counts, a=all_label: one(v, c, a))
        else:
            menu.add_command(label=title, state="disabled")
            _column(menu, variable, counts, all_label, apply, clear)
    if reset:
        menu.add_separator()
        menu.add_command(label=tr("Clear filters (keep hidden tags)"), command=reset)
    return menus.popup(menu, *_position(control))


def display(control, views, view_var, change_view, orders, current, change_order, *, direction="", busy=False):
    """Use stable keys rather than translated labels for all three tabs."""
    menu = control.menu
    menu.delete(0, "end")
    menu.add_command(label=tr("View"), state="disabled")
    for key, label in views.items():
        menu.add_radiobutton(label=tr(label), variable=view_var, value=key,
                             command=lambda: change_view(view_var.get()))
    menu.add_separator()

    def add_orders():
        control.order = tk.StringVar(control, current)
        for key, label in orders.items():
            suffix = direction if current == key else ""
            menu.add_radiobutton(label=tr(label) + suffix, variable=control.order, value=key,
                                 command=lambda: change_order(control.order.get()))

    def only_orders():
        menu.delete(0, "end")
        add_orders()
        menus.popup(menu, *_position(control))

    if busy:
        menu.add_command(label=tr("Sorting is available after the search finishes."), state="disabled")
    elif _fits(control, len(views) + len(orders) + 3):
        menu.add_command(label=tr("Sort · select again to reverse") if direction else tr("Sort"), state="disabled")
        add_orders()
    else:
        menu.add_command(label=tr("Sort") + "…", accelerator=tr(orders[current]) + direction, command=only_orders)
    return menus.popup(menu, *_position(control))
