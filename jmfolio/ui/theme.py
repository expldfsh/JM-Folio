"""JMFolio's colors, light and dark, and how they reach the widgets.

The light palette is ttk's "clam" theme as it comes, so the light look is the one JMFolio always had. A
palette names each color by its role. Changing the palette goes through every ttk style and every widget
and replaces each color of the palette in use by the color of the same role in the other one, so it needs
no list of widgets, works on windows that are open, and changing back gives the first colors again.
Colors that are in neither palette, such as the reader's dark page area, stay as they are.

This module has no translated text. Tk draws the windows; the system draws title bars, message boxes and
file choosers, which follow the system's own setting, except the title bar on Windows and macOS, which is
asked to match.
"""
import os
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

# Roles of colors that fill areas, then roles of colors for text and marks. Within each group every role
# has a color of its own in a palette, so a color leads back to its role.
BACK = ("frame", "window", "lighter", "dark", "darker", "darkest", "selectbg", "focus", "altindicator", "disabledalt",
        "tooltip", "reader")
FORE = ("text", "selectfg", "disabledfg", "muted", "strong", "accent", "error", "reader_text", "reader_choice", "success",
        "warning")
PALETTES = {
    "light": {
        # ttk's clam theme: the window, fields and lists, hover and bevel highlight, bevel shadow, troughs and
        # pressed buttons, borders, the selection, the focus ring, and the indicators of a third state.
        "frame": "#dcdad5", "window": "#ffffff", "lighter": "#eeebe7", "dark": "#cfcdc8", "darker": "#bab5ab",
        "darkest": "#9e9a91", "selectbg": "#4a6984", "focus": "#6f9dc6", "altindicator": "#5895bc", "disabledalt": "#a0a0a0",
        "text": "#000000", "selectfg": "#ffffff", "disabledfg": "#999999",
        # JMFolio's own: hover hints, the reader's toolbar, quiet text, the current tab, links and good news, problems.
        "tooltip": "#fffbe6", "reader": "#f3f3ef",
        "muted": "#5b6762", "strong": "#1f2a26", "accent": "#2f6b4f", "error": "#a13a2b", "reader_text": "#343e3a",
        "reader_choice": "#293d34",
        # How something went, beside "error": it worked, or it was canceled or left undone. Dark enough to read on
        # the window's gray, which makes the yellow an amber here.
        "success": "#136c2e", "warning": "#855700",
        # Used by name only: the filled part of a progress bar; a card, its border, a selected card and its
        # border; the place of a cover that is missing or on its way; a menu JMFolio draws, and its border.
        "bar": "#dcdad5", "card": "#ffffff", "card_border": "#d5d2cb", "card_selected": "#dbe6f0", "card_selected_border": "#4a6984",
        "placeholder": "#e6e3dd", "menu": "#ffffff", "menu_border": "#9e9a91",
        "transfer": "#10558b", "track": "#afc6dc",
        "read_bg": "#a54824", "read_hover": "#b3502a", "read_pressed": "#8e3d20", "read_fg": "#ffffff",
    },
    "dark": {
        "frame": "#25272b", "window": "#1a1b1e", "lighter": "#34373c", "dark": "#1f2124", "darker": "#141517",
        "darkest": "#4b4f56", "selectbg": "#345d87", "focus": "#4f86c0", "altindicator": "#5895bc", "disabledalt": "#5e6269",
        "text": "#e3e5e8", "selectfg": "#ffffff", "disabledfg": "#767b82",
        "tooltip": "#3b3e44", "reader": "#2d3035",
        "muted": "#9ca5a2", "strong": "#f1f3f2", "accent": "#6fc59b", "error": "#f08c7c", "reader_text": "#d3d8d6",
        "reader_choice": "#dfe3e1", "success": "#56d364", "warning": "#e3b341",
        "bar": "#3f77b0", "card": "#202226", "card_border": "#3a3d43", "card_selected": "#2a3f55", "card_selected_border": "#5b8fc4",
        "placeholder": "#2e3136", "menu": "#2b2e33", "menu_border": "#4b4f56",
        "transfer": "#90cdff", "track": "#223d58",
        "read_bg": "#db976e", "read_hover": "#e7a77e", "read_pressed": "#cb855d", "read_fg": "#241811",
    },
}
CHOICES = ("system", "light", "dark")
NAMED = {"black": "#000000", "white": "#ffffff"}
# Options of Tk's own widgets that hold a color, and the ones a ttk widget may be given.
PLAIN_OPTIONS = ("background", "foreground", "insertbackground", "selectbackground", "selectforeground",
                 "inactiveselectbackground", "highlightbackground", "activebackground", "activeforeground", "disabledforeground",
                 "troughcolor", "readonlybackground", "disabledbackground")
TTK_OPTIONS = ("foreground", "background", "placeholderforeground")
# Styles to go through where Tk cannot list them (before 8.7): clam's own and JMFolio's.
STYLES = (".", "TFrame", "TLabel", "TButton", "Toolbutton", "TCheckbutton", "TRadiobutton", "TEntry", "TCombobox",
          "ComboboxPopdownFrame", "TMenubutton", "TNotebook", "TNotebook.Tab", "Treeview", "Heading", "Treeview.Separator",
          "TScrollbar", "TProgressbar", "TLabelframe", "TSpinbox", "TScale", "TSeparator", "TPanedwindow",
          "Tab.TRadiobutton", "Empty.TLabel", "Info.Vertical.TScrollbar", "Chip.TButton", "Read.TButton", "Delete.TButton",
          "Reader.TFrame", "Reader.TLabel",
          "ReaderHint.TLabel", "Reader.TRadiobutton", "Reader.TButton", "Bar.TLabel", "Menu.TFrame", "MenuItem.TLabel")

name = "light"
listeners = []
# Keep the user's View menu choice separate from the OS display scale.
zoom = 1.0
display_scale = 1.0


def configure_scaling(root, user_zoom):
    """Read Tk's native DPI before applying the library's zoom exactly once."""
    global display_scale, zoom
    zoom = user_zoom
    # Tk already scales point sizes. Only explicit pixel sizes need the Windows factor.
    display_scale = root.winfo_pixels("1i") / 96 if sys.platform == "win32" else 1.0
    if zoom != 1.0:
        root.tk.call("tk", "scaling", float(root.tk.call("tk", "scaling")) * zoom)


def display_px(value):
    """Unzoomed 96-DPI window coordinates to physical pixels, including negative positions."""
    return round(value * display_scale)


def logical_px(value):
    """Window coordinates in the units used by existing settings files."""
    return round(value / display_scale)


def px(size):
    """An explicit widget or image size, accounting for both display and user zoom."""
    return max(1, display_px(size * zoom))


def color(role):
    """The color of role in the palette in use."""
    return PALETTES[name][role]


def dark():
    return name == "dark"


def system_dark(root=None):
    """Whether the system asks applications for dark colors; False where that cannot be told.

    JMFOLIO_THEME=light or dark overrides the system, for tests and automated checks.
    """
    override = os.environ.get("JMFOLIO_THEME", "").strip().lower()
    if override in ("light", "dark"):
        return override == "dark"
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except (ImportError, OSError):
            return False
    if sys.platform == "darwin" and root is not None:
        try:
            return bool(int(root.tk.call("::tk::unsupported::MacWindowStyle", "isdark", root)))
        except (tk.TclError, ValueError):
            return False
    return False


def resolve(choice, root=None):
    """The palette for a saved choice: "light", "dark", or the system's for "system" and anything else."""
    return choice if choice in ("light", "dark") else "dark" if system_dark(root) else "light"


def kind(option):
    return FORE if "foreground" in option or option in ("arrowcolor", "insertcolor", "insertbackground") else BACK


def swap(value, option, old, new):
    """value in the new palette when it is a color of the old one in the role option implies, else None."""
    value = str(value).strip().lower()
    value = NAMED.get(value, value)
    for role in kind(option):
        if old[role] == value:
            return new[role] if new[role] != value else None
    return None


def style_names(root):
    try:
        listed = [str(each) for each in root.tk.splitlist(root.tk.call("ttk::style", "theme", "styles"))]
    except tk.TclError:
        listed = []
    return list(dict.fromkeys(listed + list(STYLES)))


def restyle(root, old, new):
    """Replace the old palette's colors in every ttk style, in what a style sets and in what it sets by state."""
    call, split = root.tk.call, root.tk.splitlist
    for style in style_names(root):
        settings = split(call("ttk::style", "configure", style))
        for option, value in zip(settings[::2], settings[1::2]):
            changed = swap(value, str(option).lstrip("-"), old, new)
            if changed:
                call("ttk::style", "configure", style, option, changed)
        maps = split(call("ttk::style", "map", style))
        for option, states in zip(maps[::2], maps[1::2]):
            states = list(split(states))
            changes = [swap(value, str(option).lstrip("-"), old, new) for value in states[1::2]]
            if any(changes):
                states[1::2] = [changed or value for changed, value in zip(changes, states[1::2])]
                call("ttk::style", "map", style, option, tuple(states))


def recolor(root, old, new):
    """Replace the old palette's colors in every widget's own options, in every window."""
    call, split = root.tk.call, root.tk.splitlist

    def visit(path):
        try:
            made = str(call("winfo", "class", path))
        except tk.TclError:
            return
        # ttk's classes are TLabel, TButton and so on, and Treeview; Tk, Toplevel and Text are Tk's own.
        options = TTK_OPTIONS if made == "Treeview" or (made[:1] == "T" and made[1:2].isupper()) else PLAIN_OPTIONS
        for option in options:
            try:
                changed = swap(call(path, "cget", "-" + option), option, old, new)
                if changed:
                    call(path, "configure", "-" + option, changed)
            except tk.TclError:
                # The widget has no such option.
                continue
        for child in split(call("winfo", "children", path)):
            visit(child)

    visit(".")


def defaults(root):
    """Colors for the widgets Tk draws itself, where they do not say their own: windows, text areas, the lists
    of the drop-down boxes and, where Tk draws them, menus."""
    for pattern, role in (("*Toplevel.background", "frame"), ("*Text.background", "window"), ("*Text.foreground", "text"),
                          ("*Text.insertBackground", "text"), ("*Text.selectBackground", "selectbg"),
                          ("*Text.selectForeground", "selectfg"), ("*Text.inactiveSelectBackground", "darkest"),
                          ("*TCombobox*Listbox.background", "window"), ("*TCombobox*Listbox.foreground", "text"),
                          ("*TCombobox*Listbox.selectBackground", "selectbg"), ("*TCombobox*Listbox.selectForeground", "selectfg"),
                          ("*Menu.background", "window"), ("*Menu.foreground", "text"), ("*Menu.activeBackground", "selectbg"),
                          ("*Menu.activeForeground", "selectfg"), ("*Menu.disabledForeground", "disabledfg")):
        root.option_add(pattern, color(role))


def title_bar(window):
    """Ask the system for a title bar that matches the palette: Windows 10 1809 and later, and macOS."""
    try:
        if sys.platform == "win32":
            import ctypes
            handle = ctypes.windll.user32.GetParent(window.winfo_id())
            value = ctypes.c_int(1 if dark() else 0)
            # 20 is DWMWA_USE_IMMERSIVE_DARK_MODE; Windows 10 before 2004 knew it as 19.
            for attribute in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
            # A window that is on screen draws its frame again: SWP_NOSIZE, NOMOVE, NOZORDER, NOACTIVATE, FRAMECHANGED.
            ctypes.windll.user32.SetWindowPos(handle, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
        elif sys.platform == "darwin":
            window.tk.call("::tk::unsupported::MacWindowStyle", "appearance", window, "darkaqua" if dark() else "aqua")
    except (AttributeError, OSError, tk.TclError):
        pass


def windows(root):
    yield root
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel):
            yield child


def extras(root):
    """Colors specific to a control, including the library's primary action."""
    style = ttk.Style(root)
    style.configure("TProgressbar", background=color("bar"))
    style.configure("Transfer.Horizontal.TProgressbar", background=color("transfer"), troughcolor=color("track"),
                    bordercolor=color("track"), lightcolor=color("transfer"), darkcolor=color("transfer"),
                    thickness=px(7))
    style.map("TButton", bordercolor=[("alternate", color("text"))])
    style.configure("Read.TButton", foreground=color("read_fg"), focuscolor=color("read_fg"),
                    font=root.read_font)
    fill = [("disabled", color("lighter")), ("pressed", color("read_pressed")),
            ("active", color("read_hover")), ("!disabled", color("read_bg"))]
    style.map("Read.TButton", background=fill, lightcolor=fill, darkcolor=fill, bordercolor=fill,
              foreground=[("disabled", color("disabledfg")), ("!disabled", color("read_fg"))])
    style.map("Delete.TButton", foreground=[("disabled", color("disabledfg")), ("active", color("error"))])
    for group, role in (("Included", "accent"), ("Hidden", "error")):
        style.map(f"{group}.Chip.TButton", foreground=[("!disabled", color(role))])
    for role in ("transfer", "success", "warning", "error"):
        style.map(f"{role}.Reader.TButton", foreground=[("disabled", color(role)), ("!disabled", color(role))])


def start(root):
    """Use the clam theme, whose colors are the light palette, and color what Tk draws itself."""
    style = ttk.Style(root)
    style.theme_use("clam")
    root.read_font = tkfont.nametofont("TkDefaultFont", root=root).copy()
    root.read_font.configure(weight="bold")
    # Clam leaves these to the elements' own defaults, the same colors; said here, they change with the rest.
    style.configure(".", fieldbackground=color("window"), insertcolor=color("text"), arrowcolor=color("text"))
    extras(root)
    root.configure(background=color("frame"))
    defaults(root)
    # A window that opens later gets the title bar of the palette in use; so does the main window each time it
    # comes on screen, because the system forgets the request when Tk makes the window's frame anew.
    root.bind_class("Toplevel", "<Map>", lambda event: title_bar(event.widget) if isinstance(event.widget, tk.Toplevel) else None,
                    add="+")
    root.bind("<Map>", lambda event: title_bar(root) if event.widget is root else None, add="+")
    return style


def apply(root, palette):
    """Change to palette, "light" or "dark", in every style and window. Listeners run afterwards."""
    global name
    if palette == name or palette not in PALETTES:
        return
    old, new = PALETTES[name], PALETTES[palette]
    name = palette
    restyle(root, old, new)
    extras(root)
    recolor(root, old, new)
    defaults(root)
    for window in windows(root):
        title_bar(window)
    for listener in list(listeners):
        listener()
