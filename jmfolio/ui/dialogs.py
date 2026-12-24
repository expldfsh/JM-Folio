"""Small dialogs whose buttons follow the interface language, and text that wraps between Chinese characters.

tkinter's simpledialog always labels its buttons in English.
"""
import re
import shutil
import sys
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from jmfolio.ui import theme
from jmfolio.i18n import tr
from jmfolio.library.library_store import is_library

# Punctuation that may not begin a line, and punctuation that may not end one.
NO_LINE_START = "，。、；：！？）」』》〉】…—·,.;:!?)]}%"
NO_LINE_END = "（「『《〈【([{"
# Paragraphs of up to this many lines get lines of even length.
BALANCED = 4


def wide(character):
    """Whether a character is Chinese, Japanese or Korean text, or full-width punctuation."""
    return unicodedata.east_asian_width(character) in "WF"


def wrap(text, font, width):
    """text with line breaks added so that no line is wider than width pixels in font.

    Tk breaks lines at spaces only. A Chinese sentence with a Latin word in it has few spaces, so Tk
    breaks it right after that word and leaves the rest of the line empty. Here a line may end between
    any two Chinese characters, but not before closing punctuation or after opening punctuation;
    Latin words stay whole. A short paragraph gets lines of even length, so its last line is not a
    few characters on their own. Text without Chinese is returned as it is, for Tk to wrap.
    """
    if not any(wide(character) for character in text):
        return text
    lines = []
    for paragraph in text.split("\n"):
        # Pieces that stay together: a Chinese character, or a Latin word with the spaces after it.
        pieces = []
        for character in paragraph:
            last = pieces[-1] if pieces else ""
            if last and (character in NO_LINE_START or last[-1] in NO_LINE_END
                         or character.isspace() or not (wide(character) or wide(last[-1]) or last[-1].isspace())):
                pieces[-1] += character
            else:
                pieces.append(character)
        filled = fill(pieces, font, width)
        if 1 < len(filled) <= BALANCED:
            # The narrowest width that needs no more lines makes them even.
            low, high = 1, width
            while low < high:
                middle = (low + high) // 2
                if len(fill(pieces, font, middle)) > len(filled):
                    low = middle + 1
                else:
                    high = middle
            filled = fill(pieces, font, low)
        lines += filled
    return "\n".join(lines)


def wrap_path(path, font, width):
    """A path with line breaks after folder names, so that all of it shows in width pixels."""
    lines = []
    for line in fill(re.findall(r"[^\\/]+[\\/]*|[\\/]+", str(path)), font, width):
        # A single name wider than the line is cut where it must be.
        while font.measure(line) > width and len(line) > 1:
            cut = next(end for end in range(len(line) - 1, 0, -1) if font.measure(line[:end]) <= width or end == 1)
            lines.append(line[:cut])
            line = line[cut:]
        lines.append(line)
    return "\n".join(lines)


def fill(pieces, font, width):
    """pieces joined into lines no wider than width, as long as a piece fits on a line at all."""
    lines, line = [], ""
    for piece in pieces:
        if line and font.measure((line + piece).rstrip()) > width:
            lines.append(line.rstrip())
            line = piece.lstrip()
        else:
            line += piece
    lines.append(line.rstrip())
    return lines


def set_placeholder(entry, variable, text):
    """Gray words in an empty entry that say what to type there; they go once something is typed.

    Tk 8.7 and later have them built in. Before that, a label lies over the entry while variable, the
    entry's text, is empty."""
    try:
        entry.configure(placeholder=text, placeholderforeground=theme.color("muted"))
        return
    except tk.TclError:
        pass
    label = getattr(entry, "placeholder_label", None)
    if label is None:
        label = entry.placeholder_label = ttk.Label(entry, foreground=theme.color("muted"), background=theme.color("window"), cursor="xterm")
        label.bind("<Button-1>", lambda _: entry.focus_set())

        def show(*_):
            if not entry.winfo_exists():
                return
            if variable.get():
                label.place_forget()
            else:
                label.place(x=6, rely=0.5, anchor="w")

        variable.trace_add("write", show)
        show()
    label.configure(text=text)


def screen_at(widget, x, y):
    """The room windows have on the screen that the point x, y is on, or the one nearest to it, as (left, top,
    right, bottom). With several screens the first one is not the only one, and those to its left or above
    it have negative coordinates. Windows says which screen it is and leaves out the taskbar; elsewhere the
    whole desktop is the room."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class Info(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

            # A library object of its own, so that the types said here hold for nobody else's calls.
            user = ctypes.WinDLL("user32")
            user.MonitorFromPoint.restype = wintypes.HMONITOR
            user.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(Info)]
            info = Info(size=ctypes.sizeof(Info))
            # 2 is MONITOR_DEFAULTTONEAREST.
            if user.GetMonitorInfoW(user.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2), ctypes.byref(info)):
                return info.work.left, info.work.top, info.work.right, info.work.bottom
        except (AttributeError, OSError, TypeError, ValueError):
            pass
    left, top = widget.winfo_vrootx(), widget.winfo_vrooty()
    return left, top, left + widget.winfo_vrootwidth(), top + widget.winfo_vrootheight()


def screen_middle(window, width, height, near=None):
    """Where the frame of window goes for a window whose contents are width by height to be in the middle of
    the screen: of the screen near's window is on, or of the first screen while near is not on screen. The
    room the system's frame takes around the contents is taken to be what it is around near's window. A
    window larger than the screen starts at the screen's top left corner."""
    border = title = 0
    if near is not None and near.winfo_viewable():
        near = near.winfo_toplevel()
        point = (near.winfo_x() + near.winfo_width() // 2, near.winfo_y() + near.winfo_height() // 2)
        border, title = max(0, near.winfo_rootx() - near.winfo_x()), max(0, near.winfo_rooty() - near.winfo_y())
    else:
        point = (window.winfo_screenwidth() // 2, window.winfo_screenheight() // 2)
    left, top, right, bottom = screen_at(window, *point)
    outer_width, outer_height = width + 2 * border, height + title + border
    return max(left, left + (right - left - outer_width) // 2), max(top, top + (bottom - top - outer_height) // 2)


def window_bounds(window):
    """Store logical coordinates so a DPI change does not resize a saved window twice."""
    return dict(x=theme.logical_px(window.winfo_x()), y=theme.logical_px(window.winfo_y()),
                width=theme.logical_px(window.winfo_width()), height=theme.logical_px(window.winfo_height()))


def fit_saved_window(window, near, saved, default, minimum):
    """Restore normal bounds, even if a monitor moved or the zoom changed."""
    try:
        x, y, width, height = (theme.display_px(int(saved[k])) for k in ("x", "y", "width", "height"))
        if width <= 0 or height <= 0 or any(abs(v) > 1000000 for v in (x, y, width, height)):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        width, height = default
        x, y = screen_middle(window, width, height, near)
    cx, cy = x + width // 2, y + height // 2
    left, top, right, bottom = screen_at(window, cx, cy)
    if not (left <= cx < right and top <= cy < bottom):
        # The old screen is gone. Bring the list to the monitor with the library.
        left, top, right, bottom = screen_at(window, near.winfo_x() + near.winfo_width() // 2,
                                             near.winfo_y() + near.winfo_height() // 2)
        x, y = screen_middle(window, width, height, near)
    border = max(0, near.winfo_rootx() - near.winfo_x())
    title = max(0, near.winfo_rooty() - near.winfo_y())
    available = max(1, right - left - 2 * border), max(1, bottom - top - title - border)
    window.minsize(min(minimum[0], available[0]), min(minimum[1], available[1]))
    width = min(max(width, minimum[0]), available[0])
    height = min(max(height, minimum[1]), available[1])
    x = max(left, min(x, left + available[0] - width))
    y = max(top, min(y, top + available[1] - height))
    # A leading + also for negative coordinates keeps the origin on the left-hand monitor.
    window.geometry(f"{width}x{height}+{x}+{y}")


# The main window, by which center_system_dialogs finds the screen for the system's dialogs.
_system_dialogs = {"root": None}


def center_system_dialogs(root):
    """On Windows the system draws the message boxes and the file dialogs, and puts a file dialog at the corner of
    the main window. Here each of tkinter's message boxes and file dialogs is made to open in the middle of the
    screen root, the main window, is on, as JMFolio's own windows do (see Window): while one is open, a hook of
    this thread sees the dialog's window when the system is about to show it, with the size it has taken then,
    and moves it there first. Elsewhere this does nothing."""
    _system_dialogs["root"] = root
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        result = ctypes.c_ssize_t
        procedure_type = ctypes.WINFUNCTYPE(result, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        class Message(ctypes.Structure):
            # CWPRETSTRUCT: a message the window's own procedure has just handled.
            _fields_ = [("result", result), ("lparam", wintypes.LPARAM), ("wparam", wintypes.WPARAM),
                        ("message", wintypes.UINT), ("hwnd", wintypes.HWND)]

        user.SetWindowsHookExW.restype = wintypes.HHOOK
        user.SetWindowsHookExW.argtypes = [ctypes.c_int, procedure_type, wintypes.HINSTANCE, wintypes.DWORD]
        user.CallNextHookEx.restype = result
        user.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetAncestor.restype = wintypes.HWND
        user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      wintypes.UINT]
        kernel.GetCurrentThreadId.restype = wintypes.DWORD
    except (AttributeError, OSError):
        return

    def centered(function):
        def call(*arguments, **options):
            # The screen is found before the dialog opens: while it is open, Tk is busy with it.
            main = _system_dialogs["root"]
            try:
                if main.winfo_viewable():
                    point = (main.winfo_x() + main.winfo_width() // 2, main.winfo_y() + main.winfo_height() // 2)
                else:
                    point = (main.winfo_screenwidth() // 2, main.winfo_screenheight() // 2)
                left, top, right, bottom = screen_at(main, *point)
            except (AttributeError, tk.TclError):
                return function(*arguments, **options)
            moved = set()

            def watch(code, wparam, lparam):
                try:
                    message = ctypes.cast(lparam, ctypes.POINTER(Message)).contents
                    # WM_SHOWWINDOW, with wParam 1 when the window is about to be shown.
                    if code == 0 and message.message == 0x0018 and message.wparam and message.hwnd not in moved:
                        hwnd = message.hwnd
                        name = ctypes.create_unicode_buffer(16)
                        user.GetClassNameW(hwnd, name, 16)
                        # A dialog's own window, not one inside it: GA_ROOT, 2, gives back the window itself.
                        if name.value == "#32770" and user.GetAncestor(hwnd, 2) == hwnd:
                            moved.add(hwnd)
                            box = wintypes.RECT()
                            user.GetWindowRect(hwnd, ctypes.byref(box))
                            width, height = box.right - box.left, box.bottom - box.top
                            # SWP_NOSIZE, SWP_NOZORDER and SWP_NOACTIVATE: only the place changes.
                            user.SetWindowPos(hwnd, None, max(left, left + (right - left - width) // 2),
                                              max(top, top + (bottom - top - height) // 2), 0, 0, 0x0001 | 0x0004 | 0x0010)
                except Exception:
                    # A dialog that is not moved still opens.
                    pass
                return user.CallNextHookEx(None, code, wparam, lparam)

            procedure = procedure_type(watch)
            # 12 is WH_CALLWNDPROCRET, for this thread alone: Tk shows its dialogs on the thread that asks for them.
            hook = user.SetWindowsHookExW(12, procedure, None, kernel.GetCurrentThreadId())
            try:
                return function(*arguments, **options)
            finally:
                if hook:
                    user.UnhookWindowsHookEx(hook)

        call.centered = function
        return call

    for module, names in ((messagebox, ("showinfo", "showwarning", "showerror", "askquestion", "askokcancel", "askyesno",
                                        "askyesnocancel", "askretrycancel")),
                          (filedialog, ("askopenfilename", "askopenfilenames", "asksaveasfilename", "askdirectory",
                                        "askopenfile", "askopenfiles", "asksaveasfile"))):
        for name in names:
            current = getattr(module, name, None)
            if callable(current) and not hasattr(current, "centered"):
                setattr(module, name, centered(current))


class Window(tk.Toplevel):
    """A window of JMFolio's own. Unless its code gives it a place, it opens in the middle of the screen the
    main window is on, and not where the system puts a new window: in the corner of the screen. Every window
    JMFolio opens is one, a new one too, so that all of them open there."""

    def __init__(self, master=None, *arguments, **options):
        super().__init__(master, *arguments, **options)
        self.asked_size = None
        self.placed = False
        # Tk shows a new window when the program next has nothing to do, after everything else that waits for
        # that moment. This does, so the window has its place before it is seen.
        self.after_idle(self.settle)

    def wm_geometry(self, newGeometry=None):
        size = re.match(r"=?(\d+)x(\d+)", str(newGeometry or ""))
        if size:
            # Until the window is on screen, Tk does not say which size it was asked to have.
            self.asked_size = int(size.group(1)), int(size.group(2))
        return super().wm_geometry(newGeometry)

    geometry = wm_geometry

    def wm_deiconify(self):
        # Shown before the program had its moment to place it: it is placed first.
        self.settle()
        return super().wm_deiconify()

    deiconify = wm_deiconify

    def settle(self):
        """Go to the middle of the screen, once, unless the window's code gave it a place."""
        try:
            if self.placed or self.wm_positionfrom() or self.wm_overrideredirect():
                return
            self.placed = True
            self.update_idletasks()
            width, height = self.asked_size or (self.winfo_reqwidth(), self.winfo_reqheight())
            super().wm_geometry("+%d+%d" % screen_middle(self, width, height, self.master))
        except tk.TclError:
            # Closed meanwhile.
            pass


class WrapLabel(ttk.Label):
    """A label for text that may be Chinese: it wraps at wraplength between characters, not only at spaces.

    text and textvariable work as on a ttk.Label; cget("text") gives the text with its line breaks.
    """

    def __init__(self, master, wraplength, text="", textvariable=None, **options):
        # The width is given as at 100 %; it grows with the zoom, as the text does.
        wraplength = theme.px(wraplength)
        super().__init__(master, wraplength=wraplength, **options)
        self.width, self.variable, self.trace = wraplength, textvariable, None
        named = str(self.cget("font") or ttk.Style(master).lookup(str(self.cget("style")) or "TLabel", "font") or "TkDefaultFont")
        try:
            self.font = tkfont.nametofont(named)
        except tk.TclError:
            self.font = tkfont.Font(master, font=named)
        if textvariable is not None:
            self.trace = textvariable.trace_add("write", self.follow)
            self.bind("<Destroy>", self.forget, add="+")
            text = textvariable.get()
        self.set(text)

    def set(self, text):
        super().configure(text=wrap(str(text), self.font, self.width))

    def follow(self, *_):
        if self.winfo_exists():
            self.set(self.variable.get())

    def forget(self, _=None):
        if self.trace is not None:
            try:
                self.variable.trace_remove("write", self.trace)
            except tk.TclError:
                pass
            self.trace = None

    def configure(self, cnf=None, **options):
        if "text" in options:
            options["text"] = wrap(str(options["text"]), self.font, self.width)
        return super().configure(cnf, **options)

    config = configure

    def cget(self, key):
        # The variable is followed here, not by Tk, which would show its text without the line breaks.
        if key == "textvariable" and self.variable is not None:
            return str(self.variable)
        return super().cget(key)


class Tooltip:
    """A short hint shown while the pointer rests on a widget, also when the widget is disabled.

    text may be a function, so the hint can explain the widget's current state; an empty
    result shows nothing.
    """

    def __init__(self, widget, text, delay=450):
        self.widget, self.text, self.delay = widget, text, delay
        self.job = self.window = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def current(self):
        return self.text() if callable(self.text) else self.text

    def schedule(self, _=None):
        self.hide()
        self.job = self.widget.after(self.delay, self.show)

    def show(self):
        self.job = None
        text = self.current()
        if not text or not self.widget.winfo_viewable():
            return
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        if self.widget.tk.call("tk", "windowingsystem") == "aqua":
            # Keep the hint from taking focus away from the window on macOS.
            self.window.tk.call("::tk::unsupported::MacWindowStyle", "style", self.window._w, "help", "noActivates")
        tk.Label(self.window, text=wrap(text, tkfont.nametofont("TkDefaultFont"), theme.px(360)), justify="left", wraplength=theme.px(360),
                 background=theme.color("tooltip"), foreground=theme.color("strong"),
                 relief="solid", borderwidth=1, padx=6, pady=3).pack()
        self.window.wm_geometry("+%d+%d" % self.place())

    def place(self):
        """Where the hint goes on the screen: just under the widget."""
        return self.widget.winfo_rootx() + 8, self.widget.winfo_rooty() + self.widget.winfo_height() + 4

    def hide(self, _=None):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


class CellTips(Tooltip):
    """For a table: while the pointer rests on a cell that is too narrow for its text, all of the text shows
    next to the pointer."""

    def __init__(self, table, delay=450):
        super().__init__(table, self.cut, delay)
        self.cell, self.point = None, (0, 0)
        table.bind("<Motion>", self.moved, add="+")
        table.bind("<Leave>", self.left, add="+")
        table.bind("<MouseWheel>", self.left, add="+")

    def moved(self, event):
        table = self.widget
        self.point = (event.x_root, event.y_root)
        cell = ((table.identify_row(event.y), table.identify_column(event.x))
                if table.identify_region(event.x, event.y) == "cell" else None)
        if cell != self.cell:
            # Another cell: its text shows once the pointer has rested on it.
            self.cell = cell
            if cell:
                self.schedule()
            else:
                self.hide()

    def left(self, _=None):
        self.cell = None
        self.hide()

    def cut(self):
        """The text of the cell under the pointer when its column is too narrow for it, else ""."""
        table = self.widget
        if not self.cell or not table.exists(self.cell[0]):
            return ""
        row, column = self.cell
        text = str(table.item(row, "text") if column == "#0" else table.set(row, column))
        named = str(ttk.Style(table).lookup(str(table.cget("style")) or "Treeview", "font") or "TkDefaultFont")
        try:
            font = tkfont.nametofont(named)
        except tk.TclError:
            font = tkfont.Font(table, font=named)
        return text if font.measure(text) > int(table.column(column, "width")) - theme.px(12) else ""

    def place(self):
        return self.point[0] + 12, self.point[1] + 18


class Hint(Tooltip):
    """What a button does, shown while the pointer rests on it. While the button is disabled the hint also says
    why, and a click on it says so in a dialog, since a click that does nothing leaves one guessing.

    what and why are texts or functions that give them; why says what to do about it too. A disabled
    button without a why gets a general sentence in the dialog.
    """

    def __init__(self, widget, what, why=None):
        self.what, self.why = what, why
        super().__init__(widget, self.words)
        widget.bind("<ButtonPress-1>", self.pressed, add="+")

    def disabled(self):
        try:
            return self.widget.instate(["disabled"])
        except (AttributeError, tk.TclError):
            return False

    @staticmethod
    def text_of(value):
        return (value() if callable(value) else value) or ""

    def reason(self):
        return self.text_of(self.why) if self.disabled() else ""

    def words(self):
        return "\n\n".join(part for part in (self.text_of(self.what), self.reason()) if part)

    def pressed(self, _=None):
        if not self.disabled():
            return
        try:
            title = str(self.widget.cget("text")).rstrip("….").strip()
        except tk.TclError:
            title = ""
        messagebox.showinfo(title or tr("Not available now"), self.reason() or tr("This cannot be used right now."),
                            parent=self.widget.winfo_toplevel())


def size_text(count):
    """A number of bytes in the unit that fits it."""
    for unit in ("KB", "MB", "GB", "TB"):
        count /= 1024
        if count < 1024 or unit == "TB":
            return f"{count:.0f} {unit}" if count >= 100 or unit == "KB" else f"{count:.1f} {unit}"


def free_space(folder):
    """How much room the disk of folder has, as text, or "" when that cannot be told."""
    folder = Path(folder)
    for place in (folder, *folder.parents):
        try:
            if place.is_dir():
                return tr("{size} free on this disk.", size=size_text(shutil.disk_usage(place).free))
        except OSError:
            break
    return ""


def choose_first_library(parent, default=None):
    """First start: say what a library is and where it will be kept, in one dialog.

    default is the folder to offer, or None when there is none to offer and the user must choose.
    Returns the folder to use, created when it did not exist, or None to quit.
    """
    dialog = tk.Toplevel(parent)
    dialog.title(tr("Choose a location"))
    dialog.resizable(False, False)
    frame = ttk.Frame(dialog, padding=18)
    frame.pack(fill="both", expand=True)
    heading = tkfont.nametofont("TkDefaultFont").copy()
    heading.configure(size=heading.cget("size") + 4, weight="bold")
    dialog.heading_font = heading
    ttk.Label(frame, text=tr("Choose a location"), font=heading).pack(anchor="w")
    WrapLabel(frame, 460, justify="left",
              text=tr("JMFolio keeps your comics, covers, reading progress and settings together in one folder, "
                      "called the library.")).pack(anchor="w", pady=(8, 12))
    row = ttk.Frame(frame)
    row.pack(fill="x")
    ttk.Label(row, text=tr("Location:")).pack(side="left", anchor="n")
    # The whole path, on as many lines as it needs.
    body_font = tkfont.nametofont("TkDefaultFont")
    path_label = ttk.Label(row, justify="left")
    path_label.pack(side="left", anchor="n", padx=8)
    note = tk.StringVar(master=dialog)
    WrapLabel(frame, 460, textvariable=note, justify="left", foreground=theme.color("muted")).pack(anchor="w", pady=(6, 0))
    WrapLabel(frame, 460, justify="left", foreground=theme.color("muted"),
              text=tr("You can change it later with Library → Switch library….")).pack(anchor="w", pady=(4, 14))
    chosen = {"folder": default}
    result = []

    def show():
        folder = chosen["folder"]
        if folder is None:
            path_label.configure(text=tr("No folder chosen yet"))
            note.set(tr("JMFolio cannot write to its own folder here. Choose a folder for the library."))
            use_button.configure(text=tr("Choose a folder…"))
            return
        path_label.configure(text=wrap_path(folder, body_font, 330))
        try:
            holds_files = folder.is_dir() and any(folder.iterdir())
        except OSError:
            holds_files = False
        if is_library(folder):
            state = tr("This folder already holds a library. It will be opened.")
        elif holds_files:
            state = tr("A new library will be created here. Files already in this folder are left as they are.")
        else:
            state = tr("A new library will be created here.")
        room = free_space(folder)
        note.set(tr("{first} {second}", first=room, second=state) if room else state)
        use_button.configure(text=tr("Open this library") if is_library(folder) else tr("Use this location"))

    def change():
        start = chosen["folder"]
        while start is not None and not start.is_dir():
            start = start.parent if start.parent != start else None
        picked = filedialog.askdirectory(parent=dialog, title=tr("Choose or create a JMFolio library folder"),
                                         initialdir=str(start) if start else None, mustexist=True)
        if picked:
            chosen["folder"] = Path(picked)
            show()

    def use(_=None):
        folder = chosen["folder"]
        if folder is None:
            change()
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            messagebox.showerror(tr("Could not use this folder"), f"{folder}\n\n{error}", parent=dialog)
            return
        result.append(folder)
        dialog.destroy()

    change_button = ttk.Button(row, text=tr("Change…"), command=change)
    change_button.pack(side="right", anchor="n")
    Hint(change_button, tr("Choose another folder for the library, or the folder of a library you already have."))
    buttons = ttk.Frame(frame)
    buttons.pack(anchor="e")
    quit_button = ttk.Button(buttons, text=tr("Quit"), command=dialog.destroy)
    quit_button.pack(side="right")
    Hint(quit_button, tr("Close JMFolio without choosing a location."))
    use_button = ttk.Button(buttons, command=use)
    use_button.pack(side="right", padx=(0, 6))
    Hint(use_button, tr("Keep the library in this folder and open JMFolio."))
    show()
    dialog.bind("<Return>", use)
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    dialog.update_idletasks()
    dialog.geometry("+%d+%d" % screen_middle(dialog, dialog.winfo_reqwidth(), dialog.winfo_reqheight()))
    # It is the first thing JMFolio shows: in front of whatever else is on the screen, and with the keyboard.
    dialog.lift()
    try:
        dialog.attributes("-topmost", True)
        dialog.after(500, lambda: dialog.winfo_exists() and dialog.attributes("-topmost", False))
    except tk.TclError:
        pass
    try:
        dialog.wait_visibility()
        dialog.grab_set()
    except tk.TclError:
        pass
    dialog.focus_force()
    use_button.focus_set()
    dialog.wait_window()
    return result[0] if result else None


def confirm_action(parent, title, prompt, action, *, primary=False, neutral=False):
    """Two named actions. Reading defaults to the action, destructive choices to Cancel."""
    dialog = Window(parent)
    dialog.title(title)
    dialog.transient(parent)
    dialog.resizable(False, False)
    frame = ttk.Frame(dialog, padding=theme.px(16))
    frame.pack(fill="both", expand=True)
    WrapLabel(frame, 400, text=prompt, justify="left").pack(anchor="w")
    row = ttk.Frame(frame)
    row.pack(anchor="e", pady=(theme.px(16), 0))
    accepted = False

    def accept():
        nonlocal accepted
        accepted = True
        dialog.destroy()

    cancel = ttk.Button(row, text=tr("Cancel"), command=dialog.destroy)
    cancel.pack(side="left", padx=(0, theme.px(8)))
    proceed = ttk.Button(row, text=action, command=accept, style="Read.TButton" if primary else "TButton" if neutral else "Delete.TButton")
    proceed.pack(side="left")
    default = proceed if primary else cancel
    default.configure(default="active")
    for key in ("<Return>", "<KP_Enter>"):
        dialog.bind(key, lambda event: (event.widget if event.widget in (cancel, proceed) else default).invoke())
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    dialog.grab_set()
    default.focus_set()
    dialog.wait_window()
    return accepted


def ask_text(parent, title, prompt, initial="", secret=False):
    """The entered text, or None when the dialog is canceled."""
    return _ask(parent, title, prompt, initial, lambda text: text, secret)


def ask_number(parent, title, prompt, minimum, maximum, initial=None):
    """A whole number from minimum to maximum, or None when the dialog is canceled."""
    def convert(text):
        try:
            number = int(text.strip())
        except ValueError:
            raise ValueError(tr("Enter a whole number.")) from None
        if not minimum <= number <= maximum:
            raise ValueError(tr("Enter a number from {minimum} to {maximum}.", minimum=minimum, maximum=maximum))
        return number
    return _ask(parent, title, prompt, "" if initial is None else str(initial), convert)


def _ask(parent, title, prompt, initial, convert, secret=False):
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title(title)
    dialog.resizable(False, False)
    if parent.winfo_viewable():
        dialog.transient(parent)
    frame = ttk.Frame(dialog, padding=14)
    frame.pack(fill="both", expand=True)
    WrapLabel(frame, 440, text=prompt, justify="left").pack(anchor="w")
    # A secret, such as a passphrase, shows as dots.
    entry = ttk.Entry(frame, width=42, show="•" if secret else "")
    entry.insert(0, initial)
    entry.select_range(0, "end")
    entry.pack(fill="x", pady=(8, 12))
    result = []

    def accept(_=None):
        try:
            result.append(convert(entry.get()))
        except ValueError as error:
            messagebox.showwarning(title, str(error), parent=dialog)
            entry.focus_set()
            return
        dialog.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(anchor="e")
    cancel_button = ttk.Button(buttons, text=tr("Cancel"), command=dialog.destroy)
    cancel_button.pack(side="right")
    Hint(cancel_button, tr("Close this window and change nothing."))
    accept_button = ttk.Button(buttons, text=tr("OK"), command=accept)
    accept_button.pack(side="right", padx=(0, 6))
    Hint(accept_button, tr("Use what you entered."))
    for key in ("<Return>", "<KP_Enter>"):
        dialog.bind(key, accept)
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    # In the middle of the parent's window, or of the screen when the parent is hidden.
    dialog.update_idletasks()
    dialog.geometry("+%d+%d" % screen_middle(dialog, dialog.winfo_reqwidth(), dialog.winfo_reqheight(), parent))
    dialog.deiconify()
    try:
        dialog.wait_visibility()
        dialog.grab_set()
    except tk.TclError:
        pass
    entry.focus_set()
    dialog.wait_window()
    return result[0] if result else None
