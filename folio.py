from pathlib import Path
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, OrderedDict
import base64
import errno
import datetime, webbrowser
import hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time, traceback, zipfile, zlib
from app_paths import (FROZEN, LINUX_WINDOW_CLASS, RELEASES_URL, VERSION, default_library, install_linux_launcher,
                       pointer_file, program_dir, resource_dir)

if sys.argv[1:2] == ["--install-launcher"]:
    if not (FROZEN and sys.platform.startswith("linux")) or len(sys.argv) > 3:
        raise SystemExit("Run JMFolio --install-launcher [directory] from the extracted Linux package.")
    try:
        print(install_linux_launcher(sys.argv[2] if len(sys.argv) == 3 else None))
    except OSError as error:
        raise SystemExit(str(error))
    raise SystemExit

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from PIL import Image, ImageTk, ImageOps, ImageGrab, UnidentifiedImageError
from card_view import VIEWS, CardView, Thumbnails
from continuous_reader import ContinuousReader
import dialogs
from dialogs import Tooltip, WrapLabel, ask_number, ask_text
import i18n
from i18n import LANGUAGES, field_for_header, field_name, set_language, system_language, tr, variants
from jm_login import JMLoginCredentials
from library_store import (CATALOG, DEFAULT_IMAGE_THREADS, TEMP, LibraryError, LibraryInUse, LibraryLock, check_catalog,
                           image_threads, install_note, is_library, library_file, open_catalog, read_pointer, read_session,
                           read_settings, remove_abandoned_check_copies, stored_path, timestamp, write_pointer, write_session, write_settings)
from library_files import (SCREENSHOT, TRASH, chapters_of, clear_deleted, comic_day, current_cover, day, delete_item, edition_label,
                           edition_path, file_digest, free_path, move_to_comic, pack_pages, rename_edition, replace_edition, restore,
                           track_edition, trash_comic, trash_file, trash_items)
from listing_ocr import clean_title, comparable, verify_listing_metadata
import components
import library_sync
from library_panel import LibraryPanel, Selection, choose_deletion, choose_editions, confirm_cloud_deletion
import r2_library
import r2_ui
from r2_verify import verify_cloud
import menus
import theme
import task_feedback
import updater
from tags import NONE as NO_TAGS, split_tags, tag_key, tag_spans

# The JM interface, from the newest working component in the program folder or the copy built in.
# The startup check and online reading use the same JM session.
jm_source, jm_component = components.load()
JM = jm_source.Source()
from openpyxl import load_workbook, Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.packaging.relationship import get_dependents, get_rels_path
from openpyxl.xml.constants import DRAWING_NS, IMAGE_NS, REL_NS, SHEET_DRAWING_NS
from openpyxl.xml.functions import fromstring

root = tk.Tk(className=LINUX_WINDOW_CLASS if sys.platform.startswith("linux") else "Tk")
# Every window, the system's message boxes and file dialogs among them, opens in the middle of the screen.
dialogs.center_system_dialogs(root)
# Until a library is open, the interface follows the system language and the system's light or dark colors.
set_language(system_language())
WINDOWING = root.tk.call("tk", "windowingsystem")
if WINDOWING == "win32":
    root.iconbitmap(default=str(resource_dir() / "assets" / "JMFolio.ico"))
elif WINDOWING == "x11":
    root.iconphoto(True, tk.PhotoImage(master=root, file=str(resource_dir() / "assets" / "JMFolio-128.png")))
# Shortcuts use Command on macOS and Control elsewhere.
MOD = "Command" if WINDOWING == "aqua" else "Control"
SWITCH_CHILD = "--switch" in sys.argv[1:]
# Hidden options for automated checks of a built package (see run_self_test).
SELF_TEST = "--self-test" in sys.argv[1:]
SELF_TEST_CHILD = "--self-test-child" in sys.argv[1:]
# Set by the update helper when it starts a newly installed version.
AFTER_UPDATE = "--after-update" in sys.argv[1:]
FLAGS = ("--create", "--switch", "--self-test", "--self-test-child", "--after-update")
if not (AFTER_UPDATE or SWITCH_CHILD or SELF_TEST or SELF_TEST_CHILD):
    # An update downloaded earlier installs before the library opens: the helper swaps the program
    # files once this process has quit, then starts the new version.
    waiting = updater.pending()
    if waiting and not updater.why_not_updatable():
        try:
            updater.install_after_exit(waiting)
        except (OSError, updater.UpdateError):
            updater.discard()
        else:
            raise SystemExit
self_test_status = 0
if SWITCH_CHILD or SELF_TEST:
    root.withdraw()
def window_title():
    """The main window's title, which the taskbar shows too: the program's name first."""
    return "JMFolio · "+tr("JM Library")
root.title(window_title())
def fit_window(window,wide,high):
    """Give window its usual size, or as much of it as the screen has room for beside the taskbar."""
    window.geometry(f"{min(wide,window.winfo_screenwidth()-40)}x{min(high,window.winfo_screenheight()-110)}")
fit_window(root,1680,1050)
root.minsize(820,520)
# The side with the buttons and the details of what is selected, and the cover shown there.
SIDE_WIDTH=360
SIDE_COVER=(320,340)
# The text in the side's panels wraps at this width: the side less its padding and the place of its scroll bar.
PANEL_WRAP=SIDE_WIDTH-40
# The last library is remembered next to the program, so deleting the program folder
# and the library leaves nothing behind. None means this copy saves no pointer.
POINTER = pointer_file()

def requested_library():
    """Return a library folder named on the command line and whether creating it was confirmed."""
    arguments = sys.argv[1:]
    paths = [argument for argument in arguments if argument not in FLAGS]
    if not paths:
        return None, False
    folder = Path(paths[0]).expanduser()
    if not folder.is_absolute():
        folder = Path.cwd() / folder
    if folder.name.casefold() == CATALOG and folder.is_file():
        folder = folder.parent
    return folder, "--create" in arguments or SELF_TEST

def choose_library_folder(path):
    while path is not None:
        try:
            if path.is_dir():
                break
        except OSError:
            pass
        path = path.parent if path.parent != path else None
    picked = filedialog.askdirectory(parent=root, title=tr("Choose or create a JMFolio library folder"),
                                     initialdir=str(path) if path else None, mustexist=True)
    return Path(picked) if picked else None

def confirm_new_library(folder):
    return messagebox.askyesno(tr("Create library"), tr("Create a new library in this folder?\n{folder}\n\n"
                                                        "Files already in it are left as they are.", folder=folder),
                               parent=root)

def reply_to_switch(error=None):
    # One JSON line on the child's private stdout pipe. null means the catalog UI is ready.
    sys.stdout.buffer.write(json.dumps(error).encode("ascii") + b"\n")
    sys.stdout.buffer.flush()

def offered_library():
    """The default folder for a new library when JMFolio can write there, else None.

    Data in a program folder that cannot be written to, such as one in Program Files, is not offered.
    On macOS the default is in Documents and is offered without trying: writing there asks the user.
    """
    folder = default_library()
    if sys.platform != "darwin":
        try:
            with tempfile.TemporaryFile(dir=folder if folder.is_dir() else folder.parent):
                pass
        except OSError:
            return None
    return folder

def open_library():
    """Open the requested or remembered library, asking for a folder when neither works."""
    folder, confirmed = requested_library()
    chosen = folder is not None
    if not chosen and POINTER is not None:
        folder = read_pointer(POINTER)
    # A true first start: nothing requested and nothing remembered.
    first_start = folder is None and not chosen and (POINTER is None or not POINTER.exists())
    if first_start and is_library(default_library()):
        # Nothing is remembered, as in a copy that cannot save where its library is, but the usual place has one.
        folder, first_start = default_library(), False
    hint = folder
    while True:
        if folder is None:
            if first_start:
                # One dialog says what a library is and where it goes; using its folder needs no second question.
                # The main window is still empty and would lie over the dialog, so it waits out of sight.
                shown = root.state() != "withdrawn"
                root.withdraw()
                folder = dialogs.choose_first_library(root, offered_library())
                if folder is None:
                    raise SystemExit
                if shown:
                    root.deiconify()
                chosen, confirmed = True, True
            else:
                folder = choose_library_folder(hint)
                if folder is None:
                    raise SystemExit
                chosen, confirmed = True, False
        lock = LibraryLock(folder)
        try:
            create = not is_library(folder)
            if create:
                if not folder.is_dir():
                    raise LibraryError(tr("This folder is unavailable. Connect its drive or choose another folder."))
                if not chosen or (SWITCH_CHILD and not confirmed):
                    raise LibraryError(tr("This folder no longer contains a JMFolio library."))
                if not confirmed and not confirm_new_library(folder):
                    hint, folder = folder, None
                    continue
            else:
                check_catalog(folder)
            lock.acquire()
            return folder, lock, open_catalog(folder, create, initialize_temp=True)
        except (OSError, sqlite3.Error, LibraryError) as error:
            lock.release()
            if SWITCH_CHILD:
                reply_to_switch(str(error))
                raise SystemExit(1)
            if SELF_TEST:
                raise SystemExit(f"Self-test could not open {folder}: {error}")
            if isinstance(error, LibraryInUse):
                messagebox.showwarning(tr("Library in use"), f"{folder}\n\n{error}", parent=root)
            else:
                messagebox.showerror(tr("Could not open library"), f"{folder}\n\n{error}", parent=root)
        hint, folder = folder, None

# The zoom of the interface, chosen in the View menu and saved in the library.
ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)

def settings_ahead():
    """The settings of the library that is about to open, for what Tk has to be told before anything is drawn:
    they are read ahead of opening it. A first start, and a library that is chosen in a dialog instead, have
    none."""
    folder, _ = requested_library()
    if folder is None and POINTER is not None:
        folder = read_pointer(POINTER)
    try:
        return read_settings(folder) if folder is not None and is_library(folder) else {}
    except (OSError, ValueError):
        return {}

def saved_zoom():
    """The zoom saved in the library that is about to open; without one, 100 %."""
    value = settings_ahead().get("zoom")
    return float(value) if value in ZOOMS else 1.0

theme.zoom = saved_zoom()
if theme.zoom != 1.0:
    # Everything measured in points follows: the text and the theme's own spacing. Sizes written in pixels
    # go through theme.px().
    root.tk.call("tk", "scaling", float(root.tk.call("tk", "scaling")) * theme.zoom)

# The main window's size when JMFolio was last closed, and whether it was maximized, saved in the library
# (see remember_window).
WINDOW_SETTING = "window"

def saved_window():
    """(width, height, maximized) of the main window when the library about to open was last closed, or None."""
    value = settings_ahead().get(WINDOW_SETTING)
    try:
        width, height = int(value["width"]), int(value["height"])
    except (KeyError, TypeError, ValueError):
        return None
    return (width, height, value.get("maximized") is True) if width > 0 and height > 0 else None

def maximize(window):
    try:
        if WINDOWING == "x11":
            window.attributes("-zoomed", True)
        else:
            window.state("zoomed")
    except tk.TclError:
        pass

last_window = saved_window()
if last_window is not None:
    # The size it had, or as much of it as the screen has room for, and never less than the least size.
    least = root.minsize()
    fit_window(root, max(last_window[0], least[0]), max(last_window[1], least[1]))
    # A window that opens hidden and is shown later is maximized then (see the end of this file).
    if last_window[2] and not SWITCH_CHILD:
        maximize(root)
# Until a library is open, the colors are the system's light or dark ones.
style = theme.start(root)
theme.apply(root, theme.resolve("system", root))
# library_lock stays referenced for the whole session; the lock ends with the process.
library, library_lock, db = open_library()
download_threads = image_threads(read_settings(library).get("image_threads")) or DEFAULT_IMAGE_THREADS
saved_login = read_session(library)
if saved_login:
    JM.restore_session(saved_login)
del saved_login
# A language chosen in this library wins over the system language.
set_language(read_settings(library).get("language") or system_language())
root.title(window_title())
# So does an appearance chosen in it; without one, the system's setting stays.
THEMES = {"system": "Follow system", "light": "Light", "dark": "Dark"}
theme_setting = read_settings(library).get("theme") if read_settings(library).get("theme") in THEMES else "system"
theme.apply(root, theme.resolve(theme_setting, root))
if os.name == "nt":
    # OCR then reaches its language data by an ASCII-only relative path (listing_ocr.tessdata_dir).
    try:
        os.chdir(program_dir())
    except OSError:
        pass
books = library / "Books"
# Import copies, cover and screenshot staging and openpyxl's worksheet files stay in the
# library. Whatever a crash left there is removed now.
temp_dir = library / TEMP
tempfile.tempdir = str(temp_dir)
for variable in ("TMPDIR", "TEMP", "TMP", "SQLITE_TMPDIR", "TKDND_TEMP_DIR"):
    os.environ[variable] = str(temp_dir)
# Virtual files from a drag may be materialized by TkDnD itself.
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    TkinterDnD.require(root)
    root.tk.call("tkdnd::SetDropFileTempDirectory", str(temp_dir))
    DROPS = True
except (ImportError, RuntimeError, tk.TclError):
    DROPS = False
remove_abandoned_check_copies(library)
ERROR_LOG = library / ".jmfolio-errors.log"

def report_callback_error(kind, value, trace):
    """Show unexpected errors and keep the details; a packaged build has no console."""
    details = "".join(traceback.format_exception(kind, value, trace))
    if sys.stderr is not None:
        sys.stderr.write(details)
    saved = None
    try:
        previous = ERROR_LOG.read_text(encoding="utf-8")[-200_000:] if ERROR_LOG.exists() else ""
        ERROR_LOG.write_text(f"{previous}[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] JMFolio {VERSION}\n"
                             f"{details}\n", encoding="utf-8")
        saved = ERROR_LOG
    except (OSError, UnicodeError):
        pass
    if SELF_TEST or SELF_TEST_CHILD:
        global self_test_status
        self_test_status = 1
        root.destroy()
        return
    try:
        messagebox.showerror(tr("Unexpected error"),
                             f"{value}" + ("\n\n" + tr("Details were saved to {path}", path=saved) if saved else ""),
                             parent=root)
    except tk.TclError:
        pass

root.report_callback_exception = report_callback_error
HEAD = ["JM number","Clean title","Author","Cover","Tags","Tag coverage","Pages","Listed","Updated","Uploader","Listing title","Description","Work / series","Notes","Characters"]
pool = ThreadPoolExecutor(max_workers=2)
imports = ThreadPoolExecutor(max_workers=1)
import_running = False
switch_pending = False
readers = {}
ocr_reviews = {}
formats = {".webp",".jpg",".jpeg",".png",".gif"}
SWIPE_PAGE = 60  # touchpad movement that turns a page in single-page reading
# Tag coverage is stored in English and shown in the interface language.
COVERAGE = ("Partial", "All shown", "Full")
def coverage_label(value):
    return tr(value) if value in COVERAGE else value
def coverage_value(text):
    """The stored coverage for text in either interface language; other text is kept as typed."""
    text = str(text).strip()
    return next((value for value in COVERAGE if text in variants(value)), text)
def canon(s):
    m = re.fullmatch(r"(?:JM)?(\d+)", str(s).strip(), re.I)
    return "JM"+str(int(m[1])) if m else None
def directory(key):
    d = books / key
    d.mkdir(exist_ok=True)
    return d
def natural(name):
    return [int(x) if i%2 else x.casefold() for i,x in enumerate(re.split(r"(\d+)",name))]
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

CHECKED, UNCHECKED = "☑", "☐"

class Catalog(ttk.Treeview):
    """The table of the list. In the card views it is not on screen, yet it still holds the rows, their order
    and the selection, so whatever fills and sorts the list works on it as before. watcher, the one that
    shows the rows meanwhile, hears of every change through its changed() and is asked to see() a row."""
    watcher=None

    def note(self):
        if self.watcher is not None:
            self.watcher.changed()

    def insert(self,parent,index,iid=None,**options):
        row=super().insert(parent,index,iid,**options)
        self.note()
        return row

    def delete(self,*rows):
        super().delete(*rows)
        self.note()

    def set(self,row,column=None,value=None):
        result=super().set(row,column,value)
        if value is not None:
            self.note()
        return result

    def item(self,row,option=None,**options):
        result=super().item(row,option,**options)
        if options:
            self.note()
        return result

    def set_children(self,row,*children):
        super().set_children(row,*children)
        self.note()

    def see(self,row):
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
        self.table.heading(self.column, text=CHECKED if rows and len(self.table.selection()) == len(rows) else UNCHECKED)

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
def index_zip(file):
    with zipfile.ZipFile(file) as z:
        infos = [i for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in formats and "__MACOSX" not in i.filename.split("/") and not Path(i.filename).name.startswith(".")]
        if not infos: raise ValueError(tr("No comic pages found"))
        if any(i.flag_bits & 1 for i in infos): raise ValueError(tr("Password-protected ZIP"))
        if len({i.filename for i in infos}) != len(infos): raise ValueError(tr("Duplicate page paths"))
        return sorted([i.filename for i in infos],key=natural)
def copy_atomic(src,dest):
    if src.resolve()==dest.resolve(): return
    tmp=tempfile.NamedTemporaryFile(dir=temp_dir,delete=False)
    try:
        with tmp,src.open("rb") as inp: shutil.copyfileobj(inp,tmp)
        os.replace(tmp.name,dest)
    finally: Path(tmp.name).unlink(missing_ok=True)
# The status line at the bottom left says what JMFolio is doing or has just done, and its color says how that
# went: green for what worked, red for what failed, yellow for what was canceled or left undone without
# anything having gone wrong, and the usual color for everything else.
STATUS_COLORS={"ok":"success","failed":"error","stopped":"warning"}
status_kind=""
status_popup=True
def say(text,kind="",*,notice=True):
    """Show a status with an optional outcome color. Direct writes to status use the usual text color."""
    global status_kind,status_popup
    status_kind=kind
    status_popup=notice
    try:
        status.set(text)
    finally:
        status_popup=True
def book(key):
    row=db.execute("SELECT meta FROM books WHERE id=?",(key,)).fetchone()
    return {**cloud.books.get(key, {}).get("meta", {}), **(json.loads(row[0]) if row else {})}
def save(key,meta):
    # A new comic records when it was added; an existing one counts as updated only when its details change.
    now=timestamp()
    db.execute("INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
               "meta=excluded.meta, updated=CASE WHEN books.meta IS excluded.meta THEN books.updated ELSE excluded.updated END",
               (key,json.dumps(meta,ensure_ascii=False),now,now))
def touch(key):
    """Record that a comic's cover or editions changed."""
    db.execute("UPDATE books SET updated=? WHERE id=?",(timestamp(),key))
def cover_jpeg(image):
    image=ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((460,460),Image.Resampling.LANCZOS)
    with BytesIO() as buffer:
        image.save(buffer, "JPEG", quality=89)
        return buffer.getvalue()

def thumb(key,image,destination=None):
    f=destination or directory(key)/"cover.jpg"
    with tempfile.NamedTemporaryFile(dir=temp_dir,delete=False) as temp:
        staging=Path(temp.name)
    try:
        staging.write_bytes(cover_jpeg(image))
        db.execute("UPDATE books SET cover=? WHERE id=?",(stored_path(library,f),key))
        touch(key)
        staging.replace(f)
    finally:
        staging.unlink(missing_ok=True)
    return f

def replace_cover_image(key, image, previous):
    backup = trash_file(db, library, key, cover=True) if previous else None
    written = None
    try:
        with db:
            written = thumb(key, image, previous)
    except Exception:
        if written is not None:
            written.unlink(missing_ok=True)
        if backup is not None:
            restore(db, library, backup)
        raise
def cover_bounds(image):
    """Find the left cover panel in a wide desktop listing screenshot."""
    width, height = image.size
    if width < 220 or height < 180 or width < height * 1.2:
        return None
    scan = image.convert("L").resize((400, round(height * 400 / width)))
    w, h = scan.size
    pixels = scan.load()
    def edge_score(x):
        return sum(pixels[x+2,y] > 244 and pixels[x-2,y] < 230
                   for y in range(int(h*.10),int(h*.70)))
    right = max(range(int(w*.28),int(w*.62)), key=edge_score)
    if edge_score(right) < h*.24:
        return None
    def runs(values):
        for start in range(len(values)):
            if all(values[start:start+7]) and len(values[start:start+7])==7:
                return start
        return None
    lit = [sum(pixels[x,y]<227 for x in range(12,right-3))/(right-15)
           for y in range(h)]
    offset = round(h*.025)
    start = runs([v>.30 for v in lit[offset:int(h*.25)]])
    if start is not None: start += offset
    if start is None:
        return None
    left=min((x for x in range(14) if sum(pixels[x,y]<224 for y in range(start,int(h*.68)))>(int(h*.68)-start)*.32),default=0)
    square_end=start+right-left
    bottom=min(h,square_end)
    # Extend beyond a square when the same white gutter borders a portrait cover.
    window=min(h,square_end+12)
    if window>square_end and sum(pixels[right+2,y]>244 and pixels[right-2,y]<220 for y in range(square_end,window)) >= 9:
        bottom=h
    if bottom==h and lit[-1]<.09:
        while bottom>start+right-left and lit[bottom-1]<.09: bottom-=1
    scale=width/400
    return (max(0,round((left-1)*scale)),max(0,round((start-1)*scale)),
            min(width,round((right+1)*scale)),min(height,round(bottom*scale)))

def choose_crop(pic, bounds):
    dialog=dialogs.Window(root)
    dialog.title(tr("Choose the cover"))
    preview=pic.copy()
    preview.thumbnail((min(1050,root.winfo_screenwidth()-90),min(680,root.winfo_screenheight()-170)))
    canvas=tk.Canvas(dialog,width=preview.width,height=preview.height,highlightthickness=0)
    canvas.pack()
    photo=ImageTk.PhotoImage(preview)
    canvas.create_image(0,0,image=photo,anchor="nw")
    sx,sy=pic.width/preview.width,pic.height/preview.height
    rect=canvas.create_rectangle(*(bounds[0]/sx,bounds[1]/sy,bounds[2]/sx,bounds[3]/sy) if bounds else (0,0,0,0),outline="#eebb36",width=3)
    start=[]; result=[]
    def press(event): start[:]=[event.x,event.y]
    def drag(event):
        if start: canvas.coords(rect,*start,event.x,event.y)
    def use():
        x,y,a,b=canvas.coords(rect)
        x,a=sorted((max(0,min(x,preview.width)),max(0,min(a,preview.width))))
        y,b=sorted((max(0,min(y,preview.height)),max(0,min(b,preview.height))))
        if a-x<min(8,preview.width) or b-y<min(8,preview.height):
            messagebox.showinfo(tr("Choose the cover"),tr("Drag a rectangle around the cover first."),parent=dialog)
            return
        result.append(pic.crop((round(x*sx),round(y*sy),round(a*sx),round(b*sy))))
        dialog.destroy()
    canvas.bind("<Button-1>",press)
    canvas.bind("<B1-Motion>",drag)
    canvas.bind("<ButtonRelease-1>",drag)
    dialog.bind("<Escape>",lambda _:dialog.destroy())
    dialog.bind("<Return>",lambda _:use())
    ttk.Label(dialog,text=tr("Adjust the rectangle by dragging over the full cover.")).pack(pady=5)
    ttk.Button(dialog,text=tr("Use as cover"),command=use).pack(side="right",padx=8,pady=6)
    ttk.Button(dialog,text=tr("No cover"),command=dialog.destroy).pack(side="right")
    dialog.transient(root);dialog.grab_set();root.wait_window(dialog)
    return result[0] if result else None

def catalog_cover_parts(archive, sheet_path, column):
    """Map cover cells to embedded images, including broken ones that openpyxl normally drops."""
    sheet_rels=get_rels_path(sheet_path)
    images={}
    if sheet_rels not in archive.NameToInfo:
        return images
    ns={"x":SHEET_DRAWING_NS,"a":DRAWING_NS}
    for drawing in get_dependents(archive,sheet_rels).find(REL_NS+"/drawing"):
        if drawing.TargetMode=="External":
            continue
        anchors=fromstring(archive.read(drawing.target))
        rels=get_rels_path(drawing.target)
        targets={r.Id:r.target for r in get_dependents(archive,rels).find(IMAGE_NS)
                 if r.TargetMode!="External"} if rels in archive.NameToInfo else {}
        for anchor in anchors:
            if anchor.findtext("x:from/x:col",namespaces=ns)!=str(column):
                continue
            blip=anchor.find(".//x:pic/x:blipFill/a:blip",ns)
            row=anchor.findtext("x:from/x:row",namespaces=ns)
            if blip is not None and row is not None:
                embed=blip.get("{"+REL_NS+"}embed")
                if embed:
                    images[int(row)+1]=targets.get(embed,"")
    return images

def read_catalog(path):
    result=[]
    with path.open("rb") as source:
        workbook=load_workbook(source,data_only=True,read_only=True)
        try:
            for sheet in workbook:
                sheet.reset_dimensions()
                rows=iter(sheet.values)
                # English and Chinese headers name the same stored fields.
                headers=[field_for_header(header) for header in next(rows,())]
                if "JM number" not in headers:
                    continue
                illustrations=(catalog_cover_parts(workbook._archive,sheet._worksheet_path,headers.index("Cover"))
                               if "Cover" in headers else {})
                for number,row in enumerate(rows,2):
                    data=dict(zip(headers,row))
                    key=canon(data.pop("JM number",None))
                    if key:
                        data={field:(value.strftime("%Y-%m-%d") if isinstance(value,datetime.datetime) else str(value))
                              for field,value in data.items() if field and value is not None and field!="Cover"}
                        if "Tag coverage" in data:
                            data["Tag coverage"]=coverage_value(data["Tag coverage"])
                        art=None
                        if number in illustrations:
                            try:
                                art=workbook._archive.read(illustrations[number])
                            except (KeyError,OSError,EOFError,zipfile.BadZipFile,zlib.error):
                                art=b""  # An unreadable cover still belongs to this JM number.
                        result.append((key,data,art))
        finally:
            workbook.close()
    if not result:
        raise ValueError(tr("The workbook needs a JM number column and at least one row with a JM number"))
    return result

def sized_page(image,size,include_dimensions,fit):
    """An opened page picture, upright, made to fit size or to fill it; with its own dimensions when asked."""
    oriented=ImageOps.exif_transpose(image)
    dimensions=oriented.size
    if fit:
        scale=min(size[0]/oriented.width,size[1]/oriented.height)
        target=tuple(max(1,round(d*scale)) for d in dimensions)
        oriented=oriented.resize(target,Image.Resampling.LANCZOS)
    else:
        oriented.thumbnail(size,Image.Resampling.LANCZOS)
    result=oriented.convert("RGB")
    return (result,dimensions) if include_dimensions else result

def page_image(path,name,size,include_dimensions=False,fit=False):
    """A page of a ZIP."""
    with zipfile.ZipFile(path) as archive:
        info=archive.getinfo(name)
        if info.file_size>128*1024*1024:
            raise ValueError(tr("Page exceeds 128 MB"))
        with archive.open(info) as stream, Image.open(stream) as image:
            return sized_page(image,size,include_dimensions,fit)

def file_image(path,size,include_dimensions=False,fit=False):
    """A page that is a file of its own, as one read online is."""
    with Image.open(path) as image:
        return sized_page(image,size,include_dimensions,fit)

def prepare_screenshot(picture):
    bounds = cover_bounds(picture)
    return picture, bounds, verify_listing_metadata(picture, bounds)

def prepare_clipboard(picture):
    with BytesIO() as stream:
        picture.save(stream, "PNG")
        contents = stream.getvalue()
    return prepare_screenshot(picture), contents

def prepare_import(path):
    extension=path.suffix.lower()
    if extension==".xlsx":
        return read_catalog(path)
    if extension in formats:
        with Image.open(path) as original:
            picture=ImageOps.exif_transpose(original)
        return prepare_screenshot(picture)
    if extension==".zip":
        return index_zip(path), file_digest(path)
    raise ValueError(tr("Choose a ZIP, XLSX, PNG, JPEG or WebP file"))

def apply_screenshot(prepared, path=None, contents=None, confirmed=None):
    """Catalog a listing screenshot. confirmed is a JM number the user already settled, as in the import preview."""
    picture, bounds, listing = prepared
    detected = listing.key
    warning = listing.warning
    fields = listing.fields.copy()
    candidates = listing.candidates
    named = canon(path.stem) if path else None
    key = confirmed or (None if warning else detected)
    if not confirmed and (path or not key):
        if named and detected and named != detected:
            reason = tr("The file name and the screenshot show different JM numbers.")
        elif path and detected:
            reason = tr("Confirm the JM number for {name}.", name=path.name)
        else:
            reason = warning or tr("JMFolio could not tell which JM number this is.")
        entry = ask_text(root, tr("Confirm JM number"), tr("{reason}\nJM number (JM is optional):", reason=reason),
                         detected or named or "")
        if entry is None:
            return None
        key = canon(entry)
        if not key:
            raise ValueError(tr("A JM number is digits only, such as 350234 or JM350234."))
        if listing.numbers and listing.numbers != {key}:
            numbers = ", ".join(sorted(listing.numbers))
            if not messagebox.askyesno(
                tr("Verify screenshot"),
                tr("The screenshot shows {numbers}. Does it belong to {key}?", numbers=numbers, key=key),
                parent=root,
            ):
                return None
    crop = choose_crop(picture, bounds) if path else None
    extension = path.suffix.lower() if path else ".png"
    fingerprint = file_digest(path) if path else hashlib.sha256(contents).hexdigest()
    destination = directory(key) / ("listing-" + fingerprint[:16] + extension)
    if path:
        copy_atomic(path, destination)
    elif not destination.exists():
        with tempfile.NamedTemporaryFile(dir=temp_dir, delete=False) as staged:
            staging = Path(staged.name)
            try:
                staged.write(contents)
                staged.close()
                staging.replace(destination)
            finally:
                staging.unlink(missing_ok=True)
    with db:
        meta = book(key)
        for field, value in fields.items():
            if not meta.get(field):
                meta[field] = value
        for field, candidate in candidates.items():
            if candidate.verified and len(listing.numbers) <= 1 and not meta.get(field):
                meta[field] = candidate.value
                if field == "Tags":
                    meta["Tag coverage"] = candidate.coverage
        save(key, meta)
        cover = db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()[0]
        if crop is not None:
            thumb(key, crop)
        elif not path and bounds and not (cover and library_file(library, cover).is_file()):
            thumb(key, picture.crop(bounds))
    queue_ocr_review(key, destination, candidates)
    return key

def queue_ocr_review(key, screenshot, candidates):
    meta = book(key)
    pending = {}
    for field, candidate in candidates.items():
        current_value = meta.get(field, "")
        same_value = comparable(current_value) == comparable(candidate.value)
        same_coverage = field != "Tags" or meta.get("Tag coverage", "") == candidate.coverage
        if not candidate.verified or not same_value or not same_coverage:
            pending[field] = candidate
    if pending:
        ocr_reviews[key] = (screenshot, pending)
    else:
        ocr_reviews.pop(key, None)


def review_ocr():
    key = current()
    if not key or key not in ocr_reviews:
        return
    screenshot, candidates = ocr_reviews[key]
    before = book(key)
    try:
        with Image.open(screenshot) as source:
            picture = ImageOps.exif_transpose(source).convert("RGB")
    except (OSError, ValueError) as error:
        messagebox.showerror(tr("Screenshot unavailable"), str(error), parent=root)
        return

    window = dialogs.Window(root)
    window.title(tr("Review recognition · {key}", key=key))
    window.geometry(f"{theme.px(720)}x{theme.px(480)}")
    window.minsize(theme.px(630), theme.px(420))
    window.transient(root)
    notebook = ttk.Notebook(window)
    notebook.pack(expand=True, fill="both", padx=12, pady=12)
    choices = {}
    for field, candidate in candidates.items():
        panel = ttk.Frame(notebook, padding=12)
        notebook.add(panel, text=field_name(field))
        crop = picture.crop(candidate.box)
        scale = min(2, 640 / crop.width, 180 / crop.height)
        crop = crop.resize((max(1, round(crop.width * scale)),
                            max(1, round(crop.height * scale))), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(crop)
        preview = ttk.Label(panel, image=photo)
        preview.image = photo
        preview.pack(anchor="w", pady=(0, 6))
        if candidate.note:
            WrapLabel(panel, 610, text=candidate.note).pack(anchor="w")
        saved = before.get(field, "")
        WrapLabel(panel, 610, text=tr("Saved: {value}", value=saved or "—")).pack(anchor="w", pady=(4, 0))
        ttk.Label(panel, text=tr("Suggested value (editable)")).pack(anchor="w")
        entry = ttk.Entry(panel)
        entry.insert(0, candidate.value)
        entry.pack(fill="x", pady=4)
        coverage = tk.StringVar(value=coverage_label(candidate.coverage))
        if field == "Tags":
            ttk.Label(panel, text=tr("Tag coverage · saved: {value}",
                                     value=coverage_label(before.get("Tag coverage")) or "—")).pack(anchor="w")
            ttk.Combobox(panel, textvariable=coverage, values=[coverage_label(value) for value in COVERAGE],
                         state="readonly").pack(anchor="w", pady=4)
        apply = tk.BooleanVar(value=False)
        ttk.Checkbutton(panel, text=tr("Apply this value"), variable=apply).pack(anchor="w")
        choices[field] = (apply, entry, coverage)

    def close():
        window.destroy()

    def keep():
        ocr_reviews.pop(key, None)
        close()
        set_actions()
        say(tr("Kept the saved details of {key}", key=key), "ok")

    def commit():
        selected = {field: (entry.get().strip(), coverage_value(coverage.get()))
                    for field, (apply, entry, coverage) in choices.items() if apply.get()}
        if not selected:
            messagebox.showinfo(tr("Choose a field"), tr("Select Apply on each field you want to change."),
                                parent=window)
            return
        if any(not value for value, _ in selected.values()):
            messagebox.showinfo(tr("Enter a value"), tr("Enter the text from the screenshot for each selected field."),
                                parent=window)
            return
        try:
            # Read and update under one SQLite write transaction, including across instances.
            db.execute("BEGIN IMMEDIATE")
            with db:
                row = db.execute("SELECT meta FROM books WHERE id=?", (key,)).fetchone()
                metadata = json.loads(row[0]) if row else None
                checked = set(selected)
                if "Tags" in checked:
                    checked.add("Tag coverage")
                stale = metadata is None or any(metadata.get(field) != before.get(field) for field in checked)
                if not stale:
                    for field, (value, coverage) in selected.items():
                        metadata[field] = value
                        if field == "Tags":
                            metadata["Tag coverage"] = coverage
                    save(key, metadata)
            if stale:
                messagebox.showwarning(tr("Details changed"), tr("Open Review recognition again to see the latest values."),
                                       parent=window)
                close()
                return
        except sqlite3.Error as error:
            messagebox.showerror(tr("Could not save the changes"), str(error), parent=window)
            return
        remaining = {field: candidate for field, candidate in candidates.items() if field not in selected}
        if remaining:
            ocr_reviews[key] = (screenshot, remaining)
        else:
            ocr_reviews.pop(key, None)
        close()
        refresh()
        say(tr("Updated the details of {key}", key=key), "ok")

    actions = ttk.Frame(window, padding=(12, 0, 12, 12))
    actions.pack(fill="x")
    ttk.Button(actions, text=tr("Keep saved values"), command=keep).pack(side="left")
    ttk.Button(actions, text=tr("Later"), command=close).pack(side="right")
    ttk.Button(actions, text=tr("Apply selected"), command=commit).pack(side="right", padx=6)
    window.bind("<Escape>", lambda _: close())
    window.grab_set()


class VerifyProblem(Exception):
    """Why a comic's details could not be verified; the text is already in the interface language."""


def newest_screenshot(key):
    """The comic's saved listing screenshot that was added last, or None."""
    found = []
    for path in (books / key).glob(SCREENSHOT + "*"):
        try:
            if path.suffix.lower() in formats and path.is_file():
                found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return max(found)[1] if found else None


def apply_jm_details(key, details, cover=None):
    """Replace the details of key with what JMComic says, and its cover with JMComic's picture.

    Fields JMComic leaves empty stay, and so do the notes, the uploader, the files and the reading
    progress. The old cover goes to Recently Deleted. Returns the changes as (field, old, new).
    """
    before = book(key)
    after = {**before, **catalog_fields(details, details.get("pages"))}
    changes = [(field, before.get(field, ""), value) for field, value in after.items() if before.get(field, "") != value]
    if changes:
        with db:
            save(key, after)
    if cover:
        with Image.open(BytesIO(cover)) as picture:
            picture.load()
            previous = current_cover(db, library, key)
            # The same picture again is not a change, and would only fill Recently Deleted.
            if previous is None or previous.read_bytes() != cover_jpeg(picture):
                replace_cover_image(key, picture, previous)
                changes.append(("Cover", "", tr("replaced; the old one is in Recently Deleted") if previous else tr("added")))
    # What a screenshot suggested is settled by JMComic's own details.
    ocr_reviews.pop(key, None)
    return changes


def apply_listing(key, screenshot, listing):
    """Update key from its recognized screenshot, when JMComic gave nothing.

    Readings that were confirmed replace what is saved; the other readings only fill empty fields, and
    what could not be confirmed waits in Review recognition. Returns the changes as (field, old, new).
    """
    if listing.numbers and listing.numbers != {key}:
        raise VerifyProblem(tr("the saved screenshot shows {numbers}", numbers=", ".join(sorted(listing.numbers))))
    before = book(key)
    after = dict(before)
    for field, value in listing.fields.items():
        if not after.get(field):
            after[field] = value
    for field, candidate in listing.candidates.items():
        if candidate.verified and candidate.value:
            after[field] = candidate.value
            if field == "Tags":
                after["Tag coverage"] = candidate.coverage
    changes = [(field, before.get(field, ""), value) for field, value in after.items() if before.get(field, "") != value]
    if changes:
        with db:
            save(key, after)
    queue_ocr_review(key, screenshot, listing.candidates)
    return changes


def verify_selected(whole=False, *, fresh=False, local_only=False, requested=None):
    """Check each distinct book once, after obtaining a complete cloud catalog for a whole-library check."""
    requested = selected_keys() if requested is None else requested
    if cloud.identifier and (whole or requested) and not fresh and not local_only:
        if cloud.pending:
            cloud.view_task(cloud.task)
            return
        if switch_pending or tasks.library_checks is not None:
            return
        target, revision = cloud.identifier, cloud.revision
        store, previous = cloud.store, dict(cloud.books)
        def complete(catalog, error):
            if target != cloud.identifier or switch_pending or tasks.stopping:
                return
            if error:
                cloud.verified = False
                refresh(announce=False)
                if messagebox.askyesno(tr("Cloud unverified"), tr("{reason}\n\nCheck only the local library now?",reason=error),parent=root):
                    verify_selected(whole=whole, local_only=True, requested=requested)
                return
            if revision != cloud.revision:
                say(tr("The library changed. Refresh the cloud catalog again."),"stopped")
                return
            cloud.books = catalog
            if whole:
                cloud.verified = True
            cloud.revision += 1
            cloud.cache()
            verify_selected(whole=whole, fresh=True, requested=requested)
        def latest():
            if whole:
                return store.catalog(previous)
            for key in requested:
                doc,_ = store.record(key)
                if r2_library.has_book(doc):
                    previous[key]=doc
                else:
                    previous.pop(key,None)
            return previous
        if store:
            cloud.background(latest, complete)
        else:
            complete(None,tr("Reconnect to the same cloud library and retry."))
        return
    if whole:
        keys = [row[0] for row in db.execute("SELECT id FROM books ORDER BY rowid")]
        if not local_only:
            keys = list(dict.fromkeys((*keys, *cloud.books)))
    else:
        keys = [k for k in requested if not local_only or db.execute("SELECT 1 FROM books WHERE id=?",(k,)).fetchone()]
    if not keys or switch_pending or root.grab_current() is not None:
        return
    if whole or len(keys)>1:
        title=tr("Check library for updates") if whole else tr("Verify and update details")
        question=(tr("Check all {count} comics in this library?",count=len(keys)) if whole else
                  tr("Check the {count} selected comics?",count=len(keys)))
        explanation=tr("JM details and matching ZIPs will be updated. Old ZIPs go to Recently Deleted. Notes and reading progress are kept.")
        if not messagebox.askyesno(title,question+"\n\n"+explanation,parent=root,default="no"):
            return
    queued = tasks.verify(keys,whole=whole,local_only=local_only)
    if whole:
        return
    say(tr("Verifying the details of {count} comics · see the task list", count=queued) if queued != 1 else
               tr("Verifying the details of {key} · see the task list", key=keys[0]))


def paste_screenshot(event=None):
    if root.grab_current() is not None:
        return
    if event is not None and getattr(event.widget, "winfo_toplevel", lambda: None)() != root:
        return
    missing_tool = False
    try:
        picture = ImageGrab.grabclipboard()
    except NotImplementedError:
        # On Linux, Pillow reads clipboard images through wl-paste (Wayland) or xclip (X11).
        picture, missing_tool = None, True
    except OSError:
        picture = None
    if not isinstance(picture, Image.Image):
        if missing_tool and (event is None or event.widget is not search_box):
            hint = tr("Pasting screenshots on Linux needs wl-clipboard (Wayland) or xclip (X11). "
                      "Install one of them with your package manager.")
            if event is None:
                messagebox.showinfo(tr("Recognize clipboard screenshot"), hint, parent=root)
            else:
                say(hint, "failed")
        elif event is None:
            # The button was clicked and nothing can happen: say so where it is seen. The shortcut stays
            # silent, since it may only have been meant to paste text.
            messagebox.showinfo(tr("Recognize clipboard screenshot"),
                                tr("There is no picture on the clipboard. Copy a listing screenshot first, then click "
                                   "Recognize clipboard screenshot. You can also press {shortcut} in the main window.",
                                   shortcut="Command+V" if WINDOWING=="aqua" else "Ctrl+V"), parent=root)
        return
    if import_running:
        say(tr("JMFolio is importing. Try again when it finishes."), "stopped")
        return "break"
    ingest([], picture=picture.convert("RGB"))
    return "break"

def import_catalog_cover(key, illustration, replace_existing):
    previous = current_cover(db, library, key)
    with Image.open(BytesIO(illustration)) as image:
        image.load()  # Report a damaged picture even when the existing cover will be kept.
        if previous:
            if not replace_existing:
                return "kept"
            old = previous.read_bytes()
            if old == illustration or old == cover_jpeg(image):
                return "kept"
        replace_cover_image(key, image, previous)
    return "replaced" if previous else "added"

def catalog_cover_summary(counts):
    return tr("Covers · {added} added · {replaced} replaced · {kept} kept · {failed} failed",
              added=counts["added"],replaced=counts["replaced"],kept=counts["kept"],failed=counts["failed"])

class CatalogImport:
    """Import Excel rows in order. The preview yields to Tk between groups of rows."""
    def __init__(self,rows,replace_existing=False):
        self.rows=rows
        self.replace_existing=replace_existing
        self.processed=0
        self.covers=Counter()
        self.warnings=[]

    def advance(self,deadline=None):
        while self.processed<len(self.rows):
            key,data,illustration=self.rows[self.processed]
            with db:
                save(key,{**book(key),**data})
            if illustration is not None:
                try:
                    outcome=import_catalog_cover(key,illustration,self.replace_existing)
                except (OSError,ValueError,SyntaxError,EOFError,Image.DecompressionBombError) as error:
                    reason=tr("The embedded picture could not be read.") if isinstance(error,UnidentifiedImageError) else str(error)
                    self.warnings.append(tr("{key} cover could not be imported: {error}",key=key,error=reason))
                    outcome="failed"
                self.covers[outcome]+=1
            self.processed+=1
            if deadline is not None and time.monotonic()>=deadline:
                break
        return self.processed==len(self.rows)

def apply_import(path,prepared,confirmed=None,details=None,manifest=None):
    """Write a prepared file into the library. confirmed is a JM number settled in the import preview.
    details are catalog fields from JMComic: they fill the comic's empty fields in the same transaction."""
    extension=path.suffix.lower()
    key=confirmed or canon(path.stem)
    if extension==".xlsx":
        catalog=CatalogImport(prepared)
        catalog.advance()
        return "\n".join(catalog.warnings)
    if extension in formats:
        return "" if apply_screenshot(prepared, path=path, confirmed=confirmed) else None
    if not key:
        entry=ask_text(root,tr("Confirm JM number"),tr("Which JM number is this ZIP?\n{name}",name=path.name))
        if entry is None:
            return None
        key=canon(entry)
        if not key:
            raise ValueError(tr("A JM number is digits only, such as 350234 or JM350234."))
    # Downloaded archives were just packed and indexed in our private task folder.
    if manifest is not None:
        pages, fingerprint = prepared
        staged = path
    else:
        pages, fingerprint, staged = stage_zip(path)
    installed = None
    try:
        if (pages, fingerprint) != prepared:
            raise ValueError(tr("This ZIP changed after preview. Close the preview and add the file again."))
        try:
            cover = page_image(staged, pages[0], (460, 460))
        except (OSError, ValueError, zipfile.BadZipFile):
            cover = None
        known = edition_path(db, library, key, fingerprint)
        destination = known or directory(key) / (fingerprint + ".zip")
        if os.path.lexists(destination) and (not destination.is_file() or file_digest(destination) != fingerprint):
            destination = free_path(destination.parent, destination.name)
        note = None
        with db:
            save(key, fill_details(book(key), details) if details else book(key))
            if not destination.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                # Should JMFolio stop before the catalog is saved, the next start removes the new ZIP.
                note = install_note(library, key, fingerprint, stored_path(library, destination))
                staged.replace(destination)
                installed = destination
            db.execute("INSERT INTO editions(id,hash,path,pages) VALUES(?,?,?,?) ON CONFLICT(id,hash) DO UPDATE SET path=excluded.path,pages=excluded.pages",
                       (key, fingerprint, stored_path(library, destination), json.dumps(pages)))
            if manifest:
                track_edition(db, key, fingerprint, manifest)
            if known is None or installed is not None:
                touch(key)
            if cover and not db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()[0]:
                thumb(key, cover)
    except Exception:
        if installed is not None:
            installed.unlink(missing_ok=True)
        raise
    else:
        if note is not None:
            try:
                note.unlink(missing_ok=True)
            except OSError:
                pass  # The catalog is committed. The next library open cleans up the note.
    finally:
        staged.unlink(missing_ok=True)
    return "" if cover is not None else tr("The first page did not decode. The other pages can still be opened.")

def ingest(paths, picture=None):
    global import_running
    if import_running or switch_pending:
        return
    paths = iter(paths)
    problems = []
    completed = 0
    clipboard_pending = picture is not None
    pasted_key = None
    import_running = True
    set_actions()

    def advance():
        nonlocal clipboard_pending, completed, pasted_key
        global import_running
        from_clipboard = clipboard_pending
        clipboard_pending = False
        path = None if from_clipboard else next(paths, None)
        if not from_clipboard and path is None:
            import_running = False
            refresh()
            if pasted_key:
                if tree.exists(pasted_key):
                    tree.selection_set(pasted_key)
                    tree.see(pasted_key)
                say(tr("Added {key}", key=pasted_key)
                    + (" · " + tr("recognition to review") if pasted_key in ocr_reviews else ""), "ok")
            elif picture is not None:
                say(tr("Screenshot import canceled") if not problems else tr("Screenshot could not be imported"),
                    "failed" if problems else "stopped")
            else:
                say(tr("Processed {count} file(s) · {visible} comics shown", count=completed, visible=len(tree.get_children())),
                    "failed" if problems else "ok")
            if problems:
                messagebox.showwarning(tr("Import report"), "\n".join(problems[:15]), parent=root)
            return
        name = tr("clipboard screenshot") if from_clipboard else path.name
        say(tr("Importing {name}…", name=name))
        future = imports.submit(prepare_clipboard, picture) if from_clipboard else imports.submit(prepare_import, path)

        def finish():
            nonlocal completed, pasted_key
            if not future.done():
                root.after(45, finish)
                return
            try:
                if from_clipboard:
                    prepared, contents = future.result()
                    pasted_key = apply_screenshot(prepared, contents=contents)
                else:
                    warning = apply_import(path, future.result())
                    if warning is not None:
                        completed += 1
                    if warning:
                        problems.append(f"{name}: {warning}")
            except Exception as error:
                problems.append(f"{name}: {error}")
            root.after_idle(advance)
        root.after(30, finish)
    advance()

def choose(parent=None):
    paths=filedialog.askopenfilenames(parent=parent or root,filetypes=[(tr("Catalog files"),"*.zip *.xlsx *.png *.jpg *.jpeg *.webp *.jmfolio-r2"),(tr("All files"),"*.*")])
    if paths:
        preview.add(paths)

def dropped_paths(items):
    """The files of a drop. A folder brings the ZIPs and Excel catalogs directly inside it, but not its
    pictures: a folder of extracted pages would otherwise be read as screenshots one by one."""
    paths=[]
    for item in map(Path,items):
        inside=[]
        if item.is_dir():
            try:
                inside=sorted((p for p in item.iterdir() if p.suffix.lower() in (".zip",".xlsx") and p.is_file()),
                              key=lambda p:natural(p.name))
            except OSError:
                pass
        paths.extend(inside or [item])
    return paths

def accept_drops(window):
    """Files dropped anywhere on window go to the Import preview, unless a dialog is open or a library is opening."""
    if not DROPS:
        return
    def allowed():
        return not switch_pending and root.grab_current() is None
    def drop(data):
        if not allowed():
            return "refuse_drop"
        items=window.tk.splitlist(data)
        # Return first: the program the files come from waits for the drop to finish.
        root.after_idle(lambda:preview.add(dropped_paths(items)))
        return "copy"
    window.tk.call("tkdnd::drop_target","register",window._w,(DND_FILES,))
    window.tk.call("bind",window._w,"<<DropPosition>>",window.register(lambda:"copy" if allowed() else "refuse_drop"))
    window.tk.call("bind",window._w,"<<Drop:DND_Files>>",window.register(drop)+" %D")

class ImportPreview:
    """Files are read first and listed; only the rows the user checks are written to the library.

    Reading never writes anything, so closing the preview before importing leaves the library as it was.
    """
    IMPORTABLE=formats|{".zip",".xlsx"}
    # States a row can be checked in.
    CHOOSABLE=("ready","in library")

    def __init__(self):
        self.window=None

    def reset(self):
        self.rows={}; self.order=[]; self.queue=[]; self.reading=None; self.batch=[]; self.importing=False

    def build(self):
        self.reset()
        window=self.window=dialogs.Window(root)
        window.title(tr("Import preview")); window.geometry(f"{theme.px(860)}x{theme.px(420)}"); window.minsize(theme.px(640),theme.px(300))
        window.transient(root)
        window.protocol("WM_DELETE_WINDOW",self.close)
        # Packed from the bottom first, so a short window shrinks the list and keeps the buttons.
        footer=ttk.Frame(window,padding=(12,0,12,12)); footer.pack(side="bottom",fill="x")
        actions=ttk.Frame(footer); actions.pack(side="bottom",fill="x")
        self.replace_existing=tk.BooleanVar(master=window,value=False)
        self.cover_option=ttk.Checkbutton(footer,text=tr("Replace existing covers with Excel covers"),
                                          variable=self.replace_existing)
        hint(self.cover_option,tr("Apply to all selected Excel catalogs. Missing covers are always added. "
                                  "Replaced covers go to Recently Deleted."))
        self.cover_summary=ttk.Label(footer)
        self.cover_errors=ttk.Frame(footer)
        self.error_list=ttk.Treeview(self.cover_errors,columns=("problem",),show="",height=3)
        dialogs.CellTips(self.error_list)
        scroll=ttk.Scrollbar(self.cover_errors,command=self.error_list.yview)
        self.error_list.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y"); self.error_list.pack(fill="both",expand=True)
        frame=ttk.Frame(window,padding=12); frame.pack(fill="both",expand=True)
        columns=("check","file","result","number","status")
        self.table=ttk.Treeview(frame,columns=columns,show="headings",selectmode="browse")
        dialogs.CellTips(self.table)
        for column,label,width in (("check","",34),("file",tr("File"),230),("result",tr("Recognized"),200),
                                   ("number",tr("JM number"),100),("status",tr("Status"),260)):
            self.table.heading(column,text=label)
            self.table.column(column,width=width,minwidth=34 if column=="check" else 90,
                              stretch=column in ("file","status"),anchor="center" if column=="check" else "w")
        trade_column_widths(self.table,fixed=("check",))
        scrollbar=ttk.Scrollbar(frame,command=self.table.yview); self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right",fill="y"); self.table.pack(fill="both",expand=True)
        self.table.bind("<ButtonRelease-1>",self.clicked)
        self.table.bind("<Double-1>",self.double_clicked)
        self.table.bind("<space>",lambda _:self.toggle(self.table.focus()) or "break")
        ttk.Button(actions,text=tr("Select all"),command=lambda:self.select_all(True)).pack(side="left")
        ttk.Button(actions,text=tr("Select none"),command=lambda:self.select_all(False)).pack(side="left",padx=6)
        ttk.Button(actions,text=tr("Add files…"),command=lambda:choose(window)).pack(side="left")
        self.close_button=ttk.Button(actions,text=tr("Cancel"),command=self.close)
        self.close_button.pack(side="right")
        self.import_button=ttk.Button(actions,command=self.import_selected)
        hint(self.import_button,tr("Copy the ticked files into the library. The originals stay where they are."),
             lambda:tr("Tick at least one file that can be imported first, and wait for a running import to finish."))
        self.import_button.pack(side="right",padx=6)
        self.update_buttons()
        accept_drops(window)

    def add(self,paths,key=None):
        """List paths and read them. key is the JM number of a comic the ZIPs are meant for."""
        paths = list(map(Path, paths))
        for path in paths:
            if path.suffix.lower() == r2_library.EXT:
                cloud.import_file(path)
        paths = [path for path in paths if path.suffix.lower() != r2_library.EXT]
        if not paths:
            return
        if self.window is None or not self.window.winfo_exists():
            self.build()
        known={row["path"] for row in self.rows.values()}
        for path in map(Path,paths):
            if path in known:
                continue
            known.add(path)
            iid=f"row{len(self.order)}"
            supported=path.suffix.lower() in self.IMPORTABLE and not path.is_dir()
            self.rows[iid]={"path":path,"state":"reading" if supported else "unsupported","checked":False,
                            "key":"","prepared":None,"result":"","detail":"","for":key}
            self.order.append(iid)
            self.table.insert("","end",iid=iid,values=self.values(iid))
            if supported:
                self.queue.append(iid)
        self.read_next()
        self.update_buttons()
        self.window.deiconify(); self.window.lift()

    def values(self,iid):
        row=self.rows[iid]
        texts={"reading":tr("Reading…"),"ready":tr("Ready to import"),
               "needs number":tr("JM number needed: double-click to enter"),"in library":tr("Already in the library"),
               "unsupported":tr("Unsupported format"),"waiting":tr("Waiting to import"),"importing":tr("Importing…"),
               "skipped":tr("Skipped")}
        state=row["state"]
        if state=="damaged":
            text=tr("Damaged file: {reason}",reason=row["detail"])
        elif state=="failed":
            text=tr("Import failed: {reason}",reason=row["detail"])
        elif state=="importing" and row["detail"]:
            text=row["detail"]
        elif state=="imported":
            text=tr("Imported · {note}",note=row["detail"]) if row["detail"] else tr("Imported")
        elif state=="unsupported" and row["path"].is_dir():
            text=tr("No ZIP or Excel catalog directly in this folder")
        else:
            text=texts[state]
        check=("☑" if row["checked"] else "☐") if state in self.CHOOSABLE+("needs number",) else ""
        return (check,row["path"].name,row["result"],row["key"] or "—",text)

    def refresh_row(self,iid):
        if self.table.exists(iid):
            self.table.item(iid,values=self.values(iid))

    def read_next(self):
        if self.reading is not None or not self.queue:
            return
        iid=self.queue.pop(0)
        self.reading=(iid,imports.submit(prepare_import,self.rows[iid]["path"]))
        self.window.after(40,self.poll)

    def poll(self):
        if self.window is None or not self.window.winfo_exists() or self.reading is None:
            return
        iid,future=self.reading
        if not future.done():
            self.window.after(40,self.poll)
            return
        self.reading=None
        self.analyzed(iid,future)
        self.read_next()

    def analyzed(self,iid,future):
        row=self.rows[iid]
        path=row["path"]
        try:
            prepared=future.result()
        except Exception as error:
            row.update(state="damaged",detail=str(error))
        else:
            row["prepared"]=prepared
            extension=path.suffix.lower()
            if extension==".xlsx":
                row.update(result=tr("Excel · {count} rows",count=len(prepared)),state="ready",checked=True,
                           has_covers=any(cover is not None for _,_,cover in prepared))
            elif extension==".zip":
                row["result"]=tr("ZIP · {pages} pages",pages=len(prepared[0]))
                self.settle(iid,row.get("for") or canon(path.stem))
            else:
                listing=prepared[2]
                title=listing.fields.get("Clean title") or listing.fields.get("Listing title") or ""
                row["result"]=tr("Screenshot · {title}",title=title) if title else tr("Screenshot")
                named,detected=canon(path.stem),listing.key
                if listing.warning or (named and detected and named!=detected):
                    row.update(state="needs number",key=detected or named or "")
                else:
                    self.settle(iid,detected or named)
        self.refresh_row(iid)
        self.update_buttons()

    def settle(self,iid,key):
        """Use key for a row: ready to import, unless that ZIP is already this comic's edition."""
        row=self.rows[iid]
        if not key:
            row.update(state="needs number",key="")
            return
        row["key"]=key
        existing = edition_path(db, library, key, row["prepared"][1]) if row["path"].suffix.lower() == ".zip" else None
        if existing is not None and existing.is_file():
            row.update(state="in library",checked=False)
        else:
            row.update(state="ready",checked=True)

    def clicked(self,event):
        if self.table.identify_region(event.x,event.y)=="cell" and self.table.identify_column(event.x)=="#1":
            self.toggle(self.table.identify_row(event.y))

    def double_clicked(self,event):
        iid=self.table.identify_row(event.y)
        if iid and self.table.identify_column(event.x)!="#1" and self.rows[iid]["state"] in self.CHOOSABLE+("needs number",):
            self.enter_number(iid)

    def toggle(self,iid):
        if not iid or iid not in self.rows or self.importing and iid in self.batch:
            return
        row=self.rows[iid]
        if row["state"]=="needs number":
            self.enter_number(iid)
        elif row["state"] in self.CHOOSABLE:
            row["checked"]=not row["checked"]
            self.refresh_row(iid); self.update_buttons()

    def enter_number(self,iid):
        row=self.rows[iid]
        if row["path"].suffix.lower()==".xlsx":
            return
        entry=ask_text(self.window,tr("Confirm JM number"),tr("Which JM number is this file?\n{name}",name=row["path"].name),
                       row["key"])
        if entry is None:
            return
        key=canon(entry)
        if not key:
            messagebox.showwarning(tr("Confirm JM number"),tr("A JM number is digits only, such as 350234 or JM350234."),
                                   parent=self.window)
            return
        self.settle(iid,key)
        self.refresh_row(iid); self.update_buttons()

    def select_all(self,checked):
        for iid,row in self.rows.items():
            if row["state"] in self.CHOOSABLE:
                row["checked"]=checked
                self.refresh_row(iid)
        self.update_buttons()

    def chosen(self):
        return [iid for iid in self.order if self.rows[iid]["checked"] and self.rows[iid]["state"] in self.CHOOSABLE]

    def update_buttons(self):
        if self.window is None or not self.window.winfo_exists():
            return
        chosen=self.chosen()
        count=len(chosen)
        if not self.importing and any(self.rows[iid].get("has_covers") for iid in chosen):
            self.cover_option.pack(anchor="w",pady=(0,6))
        else:
            self.cover_option.pack_forget()
            self.replace_existing.set(False)
        self.import_button.configure(text=tr("Import selected ({count})",count=count),
                                     state="normal" if count and not self.importing and not switch_pending else "disabled")

    def import_selected(self):
        global import_running
        if self.importing or import_running or switch_pending:
            return
        # The batch is fixed now; files added while it runs wait for the next confirmation.
        self.batch=self.chosen()
        if not self.batch:
            return
        self.destination="local"
        if any(self.rows[i]["path"].suffix.lower()==".zip" for i in self.batch):
            self.destination=r2_ui.destination(self.window, cloud.writable)
            if not self.destination:
                return
        self.batch_replace=self.replace_existing.get()
        self.batch_covers=Counter()
        self.cover_summary.pack_forget()
        self.cover_errors.pack_forget()
        self.error_list.delete(*self.error_list.get_children())
        for iid in self.batch:
            self.rows[iid].update(state="waiting",checked=False)
            self.refresh_row(iid)
        self.importing=True; import_running=True; self.done=self.failed=0
        set_actions(); self.update_buttons()
        self.window.after(30,self.import_next)

    def import_next(self):
        global import_running
        if not self.batch:
            self.importing=False; import_running=False
            refresh(); set_actions(); self.update_buttons()
            if self.window is not None and self.window.winfo_exists():
                self.close_button.configure(text=tr("Close"))
            if self.batch_covers:
                self.cover_summary.configure(text=catalog_cover_summary(self.batch_covers))
                self.cover_summary.pack(anchor="w",pady=(0,4))
            if self.error_list.get_children():
                self.cover_errors.pack(fill="x",pady=(0,6))
            # Red when a file failed, yellow when none came in because all were skipped.
            say(tr("Imported {count} file(s)",count=self.done),
                "failed" if self.failed else "stopped" if self.batch_covers["failed"] or not self.done else "ok")
            return
        iid=self.batch.pop(0)
        row=self.rows[iid]
        row["state"]="importing"; self.refresh_row(iid); self.window.update_idletasks()
        if row["path"].suffix.lower()==".xlsx":
            self.import_excel(iid,CatalogImport(row["prepared"],self.batch_replace))
            return
        try:
            if row["path"].suffix.lower()==".zip" and self.destination in ("cloud","both"):
                path = row["path"]
                key = row["key"] or canon(path.stem)
                if not key:
                    raise ValueError(tr("Confirm JM number"))
                pages,digest = row["prepared"]
                if self.destination=="both":
                    apply_import(path,row["prepared"],confirmed=key)
                # Take the user back to this row exactly once, including after cancellation or a retry.
                def settled(error=None):
                    if row["state"]=="importing":
                        self.finish_row(iid,"",error=error)
                entries=[(path,digest,pages,None,path.name)]
                upload_files(key,entries,public_fields(book(key)),done=settled,failed=settled)
                return
            note=apply_import(row["path"],row["prepared"],confirmed=row["key"] or None)
        except Exception as error:
            self.finish_row(iid,error=error)
        else:
            self.finish_row(iid,note)

    def import_excel(self,iid,catalog):
        row=self.rows[iid]
        try:
            finished=catalog.advance(time.monotonic()+0.025)
        except Exception as error:
            self.finish_row(iid,error=error)
        else:
            row["detail"]=tr("Processed {done}/{total}",done=catalog.processed,total=len(catalog.rows))
            if not finished:
                self.refresh_row(iid)
                self.window.after(1,lambda:self.import_excel(iid,catalog))
                return
            note=row["detail"]
            if catalog.covers:
                note+=" · "+catalog_cover_summary(catalog.covers)
            self.finish_row(iid,note)
        self.batch_covers.update(catalog.covers)
        for warning in catalog.warnings:
            self.error_list.insert("","end",values=(f"{row['path'].name} · {warning}",))

    def finish_row(self,iid,note=None,error=None):
        row=self.rows[iid]
        if error is not None:
            row.update(state="failed",detail=str(error))
            self.failed+=1
        elif note is None:
            row.update(state="skipped")
        else:
            row.update(state="imported",detail=note)
            self.done+=1
        self.refresh_row(iid)
        self.window.after(30,self.import_next)

    def close(self):
        if self.importing:
            messagebox.showinfo(tr("Import in progress"),tr("Importing. Try again when it finishes."),parent=self.window)
            return
        if self.reading is not None:
            self.reading[1].cancel()
        self.window.destroy()
        self.window=None

preview=ImportPreview()
def export(keys=None):
    """Save the catalog, or only the comics in keys, as an Excel workbook."""
    name=filedialog.asksaveasfilename(defaultextension=".xlsx",initialfile=tr("Comic catalog.xlsx"))
    if not name: return
    target=Path(name)
    try:
        write_workbook(target,keys)
    except (OSError,ValueError) as error:
        messagebox.showerror(tr("Export failed"),str(error),parent=root)
        return
    say(tr("Exported {name}",name=target.name),"ok")
def write_workbook(target,keys=None):
    # Headers and tag coverage follow the interface language; importing reads either language.
    w=Workbook(); s=w.active; s.title=tr("Catalog"); s.append([field_name(k) for k in HEAD])
    local = {key: (json.loads(meta), cover) for key, meta, cover in db.execute("SELECT id,meta,cover FROM books")}
    selected = set(local) | set(cloud.books)
    if keys is not None:
        selected.intersection_update(keys)
    for n,key in enumerate(sorted(selected),2):
        meta, cover = local.get(key, ({}, None))
        remote = cloud.books.get(key, {})
        data = {**remote.get("meta",{}), **meta, "JM number":key}
        if "Tag coverage" in data: data["Tag coverage"]=coverage_label(data["Tag coverage"])
        s.append([data.get(k,"") for k in HEAD])
        for cell in s[n]:
            if cell.data_type=='f': cell.data_type='s'
        image = library_file(library,cover) if cover else None
        if image is None or not image.is_file():
            image = BytesIO(base64.b64decode(remote["cover"])) if remote.get("cover") else None
        if image:
            im=ExcelImage(image); factor=min(106/im.width,106/im.height)
            im.width=round(im.width*factor); im.height=round(im.height*factor)
            s.add_image(im,"D"+str(n)); s.row_dimensions[n].height=84
    s.freeze_panes="A2"; s.auto_filter.ref=s.dimensions
    for c,width in zip("ABCDEFGHIJKLMNO",[16,44,22,18,55,15,10,18,18,20,65,50,35,40,35]): s.column_dimensions[c].width=width
    pending=None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix=".xlsx") as temp:
            pending=Path(temp.name)
        w.save(pending)
        pending.replace(target)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
        w.close()
# The tags chosen to filter the library, {key: spelling} (see tags.tag_key); NO_TAGS stands for the comics
# without any. A comic is listed when it has all of them. The choice lasts for this run.
tag_filter={}
# For the tag panel, {key: [spelling, comics]} over the comics the list shows: with that tag chosen as well,
# so many would remain.
tag_counts={}
# The hidden tags, {key: spelling}: a comic with any of them is not listed in the library. They are saved in the
# library, so they stay hidden after a restart, until they are shown again. A hidden tag is not chosen as well.
HIDDEN_SETTING="hidden_tags"
hidden_tags={tag_key(spelling):" ".join(spelling.split()) for spelling in read_settings(library).get(HIDDEN_SETTING) or []
             if isinstance(spelling,str) and tag_key(spelling)}
# For the tag panel, {key: comics}: how many comics that would be listed each hidden tag keeps out.
hidden_counts={}
# The two quick filters apply to all library views for this session. Keep the candidates before
# either filter so each menu can count the alternatives even when a filter is already selected.
location_filter=tk.StringVar()
status_filter=tk.StringVar()
filter_rows={}

def current():
    """The library comic when exactly one is selected."""
    sel=tree.selection()
    return sel[0] if len(sel)==1 and not sel[0].startswith("jm:") else None
def selected_keys():
    """The selected library comics; JM search results are not among them."""
    return [item for item in tree.selection() if not item.startswith("jm:")]
def refresh(*_,announce=True,notice=True):
    if online_tab():
        # The list shows comics of JMComic, which change when a search or a list is loaded, not here.
        show_jm_results()
        return
    old=selected_keys(); tree.delete(*tree.get_children())
    q=query.get().strip().casefold()
    sort_data.clear(); tag_counts.clear(); hidden_counts.clear(); filter_rows.clear()
    wanted_location,wanted_status=location_filter.get(),status_filter.get()
    total=0
    local_rows = {row[0]: row[1:] for row in db.execute(
            "SELECT b.id,b.meta,b.rowid,b.added,max(e.read_at),b.cover FROM books b "
            "LEFT JOIN editions e ON b.id=e.id GROUP BY b.id ORDER BY b.id")}
    for key in dict.fromkeys((*local_rows, *cloud.books)):
        m,rowid,added,read_at,cover = local_rows.get(key, ("{}",0,None,None,None))
        data = {**cloud.books.get(key, {}).get("meta", {}), **json.loads(m)}
        total+=1
        if q not in (key+" "+" ".join(map(str,data.values()))).casefold(): continue
        tags=split_tags(data.get("Tags")) or {NO_TAGS:""}
        if any(name not in tags for name in tag_filter): continue
        hiding=[name for name in tags if name in hidden_tags]
        location=cloud_location(key,listed=True)
        caption,group=row_status(key)
        if not hiding:
            filter_rows[key]=(location,group)
        if (wanted_location and location!=wanted_location) or (wanted_status and group!=wanted_status):
            continue
        if hiding:
            for name in hiding:
                hidden_counts[name]=hidden_counts.get(name,0)+1
            continue
        for name,spelling in tags.items():
            tag_counts.setdefault(name,[spelling,0])[1]+=1
        tree.insert("","end",iid=key,values=(key,data.get("Clean title") or key,data.get("Author",""),caption,location))
        # The cards show the cover and the tags too. "updated" is the comic's own date, not the library's.
        sort_data[key]={"added":added,"updated":comic_day(data),"read":read_at,"rowid":rowid,"cover":cover,
                        "tags":"、".join(spelling for spelling in tags.values() if spelling)}
    keep=[key for key in old if tree.exists(key)]
    if keep: tree.selection_set(keep)
    list_boxes.fill()
    sort_catalog()
    shown=len(tree.get_children())
    # A list that leaves comics out says how many of the library's it shows.
    if announce:
        say(tr("Library “{name}” · {count} comics",name=library.name,count=shown) if shown==total else
                   tr("Library “{name}” · {shown} of {total} comics",name=library.name,shown=shown,total=total),notice=notice)
    detail()
    show_empty_state()
    tag_panel.fill()
def list_area():
    """The widget that shows the list now: the table, or the canvas of the cards."""
    return tree if view_mode=="list" else cards.canvas
def show_empty_state():
    """Say what to do when the list is empty: the library is, the search found nothing, or JM mode waits for a search."""
    jm_hint.place_forget()
    if tree.get_children():
        empty_label.place_forget()
        return
    text=query.get().strip()
    if search_mode.get()=="favorites":
        message=(tr("Loading your favorites…") if jm_results["busy"] else jm_results["error"] or
                 (tr("None of your favorites matches “{text}”.",text=text) if text and jm_results["items"] else
                  tr("This folder has no comics.") if favorite_view["folder"]!="0" else
                  tr("This account has no favorites yet. Comics you mark as favorites on JMComic show here.")))
    elif search_mode.get()=="jm":
        if jm_results["busy"]:
            message=(tr("Loading {list}…",list=tr(BROWSE_LABELS[jm_results["browse"]])) if jm_results["browse"] else
                     tr("Searching JMComic for “{text}”…",text=jm_results["text"]))
        elif jm_results["error"]:
            message=jm_results["error"]
            if jm_results["login"] and not JM.user:
                jm_hint.configure(text=tr("Log in to JMComic…"),command=log_in)
                jm_hint.place(in_=list_area(),relx=0.5,rely=0.55,anchor="center")
        elif jm_results["text"]:
            message=tr("Nothing on JMComic matches “{text}”.",text=jm_results["text"])
        elif jm_results["browse"]:
            message=tr("JMComic sent nothing for this list. Click Refresh to ask again.")
        else:
            message=tr("Type a JM number or keywords, then press Enter or click Search JMComic.")
    elif location_filter.get() or status_filter.get():
        message=tr("No comics match the current filters.")
        jm_hint.configure(text=tr("Clear storage and status filters"),command=clear_column_filters)
        jm_hint.place(in_=list_area(),relx=0.5,rely=0.55,anchor="center")
    elif tag_filter:
        message=(tr("Nothing in your library matches “{text}” and has all the chosen tags.",text=text) if text else
                 tr("No comic in your library has all the chosen tags."))
        jm_hint.configure(text=tr("Clear tags"),command=clear_tags)
        jm_hint.place(in_=list_area(),relx=0.5,rely=0.55,anchor="center")
    elif hidden_counts:
        # Comics are there, but every one that would be listed has a hidden tag.
        message=tr("Every comic that would be listed here has a hidden tag.")
        jm_hint.configure(text=tr("Hidden tags…"),command=tag_panel.show)
        jm_hint.place(in_=list_area(),relx=0.5,rely=0.55,anchor="center")
    elif text:
        message=tr("Nothing in your library matches “{text}”.",text=text)
        # What the library does not have may be on JMComic: the same words, searched there.
        jm_hint.configure(text=tr("Search JMComic for “{text}”",text=text if len(text)<=30 else text[:29]+"…"),
                          command=lambda:search_jm_for(text))
        jm_hint.place(in_=list_area(),relx=0.5,rely=0.55,anchor="center")
    elif DROPS:
        message=tr("Your library is empty. Drag ZIPs, an Excel catalog or listing screenshots here, or click Import files….")
    else:
        message=tr("Your library is empty. Click Import files… to add ZIPs, an Excel catalog or listing screenshots.")
    empty_label.configure(text=message)
    empty_label.place(in_=list_area(),relx=0.5,rely=0.4,anchor="center")
def detail(*_):
    result=next((item for item in tree.selection() if item.startswith("jm:")),None)
    keys=selected_keys()
    if result is None:
        result_selected(None)
    if result is not None:
        show_panel(result_panel)
        set_actions()
        show_result_detail(result[3:])
        return
    if len(keys)>1:
        show_panel(multi_panel)
        set_actions()
        show_multi_detail(keys)
        return
    key=current()
    show_panel(single_panel if key else None)
    set_actions()
    if not key:
        details.set(tr("Select a comic to see its details"))
        show_info(None,details.get())
        return
    m=book(key); row=db.execute("SELECT cover FROM books WHERE id=?",(key,)).fetchone()
    cover=load_cover=None
    if row and row[0]:
        path=library_file(library,row[0])
        try:
            stamp=path.stat()
        except OSError:
            pass
        else:
            # A replaced cover is another file, or the same one with another time or size.
            cover=(str(path),stamp.st_mtime_ns,stamp.st_size)
            def load_cover():
                with Image.open(path) as im:
                    im.thumbnail((theme.px(SIDE_COVER[0]),theme.px(SIDE_COVER[1])))
                    return ImageTk.PhotoImage(im)
    if cover is None and cloud.books.get(key, {}).get("cover"):
        cloud_doc = cloud.books[key]
        cover = ("r2", cloud.identifier, key, cloud_doc.get("etag"))
        def load_cover():
            with Image.open(BytesIO(base64.b64decode(cloud_doc["cover"]))) as image:
                image.thumbnail(tuple(theme.px(n) for n in SIDE_COVER))
                return ImageTk.PhotoImage(image.copy())
    listed=m.get("Pages","")
    ep=db.execute("SELECT pages FROM editions WHERE id=? ORDER BY rowid DESC LIMIT 1",(key,)).fetchone()
    if ep and str(listed).isdigit() and int(listed)!=len(json.loads(ep[0])):m["Pages"]=tr("{listed} listed · {archived} in the ZIP",listed=listed,archived=len(json.loads(ep[0])))
    text,links="",[]
    for k in ("Clean title","Author","Tags","Pages","Work / series"):
        if not m.get(k):
            continue
        label=field_name(k)
        if text:
            text+="\n\n"
        if k=="Tags":
            # Where each tag is in the text: a click on one filters the library by it.
            start=len(text)+len(label)+1
            links=[(start+first,start+last,name) for first,last,name in tag_spans(m[k])]
        text+=f"{label}\n{m[k]}"
    added,updated,read_at=db.execute("SELECT b.added,b.updated,max(e.read_at) FROM books b LEFT JOIN editions e ON b.id=e.id "
                                     "WHERE b.id=? GROUP BY b.id",(key,)).fetchone() or (None,None,None)
    # The comic's own dates first, as its listing gives them: "Date updated" sorts by these. Then the library's.
    dates=[tr("{field}: {new}",field=field_name(field),new=m[field]) for field in ("Listed","Updated") if m.get(field)]
    if added: dates.append(tr("Added on {date}",date=local_date(added,seconds=True)))
    if updated: dates.append(tr("Details last changed on {date}",date=local_date(updated)))
    if read_at: dates.append(tr("Last read on {date}",date=local_date(read_at)))
    versions = cloud.books.get(key, {}).get("editions", {})
    local_hashes = availability["hashes"].get(key, set())
    edition_lines = [f"{item['name']} · {tr('Local and cloud') if h in local_hashes else tr('Cloud only')}"
                     for h, item in versions.items()]
    edition_lines.extend(f"{edition_label(p,h)} · {tr('Local only')}" for h,p,_,_ in readable_editions(key) if h not in versions)
    details.set("\n\n".join(part for part in (text,"\n".join(edition_lines),"\n".join(dates)) if part))
    show_info(key,details.get(),cover,load_cover,links=links)
def local_date(stamp, *, seconds=False):
    """Show the local calendar day, including the time only for a book's addition."""
    local=datetime.datetime.fromisoformat(stamp).astimezone()
    return local.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d")
def edit():
    key=current()
    if not key: return
    m=book(key); window=dialogs.Window(root); window.title(tr("Edit details · {key}",key=key)); fields={}
    for i,k in enumerate(x for x in HEAD if x not in ("Cover","JM number")):
        ttk.Label(window,text=field_name(k)).grid(row=i,column=0,sticky="w",padx=10,pady=3)
        value=m.get(k,"")
        field=ttk.Entry(window,width=64); field.insert(0,coverage_label(value) if k=="Tag coverage" else value); field.grid(row=i,column=1,padx=8); fields[k]=field
    def commit():
        changes={k:coverage_value(f.get()) if k=="Tag coverage" else f.get() for k,f in fields.items()}
        with db: save(key,{**m,**changes})
        window.destroy(); refresh()
    ttk.Button(window,text=tr("Save changes"),command=commit).grid(column=1,pady=8)
    window.transient(root); window.grab_set()
    window.bind("<Escape>",lambda _:window.destroy())

def delete_entry(event=None):
    """The Delete key and the single-comic button have exactly the same scope."""
    key = current()
    if not key or import_running or switch_pending or tasks.stopping or root.grab_current() is not None:
        return "break"
    selection = selection_for(key)
    if not selection.delete_options:
        if selection.cloud_block:
            messagebox.showinfo(tr("Delete comic"), selection.cloud_block, parent=root)
        return "break"
    if tasks.pending(key):
        messagebox.showinfo(tr("Task in progress"),
                            tr("{key} still has a task running or waiting. Cancel it in the task list first.", key=key),
                            parent=root)
        return "break"
    title = book(key).get("Clean title")
    name = f"{title} · {key}" if title else key
    doc = cloud.books.get(key)
    chosen = choose_deletion(root, selection, name)
    if not chosen:
        return "break"
    # The dialog runs Tk's event loop. A transfer or a refresh may have changed what was confirmed.
    if (current() != key or import_running or switch_pending or tasks.stopping or tasks.pending(key)
            or selection_for(key) != selection or cloud.books.get(key) != doc):
        messagebox.showinfo(tr("Delete comic"), tr("The selection changed. Check the comic and try again."), parent=root)
        return "break"
    local = "entry" in chosen or "files" in chosen
    if local and any(entry == key for entry, _ in readers):
        messagebox.showinfo(tr("Comic is open"), tr("Close its reader window before moving it to Recently Deleted."),
                            parent=root)
        return "break"
    if local:
        try:
            if "entry" in chosen:
                trash_one(key)
            else:
                for digest in sorted(selection.local):
                    trash_file(db, library, key, fingerprint=digest)
        except (OSError, ValueError, sqlite3.Error) as error:
            # Some ZIPs might be in Recently Deleted already. Do not attempt a permanent operation.
            refresh(announce=False)
            tasks.problem(tr("Move to Recently Deleted"), name, tr("Could not move to Recently Deleted"), error, key=key)
            return "break"
        refresh(announce=False)
        if "cloud" not in chosen:
            say(tr("Moved {name} to Recently Deleted", name=name) if "entry" in chosen else
                tr("Moved the local ZIPs of {key} to Recently Deleted.", key=key), "ok")
    if "cloud" in chosen:
        delete_cloud_editions(key, name, doc, local)
    return "break"


def delete_cloud_editions(key, name, doc, local_removed):
    """Only the R2 step is queued or retried. The confirmed document guards against concurrent edits."""
    def work(store, folder, check, progress):
        check()
        return store.remove(key, doc)

    def done(new):
        cloud.updated(key, new)
        say(tr("Deleted the cloud copies of {key}.", key=key), "ok")

    def failed(error):
        if local_removed:
            say(tr("Local items moved to Recently Deleted. Cloud deletion did not finish. Check the task list."),
                "failed" if not isinstance(error, jm_source.Cancelled) else "stopped")

    def retry():
        if not cloud.verified or not cloud.writable or cloud.pending or cloud.books.get(key) != doc:
            say(tr("The cloud copy changed on another device. Refresh and try again."), "stopped")
            return False
        return confirm_cloud_deletion(root, name, len(doc["editions"]))

    task = tasks.cloud_job(key, tr("Delete cloud copy…"), work, done, failed)
    task["confirm_retry"] = retry


def trash_one(key):
    """Move one comic to Recently Deleted. The list is refreshed by whoever calls."""
    trash_comic(db, library, key)
    ocr_reviews.pop(key, None)


def delete_entries(keys):
    """Move several comics to Recently Deleted after one confirmation, and report what happened."""
    if not keys or import_running or switch_pending or root.grab_current() is not None:
        return
    keys = [k for k in keys if db.execute("SELECT 1 FROM books WHERE id=?", (k,)).fetchone()]
    if not keys:
        return
    queued = [key for key in keys if tasks.pending(key)]
    if queued:
        messagebox.showinfo(tr("Task in progress"), tr("{keys} still have tasks running or waiting. Cancel them in the task list "
                                                       "first.", keys=", ".join(queued[:8])), parent=root)
        return
    open_ = [key for key in keys if any(entry == key for entry, _ in readers)]
    if open_:
        messagebox.showinfo(tr("Comic is open"), tr("Close the reader windows of {keys} first.", keys=", ".join(open_[:8])),
                            parent=root)
        return
    listed = ", ".join(keys[:10]) + ("…" if len(keys) > 10 else "")
    if not messagebox.askyesno(tr("Move to Recently Deleted"),
                               tr("Move {count} comics to Recently Deleted?\n{keys}\n\nYou can restore them later from "
                                  "Library → Recently Deleted.", count=len(keys), keys=listed), parent=root, default="no"):
        return
    moved, failed = [], []
    for key in keys:
        title = book(key).get("Clean title") or ""
        try:
            trash_one(key)
            moved.append(key)
        except (OSError, ValueError, sqlite3.Error) as error:
            # The ones that stayed are listed, with the reason, where they can be tried again.
            failed.append(tasks.problem(tr("Move to Recently Deleted"), f"{key} · {title}" if title else key,
                                        tr("Could not move to Recently Deleted"), error,
                                        retry=lambda key=key: trash_one(key), key=key, show=False))
    refresh()
    say(tr("Moved {count} comics to Recently Deleted", count=len(moved))
        + (" · " + tr("{count} could not be moved", count=len(failed)) if failed else ""), "failed" if failed else "ok")


def delete_selection(event=None):
    keys = selected_keys()
    if len(keys) > 1:
        delete_entries(keys)
        return "break"
    return delete_entry(event)


# The open Recently Deleted window's way to list its items again, after a retry from the task list.
trash_window = {"fill": None}

def recently_deleted():
    """What was moved to Recently Deleted, with a way to put it back or to delete it for good."""
    if import_running or switch_pending or root.grab_current() is not None:
        return
    # What an earlier permanent delete could not remove goes now.
    clear_deleted(library)
    window = dialogs.Window(root)
    window.title(tr("Recently Deleted"))
    window.geometry(f"{theme.px(720)}x{theme.px(400)}")
    window.transient(root)
    actions = ttk.Frame(window, padding=(12, 0, 12, 12))
    actions.pack(side="bottom", fill="x")
    frame = ttk.Frame(window, padding=(12, 12, 12, 8))
    frame.pack(fill="both", expand=True)
    # The boxes come first on screen; they are the last column, so the other values keep their places.
    table = ttk.Treeview(frame, columns=("item", "kind", "deleted", "check"), show="headings", selectmode="extended",
                         displaycolumns=("check", "item", "kind", "deleted"))
    for column, label, width in (("item", tr("Item"), 366), ("kind", tr("Kind"), 110), ("deleted", tr("Deleted on"), 120)):
        table.heading(column, text=label)
        table.column(column, width=width, minwidth=160 if column == "item" else 80, stretch=column == "item")
    boxes = Checkboxes(table)
    trade_column_widths(table, fixed=("check",))
    scrollbar = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    empty = ttk.Label(frame, text=tr("Recently Deleted is empty."), style="Empty.TLabel", padding=12)
    kinds = {"comic": tr("Comic"), "edition": tr("Edition"), "cover": tr("Cover"), "screenshot": tr("Screenshot")}
    items = {}

    def describe(item):
        if item["kind"] == "comic":
            return f"{item['id']} · {item['title']}" if item["title"] else item["id"]
        return f"{item['id']} · {item['name']}"

    def fill():
        table.delete(*table.get_children())
        items.clear()
        for number, item in enumerate(trash_items(library)):
            items[f"item{number}"] = item
            table.insert("", "end", iid=f"item{number}",
                         values=(describe(item), kinds[item["kind"]], local_date(item["deleted"])))
        boxes.fill()
        select_all_button.configure(state="normal" if items else "disabled")
        if items:
            empty.place_forget()
        else:
            empty.place(in_=table, relx=0.5, rely=0.4, anchor="center")
        update()

    def update(*_):
        for button in (restore_button, delete_button):
            button.configure(state="normal" if table.selection() else "disabled")

    def put_back():
        # Comics first, so a file restored with its comic goes into the comic with its details.
        chosen = sorted((items[iid] for iid in table.selection()), key=lambda item: item["kind"] != "comic")
        restored, failed = [], []
        for item in chosen:
            try:
                restored.append(restore(db, library, item["path"]))
            except (OSError, ValueError, sqlite3.Error) as error:
                failed.append(tasks.problem(tr("Restore"), describe(item), tr("Could not restore"), error,
                                            retry=lambda item=item: restore(db, library, item["path"]), show=False))
        fill()
        refresh()
        if failed:
            say(tr("{count} items could not be restored. See the task list.",count=len(failed)),"failed")
        elif restored:
            if tree.exists(restored[0]):
                tree.selection_set(restored[0])
                tree.see(restored[0])
            say(tr("Restored {name}", name=describe(chosen[0])) if len(restored) == 1
                else tr("Restored {count} items", count=len(restored)), "ok")

    def delete_for_good():
        chosen = [items[iid] for iid in table.selection()]
        if not chosen:
            return
        names = "\n".join(describe(item) for item in chosen[:10]) + ("\n…" if len(chosen) > 10 else "")
        question = (tr("Delete {name} permanently?\n\nIt is removed from the disk and cannot be restored.", name=describe(chosen[0]))
                    if len(chosen) == 1 else
                    tr("Delete these {count} items permanently?\n{names}\n\nThey are removed from the disk and cannot be restored.",
                       count=len(chosen), names=names))
        if not messagebox.askokcancel(tr("Delete permanently"), question, parent=window, default="cancel", icon="warning"):
            return
        deleted, failed = [], []
        for item in chosen:
            try:
                delete_item(library, item["path"])
                deleted.append(item)
            except (OSError, ValueError) as error:
                # It is still whole in Recently Deleted, and listed with the reason where it can be tried again.
                failed.append(tasks.problem(tr("Delete permanently"), describe(item), tr("Could not delete"), error,
                                            retry=lambda item=item: delete_item(library, item["path"]), show=False))
        fill()
        say(" · ".join(part for part in (
            tr("Deleted {name} permanently", name=describe(deleted[0])) if len(deleted) == 1 else
            tr("Deleted {count} items permanently", count=len(deleted)) if deleted else "",
            tr("{count} could not be deleted", count=len(failed)) if failed else "") if part), "failed" if failed else "ok")

    def show():
        chosen = table.selection()
        if len(chosen) == 1:
            reveal(items[chosen[0]]["path"])
        else:
            (library / TRASH).mkdir(exist_ok=True)
            open_folder(library / TRASH)

    select_all_button = ttk.Button(actions, text=tr("Select all"),
                                  command=lambda: table.selection_set(table.get_children()))
    select_all_button.pack(side="left", padx=(0, 6))
    hint(select_all_button, tr("Select every item in Recently Deleted."), why=lambda: tr("Recently Deleted is empty."))
    restore_button = ttk.Button(actions, text=tr("Restore"), command=put_back)
    restore_button.pack(side="left")
    hint(restore_button, why=lambda: tr("Select what to restore first"))
    delete_button = ttk.Button(actions, text=tr("Delete permanently…"), command=delete_for_good)
    delete_button.pack(side="left", padx=(6, 0))
    hint(delete_button, why=lambda: tr("Select what to delete first"))
    ttk.Button(actions, text=tr("Show in folder"), command=show).pack(side="left", padx=6)

    def close():
        if trash_window["fill"] is fill:
            trash_window["fill"] = None
        window.destroy()

    ttk.Button(actions, text=tr("Close"), command=close).pack(side="right")
    table.bind("<<TreeviewSelect>>", update, add="+")
    window.bind("<Escape>", lambda _: close())
    window.protocol("WM_DELETE_WINDOW", close)
    trash_window["fill"] = fill
    fill()
    window.update_idletasks()
    window.minsize(max(theme.px(520), actions.winfo_reqwidth()), theme.px(280))
    try:
        window.grab_set()
    except tk.TclError:
        pass


def reveal(path):
    """Open the folder that holds path, with path selected where the file manager can do that."""
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])
    except OSError as error:
        messagebox.showerror(tr("Could not open folder"), str(error), parent=root)


def file_facts(path):
    """A file's size for people, such as 12.4 MB, and the day it last changed."""
    try:
        info = path.stat()
    except OSError:
        return "", ""
    size, unit = info.st_size, "B"
    for larger in ("KB", "MB", "GB"):
        if size < 1024:
            break
        size, unit = size / 1024, larger
    return (f"{size} B" if unit == "B" else f"{size:.1f} {unit}",
            datetime.datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d"))


def forget_review(key, screenshot):
    """Drop a pending recognition review whose screenshot left the comic."""
    if ocr_reviews.get(key, (None,))[0] == screenshot:
        ocr_reviews.pop(key)


def cover_from(key, kind, path):
    """Give key a cover from a file moved into it, as importing the file would have, unless it has one."""
    if current_cover(db, library, key) is not None:
        return
    try:
        if kind == "edition":
            image = page_image(path, index_zip(path)[0], (460, 460))
        else:
            with Image.open(path) as source:
                picture = ImageOps.exif_transpose(source).convert("RGB")
            bounds = cover_bounds(picture)
            if not bounds:
                return
            image = picture.crop(bounds)
        with db:
            thumb(key, image)
    except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error):
        pass  # The comic stays without a cover; Replace… in Manage files can add one.


def stage_zip(path):
    """Copy and hash a ZIP, then index the same bytes that will go into the library."""
    fingerprint = hashlib.sha256()
    staged = tempfile.NamedTemporaryFile(dir=temp_dir, delete=False)
    try:
        with staged, path.open("rb") as source:
            for chunk in iter(lambda: source.read(1048576), b""):
                fingerprint.update(chunk)
                staged.write(chunk)
        pages = index_zip(staged.name)
    except BaseException:
        Path(staged.name).unlink(missing_ok=True)
        raise
    return pages, fingerprint.hexdigest(), Path(staged.name)


def manage_files():
    """The comic's editions, cover and screenshots, and what can be done with each."""
    key = current()
    if not key or import_running or switch_pending or root.grab_current() is not None:
        return
    if any(entry == key for entry, _ in readers):
        messagebox.showinfo(tr("Comic is open"), tr("Close the reader of {key} first, then manage its files.", key=key),
                            parent=root)
        return
    window = dialogs.Window(root)
    window.title(tr("Manage files · {key}", key=key))
    window.geometry(f"{theme.px(800)}x{theme.px(440)}")
    window.minsize(theme.px(680), theme.px(320))
    window.transient(root)
    working = False
    # Packed from the bottom first, so a small window shrinks the list and keeps the buttons.
    actions = ttk.Frame(window, padding=(12, 0, 12, 12))
    actions.pack(side="bottom", fill="x")
    note = tk.StringVar(master=window)
    ttk.Label(window, textvariable=note, padding=(12, 2)).pack(side="bottom", fill="x")
    frame = ttk.Frame(window, padding=(12, 12, 12, 4))
    frame.pack(fill="both", expand=True)
    table = ttk.Treeview(frame, columns=("details", "date"), selectmode="browse")
    for column, label, width in (("#0", tr("File"), 340), ("details", tr("Details"), 250), ("date", tr("Modified"), 110)):
        table.heading(column, text=label)
        table.column(column, width=width, minwidth=160 if column == "#0" else 90, stretch=column != "date")
    trade_column_widths(table)
    scrollbar = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)

    def selected():
        """("edition", fingerprint), ("cover", ""), ("cover", "none") without one, ("screenshot", name) or (None, "")."""
        kind, _, name = next(iter(table.selection()), "").partition(":")
        return (kind, name) if kind in ("edition", "cover", "screenshot") else (None, "")

    def path_of(kind, name):
        if kind == "edition":
            return edition_path(db, library, key, name)
        if kind == "cover":
            return current_cover(db, library, key)
        return books / key / name if kind == "screenshot" else None

    def describe(kind, name):
        path = path_of(kind, name)
        return tr("the cover") if kind == "cover" else path.name if path else name

    def fill(select=None):
        table.delete(*table.get_children())
        editions = db.execute("SELECT hash,path,pages FROM editions WHERE id=? ORDER BY rowid", (key,)).fetchall()
        table.insert("", "end", iid="editions", text=tr("Editions ({count})", count=len(editions)), open=True)
        for fingerprint, stored, pages in editions:
            path = library_file(library, stored)
            size, day = file_facts(path)
            details = tr("{pages} pages · {size}", pages=len(json.loads(pages)), size=size) if path.is_file() else tr("ZIP missing")
            table.insert("editions", "end", iid="edition:" + fingerprint, text=path.name, values=(details, day))
        table.insert("", "end", iid="covers", text=tr("Cover"), open=True)
        cover = current_cover(db, library, key)
        if cover is None:
            table.insert("covers", "end", iid="cover:none", text=tr("No cover yet"), values=("", ""))
        else:
            table.insert("covers", "end", iid="cover:", text=cover.name, values=file_facts(cover))
        home = books / key
        shots = sorted(path for path in home.glob(SCREENSHOT + "*")
                       if path.suffix.lower() in formats and path.is_file()) if home.is_dir() else []
        table.insert("", "end", iid="screenshots", text=tr("Screenshots ({count})", count=len(shots)), open=True)
        for path in shots:
            table.insert("screenshots", "end", iid="screenshot:" + path.name, text=path.name, values=file_facts(path))
        if select and table.exists(select):
            table.selection_set(select)
            table.focus(select)
            table.see(select)
        update()

    def reason(action):
        """Why action can't be used on the selected file now; empty when it can."""
        if working:
            return tr("Reading the new ZIP. Please wait.")
        kind, name = selected()
        if kind is None:
            return "" if action == "show" else tr("Select a file first")
        path = path_of(kind, name)
        missing = kind == "edition" and (path is None or not path.is_file())
        if action == "rename" and kind != "edition":
            return tr("Only an edition's ZIP can be renamed")
        if action == "move" and kind == "cover":
            return tr("A cover stays with its comic. Use Replace… to change it.")
        if action in ("rename", "move") and missing:
            return tr("The ZIP is missing. Import the same ZIP again to restore it.")
        if action == "replace" and kind == "screenshot":
            return tr("To use another screenshot, copy it and click Recognize clipboard screenshot")
        if action == "trash" and name == "none":
            return tr("This comic has no cover")
        return ""

    def update(*_):
        for action, button in buttons.items():
            button.configure(state="disabled" if reason(action) else "normal")

    def regrab():
        # A text dialog takes the grab while it is open.
        try:
            window.grab_set()
        except tk.TclError:
            pass

    def finish(message, select=None):
        fill(select)
        refresh()
        note.set(message)
        say(message, "ok")

    def failed(title, error):
        messagebox.showerror(title, str(error), parent=window)
        fill()
        refresh()

    def rename():
        _, fingerprint = selected()
        path = path_of("edition", fingerprint)
        text = ask_text(window, tr("Rename edition"), tr("New name for {name}:", name=path.name), path.stem)
        regrab()
        if text is None:
            return
        try:
            target = rename_edition(db, library, key, fingerprint, text)
        except (OSError, ValueError, sqlite3.Error) as error:
            return failed(tr("Could not rename"), error)
        finish(tr("Renamed to {name}", name=target.name), "edition:" + fingerprint)

    def move():
        kind, name = selected()
        label, old = describe(kind, name), path_of(kind, name)
        text = ask_text(window, tr("Move to another comic"), tr("Move {name} to which JM number?", name=label))
        regrab()
        if text is None:
            return
        target = canon(text)
        if not target:
            messagebox.showwarning(tr("Move to another comic"), tr("A JM number is digits only, such as 350234 or JM350234."),
                                   parent=window)
            return
        if target == key:
            return
        if not db.execute("SELECT 1 FROM books WHERE id=?", (target,)).fetchone() and not messagebox.askyesno(
                tr("Move to another comic"), tr("{key} is not in your library yet. Add it and move the file there?", key=target),
                parent=window):
            return
        try:
            destination = move_to_comic(db, library, key, target, **{"fingerprint" if kind == "edition" else "screenshot": name})
        except (OSError, ValueError, sqlite3.Error) as error:
            return failed(tr("Could not move the file"), error)
        if kind == "screenshot":
            forget_review(key, old)
        cover_from(target, kind, destination)
        finish(tr("Moved {name} to {key}", name=label, key=target))

    def replace():
        kind, name = selected()
        if kind == "cover":
            replace_cover()
        else:
            replace_zip(name)

    def replace_cover():
        chosen = filedialog.askopenfilename(parent=window, title=tr("Choose a cover image"),
                                            filetypes=[(tr("Images"), "*.png *.jpg *.jpeg *.webp *.gif")])
        regrab()
        if not chosen:
            return
        try:
            with Image.open(chosen) as source:
                picture = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            return failed(tr("Could not use this image"), error)
        previous = current_cover(db, library, key)
        try:
            replace_cover_image(key, picture, previous)
        except (OSError, ValueError, sqlite3.Error) as error:
            return failed(tr("Could not replace the cover"), error)
        finish(tr("Replaced the cover. The old one is in Recently Deleted.") if previous else tr("Added a cover"), "cover:")

    def replace_zip(fingerprint):
        nonlocal working
        chosen = filedialog.askopenfilename(parent=window, title=tr("Choose the new ZIP"), filetypes=[("ZIP", "*.zip")])
        regrab()
        if not chosen:
            return
        working = True
        update()
        note.set(tr("Reading {name}…", name=Path(chosen).name))
        future = imports.submit(stage_zip, Path(chosen))

        def staged():
            nonlocal working
            if not future.done():
                window.after(60, staged)
                return
            working = False
            note.set("")
            try:
                pages, new_fingerprint, copy = future.result()
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                return failed(tr("Could not use this ZIP"), error)
            try:
                replace_edition(db, library, key, fingerprint, copy, new_fingerprint, pages)
            except (OSError, ValueError, sqlite3.Error) as error:
                copy.unlink(missing_ok=True)
                return failed(tr("Could not replace the edition"), error)
            finish(tr("Replaced the edition. The old ZIP is in Recently Deleted."), "edition:" + new_fingerprint)

        window.after(60, staged)

    def discard():
        kind, name = selected()
        label, old = describe(kind, name), path_of(kind, name)
        if not messagebox.askyesno(tr("Move to Recently Deleted"),
                                   tr("Move {name} to Recently Deleted?\n\nYou can restore it later from Library → Recently Deleted.",
                                      name=label), parent=window, default="no"):
            return
        try:
            if kind == "edition":
                trash_file(db, library, key, fingerprint=name)
            elif kind == "cover":
                trash_file(db, library, key, cover=True)
            else:
                trash_file(db, library, key, screenshot=name)
        except (OSError, ValueError, sqlite3.Error) as error:
            return failed(tr("Could not move to Recently Deleted"), error)
        if kind == "screenshot":
            forget_review(key, old)
        finish(tr("Moved {name} to Recently Deleted", name=label))

    def show():
        kind, name = selected()
        path = path_of(kind, name)
        if path is not None and path.is_file():
            reveal(path)
        else:
            open_folder(directory(key))

    def close():
        if not working:
            window.destroy()

    buttons = {"rename": ttk.Button(actions, text=tr("Rename…"), command=rename),
               "move": ttk.Button(actions, text=tr("Move…"), command=move),
               "replace": ttk.Button(actions, text=tr("Replace…"), command=replace),
               "trash": ttk.Button(actions, text=tr("Move to Recently Deleted"), command=discard),
               "show": ttk.Button(actions, text=tr("Show in folder"), command=show)}
    for action, button in buttons.items():
        button.pack(side="left", padx=(0, 6))
        hint(button, why=lambda action=action: reason(action))
    ttk.Button(actions, text=tr("Close"), command=close).pack(side="right")
    table.bind("<<TreeviewSelect>>", update)
    table.bind("<Delete>", lambda _: None if reason("trash") else discard())
    window.bind("<Escape>", lambda _: close())
    window.protocol("WM_DELETE_WINDOW", close)
    fill()
    regrab()

# JM: details, downloads and login. jm_source is the only code that talks to JMComic.
def catalog_fields(details, pages=None):
    """Catalog fields for what JMComic says about a comic."""
    title=details.get("title","")
    fields={"Listing title":title,"Clean title":clean_title(title) or title,
            "Author":"、".join(details.get("authors") or []),"Tags":"、".join(details.get("tags") or []),
            "Work / series":"、".join(details.get("works") or []),"Characters":"、".join(details.get("actors") or []),
            "Listed":details.get("published",""),"Updated":details.get("updated",""),"Description":details.get("description","")}
    if pages:
        fields["Pages"]=str(pages)
    fields={field:value for field,value in fields.items() if value}
    if "Tags" in fields:
        # JMComic gives the whole tag list.
        fields["Tag coverage"]="Full"
    return fields

def fill_details(saved, fields):
    """saved with its empty fields filled from fields; what the user entered stays. The day the comic was
    updated is the exception: a later day than the saved one is the newer truth."""
    merged=dict(saved)
    for field,value in fields.items():
        if field!="Tag coverage" and not merged.get(field):
            merged[field]=value
            if field=="Tags" and "Tag coverage" in fields:
                merged["Tag coverage"]=fields["Tag coverage"]
    if day(fields.get("Updated"))>day(merged.get("Updated")):
        merged["Updated"]=fields["Updated"]
    return merged

def jm_message(error):
    """What to tell the user about an error from JMComic."""
    if isinstance(error,jm_source.NotFound):
        return (tr("JMComic has no comic with this JM number, or this account may not see it.") if JM.user else
                tr("JMComic has no comic with this JM number, or only logged-in accounts can see it."))
    if isinstance(error,jm_source.LoginFailed):
        return tr("The account name or password was not accepted.")
    if isinstance(error,jm_source.LoggedOut):
        # Most often the saved login has run out: logging in again is what helps.
        return tr("The account request failed. Try logging in again.")
    if isinstance(error,jm_source.NoPages):
        return tr("JMComic returned an empty page list. Try again in a moment.")
    if isinstance(error,jm_source.Cancelled):
        return tr("Canceled")
    if isinstance(error,jm_source.Incomplete):
        return tr("Some pages could not be downloaded. Try again later.")
    if isinstance(error,jm_source.Unreachable):
        return tr("Could not reach the site. Check the network and try again.")
    if isinstance(error,jm_source.Unavailable):
        return tr("JM features need the jmcomic package, which could not be loaded: {reason}",reason=error)
    return str(error)

# JM calls run in threads of their own, so a slow site never holds up the reader's pages. A new JM
# component is used only while none of them runs.
jm_pool=ThreadPoolExecutor(max_workers=2)
jm_futures=set()
# Books requested while their session is connecting, in click order.
pending_jm_reads = {}

def jm_call(function,*args):
    future=jm_pool.submit(function,*args)
    jm_futures.add(future)
    return future

def jm_idle():
    for future in list(jm_futures):
        if future.done():
            jm_futures.discard(future)
    # A comic being read online keeps fetching pages with the component it was opened with.
    return not tasks.workers and not jm_futures and not pending_jm_reads and not online_volumes

# A JM component downloaded by the update check, as (its entry in the update list, its folder).
component_update={"pending":None,"waiting":False}
def try_new_component():
    """Use the downloaded JM component as soon as no JM task runs: a running download finishes with the
    one it started with. While logged in it waits, since a new component starts a new session."""
    global jm_source,jm_component,JM
    pending=component_update["pending"]
    if pending is None or JM.user:
        return
    if not jm_idle():
        if not component_update["waiting"]:
            component_update["waiting"]=True
            def again():
                component_update["waiting"]=False
                try_new_component()
            root.after(1000,again)
        return
    component_update["pending"]=None
    entry,folder=pending
    jm_source,jm_component=components.switch(folder,{"version":entry["version"],"interface":entry["interface"]},jm_component)
    JM=jm_source.Source()
    if jm_component is not None and jm_component.get("folder")==str(folder):
        say(tr("JMFolio now uses JM component {version}",version=entry["version"]),"ok")
    else:
        say(tr("JM component {version} did not load, so JMFolio keeps the one it had.",version=entry["version"]),"failed")

def jm_component_text():
    if jm_component:
        return tr("JM component: {version}",version=jm_component["version"])
    return tr("JM component: {version} (built in)",version=jm_source.version() or "—")

# Which comics have an edition ZIP on disk, looked up again only when the catalog has changed:
# the list refreshes on every keystroke in the search box.
availability={"changes":None,"keys":{}}
def readable():
    if availability["changes"]!=db.total_changes:
        found={}
        hashes={}
        for key,digest,stored in db.execute("SELECT id,hash,path FROM editions"):
            if library_file(library,stored).is_file():
                found[key]=True
                hashes.setdefault(key,set()).add(digest)
        availability.update(changes=db.total_changes,keys=found,hashes=hashes)
    return availability["keys"]

def forget_readable():
    """For file changes the catalog does not see."""
    availability["changes"]=None

def result_of(key):
    """What JMComic's lists said about key, the list on screen first, or {}."""
    for results in (jm_results,explore_results,favorite_results):
        for item in results["items"]:
            if "JM"+item["number"]==key:
                return item
    return {}

def comic_title(key):
    """The title to show for key: the library's, else the one JMComic's lists gave."""
    return book(key).get("Clean title") or result_of(key).get("title","")

class Tasks:
    """Work that takes long and may fail, one task for each comic: downloads and checks of details, one of
    each kind at a time, for the library that was open when they were queued. The task list, the details
    beside the list and JM results read the same tasks."""

    KINDS=("download","verify","cloud")

    def __init__(self):
        # id -> task, in the order they were added. A task is a dict: kind, key, title, state (waiting,
        # running, cancelling, done, failed or cancelled) and what its kind adds.
        self.rows={}
        self.last=0
        # The newest task of each (kind, comic).
        self.newest={}
        self.running={kind:None for kind in self.KINDS}
        # Threads that still run, also those of tasks that are over for the user.
        self.workers=set()
        # Both kinds of task fetch complete ZIPs. One album owns the image threads at a time.
        self.download_slot=threading.Lock()
        # Set while JMFolio waits for running tasks to stop before it closes or switches.
        self.stopping=False
        # Why waiting tasks do not start: the site cannot be reached or the disk is full. A retry continues.
        self.paused=""
        self.ticking=False
        self.library_checks=None

    def new(self,kind,key):
        old=self.newest.get((kind,key))
        if old is not None:
            # One row for each comic: a new try replaces the old result.
            self.rows.pop(old["id"],None)
        self.last+=1
        # updated: the day the comic was updated, which only the list it was found in says (see finish_download).
        task={"id":self.last,"kind":kind,"key":key,"title":comic_title(key),"state":"waiting","report":None,"since":0.0,
              "error":None,"pages":0,"left":None,"control":None,"source":None,"changes":[],"why":None,"screenshots only":False,
              "updated":result_of(key).get("updated","")}
        self.rows[task["id"]]=self.newest[(kind,key)]=task
        return task

    def problem(self,operation,item,problem,error,retry=None,key=None,show=True):
        """Record that a quick operation did not work on item: what it was, the words for the failure
        (problem), why, and retry() to do it again. The row is all that is kept of such an operation."""
        self.last+=1
        task={"id":self.last,"kind":"problem","key":key,"title":item,"state":"failed","operation":operation,
              "problem":problem,"error":error,"retry":retry}
        self.rows[task["id"]]=task
        show_tasks()
        if show:
            say(tr("{problem}: {reason}",problem=problem,reason=error),"failed")
        return task

    def retry(self,task):
        """Try a failed or canceled task again."""
        if task["state"] not in ("failed","cancelled"):
            return
        if task["kind"]=="connection":
            cloud.connect(task["identifier"],test=task["test"],task=task)
        elif task["kind"]=="cloud":
            if task.get("confirm_retry"):
                if task["target"] != cloud.identifier or self.pending(task["key"]):
                    say(tr("Check the connection and finish this comic’s other tasks before retrying."), "stopped")
                    return
                if not task["confirm_retry"]():
                    return
            task["state"]="waiting"
            self.start_next()
            show_tasks()
        elif task["kind"]=="download":
            self.paused=""
            if task.get("target") and task["target"]!=cloud.identifier:
                say(tr("Reconnect to the same cloud library and retry."),"failed")
                return
            if task.get("local_saved"):
                saved = next((e for e in library_sync.editions_for(db,library,task["key"])
                              if e.fingerprint == task["local_saved"] and e.path.is_file()), None)
                if saved:
                    if not cloud.writable:
                        say(tr("Connect with cloud write access to upload."),"failed")
                        return
                    entries=[(saved.path,saved.fingerprint,saved.pages,saved.manifest,edition_label(str(saved.path),saved.fingerprint))]
                    upload_files(task["key"],entries,public_fields(book(task["key"])))
                    self.remove([task])
                    return
            self.download([task["key"]],task.get("destination","local"))
        elif task["kind"]=="verify":
            self.paused=""
            if task.get("target") and task["target"]!=cloud.identifier:
                say(tr("Reconnect to the same cloud library and retry."),"failed")
                return
            self.verify([task["key"]],local_only=task.get("local_only",False))
        elif task["kind"]=="problem" and task["retry"] is not None:
            try:
                task["retry"]()
            except (OSError,ValueError,sqlite3.Error) as error:
                task["error"]=error
            else:
                task["state"]="done"
            refresh()
            if trash_window["fill"] is not None:
                # Recently Deleted is open: what was restored or deleted there leaves its list.
                trash_window["fill"]()
            show_tasks()

    def remove(self,chosen):
        """Take the rows of the tasks in chosen that are over off the list, the failed ones too. The library is
        not touched. A task that waits or runs stays: it has to be canceled first."""
        removed=set()
        for task in chosen:
            if task["state"] in RESULTS and task["id"] in self.rows:
                del self.rows[task["id"]]
                removed.add(task["key"])
                if self.newest.get((task["kind"],task["key"])) is task:
                    del self.newest[(task["kind"],task["key"])]
        show_tasks(removed)

    def clear_finished(self):
        """Take the rows of finished and canceled tasks off the list. Failed ones stay until they are removed
        themselves, so that one click does not lose what went wrong."""
        self.remove([task for task in list(self.rows.values()) if task["state"] in ("done","cancelled")])

    def of(self,key,kind="download"):
        return self.newest.get((kind,key))

    def state(self,key,kind="download"):
        task=self.newest.get((kind,key))
        return task["state"] if task else None

    def waiting(self,kind="download"):
        return [task for task in self.rows.values() if task["kind"]==kind and task["state"]=="waiting"]

    def pending(self,key):
        """Whether a task of key still waits or runs: such a comic cannot be deleted."""
        return any(task["key"]==key and task["state"] in ("waiting","running","cancelling") for task in self.rows.values())

    def busy(self):
        # Comic tasks can change the library during a catalog refresh. The refresh checks its own state separately.
        return any(task["kind"] in self.KINDS and task["state"] in ("waiting","running","cancelling")
                   for task in self.rows.values())

    def track_connection(self,task):
        """Publish the R2 connection's progress in one row across cancellation and retry."""
        if "id" not in task:
            self.last+=1
            task["id"]=self.last
        self.rows[task["id"]]=task
        show_tasks()
        if task["state"]=="running":
            self.tick()

    def download(self,keys,destination=None):
        """Queue downloads of keys. Comics that can be read already, and those queued or downloading, are skipped.
        Returns how many were queued."""
        if self.stopping:
            return 0
        if destination is None:
            destination = r2_ui.destination(root, cloud.writable)
        if not destination:
            return 0
        queued=0
        for key in keys:
            if readable().get(key) or self.state(key) in ("waiting","running","cancelling"):
                continue
            task=self.new("download",key)
            task.update(destination=destination, target=cloud.identifier if destination!="local" else "")
            queued+=1
        if queued:
            self.paused=""
        self.start_next()
        show_tasks()
        return queued

    def verify(self,keys,*,whole=False,local_only=False):
        """Queue checks of the details of keys; comics whose check waits or runs are skipped. Returns how many
        were queued."""
        if self.stopping:
            return 0
        if whole:
            if self.library_checks is not None:
                return 0
            self.library_checks={}
        queued=0
        for key in keys:
            if self.state(key,"verify") in ("waiting","running"):
                if whole:
                    self.library_checks[key]=self.of(key,"verify")
                    self.library_checks[key]["quiet"]=True
                continue
            task=self.new("verify",key)
            task["local_only"]=local_only
            task["target"]=cloud.identifier
            task["quiet"]=whole or (self.library_checks is not None and key in self.library_checks)
            if task["quiet"]:
                self.library_checks[key]=task
            queued+=1
        self.start_next()
        if whole:
            self.library_progress()
        show_tasks()
        return queued

    def library_progress(self):
        if self.library_checks is None:
            return
        batch=list(self.library_checks.values())
        finished=[t for t in batch if t["state"] in RESULTS]
        if len(finished)<len(batch):
            say(tr("Checking library · {done} of {total} finished",done=len(finished),total=len(batch)),notice=False)
            return
        failed=sum(t["state"]=="failed" for t in batch)
        cancelled=sum(t["state"]=="cancelled" for t in batch)
        done=[t for t in batch if t["state"]=="done"]
        partial=sum(t["source"]!="jm" or bool(t.get("warnings")) for t in done)
        updated=sum(bool(t["changes"] or t.get("archive_changed")) for t in done if t["source"]=="jm" and not t.get("warnings"))
        say(tr("Library check · {total} comics · {updated} updated · {current} current · {partial} to review · "
               "{failed} failed · {cancelled} canceled",total=len(batch),updated=updated,current=len(done)-partial-updated,
               partial=partial,failed=failed,cancelled=cancelled),"failed" if failed else "stopped" if cancelled or partial else "ok",
            notice=False)
        self.library_checks=None

    def screenshots_only(self):
        """While the site cannot be reached: let the waiting checks go on with the saved screenshots alone."""
        for task in self.waiting("verify"):
            task["screenshots only"]=True
        self.start_next()
        show_tasks()

    def earlier(self,task):
        """Whether the comic has an earlier task that is not over: a comic gets one thing done at a time."""
        return any(other["key"]==task["key"] and other["id"]<task["id"] and other["state"] in ("waiting","running","cancelling")
                   for other in self.rows.values())

    def start_next(self):
        if switch_pending or self.stopping:
            return
        for kind in self.KINDS:
            if self.running[kind] is not None:
                continue
            # While the site cannot be reached, only what does not need it starts.
            task=next((task for task in self.waiting(kind) if not self.earlier(task)
                       and (not self.paused or kind=="cloud" or task["screenshots only"])),None)
            if task is not None:
                getattr(self,"run_"+kind)(task)
        self.tick()

    def tick(self):
        """While something runs, show its progress, and the seconds a download has waited for a page."""
        if self.ticking:
            return
        def again():
            self.ticking=False
            if any(task["state"] in ("running","cancelling") for task in self.rows.values()):
                show_tasks()
                self.tick()
        self.ticking=True
        root.after(400,again)

    def prepare_download(self,task,session,folder):
        control=task["control"]
        task["report"]={"step":"slot","pages":0,"total":0}
        def report(update):
            before=task["report"]
            if before["step"]!=update["step"] or before["pages"]!=update["pages"]:
                task["since"]=time.monotonic()
            task["report"]=update
        while not self.download_slot.acquire(timeout=0.1):
            if control.is_cancelled:
                raise jm_source.Cancelled()
        try:
            if control.is_cancelled:
                raise jm_source.Cancelled()
            details,pages=session.download(task["key"][2:],folder/"pages",control=control,progress=report,
                                           image_threads=task["threads"])
        finally:
            self.download_slot.release()
        if control.is_cancelled:
            raise jm_source.Cancelled()
        task["report"]={**task["report"],"step":"packing"}
        archive=pack_pages(pages,folder/(task["key"]+".zip"))
        with zipfile.ZipFile(archive) as packed:
            if len(packed.infolist())!=len(pages) or packed.testzip() is not None:
                raise VerifyProblem(tr("The downloaded ZIP did not pass its page check."))
        return dict(details=details,zip=archive,prepared=prepare_import(archive),pages=len(pages))


    def cloud_job(self, key, label, work, done, failed=None, *, save_to_device=False, batch=False):
        # Several editions of the same book can be queued. Every operation keeps its own row and target.
        self.last += 1
        task = {"id": self.last, "kind": "cloud", "key": key, "title": comic_title(key), "state": "waiting",
                "operation": label, "work": work, "done": done, "failed": failed, "target": cloud.identifier,
                "save_to_device": save_to_device,
                "report": None, "error": None, "screenshots only": False, "since": 0, "control": None}
        self.rows[self.last] = self.newest[("cloud",key)] = task
        self.start_next()
        if not batch:
            show_tasks()
        return task

    def run_cloud(self, task):
        task.update(state="running", error=None, report=None, control=jm_source.new_control())
        self.running["cloud"] = task
        result = {}
        def check():
            if task["control"].is_cancelled:
                raise jm_source.Cancelled()
        def progress(done, total):
            check()
            task["report"] = (done, total)
        def work():
            try:
                if not cloud.store or cloud.identifier != task["target"]:
                    raise ValueError(tr("Reconnect to the same cloud library and retry."))
                folder = result["folder"] = Path(tempfile.mkdtemp(dir=temp_dir, prefix="r2-"))
                result["value"] = task["work"](cloud.store, folder, check, progress)
            except Exception as error:
                result["error"] = error
        worker = threading.Thread(target=work, daemon=True)
        self.workers.add(worker)
        worker.start()
        def finish():
            if worker.is_alive():
                root.after(100, finish)
                return
            self.workers.discard(worker)
            self.running["cloud"] = None
            try:
                if "error" in result:
                    raise result["error"]
                task["done"](result["value"])
                task["state"] = "done"
            except Exception as error:
                task.update(state="cancelled" if isinstance(error, jm_source.Cancelled) else "failed", error=error)
                if task["failed"]:
                    task["failed"](error)
            finally:
                if result.get("folder"):
                    shutil.rmtree(result["folder"], ignore_errors=True)
            refresh(announce=False)
            self.start_next()
            show_tasks()
        root.after(100, finish)

    def run_download(self,task):
        key=task["key"]
        task.update(state="running",report={"step":"details","pages":0,"total":0},since=time.monotonic(),error=None,
                    pages=0,left=None,threads=download_threads)
        self.running["download"]=task
        task["control"]=jm_source.new_control()
        session=JM
        result={}
        remote=cloud.store if task.get("destination") in ("both","cloud") else None
        public_meta = public_fields(book(key))
        def work():
            try:
                folder=result["folder"]=Path(tempfile.mkdtemp(prefix=f"jm-{key}-",dir=temp_dir))
                result.update(self.prepare_download(task,session,folder))
                if task.get("destination") in ("both","cloud"):
                    if not remote or task["target"]!=cloud.identifier:
                        raise ValueError(tr("Reconnect to the same cloud library and retry."))
                    def check():
                        if task["control"].is_cancelled:
                            raise jm_source.Cancelled()
                    pages,digest=result["prepared"]
                    data={**result["details"],"updated":result["details"].get("updated") or task["updated"]}
                    try:
                        def upload_progress(sent, total):
                            task["report"]={"step":"upload","bytes":sent,"total":total}
                        upload_progress(0,0)
                        result["cloud"]=remote.publish(key,result["zip"],digest,key+".zip",
                            fill_details(public_meta,catalog_fields(data,len(pages))),cloud_cover(result["zip"],pages),check,
                            manifest=data["manifest"],progress=upload_progress)
                    except jm_source.Cancelled:
                        raise
                    except Exception as error:
                        if task.get("destination") != "both":
                            raise
                        result["cloud_error"] = error
            except Exception as error:
                result["error"]=error
        worker=threading.Thread(target=work,daemon=True)
        self.workers.add(worker)
        worker.start()
        def watch():
            if worker.is_alive():
                root.after(200,watch)
                return
            self.workers.discard(worker)
            self.finish_download(task,result)
        root.after(200,watch)

    def finish_download(self,task,result):
        """In the main thread, once the download's thread is over: add the comic, or say why not, and clean up."""
        key=task["key"]
        if self.running["download"] is task:
            self.running["download"]=None
        try:
            if task["state"]=="cancelling":
                raise jm_source.Cancelled()
            if "error" in result:
                raise result["error"]
            # The comic is saved with its details only now, after every page arrived. JMComic's details of one
            # comic do not say when it was updated; the list it was chosen from did.
            details={**result["details"],"updated":result["details"].get("updated") or task["updated"]}
            if result.get("cloud"):
                cloud.updated(key,result["cloud"])
            if task.get("destination")!="cloud":
                apply_import(result["zip"],result["prepared"],confirmed=key,details=catalog_fields(details,result["pages"]),
                             manifest=details["manifest"])
            if "cloud_error" in result:
                task["local_saved"] = result["prepared"][1]
                raise ValueError(tr("Saved locally; cloud upload failed: {reason}",reason=result["cloud_error"]))
            task["state"]="done"
        except jm_source.Cancelled:
            task["state"]="cancelled"
        except Exception as error:
            task.update(state="failed",error=error)
            if isinstance(error,(jm_source.Unreachable,OSError)) or getattr(error,"no_response",False):
                # The next comics would fail the same way: wait until the user retries.
                self.paused=failure_reason(error)
        finally:
            folder=result.get("folder")
            if folder is not None:
                # What the download leaves behind is counted before it is removed, for the report.
                pages=folder/"pages"
                task["pages"]=sum(1 for page in pages.rglob("*") if page.is_file()) if pages.is_dir() else 0
                shutil.rmtree(folder,ignore_errors=True)
                task["left"]=folder if folder.exists() else None
        refresh(notice=False)
        # Between two comics: a JM component that arrived meanwhile takes over from here.
        try_new_component()
        self.start_next()
        show_tasks()

    def run_verify(self,task):
        key=task["key"]
        task.update(state="running",report={"step":"screenshot" if task["screenshots only"] else "jm"},error=None,
                    source=None,changes=[],why=None,archive="",warnings=[],threads=download_threads,since=time.monotonic())
        editions=library_sync.editions_for(db,library,key)
        tracked=next((edition for edition in editions if edition.manifest),None)
        self.running["verify"]=task
        control=task["control"]=jm_source.new_control()
        session=JM
        result={}
        def check():
            if control.is_cancelled:
                raise jm_source.Cancelled()
        def work():
            try:
                if editions:
                    task["report"]={"step":"local"}
                    result["states"]=[library_sync.file_state(edition.path) for edition in editions]
                    result["healthy"]=library_sync.inspect_editions(editions,check)
                    task["warnings"]=[edition.path.name for edition in editions
                                      if edition.fingerprint not in result["healthy"] and edition!=tracked]
                    task["archive"]=tr("ZIP not checked against JMComic")
                if not task["screenshots only"]:
                    task["report"]={"step":"jm"}
                    try:
                        reading=session.open_comic(key[2:]) if editions else None
                        result["details"]=reading.details if reading else session.lookup(key[2:])
                    except jm_source.JmError as error:
                        # Without JMComic's details the saved screenshot is read again.
                        result["why"]=error
                    else:
                        try:
                            result["cover"]=session.cover(key[2:],small=False)
                        except jm_source.JmError:
                            # The details are worth having without the picture.
                            pass
                        if reading:
                            check()
                            task["report"]={"step":"manifest"}
                            manifest=reading.manifest(control)
                            result["details"]["pages"]=sum(len(names) for _,names in manifest)
                            if tracked and tracked.manifest==manifest and tracked.fingerprint in result["healthy"]:
                                result["archive_status"]=tr("ZIP matches JMComic")
                            elif not tracked and len(result["healthy"])==len(editions) and all(e.observed==manifest for e in editions):
                                result["archive_status"]=tr("The JM page list has not changed since the last check")
                            else:
                                folder=result["folder"]=Path(tempfile.mkdtemp(prefix=f"check-{key}-",dir=temp_dir))
                                archive=result["download"]=self.prepare_download(task,session,folder)
                                check()
                                names,fingerprint=archive["prepared"]
                                task["report"]={"step":"local"}
                                result["match"]=library_sync.matching_edition(editions,result["healthy"],archive["zip"],
                                                                             names,fingerprint,check)
                                if not tracked and not result["match"]:
                                    old,extended=library_sync.earlier_edition(editions,result["healthy"],archive["zip"],names,check)
                                    result["previous"]=old
                                    changed=any(e.observed and e.observed!=archive["details"]["manifest"] for e in editions)
                                    result["baseline_only"]=not (extended or changed or len(result["healthy"])<len(editions))
                                result["details"]=dict(archive["details"],pages=archive["pages"])
                        return
                if control.is_cancelled:
                    return
                task["report"]={"step":"screenshot"}
                screenshot=newest_screenshot(key)
                if screenshot is None:
                    raise VerifyProblem(tr("this comic has no saved screenshot"))
                # One recognition at a time, also with the imports.
                result.update(screenshot=screenshot,listing=imports.submit(prepare_import,screenshot).result()[2])
            except Exception as error:
                result["error"]=error

        if key in cloud.books and not task.get("local_only") and not task["screenshots only"]:
            remote, writable = cloud.store, cloud.writable
            editions = [e for e in editions if e.path.is_file()]
            tracked = next((e for e in editions if e.manifest), None)
            def work():
                try:
                    if not remote:
                        raise ValueError(tr("Reconnect to the same cloud library and retry."))
                    folder = result["folder"] = Path(tempfile.mkdtemp(dir=temp_dir, prefix="verify-r2-"))
                    result["states"] = [library_sync.file_state(e.path) for e in editions]
                    result.update(verify_cloud(remote, key, editions, session, folder,
                                  lambda: self.prepare_download(task, session, folder), index_zip,
                                  catalog_fields, writable, check, control))
                    if result.get("notice"):
                        task["archive"] = result["notice"]
                except Exception as error:
                    result["error"] = error

        worker=threading.Thread(target=work,daemon=True)
        self.workers.add(worker)
        worker.start()
        def watch():
            if worker.is_alive():
                root.after(200,watch)
                return
            self.workers.discard(worker)
            self.finish_verify(task,result,editions,tracked)
        root.after(200,watch)

    def install_verified(self,task,result,tracked):
        key=task["key"]
        archive=result["download"]
        names,fingerprint=archive["prepared"]
        manifest=archive["details"]["manifest"]
        match=result["match"]
        if result.get("baseline_only"):
            # A translation or personal edit is not evidence that the site released an update.
            with db:
                db.execute("UPDATE editions SET jm_observed=? WHERE id=?", (json.dumps(manifest),key))
            return tr("Kept imported editions and recorded the JM page list"),False
        tracked=tracked or result.get("previous")
        if tracked and match and tracked!=match and match.fingerprint!=fingerprint:
            # This second ZIP was repacked. Update the managed file and leave the other edition intact.
            match=None
        affected=set()
        if tracked and tracked!=match:
            affected.add(tracked.fingerprint)
        if match and match.fingerprint not in result["healthy"]:
            affected.add(match.fingerprint)
        if any((key,h) in readers for h in affected):
            raise VerifyProblem(tr("Close the reader of {key}, then retry the check.",key=key))
        if match:
            if match.fingerprint not in result["healthy"]:
                replace_edition(db,library,key,match.fingerprint,archive["zip"],fingerprint,names,repair=True)
                task["warnings"]=[name for name in task["warnings"] if name!=match.path.name]
                outcome=tr("Repaired the JM edition")
            else:
                outcome=tr("Matched the local edition to JMComic")
            if tracked and tracked!=match:
                old=db.execute("SELECT position FROM editions WHERE id=? AND hash=?",(key,tracked.fingerprint)).fetchone()[0]
                position=library_sync.reading_position(tracked.manifest,manifest,old or 0)
                trash_file(db,library,key,fingerprint=tracked.fingerprint,
                           successor=(match.fingerprint,manifest,min(position,len(names)-1)))
                outcome=tr("Updated the JM edition")
            else:
                with db:
                    track_edition(db,key,match.fingerprint,manifest)
            changed=(tracked is not None and tracked!=match) or match.fingerprint not in result["healthy"]
            return outcome,changed
        if tracked:
            saved=db.execute("SELECT position FROM editions WHERE id=? AND hash=?",(key,tracked.fingerprint)).fetchone()[0]
            position=library_sync.reading_position(tracked.manifest,manifest,saved or 0)
            replace_edition(db,library,key,tracked.fingerprint,archive["zip"],fingerprint,names,
                            manifest=manifest,position=position)
            return tr("Updated the JM edition"), True
        apply_import(archive["zip"],archive["prepared"],confirmed=key,manifest=manifest)
        return tr("Added a JM edition alongside the imported files"), True

    def finish_verify(self,task,result,editions,tracked):
        """In the main thread, once the check's thread is over: save what it found, or say why nothing changed."""
        key=task["key"]
        if self.running["verify"] is task:
            self.running["verify"]=None
        why=task["why"]=result.get("why")
        try:
            if task["state"]=="cancelling":
                raise jm_source.Cancelled()
            if not in_library(key):
                raise VerifyProblem(tr("{key} is no longer in the library.",key=key))
            if "error" in result:
                raise result["error"]
            if "doc" in result:
                cloud.updated(key,result["doc"])
                task["archive"]=result["archive_status"]
            if "details" in result:
                if editions:
                    live=library_sync.editions_for(db,library,key)
                    if "doc" in result:
                        live=[e for e in live if e.path.is_file()]
                    if (live!=editions or
                            result["states"]!=[library_sync.file_state(edition.path) for edition in editions]):
                        raise VerifyProblem(tr("The library files changed during the check. Try again."))
                    if "download" in result:
                        task["archive"],task["archive_changed"]=self.install_verified(task,result,tracked)
                    else:
                        task["archive"]=result["archive_status"]
                listed=db.execute("SELECT 1 FROM books WHERE id=?",(key,)).fetchone()
                changed=apply_jm_details(key,result["details"],result.get("cover")) if listed or "doc" not in result else []
                task.update(source="jm",changes=changed)
                if result.get("notice"):
                    task["archive"]=result["notice"]
            else:
                task.update(source="screenshot",changes=apply_listing(key,result["screenshot"],result["listing"]))
            task["state"]="done"
        except jm_source.Cancelled:
            task["state"]="cancelled"
        except Exception as error:
            task.update(state="failed",error=error)
            if isinstance(error,(jm_source.Unreachable,OSError)) or getattr(error,"no_response",False):
                self.paused=failure_reason(error)
        finally:
            if "folder" in result:
                shutil.rmtree(result["folder"],ignore_errors=True)
        if why is not None and (isinstance(why,jm_source.Unreachable) or why.no_response) and not self.paused:
            # The next ones would wait for the same time-out: they stay waiting until the user decides.
            self.paused=verify_reason(why)
        refresh(announce=not task.get("quiet"),notice=False)
        if self.library_checks is not None and self.library_checks.get(key) is task:
            self.library_progress()
        try_new_component()
        self.start_next()
        show_tasks()

    def cancel(self,task):
        if task["kind"]=="connection":
            cloud.cancel_task(task)
            return
        if task["state"]=="waiting":
            task["state"]="cancelled"
            if task["kind"]=="cloud" and task["failed"]:
                task["failed"](jm_source.Cancelled())
            if self.library_checks is not None and self.library_checks.get(task["key"]) is task:
                self.library_progress()
        elif task["state"]=="running":
            task["state"]="cancelling"
            task["control"].cancel()
            # A request that is under way cannot be interrupted and may take a while to come back. The next
            # comic does not wait for it; this one is cleaned up when its thread ends.
            if task["kind"]!="cloud" and self.running[task["kind"]] is task:
                self.running[task["kind"]]=None
            self.start_next()
        show_tasks()

    def cancel_waiting(self):
        for task in self.waiting():
            task["state"]="cancelled"
            if task["kind"]=="cloud" and task["failed"]:
                task["failed"](jm_source.Cancelled())
        self.paused=""
        show_tasks()

    def cancel_all(self):
        self.cancel_waiting()
        for task in list(self.rows.values()):
            if task["state"] in ("waiting","running"):
                self.cancel(task)

    def retry_failed(self):
        """Queue the failed comics again, and continue a paused queue."""
        self.paused=""
        failed=[task for task in list(self.rows.values()) if task["state"]=="failed"]
        for task in failed:
            if task["kind"] in ("download","cloud"):
                self.retry(task)
        for task in failed:
            if task["kind"]=="verify":
                self.retry(task)
        self.start_next()
        show_tasks()

tasks=Tasks()
def cloud_busy_reason():
    if import_running:
        return tr("Importing…")
    if switch_pending:
        return tr("Opening the other window. Please wait.")
    return tr("Library tasks are running or waiting. See the task list.") if tasks.busy() else ""

cloud=r2_ui.Cloud(root, library, lambda: refresh(announce=False), cloud_busy_reason, lambda: import_bucket_archives(),
                  tasks.track_connection, lambda task: task_list.show(task))
# How a task ended, by its state: the word that starts its status wherever it is shown, and the role of the
# color the word and the task's row in the task list have.
RESULTS={"done":("Succeeded","success"),"cancelled":("Canceled","warning"),"failed":("Failed","error")}

def failure_reason(error):
    """Why a download failed, in a few words, by what jm_source says about the error."""
    if isinstance(error,OSError) and (error.errno == errno.ENOSPC or getattr(error,"winerror",None) == 112):
        return tr("Not enough disk space. Free up space and retry.")
    if isinstance(error,jm_source.NotFound):
        return (tr("The comic does not exist, or this account cannot see it") if JM.user else
                tr("The comic does not exist, or only logged-in accounts can see it"))
    if isinstance(error,jm_source.Incomplete):
        counts={"received":error.received,"total":error.total}
        if error.no_response:
            return (tr("Received {received} of {total} pages, then the site stopped responding",**counts) if error.total else
                    tr("Received {received} pages, then the site stopped responding",received=error.received))
        return (tr("Received {received} of {total} pages; the others did not download, and the reason is not known",**counts)
                if error.total else tr("Received {received} pages; the others did not download, and the reason is not known",
                                       received=error.received))
    if isinstance(error,jm_source.Unreachable) and error.no_response:
        return {"details":tr("The site did not respond while reading the comic's details"),
                "chapter":tr("The site did not respond while reading the page list")}.get(
                    error.step,tr("The site did not respond while waiting for page 1"))
    if isinstance(error,jm_source.JmError):
        return jm_message(error)
    return str(error)

def verify_reason(error):
    """Why JMComic gave no details, in a few words."""
    if isinstance(error,jm_source.NotFound):
        return tr("JMComic has no such comic for this account") if JM.user else tr("JMComic has no such comic, or it needs a login")
    if isinstance(error,jm_source.Unavailable):
        return tr("JM features are not available")
    return tr("JMComic did not respond") if error.no_response else tr("JMComic could not be reached")

def changed_fields(task):
    """The names of the fields a check changed, for one line."""
    return tr("、").join(dict.fromkeys(field_name(field) for field,_,_ in task["changes"] if field!="Tag coverage"))

def verify_status(task):
    """What a check of details is doing, or what came of it: task_status puts the word for how it ended in front."""
    state,why=task["state"],task["why"]
    if state=="running":
        report=task["report"]
        step=report["step"]
        if step=="screenshot":
            return tr("Recognizing the screenshot…")
        if step=="local":
            return tr("Checking the local ZIP files…")
        if step=="manifest":
            return tr("Comparing chapters and pages…")
        return tr("Getting the details from JMComic…") if step=="jm" else download_status(task,report)
    if state=="cancelled":
        return tr("The details are as they were")
    because=verify_reason(why) if why is not None else tr("Screenshots only")
    if state=="failed":
        error=task["error"]
        if isinstance(error,VerifyProblem) and (why is not None or task["screenshots only"]):
            return tr("{reason}, and {problem} · the details are as they were",reason=because,problem=error)
        if isinstance(error,VerifyProblem):
            return str(error)
        if isinstance(error,jm_source.JmError):
            return failure_reason(error)
        return tr("Could not verify the details: {error}",error=error)
    waiting=len(ocr_reviews.get(task["key"],(None,{}))[1])
    review=" · "+tr("{count} to review",count=waiting) if waiting else ""
    if task["source"]=="jm":
        return tr("Updated from JMComic: {fields}",fields=changed_fields(task)) if task["changes"] else tr("The details match JMComic")
    if task["changes"]:
        return tr("{reason} · updated from the screenshot: {fields}",reason=because,fields=changed_fields(task))+review
    return tr("{reason} · the screenshot gives nothing new",reason=because)+review

def task_status(task,positions=None):
    """What a task is doing or how it ended, in one line. A task that is over starts with the word for how it
    ended: Succeeded, Canceled or Failed (see RESULTS). The same words go wherever the task is shown."""
    state=task["state"]
    if task["kind"]=="connection":
        if state in ("cancelling","cancelled"):
            return tr("Canceling…") if state=="cancelling" else tr("Canceled")
        if state in RESULTS:
            return tr(RESULTS[state][0])+" · "+task["report"]
        return task["report"]
    if state=="waiting":
        position=(positions[task["id"]] if positions is not None else tasks.waiting(task["kind"]).index(task)+1)
        return tr("Waiting, number {position} in line",position=position)
    if task["kind"]=="cloud":
        if state in RESULTS:
            return tr(RESULTS[state][0]) + (f" · {task['error']}" if task.get('error') else "")
        if state=="running" and task["report"]:
            done,total=task["report"]
            return task_feedback.byte_counts(done,total)
        return tr("Canceling…") if state=="cancelling" else task["operation"]
    if state=="cancelling":
        return tr("Canceling…")
    if state=="running":
        return verify_status(task) if task["kind"]=="verify" else download_status(task)
    # Over. What follows the word says what that means for the comic or the file.
    if task["kind"]=="problem":
        words="" if state=="done" else tr("{problem}: {reason}",problem=task["problem"],reason=task["error"])
    elif task["kind"]=="verify":
        words=verify_status(task)
        if task.get("archive") and state!="cancelled":
            words+=" · "+task["archive"]
        if task.get("warnings"):
            words+=" · "+tr("Missing or damaged editions: {names}",names=", ".join(task["warnings"]))
    elif state=="done":
        words=tr("Added to the library")
    elif state=="failed":
        words=failure_reason(task["error"])
    elif task["left"] is not None:
        words=tr("Temporary files are still in {path}",path=task["left"])
    elif task["pages"]:
        words=tr("Removed the {pages} downloaded pages",pages=task["pages"])
    else:
        words=""
    word=tr(RESULTS[state][0])
    return f"{word} · {words}" if words else word

def download_status(task,report=None):
    report=report or task["report"]
    if report["step"]=="slot":
        return tr("Waiting for the image download…")
    if report["step"]=="details":
        return tr("Reading the comic's details…")
    if report["step"]=="packing":
        return tr("Packing the pages…")
    if report["step"]=="upload":
        return tr("Uploading to cloud…")
    if report["step"]=="chapter":
        return tr("Reading the page list…")
    if not report["pages"]:
        return tr("Waiting for page 1 ({seconds} s)",seconds=int(time.monotonic()-task["since"]))
    if report["total"]:
        return tr("Downloaded {pages} of {total} pages",pages=report["pages"],total=report["total"])
    return tr("Downloaded {pages} pages",pages=report["pages"])

def task_detail(task):
    """task_status with what it means for the comic, for the details beside the list."""
    text=task_status(task)
    if task["kind"]=="download" and task["state"]=="cancelled" and task["left"] is None:
        text+=tr(". Nothing was added to the library; downloading again starts from the beginning.")
    return text

def task_operation(task):
    return task["operation"] if "operation" in task else tr("Verify and update details") if task["kind"]=="verify" else tr("Download")

def task_item(task):
    """The comic or file of a task, for the list."""
    if task["kind"] in ("problem","connection"):
        return task["title"]
    return f"{task['key']} · {task['title']}" if task["title"] else task["key"]

def task_explanation(task):
    """Everything known about a task, for the area below the task list."""
    text=f"{task_operation(task)} · {task_item(task)}\n{task_detail(task)}"
    error=task.get("error")
    if task["state"]=="failed" and task["kind"] in ("download","verify") and str(error or "") and str(error) not in text:
        # What jmcomic or the system said, for whoever has to find out more.
        text+="\n"+tr("Details: {error}",error=f"{type(error).__name__}: {error}")
    if task["kind"]=="verify" and task["state"]=="done":
        # Each changed field, as it was and as it is.
        for field,old,new in task["changes"]:
            if field=="Tag coverage":
                old,new=coverage_label(old),coverage_label(new)
            text+="\n"+(tr("{field}: {new}",field=field_name(field),new=new) if field=="Cover" else
                        tr("{field}: {old} → {new}",field=field_name(field),old=old or "—",new=new))
    return text

def task_choices(task):
    """What can be done about a task, as (text, command) pairs."""
    state=task["state"]
    if task["kind"] in ("cloud","connection"):
        if state in ("waiting","running"):
            return [(tr("Cancel"),lambda:tasks.cancel(task))]
        return [(tr("Try again"),lambda:tasks.retry(task))] if state in ("failed","cancelled") else []
    if task["kind"]=="problem":
        return [(tr("Try again"),lambda:tasks.retry(task))] if state=="failed" and task["retry"] is not None else []
    if state in ("running","waiting"):
        return [(tr("Cancel this download") if task["kind"]=="download" else tr("Cancel this check"),lambda:tasks.cancel(task))]
    if state=="cancelled":
        return [(tr("Try again"),lambda:tasks.retry(task))]
    if state!="failed":
        return []
    # For a check, what matters is why JMComic gave nothing.
    error=task.get("why") or task["error"]
    if isinstance(error,jm_source.NotFound) and not JM.user:
        # It may be a comic that only accounts can see.
        return [(tr("Log in and try again"),lambda:log_in(then=lambda:tasks.retry(task)))]
    choices=[(tr("Try again"),lambda:tasks.retry(task))]
    if isinstance(error,jm_source.Unreachable) or getattr(error,"no_response",False):
        choices.append((tr("Test connection…"),test_connection))
    return choices

def task_counts():
    """How many tasks are in each state."""
    counts=dict.fromkeys(("running","waiting","failed","done","cancelled"),0)
    for task in tasks.rows.values():
        counts["running" if task["state"]=="cancelling" else task["state"]]+=1
    return counts

def cloud_task_status(key):
    active=tasks.running["cloud"]
    task=active if active and active["key"]==key else tasks.of(key,"cloud")
    if task and task["state"] in ("waiting","running","cancelling"):
        words=task_status(task)
        return words if words==task["operation"] else task["operation"]+" · "+words
    return ""

def row_status(key):
    """The status caption and its stable filter category, independent of percentages and queue positions."""
    cloud_status=cloud_task_status(key)
    if cloud_status:
        return cloud_status,tr("Transfers")
    state=tasks.state(key)
    if state in ("running","waiting","cancelling"):
        return task_feedback.reader_caption(tasks.of(key),False)[0],tr("Transfers")
    if readable().get(key) or cloud.books.get(key, {}).get("editions") and cloud.verified:
        caption=tr("Ready")
    else:
        caption=tr("Download failed") if state=="failed" else tr("No file")
    return caption,caption

def show_tasks(removed=()):
    """Bring what shows tasks up to date: the count in the footer, the rows of their comics, the selected
    comic's details and the task list."""
    counts=task_counts()
    parts=[tr(text,count=counts[state]) for state,text in (("running","{count} running"),("waiting","{count} waiting"),
                                                           ("failed","{count} failed")) if counts[state]]
    summary=tr("Tasks: {summary}",summary=tr(", ").join(parts)) if parts else ""
    if cloud.pending:
        summary+=" · "+cloud.task["operation"]
        cloud.show_progress()
    task_summary.set(summary, tasks.rows, tasks.paused)
    library_check_button.configure(state="disabled" if library_check_reason() else "normal")
    # A retry or a cleared failure can bring a filtered-out row back. Progress ticks within
    # one category only update the caption, without rebuilding the whole catalog.
    keys={task["key"] for task in tasks.rows.values()}.union(removed)
    for key in keys-{None}:
        if search_mode.get()=="library" and key in filter_rows:
            caption,group=row_status(key)
            location,previous=filter_rows[key]
            if previous!=group:
                filter_rows[key]=(location,group)
                if status_filter.get() in (previous,group) or sort_column=="Status":
                    refresh(announce=False)
                    break
            if tree.exists(key):
                tree.set(key,"Status",caption)
        elif online_tab() and tree.exists("jm:"+key[2:]):
            tree.set("jm:"+key[2:],"Status",result_status(key))
    update_download_panel()
    task_list.refresh()

class TaskList:
    """The window that lists every task: what runs, what waits and what failed, with what can be done about
    each. It stays open beside the main window; closing it stops nothing."""

    UNFINISHED=("waiting","running","cancelling","failed")
    ORDER={"running":0,"cancelling":0,"failed":1,"waiting":2}

    def __init__(self):
        self.window=None
        theme.listeners.append(self.colors)

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def colors(self):
        """The colors of how tasks ended, for the rows and for the word below the list, in the appearance in use."""
        if not self.open():
            return
        for role in ("success","warning","error"):
            self.table.tag_configure(role,foreground=theme.color(role))
            self.detail.tag_configure(role,foreground=theme.color(role),font=self.result_font)

    def build(self):
        window=self.window=dialogs.Window(root)
        window.title(tr("Task list"))
        window.transient(root)
        dialogs.fit_saved_window(window, root, read_settings(library).get("task_window"),
                                 (theme.px(760),theme.px(470)), (theme.px(600),theme.px(340)))
        window.protocol("WM_DELETE_WINDOW",self.close)
        # Packed from the bottom first, so a short window shrinks the list and keeps the buttons.
        actions=ttk.Frame(window,padding=(12,0,12,12)); actions.pack(side="bottom",fill="x")
        detail=ttk.Frame(window,padding=(12,0,12,8)); detail.pack(side="bottom",fill="x")
        summary=ttk.Frame(window,padding=(12,0,12,6)); summary.pack(side="bottom",fill="x")
        # Shown only while a download runs, and only while waiting tasks are paused.
        self.progress=ttk.Frame(window,padding=(12,0,12,6))
        self.banner=ttk.Frame(window,padding=(12,10,12,0))
        self.frame=frame=ttk.Frame(window,padding=(12,12,12,8)); frame.pack(fill="both",expand=True)
        # The boxes come first on screen; they are the last column, so the other values keep their places.
        table=self.table=ttk.Treeview(frame,columns=("operation","item","status","check"),show="headings",selectmode="extended",
                                      displaycolumns=("check","operation","item","status"))
        for column,label,width,narrowest in (("operation",tr("Task"),120,80),("item",tr("Comic or file"),230,120),
                                             ("status",tr("Status"),320,160)):
            table.heading(column,text=label)
            table.column(column,width=width,minwidth=narrowest,stretch=column!="operation")
        self.boxes=Checkboxes(table)
        trade_column_widths(table,fixed=("check",))
        scrollbar=ttk.Scrollbar(frame,command=table.yview); table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right",fill="y"); table.pack(fill="both",expand=True)
        self.empty=ttk.Label(frame,text=tr("No tasks yet."),style="Empty.TLabel",padding=12)
        table.bind("<<TreeviewSelect>>",self.selected,add="+")
        table.bind("<Double-1>",self.go)
        table.bind("<Delete>",lambda _:self.remove_selected())
        # A status is often longer than its column: all of it shows while the pointer rests on it.
        dialogs.CellTips(table)
        self.paused=tk.StringVar(master=window)
        ttk.Button(self.banner,text=tr("Try again"),command=tasks.retry_failed).pack(side="right")
        # For checks that wait: go on without JMComic.
        self.screenshots_button=ttk.Button(self.banner,text=tr("Verify from screenshots only"),command=tasks.screenshots_only)
        WrapLabel(self.banner,420,textvariable=self.paused,foreground=theme.color("error"),justify="left").pack(side="left")
        self.running=tk.StringVar(master=window)
        ttk.Label(self.progress,textvariable=self.running).pack(side="left")
        self.bar=task_feedback.ProgressBar(self.progress)
        self.bar.pack(side="left",fill="x",expand=True,padx=(10,0))
        self.counts=tk.StringVar(master=window)
        ttk.Label(summary,textvariable=self.counts).pack(side="left")
        self.only_open=tk.BooleanVar(master=window,value=False)
        ttk.Checkbutton(summary,text=tr("Only unfinished and failed"),variable=self.only_open,command=self.refresh).pack(side="right")
        # The reason or the result of the selected task, as text that can be copied.
        self.detail=tk.Text(detail,height=3,wrap="word",relief="flat",borderwidth=0,highlightthickness=0,padx=0,pady=0,
                            font="TkDefaultFont",background=style.lookup("TFrame","background"),takefocus=False,state="disabled")
        self.detail.pack(fill="x")
        self.detail.bind("<Button-1>",lambda _:self.detail.focus_set(),add="+")
        self.result_font=tkfont.nametofont("TkDefaultFont").copy()
        self.result_font.configure(weight="bold")
        self.choices=ttk.Frame(detail); self.choices.pack(fill="x",pady=(4,0))
        self.choice_buttons=[ttk.Button(self.choices) for _ in range(3)]
        self.cancel_button=ttk.Button(actions,text=tr("Cancel selected"),command=self.cancel_selected)
        self.cancel_button.pack(side="left")
        self.retry_button=ttk.Button(actions,text=tr("Retry selected"),command=self.retry_selected)
        self.retry_button.pack(side="left",padx=6)
        # Any task that is over can leave the list, also one that failed.
        self.remove_button=ttk.Button(actions,text=tr("Remove selected"),command=self.remove_selected)
        self.remove_button.pack(side="left",padx=(0,6))
        self.clear_button=ttk.Button(actions,text=tr("Clear finished"),command=tasks.clear_finished)
        hint(self.cancel_button,why=lambda:tr("Tick a task that is running or waiting first."))
        hint(self.retry_button,why=lambda:tr("Tick a task that failed or was canceled first."))
        hint(self.remove_button,why=lambda:tr("Tick a task that is over first: one that finished, failed or was canceled."))
        hint(self.clear_button,why=lambda:tr("No task has finished or been canceled yet."))
        for button in self.choice_buttons:
            hint(button,why=waiting_reason)
        self.clear_button.pack(side="left")
        ttk.Button(actions,text=tr("Close"),command=self.close).pack(side="right")
        window.bind("<Escape>",lambda _:self.close())
        self.shown_detail=None
        self.colors()

    def remember(self):
        """Save on close and before a library switch, not on every mouse movement."""
        if not self.open():
            return
        try:
            window=self.window
            if not window.winfo_viewable() or window.state()!="normal":
                return
            if WINDOWING=="x11" and window.tk.getboolean(window.attributes("-zoomed")):
                return
            bounds=dict(x=window.winfo_x(),y=window.winfo_y(),width=window.winfo_width(),height=window.winfo_height())
            settings=read_settings(library)
            if settings.get("task_window")!=bounds:
                write_settings(library,{**settings,"task_window":bounds})
        except (OSError,tk.TclError):
            pass

    def close(self):
        if self.open():
            self.remember()
            self.window.destroy()
        self.window=None

    def show(self,task=None):
        """Only an explicit request opens or raises the window. Task updates call refresh()."""
        if not self.open():
            self.build()
        self.window.deiconify()
        self.window.lift()
        if task is not None and task["state"] not in self.UNFINISHED:
            self.only_open.set(False)
        self.refresh()
        if task is not None and self.table.exists(self.row(task)):
            row=self.row(task)
            self.table.selection_set(row)
            self.table.focus(row)
            self.table.see(row)
        self.table.focus_set()

    @staticmethod
    def row(task):
        return f"task{task['id']}"

    def listed(self):
        """The tasks to show: the running and the failed first, then the waiting, then the rest."""
        shown=[task for task in tasks.rows.values() if not self.only_open.get() or task["state"] in self.UNFINISHED]
        return sorted(shown,key=lambda task:(self.ORDER.get(task["state"],3),task["id"]))

    def chosen(self):
        return [tasks.rows[number] for number in (int(row[4:]) for row in self.table.selection()) if number in tasks.rows]

    def refresh(self):
        if not self.open():
            return
        table=self.table
        wanted=self.listed()
        positions={t["id"]:i for kind in tasks.KINDS for i,t in enumerate(tasks.waiting(kind),1)}
        rows=[self.row(task) for task in wanted]
        for row in set(table.get_children())-set(rows):
            table.delete(row)
        added=False
        for row,task in zip(rows,wanted):
            values=(task_operation(task),task_item(task),task_status(task,positions))
            # A task that is over has the color of how it ended; a ticked row has the colors of the selection.
            mark=(RESULTS[task["state"]][1],) if task["state"] in RESULTS else ()
            if not table.exists(row):
                table.insert("","end",iid=row,values=values,tags=mark)
                added=True
                continue
            if tuple(table.item(row,"values"))[:3]!=values:
                for column,value in zip(("operation","item","status"),values):
                    table.set(row,column,value)
            if tuple(table.item(row,"tags"))!=mark:
                table.item(row,tags=mark)
        if list(table.get_children())!=rows:
            table.set_children("",*rows)
        if added:
            self.boxes.fill()
        else:
            self.boxes.mark_heading()
        if rows:
            self.empty.place_forget()
        else:
            self.empty.place(in_=table,relx=0.5,rely=0.45,anchor="center")
        counts=task_counts()
        self.counts.set(" · ".join(tr(text,count=counts[state]) for state,text in (
            ("running","{count} running"),("waiting","{count} waiting"),("failed","{count} failed"),
            ("done","{count} finished"),("cancelled","{count} canceled")) if counts[state]))
        running=next((t for t in tasks.running.values() if t and t["state"]=="running" and
                      t.get("report") and (t["kind"]=="cloud" or t["report"]["step"] in ("details","chapter","pages","packing","upload"))),None)
        self.bar.show(running)
        if running is not None:
            self.running.set(f"{running['key']} · {task_feedback.with_percent(running,task_status(running))}")
            if not self.progress.winfo_manager():
                self.progress.pack(side="bottom",fill="x",before=self.frame)
        else:
            self.progress.pack_forget()
        held=[task for kind in ("download","verify") for task in tasks.waiting(kind) if not task["screenshots only"]]
        if tasks.paused and held:
            self.paused.set(tr("Waiting tasks do not start: {reason}",reason=tasks.paused))
            if not self.banner.winfo_manager():
                self.banner.pack(side="top",fill="x",before=self.frame)
            if any(task["kind"]=="verify" for task in held):
                self.screenshots_button.pack(side="right",padx=6)
            else:
                self.screenshots_button.pack_forget()
        else:
            self.banner.pack_forget()
        self.selected()

    def selected(self,_=None):
        """Show the selected task's reason or result with its actions, and say which buttons apply."""
        chosen=self.chosen()
        text,choices="",[]
        if len(chosen)==1:
            text,choices=task_explanation(chosen[0]),task_choices(chosen[0])
        elif chosen:
            text=tr("{count} tasks selected",count=len(chosen))
        if text!=self.shown_detail:
            self.shown_detail=text
            self.detail.configure(state="normal")
            self.detail.delete("1.0","end")
            self.detail.insert("end",text)
            if len(chosen)==1 and chosen[0]["state"] in RESULTS:
                # The second line is the status: its first word says how the task ended, in its color.
                word,role=RESULTS[chosen[0]["state"]]
                self.detail.tag_add(role,"2.0",f"2.{len(tr(word))}")
            self.detail.configure(state="disabled")
        offer(self.choices,self.choice_buttons,choices,across=True)
        for button,(label,_) in zip(self.choice_buttons,choices):
            button.configure(state="disabled" if label not in (tr("Cancel this download"),tr("Test connection…"))
                             and (switch_pending or tasks.stopping) else "normal")
        self.cancel_button.configure(state="normal" if any(task["state"] in ("waiting","running") for task in chosen) else "disabled")
        self.retry_button.configure(state="normal" if any(self.can_retry(task) for task in chosen)
                                    and not (switch_pending or tasks.stopping) else "disabled")
        self.remove_button.configure(state="normal" if any(task["state"] in RESULTS for task in chosen) else "disabled")
        self.clear_button.configure(state="normal" if any(task["state"] in ("done","cancelled") for task in tasks.rows.values())
                                    else "disabled")

    @staticmethod
    def can_retry(task):
        return task["state"] in ("failed","cancelled") and (task["kind"]!="problem" or task["retry"] is not None)

    def cancel_selected(self):
        for task in self.chosen():
            if task["state"] in ("waiting","running"):
                tasks.cancel(task)

    def retry_selected(self):
        for task in self.chosen():
            if self.can_retry(task):
                tasks.retry(task)

    def remove_selected(self):
        """Take the ticked tasks that are over off the list."""
        tasks.remove(self.chosen())

    def go(self,event):
        """A double click on a task goes to its comic in the main list."""
        row=self.table.identify_row(event.y)
        task=tasks.rows.get(int(row[4:])) if row else None
        key=task["key"] if task else None
        if not key or self.table.column(self.table.identify_column(event.x),"id")=="check":
            return
        if in_library(key):
            go_to_library(key)
        elif online_tab() and tree.exists("jm:"+key[2:]):
            tree.selection_set("jm:"+key[2:])
            tree.see("jm:"+key[2:])
        root.lift()

task_list=TaskList()

def finish_tasks(then):
    """Before quitting or switching: offer to cancel the tasks of this library, wait for the running ones to
    stop, then run then(). Returns False when the user keeps them, or is already waiting."""
    if tasks.stopping:
        return False
    unfinished=[task for task in tasks.rows.values() if task["state"] in ("waiting","running","cancelling")]
    if not unfinished:
        then()
        return True
    if not messagebox.askyesno(tr("Tasks in progress"),tr("{count} tasks are still running or waiting. Cancel them and continue?",
                                                           count=len(unfinished)),parent=root,default="no"):
        return False
    tasks.stopping=True
    tasks.cancel_all()
    say(tr("Canceling…"))
    started=time.monotonic()
    def wait():
        # A request that does not come back is not waited for: what it leaves in the library's temporary
        # folder is removed the next time the library opens.
        if (tasks.workers or cloud.pending) and time.monotonic()-started<3:
            root.after(100,wait)
            return
        tasks.stopping=False
        then()
    wait()
    return True

def import_zip_for(key):
    """Import a ZIP as an edition of key, through the Import preview."""
    path=filedialog.askopenfilename(parent=root,title=tr("Choose the ZIP of {key}",key=key),filetypes=[("ZIP","*.zip")])
    if path:
        preview.add([path],key=key)

def library_transfer(key):
    """An R2 save is a download too. Opening a temporary cloud reader is not."""
    active = tasks.running["cloud"]
    latest = tasks.of(key, "cloud")
    download = tasks.of(key)
    candidates = [task for task in (active, latest) if task and task["key"] == key
                  and task.get("save_to_device") and task["target"] == cloud.identifier]
    if download:
        candidates.append(download)
    for task in candidates:
        if task["state"] in ("waiting", "running", "cancelling"):
            return task
    return max(candidates, key=lambda task: task["id"], default=None)


def selection_for(key, editions=None):
    editions = readable_editions(key) if editions is None else editions
    transfer = library_transfer(key)
    return Selection(
        key=key, listed=bool(db.execute("SELECT 1 FROM books WHERE id=?", (key,)).fetchone()),
        local=frozenset(row[0] for row in editions), position=editions[0][3] if editions else 0,
        remote=frozenset(cloud.books.get(key, {}).get("editions", {})) if cloud.identifier else frozenset(),
        connection=cloud.identifier, verified=bool(cloud.identifier and cloud.verified and cloud.store and not cloud.pending),
        writable=cloud.writable, missing=not editions and has_edition(key),
        transfer=transfer["state"] if transfer else "", reviews=len(ocr_reviews.get(key, (None, {}))[1]))


def offer_online(key, confirm):
    if confirm:
        title, prompt = selection_for(key, []).online_prompt()
        if not dialogs.confirm_action(root, title, prompt, tr("Read online"), primary=True):
            return
    read_online(key[2:])


def readable_editions(key):
    """Local ZIPs for the reader, most recently read first."""
    rows=db.execute("SELECT hash,path,pages,position FROM editions WHERE id=? ORDER BY read_at DESC,rowid DESC",(key,))
    return [row for row in rows if library_file(library,row[1]).is_file()]

def read(key=None, *, confirm_online=False):
    """Only keyboard/double-click activation in My Library asks before going online."""
    key = key or current()
    if not key or import_running or switch_pending:
        return
    editions = readable_editions(key)
    if not editions:
        if readable().get(key):
            forget_readable()
            refresh(announce=False)
        return offer_online(key, confirm_online)
    idx = 1
    if len(editions) > 1:
        choices = []
        for i, (digest, path, pages, position) in enumerate(editions, 1):
            label = tr("{number}. {edition} · {pages} pages", number=i, edition=edition_label(path, digest),
                       pages=len(json.loads(pages)))
            if position:
                label += " · " + tr("Continue · page {page}", page=position + 1)
            choices.append(label)
        idx = ask_number(root, tr("Choose edition"), "\n".join(choices), 1, len(editions), 1)
        if not idx:
            return
    path = library_file(library, editions[idx-1][1])
    if not path.is_file():
        forget_readable()
        refresh(announce=False)
        return offer_online(key, confirm_online)
    fingerprint,_,names,pos=editions[idx-1]
    edition=(key,fingerprint)
    if edition in readers:
        readers[edition].lift()
        readers[edition].focus_force()
        return
    names=json.loads(names)
    if not names:
        messagebox.showerror(tr("No pages"), tr("Reimport this archive to rebuild its page list."), parent=root)
        return
    if not pos and key[2:] in online_positions:
        # Read online before it was in the library: go on from the page that reading reached.
        pos=online_positions.pop(key[2:])
    open_reader(LibraryVolume(key,fingerprint,path,names,pos))

def chapter_name(number,label):
    """How the reader names chapter number, counted from 1: by its own name, or by its number when it has none
    or its name is a number. A name that does not show the number gets it in front."""
    label=str(label or "").strip()
    if not label or label.isdigit():
        return tr("Chapter {number}",number=int(label) if label else number)
    return label if number in map(int,re.findall(r"\d+",label)) else f"{number}. {label}"

class LibraryVolume:
    """An edition in the library as the reader sees it: its pages come out of the ZIP."""
    online=False
    complete=True

    def __init__(self,key,fingerprint,path,names,position):
        self.key,self.fingerprint,self.path,self.names=key,fingerprint,path,names
        self.id=(key,fingerprint)
        self.title=book(key).get("Clean title") or key
        self.total=len(names)
        self.start=self.saved=max(0,min(position or 0,self.total-1))
        # The folders of the ZIP are its chapters: a download from JMComic has one for each.
        self.sections=[(chapter_name(number,label),first,count) for number,(label,first,count) in enumerate(chapters_of(names),1)]

    def chapters(self):
        """The chapters as (name, index of the first page, number of pages); [] for a comic that has none."""
        return self.sections

    def page(self,index,size,with_dimensions):
        """A future of page index, from 0, as a picture of at most size; with the page's own dimensions when asked."""
        return pool.submit(page_image,self.path,self.names[index],size,with_dimensions,True)

    def moved(self,position):
        """Reading reached position: saved with the edition, and with it when the comic was last read."""
        if position==self.saved:
            return
        with db:
            db.execute("UPDATE editions SET position=?, read_at=? WHERE id=? AND hash=?",(position,timestamp(),self.key,self.fingerprint))
        self.saved=position
        if self.key in sort_data:
            sort_data[self.key]["read"]=db.execute("SELECT max(read_at) FROM editions WHERE id=?",(self.key,)).fetchone()[0]
            if sort_column=="read":
                sort_catalog()

    def closed(self):
        if current()==self.key:
            detail()

# Reading a JM comic without downloading it. Where reading stopped is kept by JM number for this run only: a
# comic that is not in the library has nowhere to keep it.
online_positions={}
online_opening=set()
online_volumes=set()
# Pages fetched ahead of the one being read.
PAGES_AHEAD=3


cloud_volumes = set()


class CloudVolume(LibraryVolume):
    """A checked temporary ZIP. Its reading position belongs to this device and this edition."""
    def __init__(self, key, digest, path, pages, identity, metadata, manifest):
        self.metadata, self.manifest = metadata, manifest
        db.execute("CREATE TABLE IF NOT EXISTS r2_reading(connection TEXT,id TEXT,hash TEXT,position INTEGER,PRIMARY KEY(connection,id,hash))")
        self.connection = cloud.identifier
        row = db.execute("SELECT position FROM r2_reading WHERE connection=? AND id=? AND hash=?",
                         (self.connection, key, digest)).fetchone()
        super().__init__(key, digest, path, pages, row[0] if row else 0)
        self.title += " · " + tr("Read from cloud")
        self.id = identity
        self.jobs = []
        cloud_volumes.add(self)

    def page(self, index, size, with_dimensions):
        job = super().page(index, size, with_dimensions)
        self.jobs = [f for f in self.jobs if not f.done()]
        self.jobs.append(job)
        return job
    def moved(self, position):
        if position != self.saved:
            with db:
                db.execute("INSERT OR REPLACE INTO r2_reading VALUES(?,?,?,?)",
                           (self.connection, self.key, self.fingerprint, position))
            self.saved = position
    def closed(self):
        cloud_volumes.discard(self)
        def clean(_=None):
            if all(f.done() for f in self.jobs):
                self.path.unlink(missing_ok=True)
        for job in self.jobs:
            job.add_done_callback(clean)
        clean()


class PageError(Exception):
    """A page that cannot be shown. Its text is for the reader's window."""

def page_problem(error):
    """Why a page or a page list read online did not come, in a few words."""
    if isinstance(error,jm_source.Unreachable) and error.no_response:
        return tr("The site did not respond")
    if isinstance(error,jm_source.JmError):
        return jm_message(error)
    return str(error)

class OnlineVolume:
    """A JMComic comic read without downloading it. Its pages are fetched as they are needed, and a few
    ahead, into a folder of the library's temporary folder that goes when the reader closes. Nothing is
    added to the library.

    The chapters follow one another as one comic. lengths are the page counts of the chapters known when
    the reader opens, the first one at least; the others are read in the background, each adding its
    pages to total, until complete."""
    online=True
    # Chapters whose page lists are read at the same time.
    COUNTERS=3

    def __init__(self,number,reading,lengths):
        self.number,self.reading=number,reading
        self.key="JM"+number
        self.id=("online",number)
        title=reading.details.get("title","")
        self.title=tr("{title} · reading online",title=clean_title(title) or title or self.key)
        self.lengths=list(lengths)
        self.titles=list(getattr(reading,"titles",None) or [])
        self.total=sum(self.lengths)
        self.complete=len(self.lengths)>=reading.chapters
        # Why the chapters not counted yet could not be, when that is so.
        self.problem=""
        self.counting=False
        self.start=max(0,min(online_positions.get(number,0),self.total-1))
        self.folder=Path(tempfile.mkdtemp(prefix=f"reading-{number}-",dir=temp_dir))
        self.pool=ThreadPoolExecutor(max_workers=3)
        self.lock=threading.Lock()
        self.pages={}
        self.shut=False
        online_volumes.add(self)
        self.count()

    def count(self):
        """Read the page lists of the chapters not counted yet in the background, from the first of them on and
        a few at a time. A chapter's pages count once every chapter before it is counted, because the pages
        are numbered through the whole comic."""
        if self.counting or self.shut or len(self.lengths)>=self.reading.chapters:
            return
        self.counting,self.problem=True,""
        waiting=iter(range(len(self.lengths),self.reading.chapters))
        found={}
        running=[min(self.COUNTERS,self.reading.chapters-len(self.lengths))]
        def work():
            try:
                while not self.shut and not self.problem:
                    with self.lock:
                        chapter=next(waiting,None)
                    if chapter is None:
                        break
                    length=self.reading.pages(chapter)
                    with self.lock:
                        found[chapter]=length
                        while len(self.lengths) in found:
                            self.lengths.append(found.pop(len(self.lengths)))
            except Exception as error:
                self.problem=page_problem(error)
            finally:
                with self.lock:
                    running[0]-=1
                    if not running[0]:
                        self.counting=False
        for _ in range(running[0]):
            threading.Thread(target=work,daemon=True).start()

    def chapters(self):
        """The chapters as (name, index of the first page, number of pages); [] for a comic that has only one.
        The number of pages is None until the chapter is counted, and the first page is None until every
        chapter before it is."""
        with self.lock:
            lengths=list(self.lengths)
        found,first=[],0
        for number in range(self.reading.chapters):
            count=lengths[number] if number<len(lengths) else None
            found.append((chapter_name(number+1,self.titles[number] if number<len(self.titles) else ""),first,count))
            first=first+count if first is not None and count is not None else None
        return found if len(found)>1 else []

    def poll(self):
        """For the reader, now and then: True when more pages have become known since it last asked."""
        with self.lock:
            total,complete=sum(self.lengths),len(self.lengths)>=self.reading.chapters
        changed=(total,complete)!=(self.total,self.complete)
        self.total,self.complete=total,complete
        return changed

    def where(self,index):
        """Page index of the comic as (chapter, page of that chapter)."""
        with self.lock:
            lengths=list(self.lengths)
        for chapter,length in enumerate(lengths):
            if index<length:
                return chapter,index
            index-=length
        raise IndexError(index)

    def file(self,index,quiet=False):
        """The file of page index, fetched if it is not there. The first thread to ask fetches; others wait
        for it. A page that failed stays failed until retry(), except when only fetching ahead failed."""
        with self.lock:
            state=self.pages.get(index)
            if state is not None and not quiet and state["quiet"] and state["ready"].is_set() and state["error"] is not None:
                # It failed while it was fetched ahead; now it is wanted, it gets a try of its own.
                state=None
            mine=state is None
            if mine:
                state=self.pages[index]={"ready":threading.Event(),"path":None,"error":None,"quiet":quiet}
        if mine:
            try:
                if self.shut:
                    raise jm_source.Cancelled("the reader closed")
                chapter,page=self.where(index)
                state["path"]=self.reading.fetch(chapter,page,self.folder)
            except Exception as error:
                state["error"]=error
            finally:
                state["ready"].set()
        else:
            state["ready"].wait()
        if state["error"] is not None:
            raise state["error"]
        return state["path"]

    def ahead(self,index):
        """Fetch the pages that reading reaches after index, so that they are there when it does."""
        for later in range(index+1,min(index+1+PAGES_AHEAD,self.total)):
            with self.lock:
                known=later in self.pages
            if not known and not self.shut:
                self.pool.submit(self.quietly,later)

    def quietly(self,index):
        try:
            self.file(index,quiet=True)
        except Exception:
            # It says so when reading gets there.
            pass

    def picture(self,index,size,with_dimensions):
        try:
            return file_image(self.file(index),size,with_dimensions,True)
        except Exception as error:
            raise PageError(page_problem(error)) from error

    def page(self,index,size,with_dimensions):
        self.ahead(index)
        return self.pool.submit(self.picture,index,size,with_dimensions)

    def retry(self,index):
        """Forget that page index failed, so that it is fetched again when it is next asked for."""
        with self.lock:
            state=self.pages.get(index)
            if state is not None and state["ready"].is_set() and state["error"] is not None:
                del self.pages[index]

    def moved(self,position):
        online_positions[self.number]=position

    def closed(self):
        """The reader closed: stop fetching, and delete the pages once the fetches under way have ended."""
        self.shut=True
        online_volumes.discard(self)
        self.pool.shutdown(wait=False,cancel_futures=True)
        threading.Thread(target=self.discard,daemon=True).start()
        selection=tree.selection()
        if len(selection)==1 and selection[0] in (self.key,"jm:"+self.number):
            detail()

    def discard(self):
        self.pool.shutdown(wait=True)
        shutil.rmtree(self.folder,ignore_errors=True)



def import_bucket_archives():
    store, generation = cloud.store, cloud.generation
    if not store or not cloud.writable:
        if cloud.pending:
            cloud.view_task(cloud.task)
        else:
            cloud.report(tr("Connect with cloud write access to upload."))
        return
    cloud.report(tr("Looking for ZIPs in the selected bucket folder…"))
    def scan():
        result = []
        for obj in store.objects(""):
            relative = obj["Key"][len(store.prefix):]
            if relative.lower().endswith(".zip") and not relative.startswith(("files/", "books/", "probes/")):
                result.append(obj["Key"])
        return result
    def preview_rows(paths, error):
        if generation != cloud.generation:
            return
        if error or not paths:
            cloud.report(str(error) if error else tr("No ZIPs found in this bucket folder."))
            return
        window = dialogs.Window(root)
        window.title(tr("Import existing bucket ZIPs…"))
        window.transient(cloud.window or root)
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        listing = tk.Listbox(frame, selectmode="extended", width=65, height=12, exportselection=False)
        listing.pack(fill="both", expand=True)
        for path in paths:
            listing.insert("end", path)
        def submit():
            if generation != cloud.generation:
                window.destroy()
                return
            chosen = []
            for i in listing.curselection():
                obj = paths[i]
                found = re.search(r"(?i)JM([0-9]+)", Path(obj).stem)
                key = canon(found[0]) if found else canon(Path(obj).stem)
                if not key:
                    value = ask_text(window, tr("Confirm JM number"), tr("Which JM number is this ZIP?\n{name}", name=obj))
                    if not value:
                        return
                    key = canon(value)
                    if not key:
                        messagebox.showerror(tr("Confirm JM number"), tr("A JM number is digits only, such as 350234 or JM350234."), parent=window)
                        return
                chosen.append((obj,key,public_fields(book(key))))
            window.destroy()
            for obj,key,meta in chosen:
                def work(remote, folder, check, progress, obj=obj, key=key, meta=meta):
                    staging = folder / "archive.zip"
                    with staging.open("wb") as target:
                        digest, _ = remote.stream(obj, target, check, progress)
                    pages = index_zip(staging)
                    return remote.publish(key,staging,digest,Path(obj).name,meta,cloud_cover(staging,pages),check,progress=progress)
                tasks.cloud_job(key,tr("Import existing bucket ZIPs…"),work,lambda doc,k=key:cloud.updated(k,doc))
        ttk.Button(frame,text=tr("Select all"),command=lambda:listing.selection_set(0,"end")).pack(side="left")
        ttk.Button(frame,text=tr("Import selected"),command=submit).pack(side="right")
    cloud.background(scan,preview_rows)


def cloud_location(key, *, listed=None):
    readable()
    local = availability["hashes"].get(key, set())
    doc = cloud.books.get(key, {})
    # Library rows are already known to be listed. Only online results need a separate lookup.
    if listed is None:
        listed = in_library(key)
    return r2_library.location(local, set(doc.get("editions", {})), listed, cloud.identifier, cloud.verified)


def public_fields(meta):
    # Personal notes, reader progress, paths, credentials and the JM login stay on the device.
    return {k: v for k, v in meta.items() if k in HEAD and k not in ("Notes", "Cover", "JM number") and v}


def cloud_cover(path, pages):
    try:
        return base64.b64encode(cover_jpeg(page_image(path, pages[0], (240, 320)))).decode("ascii")
    except (OSError, ValueError, zipfile.BadZipFile, IndexError):
        return ""


def publish_entries(store, key, entries, meta, cover, check, progress):
    """In a cloud task: publish the local editions of key in entries, (path, digest, pages, manifest, label), with
    meta and cover, the comic's cover file or None. Returns the book as the cloud has it then."""
    doc = None
    picture = None
    for path, digest, pages, manifest, label in entries:
        check()
        if file_digest(path, check) != digest:
            raise ValueError(tr("The ZIP changed. Select it again."))
        if not picture:
            if cover and cover.is_file():
                with Image.open(cover) as image:
                    picture = base64.b64encode(cover_jpeg(image)).decode("ascii")
            else:
                picture = cloud_cover(path, pages)
        doc = store.publish(key, path, digest, label, meta, picture, check, manifest=manifest, progress=progress)
    return doc


def local_entries(key):
    """The editions of key whose ZIPs are here, as publish_entries takes them."""
    return [(e.path, e.fingerprint, e.pages, e.manifest, edition_label(str(e.path), e.fingerprint))
            for e in library_sync.editions_for(db, library, key) if e.path.is_file()]


def upload_files(key, entries, meta, *, done=None, failed=None):
    if not cloud.store or not cloud.writable:
        raise ValueError(tr("Connect with cloud write access to upload."))
    cover = current_cover(db, library, key)
    def work(store, folder, check, progress):
        return publish_entries(store, key, entries, meta, cover, check, progress)
    def finish(doc):
        cloud.updated(key, doc)
        if done:
            done()
    return tasks.cloud_job(key, tr("Upload to cloud"), work, finish, failed)


def upload_selected(keys):
    if not cloud.writable:
        cloud.show()
        return
    for key in keys:
        entries = local_entries(key)
        if entries:
            upload_files(key, entries, public_fields(book(key)))


def choose_cloud_edition(doc):
    versions = list(doc["editions"].items())
    if len(versions) == 1:
        return versions[0]
    if versions:
        choices = "\n".join(f"{i}. {e['name']} · {h[:10]}" for i, (h, e) in enumerate(versions, 1))
        number = ask_number(root, tr("Choose edition"), choices, 1, len(versions), 1)
        if number:
            return versions[number-1]
    return None


def receive_cloud(key, doc, *, reading=False, edition=None, batch=False):
    selected = edition or choose_cloud_edition(doc)
    if not selected:
        return
    digest, item = selected
    identity = ("r2:" + cloud.identifier + ":" + key, digest)
    if reading and identity in readers:
        readers[identity].lift()
        return
    def work(store, folder, check, progress):
        path = folder / "book.zip"
        store.fetch(key, digest, item, path, check, progress)
        return path, index_zip(path)
    def finish(result):
        path, pages = result
        if reading:
            if identity in readers:
                readers[identity].lift()
                return
            fd, filename = tempfile.mkstemp(suffix=".zip", dir=temp_dir, prefix="reading-r2-")
            os.close(fd)
            target = Path(filename)
            path.replace(target)
            try:
                open_reader(CloudVolume(key, digest, target, pages, identity, doc["meta"], item.get("manifest")))
            except Exception:
                target.unlink(missing_ok=True)
                raise
        else:
            apply_import(path, (pages, digest), confirmed=key, details=doc["meta"], manifest=item.get("manifest"))
    def failure(error):
        if reading and not isinstance(error, jm_source.Cancelled) and not tasks.stopping:
            cloud_read_error(key, error)
    tasks.cloud_job(key, tr("Read from cloud") if reading else tr("Save to this device"), work, finish, failure,
                    save_to_device=not reading, batch=batch)



def resolve_editions():
    key = current()
    if not key or tasks.pending(key):
        return
    selection = selection_for(key)
    if not selection.mismatch:
        return
    choice = choose_editions(root, selection)
    if not choice:
        return
    if current() != key or selection_for(key) != selection or tasks.pending(key):
        say(tr("The selection changed. Check the comic and try again."), "stopped")
        return
    if choice == "cloud":
        use_cloud_editions([key])
    elif choice == "local" and selection.can_write:
        use_local_editions([key])


# When this computer and the cloud have different editions of a comic, one side can be made the same as the other.
# Nothing is taken away before the other side has what it lacked: first the missing editions are copied over, then
# the ones the other side does not have are removed.

def edition_sets(key):
    """The editions of key, by digest: those whose ZIPs are on this computer, and those in the cloud."""
    readable()
    return set(availability["hashes"].get(key, set())), set(cloud.books.get(key, {}).get("editions", {}))


def editions_differ(key):
    """Whether this computer and the cloud both have editions of key, but not the same ones."""
    local, remote = edition_sets(key)
    return bool(cloud.verified and local and remote and local != remote)


def confirm_replacement(title, question, consequences):
    return messagebox.askyesno(title, question + "\n\n" + consequences, parent=root, default="no")


def say_replacements(queued, skipped):
    if skipped:
        say(tr("Started for {count} comics · {skipped} skipped: a task of theirs is still running, or an edition to remove is open",
               count=queued, skipped=", ".join(skipped)), "stopped")
    elif queued > 1:
        say(tr("Started for {count} comics · see the task list", count=queued))


def use_cloud_editions(keys):
    """Make the editions on this computer those of the cloud, for each of keys whose editions differ: the cloud's
    editions that are not here are downloaded, then the ones here that the cloud does not have go to Recently
    Deleted. A task each."""
    keys = [key for key in keys if editions_differ(key)]
    if not keys or not cloud.store:
        return
    if not confirm_replacement(tr("Replace local with cloud editions"),
                               tr("Replace the editions of {key} on this computer with the cloud's?", key=keys[0]) if len(keys) == 1
                               else tr("Replace the editions of {count} comics on this computer with the cloud's?", count=len(keys)),
                               tr("The cloud's editions that are not on this computer are downloaded first. Then the "
                                  "editions on this computer that the cloud does not have go to Recently Deleted, where "
                                  "they can be restored with their reading position.")):
        return
    skipped = []
    for key in keys:
        local, remote = edition_sets(key)
        extra = local - remote
        if tasks.pending(key) or any((key, digest) in readers for digest in extra):
            skipped.append(key)
            continue
        replace_local_editions(key, local, extra)
    say_replacements(len(keys) - len(skipped), skipped)


def replace_local_editions(key, local, extra):
    """The task of use_cloud_editions for key: local are the digests of its editions here, extra the ones of them
    the cloud did not have when this was asked for."""
    def work(store, folder, check, progress):
        doc, _ = store.record(key)
        if not r2_library.has_book(doc):
            raise ValueError(tr("The cloud no longer has {key}.", key=key))
        fetched = []
        for digest, edition in doc["editions"].items():
            if digest in local:
                continue
            path = folder / (digest + ".zip")
            store.fetch(key, digest, edition, path, check, progress)
            fetched.append((path, digest, index_zip(path), edition.get("manifest")))
        return doc, fetched

    def done(result):
        doc, fetched = result
        for path, digest, pages, manifest in fetched:
            apply_import(path, (pages, digest), confirmed=key, details=doc["meta"], manifest=manifest)
        # Only now that the cloud's editions are here do the others go; one opened meanwhile stays.
        for digest in extra - set(doc["editions"]):
            if (key, digest) not in readers:
                trash_file(db, library, key, fingerprint=digest)
        cloud.updated(key, doc)
        say(tr("{key} on this computer now has the cloud's editions", key=key), "ok")

    tasks.cloud_job(key, tr("Replace local with cloud editions"), work, done)


def use_local_editions(keys):
    """Make the cloud's editions those of this computer, for each of keys whose editions differ: the editions here
    that the cloud does not have are uploaded, then the cloud's that are not here are deleted from R2, for everyone
    who uses the bucket. A task each."""
    keys = [key for key in keys if editions_differ(key)]
    if not keys or not cloud.writable:
        return
    if not confirm_replacement(tr("Replace cloud with local editions"),
                               tr("Replace the cloud's editions of {key} with the ones on this computer?", key=keys[0]) if len(keys) == 1
                               else tr("Replace the cloud's editions of {count} comics with the ones on this computer?", count=len(keys)),
                               tr("The editions on this computer that the cloud does not have are uploaded first. Then the "
                                  "cloud's editions that are not on this computer are deleted from R2, for everyone who "
                                  "uses this bucket. This cannot be undone.")):
        return
    skipped = []
    for key in keys:
        if tasks.pending(key):
            skipped.append(key)
            continue
        local, remote = edition_sets(key)
        replace_cloud_editions(key, local_entries(key), remote - local)
    say_replacements(len(keys) - len(skipped), skipped)


def replace_cloud_editions(key, entries, extra):
    """The task of use_local_editions for key: entries are its editions here, as publish_entries takes them, and
    extra the digests of the cloud's editions that were not here when this was asked for."""
    meta = public_fields(book(key))
    cover = current_cover(db, library, key)
    mine = {entry[1] for entry in entries}

    def work(store, folder, check, progress):
        doc, _ = store.record(key)
        present = set(doc["editions"]) if r2_library.has_book(doc) else set()
        publish_entries(store, key, [entry for entry in entries if entry[1] not in present], meta, cover, check, progress)
        doc, _ = store.record(key)
        # Only what was seen is deleted: an edition another device added meanwhile stops this.
        left = set(doc["editions"]) - mine
        if left != extra:
            raise r2_library.Conflict()
        check()
        if left:
            doc = store.retire(key, left)
        # A JM edition carries its page list in the cloud too, which one edition of a book can have; the one
        # deleted may have had it.
        for path, digest, pages, manifest, label in entries:
            if manifest and not doc["editions"].get(digest, {}).get("manifest"):
                doc = store.publish(key, path, digest, label, meta, "", check, manifest=manifest)
        return doc

    def done(doc):
        cloud.updated(key, doc)
        say(tr("The cloud now has the editions of {key} that are on this computer", key=key), "ok")

    tasks.cloud_job(key, tr("Replace cloud with local editions"), work, done)


def cloud_read_error(key, error):
    choice = r2_ui.choose_action(root, tr("Could not read from R2"),
                                 (("retry", tr("Retry R2")), ("jm", tr("Read from JMComic"))), str(error))
    if choice == "retry":
        if cloud.store:
            read_online(key[2:])
        elif cloud.identifier:
            cloud.connect(cloud.identifier, after=lambda: read_online(key[2:]))
    elif choice == "jm":
        read_jm_online(key[2:])


def read_online(number):
    key = "JM" + str(number)
    cloud.resolve_online(key, lambda doc: receive_cloud(key,doc,reading=True), lambda: read_jm_online(number),
                         lambda error: cloud_read_error(key,error), lambda: not switch_pending and not tasks.stopping)

def read_jm_online(number):
    """Open the reader on JM comic number without downloading it. The comic's details and its first page
    list are read first; what goes wrong then is said in a dialog, and no reader opens."""
    number=str(number)
    if ("online",number) in readers:
        readers[("online",number)].lift()
        readers[("online",number)].focus_force()
        return
    if number in online_opening or switch_pending:
        return
    if connection["probed_session"] is not JM:
        if JM not in pending_jm_reads:
            check_jm_connection(at_startup=False)
        waiting = pending_jm_reads[JM]
        if number not in waiting:
            waiting.append(number)
            say(tr("Connecting to JMComic…"))
        return
    key="JM"+number
    online_opening.add(number)
    say(tr("Opening {key} to read online…",key=key))
    session,reached=JM,online_positions.get(number,0)
    def work():
        reading=session.open_comic(number)
        # As many chapters as it takes to go on where reading stopped; the others are counted while reading.
        lengths=[reading.pages(0)]
        while sum(lengths)<=reached and len(lengths)<reading.chapters:
            lengths.append(reading.pages(len(lengths)))
        return reading,lengths
    future=jm_call(work)
    def finish():
        if not future.done():
            root.after(100,finish)
            return
        jm_futures.discard(future)
        online_opening.discard(number)
        try:
            reading,lengths=future.result()
        except jm_source.NoPages:
            # The page list of the first chapter was asked for again, and of every server, and stayed empty.
            say(tr("Could not open {key} to read online",key=key),"failed")
            if messagebox.askretrycancel(tr("Could not read online"),
                                         tr("JMComic returned an empty page list for {key}. Try again?",key=key),parent=root):
                read_jm_online(number)
            return
        except Exception as error:
            if session is JM and isinstance(error,jm_source.Unreachable):
                connection["probed_session"] = None
            say(tr("Could not open {key} to read online",key=key),"failed")
            if isinstance(error,jm_source.NotFound) and not JM.user:
                # It may be a comic that only accounts may see.
                if messagebox.askyesno(tr("Could not read online"),f"{key}\n\n{jm_message(error)}\n\n"+
                                       tr("Log in to JMComic and try again?"),parent=root):
                    log_in(then=lambda:read_jm_online(number))
            else:
                messagebox.showerror(tr("Could not read online"),f"{key}\n\n{page_problem(error)}",parent=root)
            return
        say(tr("Reading {key} online. It is not in your library.",key=key))
        open_reader(OnlineVolume(number,reading,lengths))
    root.after(100,finish)

def open_reader(volume):
    """Open the reading window on volume, a LibraryVolume or an OnlineVolume."""
    pos=volume.start
    win=dialogs.Window(root)
    readers[volume.id]=win
    # Upright like a page; a screen that is not as tall gets its own height.
    fit_window(win,1050,1680)
    win.title(volume.title)
    palette=ttk.Style(win)
    palette.configure("Reader.TFrame",background=theme.color("reader"))
    palette.configure("Reader.TLabel",background=theme.color("reader"),foreground=theme.color("reader_text"))
    palette.configure("ReaderHint.TLabel",background=theme.color("reader"),foreground=theme.color("error"))
    palette.configure("Reader.TRadiobutton",background=theme.color("reader"),foreground=theme.color("reader_choice"),padding=3)
    palette.configure("Reader.TButton",padding=(9,4))
    bar=ttk.Frame(win,style="Reader.TFrame",padding=(12,7)); bar.pack(fill="x")
    # A row of its own for a comic that has chapters: choose one, step through them, go to a page of one.
    sections=volume.chapters()
    divided=len(sections)>1
    chapter_bar=ttk.Frame(win,style="Reader.TFrame",padding=(12,0,12,7))
    if divided:
        chapter_bar.pack(fill="x")
    tools_bar=ttk.Frame(win,style="Reader.TFrame",padding=(12,4,12,8)); tools_bar.pack(fill="x")
    win.minsize(min(650,root.winfo_screenwidth()-30),320)
    frame=ttk.Frame(win)
    frame.pack(fill="both",expand=True)
    frame.rowconfigure(0,weight=1)
    frame.columnconfigure(0,weight=1)
    viewport=tk.Canvas(frame,bg="#151b1b",highlightthickness=0,yscrollincrement=1)
    viewport.grid(row=0,column=0,sticky="nsew")
    mode=tk.StringVar(master=win,value="single")
    active={}
    render_job=None
    poll_job=None
    photo=None
    wheel_remainder=0
    swipe={"total":0,"last":0.0,"done":False}
    levels=(0.5,0.75,1.0,1.25,1.5,2.0,2.5)
    zoom=1.0
    fullscreen=False
    press_point=None
    dragged=False
    retried=False
    watch_job=None
    # A chapter chosen while reading online whose first page is not known yet (see go_to_chapter).
    awaited=None

    def typing(box):
        try:
            return win.focus_get() is box
        except (KeyError,tk.TclError):
            return False

    def typing_page():
        return typing(page_entry)

    def chapter_of(page):
        """The chapter page is in as (its number from 0, its first page, its number of pages), or None."""
        for number,(_,first,count) in enumerate(sections):
            if first is not None and count is not None and first<=page<first+count:
                return number,first,count
        return None

    def update_controls():
        # Leave the page box alone while the user is typing a page number into it.
        if not typing_page():
            page_entry.delete(0,"end")
            page_entry.insert(0,str(pos+1))
        for button in (first_button,previous):
            button.configure(state="normal" if pos else "disabled")
        for button in (following,last_button):
            button.configure(state="normal" if pos+1<volume.total else "disabled")
        if not divided:
            return
        here=chapter_of(pos)
        if here is not None and awaited is None:
            number,first,count=here
            if chapter_box.current()!=number:
                chapter_box.current(number)
            if not typing(chapter_entry):
                chapter_entry.delete(0,"end")
                chapter_entry.insert(0,str(pos-first+1))
            chapter_total.configure(text=f"/ {count}")
        previous_chapter.configure(state="normal" if here is not None and here[0] else "disabled")
        next_chapter.configure(state="normal" if here is not None and here[0]+1<len(sections) else "disabled")

    def fill_chapters():
        """The chapters in the box, each with its number of pages once that is known."""
        nonlocal sections
        sections=volume.chapters()
        names=[name if count is None else tr("{chapter} · {pages} pages",chapter=name,pages=count) for name,_,count in sections]
        if names!=getattr(chapter_box,"names",None):
            # The box goes on showing the chapter it showed, under its new name.
            chosen=chapter_box.current()
            chapter_box.configure(values=names)
            chapter_box.names=names
            if chosen>=0:
                chapter_box.current(chosen)

    def go_to_chapter(number):
        """Go to the first page of chapter number, counted from 0. Read online, the chapters before it have to
        be counted first, because the pages are numbered through the whole comic: the reader says so and goes
        there once they are."""
        nonlocal awaited
        number=max(0,min(number,len(sections)-1))
        _,first,count=sections[number]
        if first is None or count is None:
            awaited=number
            chapter_box.current(number)
            counted=sum(1 for _,_,pages in sections if pages is not None)
            chapter_hint.configure(text=tr("Counting the pages of the chapters before it: {done} of {needed}…",done=counted,needed=number+1))
            return "break"
        awaited=None
        chapter_hint.configure(text="")
        viewport.focus_set()
        show(first)
        return "break"

    def step_chapter(amount):
        here=chapter_of(pos)
        return go_to_chapter(here[0]+amount) if here is not None else "break"

    def go_to_chapter_page(_=None):
        """Enter in the box of the page within the chapter."""
        here=chapter_of(pos)
        if here is None:
            return "break"
        _,first,count=here
        text=chapter_entry.get().strip()
        if not text.isdigit() or not 1<=int(text)<=count:
            chapter_hint.configure(text=tr("Enter a page from 1 to {total}",total=count))
            win.after(3000,lambda:chapter_hint.winfo_exists() and awaited is None and chapter_hint.configure(text=""))
            chapter_entry.selection_range(0,"end")
            return "break"
        chapter_hint.configure(text="")
        viewport.focus_set()
        show(first+int(text)-1)
        return "break"

    def leave_chapter_box(_=None):
        update_controls()
        viewport.focus_set()
        return "break"

    def continuous_position(page):
        nonlocal pos
        pos=page
        update_controls()
        volume.moved(pos)

    continuous=ContinuousReader(
        viewport,win,volume.total,
        lambda index,size:volume.page(index,size,True),
        continuous_position,
    )
    if volume.online:
        # A page that did not come says why, and a click on it tries again.
        continuous.retry=volume.retry
    scrollbar=ttk.Scrollbar(frame,orient="vertical",command=continuous.scroll_to)
    viewport.configure(yscrollcommand=scrollbar.set)

    horizontal=ttk.Scrollbar(frame,orient="horizontal",command=viewport.xview)
    viewport.configure(xscrollcommand=horizontal.set)

    def set_zoom(value):
        nonlocal zoom
        zoom=value
        zoom_label.configure(text=f"{zoom:.0%}")
        smaller.configure(state="disabled" if zoom==levels[0] else "normal")
        larger.configure(state="disabled" if zoom==levels[-1] else "normal")
        if zoom>1:
            horizontal.grid(row=1,column=0,sticky="ew")
        else:
            horizontal.grid_remove()
        continuous.set_zoom(zoom)
        if not continuous.enabled:
            show(pos)
        return "break"

    def zoom_step(step):
        return set_zoom(levels[max(0,min(len(levels)-1,levels.index(zoom)+step))])

    def toggle_fullscreen():
        nonlocal fullscreen
        fullscreen=not fullscreen
        win.attributes("-fullscreen",fullscreen)
        screen_button.configure(text=tr("Exit full screen") if fullscreen else tr("Full screen"))
        return "break"

    def stop_single():
        nonlocal poll_job,photo
        if poll_job is not None:
            win.after_cancel(poll_job)
            poll_job=None
        for future in active.values():
            future.cancel()
        active.clear()
        photo=None
        viewport.delete("all")

    def show(number):
        nonlocal pos,poll_job,photo
        number=max(0,min(number,volume.total-1))
        if continuous.enabled:
            continuous.goto(number)
            continuous_position(number)
            return
        if poll_job is not None:
            win.after_cancel(poll_job)
            poll_job=None
        pos=number
        volume.moved(pos)
        size=(max(viewport.winfo_width()-12,1),max(viewport.winfo_height()-12,1))
        if min(size)<10:
            return
        size=tuple(min(3600,max(1,round(d*zoom))) for d in size)
        # The next pages are made ready too. Online only their files are fetched ahead, by the volume.
        wanted=[(i,size) for i in range(pos,min(pos+(1 if volume.online else 3),volume.total))]
        for item in list(active):
            if item not in wanted:
                active.pop(item).cancel()
        for item in wanted:
            if item not in active:
                index,dimensions=item
                active[item]=volume.page(index,dimensions,False)
        future=active[wanted[0]]
        update_controls()
        viewport.delete("all")
        center=(viewport.winfo_width()//2,viewport.winfo_height()//2)
        viewport.create_text(*center,text=tr("Loading page {page}…",page=pos+1),fill="#e4e6e6")
        def display():
            nonlocal poll_job,photo
            poll_job=None
            if not future.done():
                poll_job=win.after(30,display)
                return
            viewport.delete("all")
            try:
                image=future.result()
                photo=ImageTk.PhotoImage(image,master=win)
                width=max(viewport.winfo_width(),image.width+12)
                height=max(viewport.winfo_height(),image.height+12)
                viewport.configure(scrollregion=(0,0,width,height))
                viewport.create_image(width//2,height//2,image=photo)
                viewport.xview_moveto(max(0,(width-viewport.winfo_width())/(2*width)))
                viewport.yview_moveto(0)
            except Exception as error:
                words=tr("Page could not open\n{error}",error=error)
                if volume.online:
                    words+="\n\n"+tr("Click here to try again")
                viewport.create_text(*center,text=words,fill="#f2e3e3",width=max(size[0]-40,100),justify="center",
                                     tags=("retry",) if volume.online else ())
        display()

    def retry_page(_=None):
        """A click on a page that did not come: fetch it again."""
        nonlocal retried
        retried=True
        volume.retry(pos)
        for item in [item for item in active if item[0]==pos]:
            del active[item]
        show(pos)

    viewport.tag_bind("retry","<ButtonRelease-1>",retry_page)

    def pages_changed():
        """More pages of an online comic are known."""
        total_label.configure(text=total_text())
        if divided:
            fill_chapters()
        update_controls()
        continuous.set_page_count(volume.total)

    def total_text():
        # While chapters are still being counted, more pages will come.
        return f"/ {volume.total}"+("" if volume.complete else "…")

    def watch():
        """Now and then, for a comic read online: more pages, the state of its download, a problem."""
        nonlocal watch_job
        if volume.poll():
            pages_changed()
        if awaited is not None:
            # Goes there when the chapters before it are counted, and says how far the counting is until then.
            go_to_chapter(awaited)
        task=library_transfer(volume.key)
        ready=readable().get(volume.key) or (task and task["state"]=="done" and task.get("destination")=="cloud"
                                            and task.get("target")==cloud.identifier and cloud.books.get(volume.key,{}).get("editions"))
        caption,role=task_feedback.reader_caption(task,ready)
        disabled=switch_pending or tasks.stopping or role not in ("","error")
        download_button.configure(text=caption,state="disabled" if disabled else "normal",
                                  style=f"{role}.Reader.TButton" if role else "Reader.TButton")
        online_note.configure(text=tr("Reading online") if role or in_library(volume.key) else
                              tr("Reading online · not in your library"))
        if volume.problem and not volume.complete:
            page_hint.configure(text=tr("The later chapters could not be counted: {reason} Click here to try again.",reason=volume.problem))
        elif page_hint.cget("text") and not typing_page() and volume.counting:
            page_hint.configure(text="")
        watch_job=win.after(300,watch)
    def resized(_):
        nonlocal render_job
        if render_job is not None:
            win.after_cancel(render_job)
        def refit():
            nonlocal render_job
            render_job=None
            if continuous.enabled:
                continuous.resize(viewport.winfo_width(),viewport.winfo_height())
            else:
                show(pos)
        render_job=win.after(140,refit)

    def change_mode():
        nonlocal wheel_remainder
        want_continuous=mode.get()=="continuous"
        if want_continuous==continuous.enabled:
            viewport.focus_set()
            return
        wheel_remainder=0
        if want_continuous:
            stop_single()
            scrollbar.grid(row=0,column=1,sticky="ns")
            continuous.start(pos)
            viewport.xview_moveto(max(0,(continuous.strip_width-continuous.width)/(2*continuous.strip_width)))
        else:
            continuous_position(continuous.position())
            continuous.stop()
            scrollbar.grid_remove()
            viewport.configure(scrollregion=(0,0,viewport.winfo_width(),viewport.winfo_height()))
            viewport.yview_moveto(0)
            show(pos)
        viewport.focus_set()

    def close():
        if render_job is not None:
            win.after_cancel(render_job)
        if continuous.enabled:
            continuous_position(continuous.position())
            continuous.stop()
        stop_single()
        if watch_job is not None:
            win.after_cancel(watch_job)
        readers.pop(volume.id,None)
        win.destroy()
        volume.closed()
    # Lets a restart close the reader the same way, saving the last position. The rest is for automated checks.
    win.close_reader=close
    win.show_page,win.page,win.continuous=show,lambda:pos,continuous
    win.go_to_chapter,win.chapters=go_to_chapter,lambda:sections
    def turn(amount):
        number = max(0, min(pos + amount, volume.total - 1))
        if number != pos:
            show(number)
        return "break"

    def start_pan(event):
        nonlocal press_point,dragged
        press_point=(event.x,event.y)
        dragged=False
        viewport.scan_mark(event.x,event.y)

    def pan(event):
        nonlocal dragged
        if not press_point or (zoom<=1 and not continuous.enabled):
            return
        if max(abs(event.x-press_point[0]),abs(event.y-press_point[1]))>=5:
            dragged=True
        if dragged:
            viewport.scan_dragto(event.x,event.y,gain=1)
            if continuous.enabled:
                continuous.schedule()

    def click_page_side(event):
        nonlocal press_point,retried
        press_point=None
        if retried:
            # The click was on a page that did not come, and tried it again.
            retried=False
            return
        if continuous.enabled or dragged:
            return
        return turn(-1 if event.x < viewport.winfo_width() / 2 else 1)

    def wheel_page(event):
        nonlocal wheel_remainder
        if not event.delta:
            return "break"
        # Tk 9 reports 120 per wheel notch on every system. Tk 8.6 on macOS reports
        # single steps, so each of its events counts as one notch there.
        legacy_aqua = WINDOWING == "aqua" and tk.TkVersion < 9
        if continuous.enabled:
            return scroll_strip(round(-event.delta * (16 if legacy_aqua else 1.2)))
        delta = (120 if event.delta > 0 else -120) if legacy_aqua else event.delta
        if wheel_remainder * delta < 0:
            wheel_remainder = 0
        # Precise wheels send parts of a notch; a page turns once they add up to one.
        wheel_remainder += delta
        steps, remainder = divmod(abs(wheel_remainder), 120)
        direction = 1 if wheel_remainder >= 0 else -1
        wheel_remainder = direction * remainder
        return turn(-direction * steps)

    def touchpad_scroll(event):
        # Tk 9 packs the horizontal and vertical touchpad movement into %D.
        try:
            dx, dy = (int(value) for value in win.tk.splitlist(win.tk.call("tk::PreciseScrollDeltas", event.delta)))
        except (tk.TclError, ValueError):
            return "break"
        scale = float(win.tk.call("tk", "scaling")) * 0.75  # the factor Tk's own widgets use
        if dx:
            pan_horizontally(round(-dx * scale))
        if not dy:
            return "break"
        if continuous.enabled:
            return scroll_strip(round(-dy * scale))
        # Single page: one swipe turns one page and the rest of it, including its
        # momentum, is ignored. A short pause starts a new swipe.
        now = time.monotonic()
        if now - swipe["last"] > 0.3:
            swipe.update(total=0, done=False)
        swipe["last"] = now
        if swipe["done"]:
            return "break"
        swipe["total"] += dy
        if abs(swipe["total"]) < SWIPE_PAGE:
            return "break"
        swipe["done"] = True
        return turn(-1 if swipe["total"] > 0 else 1)

    def pan_horizontally(pixels):
        first, last = viewport.xview()
        region = [float(value) for value in viewport.tk.splitlist(viewport.cget("scrollregion"))]
        if last - first >= 1 or len(region) != 4 or region[2] <= region[0]:
            return
        viewport.xview_moveto(max(0.0, first + pixels / (region[2] - region[0])))
        if continuous.enabled:
            continuous.schedule()

    def scroll_strip(pixels):
        continuous.scroll(pixels)
        return "break"

    def finish_book():
        if continuous.enabled:
            continuous.scroll_to("moveto",1)
        else:
            show(volume.total-1)
        return "break"

    def go_to_typed_page(_=None):
        text=page_entry.get().strip()
        if not text.isdigit() or not 1<=int(text)<=volume.total:
            # Say what is valid and stay on the page being read.
            page_hint.configure(text=tr("Enter a page from 1 to {total}",total=volume.total))
            win.after(3000,lambda:page_hint.winfo_exists() and page_hint.configure(text=""))
            page_entry.selection_range(0,"end")
            return "break"
        page_hint.configure(text="")
        viewport.focus_set()
        show(int(text)-1)
        return "break"

    def restore_page(_=None):
        page_entry.delete(0,"end")
        page_entry.insert(0,str(pos+1))

    def leave_page_box(_=None):
        restore_page()
        viewport.focus_set()
        return "break"

    first_button=ttk.Button(bar,text=tr("First"),command=lambda:show(0))
    previous=ttk.Button(bar,text=tr("Previous"),command=lambda:turn(-1))
    page_entry=ttk.Entry(bar,width=5,justify="center")
    total_label=ttk.Label(bar,style="Reader.TLabel",text=total_text())
    following=ttk.Button(bar,text=tr("Next"),command=lambda:turn(1))
    # In continuous reading this goes to the top of the last page, so a long page is read from its start.
    last_button=ttk.Button(bar,text=tr("Last"),command=lambda:show(volume.total-1))
    for button in (first_button,previous):
        hint(button,why=lambda:tr("This is the first page."))
    for button in (following,last_button):
        hint(button,why=lambda:tr("This is the last page."))
    for widget in (first_button,previous,page_entry,total_label,following,last_button):
        widget.pack(side="left",padx=3)
    page_hint=ttk.Label(bar,style="ReaderHint.TLabel")
    page_hint.pack(side="left",padx=6)
    for key_event in ("<Return>","<KP_Enter>"):
        page_entry.bind(key_event,go_to_typed_page)
    page_entry.bind("<Escape>",leave_page_box)
    page_entry.bind("<FocusIn>",lambda _:page_entry.after_idle(lambda:page_entry.selection_range(0,"end")))
    page_entry.bind("<FocusOut>",restore_page)
    ttk.Radiobutton(bar,style="Reader.TRadiobutton",text=tr("Single page"),variable=mode,value="single",
                    command=change_mode).pack(side="left",padx=(14,3))
    ttk.Radiobutton(bar,style="Reader.TRadiobutton",text=tr("Scroll"),variable=mode,value="continuous",
                    command=change_mode).pack(side="left",padx=3)
    page_boxes=[page_entry]
    if divided:
        ttk.Label(chapter_bar,style="Reader.TLabel",text=tr("Chapter:")).pack(side="left",padx=(3,6))
        chapter_box=ttk.Combobox(chapter_bar,state="readonly",width=34)
        chapter_box.pack(side="left")
        chapter_box.bind("<<ComboboxSelected>>",lambda _:go_to_chapter(chapter_box.current()))
        # The wheel turns pages in this window; over the box it would step through the chapters as well.
        chapter_box.bind("<MouseWheel>",lambda _:"break")
        hint(chapter_box,tr("Go to the first page of a chapter."))
        previous_chapter=ttk.Button(chapter_bar,style="Reader.TButton",text=tr("Previous chapter"),command=lambda:step_chapter(-1))
        next_chapter=ttk.Button(chapter_bar,style="Reader.TButton",text=tr("Next chapter"),command=lambda:step_chapter(1))
        previous_chapter.pack(side="left",padx=(8,3))
        next_chapter.pack(side="left",padx=3)
        hint(previous_chapter,why=lambda:tr("This is the first chapter."))
        hint(next_chapter,why=lambda:tr("This is the last chapter."))
        ttk.Label(chapter_bar,style="Reader.TLabel",text=tr("Page in this chapter:")).pack(side="left",padx=(14,6))
        chapter_entry=ttk.Entry(chapter_bar,width=5,justify="center")
        chapter_entry.pack(side="left")
        chapter_total=ttk.Label(chapter_bar,style="Reader.TLabel")
        chapter_total.pack(side="left",padx=3)
        chapter_hint=ttk.Label(chapter_bar,style="ReaderHint.TLabel")
        chapter_hint.pack(side="left",padx=6)
        for key_event in ("<Return>","<KP_Enter>"):
            chapter_entry.bind(key_event,go_to_chapter_page)
        chapter_entry.bind("<Escape>",leave_chapter_box)
        chapter_entry.bind("<FocusIn>",lambda _:chapter_entry.after_idle(lambda:chapter_entry.selection_range(0,"end")))
        chapter_entry.bind("<FocusOut>",lambda _:update_controls())
        page_boxes.append(chapter_entry)
        fill_chapters()
    ttk.Label(tools_bar,style="Reader.TLabel",text=tr("Zoom")).pack(side="left",padx=(0,8))
    smaller=ttk.Button(tools_bar,style="Reader.TButton",text="−",width=3,command=lambda:zoom_step(-1))
    smaller.pack(side="left")
    zoom_label=ttk.Label(tools_bar,style="Reader.TLabel",text="100%",width=6,anchor="center")
    zoom_label.pack(side="left")
    larger=ttk.Button(tools_bar,style="Reader.TButton",text="+",width=3,command=lambda:zoom_step(1))
    hint(smaller,why=lambda:tr("The page cannot get smaller than this."))
    hint(larger,why=lambda:tr("The page cannot get larger than this."))
    larger.pack(side="left")
    ttk.Button(tools_bar,style="Reader.TButton",text=tr("Fit to window"),command=lambda:set_zoom(1.0)).pack(side="left",padx=8)
    screen_button=ttk.Button(tools_bar,style="Reader.TButton",text=tr("Full screen"),command=toggle_fullscreen)
    screen_button.pack(side="right")
    def comments_title():
        title=comic_title(volume.key)
        if not title and volume.online:
            title=volume.reading.details.get("title","")
            title=clean_title(title) or title
        return title
    comments_button=ttk.Button(tools_bar,style="Reader.TButton",text=tr("Comments"),
                               command=lambda:show_comments(volume.key[2:],comments_title()))
    comments_button.pack(side="right",padx=(8,0))
    hint(comments_button)
    if isinstance(volume, CloudVolume):
        def keep_cloud_volume():
            if volume.fingerprint not in availability["hashes"].get(volume.key,set()):
                apply_import(volume.path, (volume.names,volume.fingerprint), confirmed=volume.key,
                             details=volume.metadata)
                if volume.manifest:
                    with db:
                        track_edition(db, volume.key, volume.fingerprint, volume.manifest)
                refresh(announce=False)
            keep.configure(state="disabled",text=tr("In library"),style="success.Reader.TButton")
        keep=ttk.Button(tools_bar,style="Reader.TButton",text=tr("Save to this device"),command=keep_cloud_volume)
        keep.pack(side="right",padx=(8,8))
    if volume.online:
        def download_from_reader():
            task=library_transfer(volume.key)
            if task and task["state"]=="failed":
                tasks.retry(task)
            elif not transfer_pending(volume.key):
                tasks.download([volume.key])
            if watch_job is not None:
                win.after_cancel(watch_job)
            watch()
        # Reserve the retry label's full width even while the button has a shorter caption.
        # A narrow reader wraps once on resize, never on page progress.
        tools=tools_bar.pack_slaves()
        online_tools=ttk.Frame(tools_bar,style="Reader.TFrame")
        download_button=ttk.Button(online_tools,style="Reader.TButton",text=tr("Download failed · Retry"),
                                   command=download_from_reader)
        download_button.pack(side="right",padx=(8,8))
        online_note=ttk.Label(online_tools,style="Reader.TLabel")
        online_note.pack(side="right")
        minimum=sum(widget.winfo_reqwidth() for widget in tools)+download_button.winfo_reqwidth()+theme.px(96)
        def arrange_download(event):
            narrow=event.width<minimum
            side="bottom" if narrow else "right"
            if online_tools.winfo_manager() and online_tools.pack_info()["side"]==side:
                return
            online_tools.pack_forget()
            if narrow:
                online_tools.pack(side="bottom",fill="x",before=tools[0],pady=(theme.px(4),0))
            else:
                online_tools.pack(side="right")
        tools_bar.bind("<Configure>",arrange_download,add="+")
        page_hint.bind("<Button-1>",lambda _:volume.count() if volume.problem else None)
        watch()
    for key_event in ("plus","equal","KP_Add"):
        win.bind(f"<{MOD}-{key_event}>",lambda _:zoom_step(1))
    for key_event in ("minus","KP_Subtract"):
        win.bind(f"<{MOD}-{key_event}>",lambda _:zoom_step(-1))
    win.bind(f"<{MOD}-0>",lambda _:set_zoom(1.0))
    win.bind(f"<{MOD}-MouseWheel>",lambda e:zoom_step(1 if e.delta>0 else -1))
    win.bind("<F11>",lambda _:toggle_fullscreen())
    viewport.bind("<space>",lambda _:scroll_strip(max(1,viewport.winfo_height()-48)) if continuous.enabled else turn(1))
    viewport.bind("<ButtonPress-1>",start_pan)
    viewport.bind("<B1-Motion>",pan)
    def reader_key(action):
        # Keys typed into a page box edit the number instead of turning pages.
        return lambda event: None if event.widget in page_boxes else action()
    win.bind("<Right>",reader_key(lambda:turn(1)))
    win.bind("<Left>",reader_key(lambda:turn(-1)))
    win.bind("<Home>",reader_key(lambda:show(0)))
    win.bind("<End>",reader_key(finish_book))
    win.bind("<Prior>",reader_key(lambda:scroll_strip(-max(1,viewport.winfo_height()-48))
                                  if continuous.enabled else turn(-1)))
    win.bind("<Next>",reader_key(lambda:scroll_strip(max(1,viewport.winfo_height()-48))
                                 if continuous.enabled else turn(1)))
    win.bind("<Escape>",lambda _:toggle_fullscreen() if fullscreen else close())
    win.protocol("WM_DELETE_WINDOW",close)
    viewport.bind("<Configure>",resized)
    viewport.bind("<ButtonRelease-1>",click_page_side)
    win.bind("<MouseWheel>",wheel_page)
    if tk.TkVersion>=9:
        win.bind("<TouchpadScroll>",touchpad_scroll)
    elif WINDOWING=="x11":
        # Tk 8.6 on Linux reports the wheel as buttons 4 and 5; Tk 9 sends MouseWheel.
        viewport.bind("<Control-Button-4>",lambda _:zoom_step(1))
        viewport.bind("<Control-Button-5>",lambda _:zoom_step(-1))
        viewport.bind("<Button-4>",lambda _:scroll_strip(-144) if continuous.enabled else turn(-1))
        viewport.bind("<Button-5>",lambda _:scroll_strip(144) if continuous.enabled else turn(1))
    viewport.focus_set()

# Column headings by column id.
COLUMN_LABELS={"JM":"JM number","Title":"Title","Author":"Author","Status":"Status","Location":"Storage location"}
# Orders offered next to the search box. The three dates are not columns: when the comic was added to the
# library and last read come from the catalog, and "Date updated" is the comic's own date, the day its listing
# was updated or else the day it was listed (see comic_day). Comics without the date stay at the end.
SORTS={"added":"Date added","updated":"Date updated","read":"Last read",**COLUMN_LABELS}
TIME_SORTS=("added","updated","read")
# The orders JMComic offers for a search, in the same box while its tab is shown. The site does the sorting,
# so choosing one searches again. The choice lasts for this run.
JM_SORTS={"latest":"Newest","likes":"Most liked","views":"Most viewed","pictures":"Most pictures"}
jm_sort="latest"
sort_data={}
# The list as a table, as cards or as a grid of covers; the choice is kept in the library, for both tabs. A
# library that has not chosen shows the grid. The choice got a new name in the settings when the grid became
# what a library starts with, so a view saved under the old name, "view", is not carried over.
VIEW_LABELS={"list":"List","cards":"Cards","tiles":"Large icons"}
VIEW_SETTING="list_view"
view_mode=read_settings(library).get(VIEW_SETTING) if read_settings(library).get(VIEW_SETTING) in VIEWS else "tiles"

def set_view(mode=None):
    """Show the list in the view chosen, or in mode, which is then kept in the library."""
    global view_mode
    if mode is not None and mode!=view_mode:
        view_mode=mode
        try:
            write_settings(library,{**read_settings(library),VIEW_SETTING:mode})
        except OSError:
            pass
    chosen=tree.selection()
    if view_mode=="list":
        cards.canvas.pack_forget()
        tree.configure(yscrollcommand=list_scrolled)
        scroll.configure(command=tree.yview)
        if not tree.winfo_manager():
            tree.pack(fill="both",expand=True)
    else:
        tree.pack_forget()
        # The scroll bar belongs to the list on screen.
        tree.configure(yscrollcommand="")
        scroll.configure(command=cards.yview)
        cards.mode=view_mode
        if not cards.canvas.winfo_manager():
            cards.canvas.pack(fill="both",expand=True)
        cards.changed()
    # The box next to Sort and the View menu both say which view it is.
    view_choice.set(tr(VIEW_LABELS[view_mode]))
    view_var.set(view_mode)
    root.update_idletasks()
    if chosen:
        tree.see(chosen[0])
    show_empty_state()

def choose_view(_=None):
    view_box.selection_clear()
    set_view(next((mode for mode,label in VIEW_LABELS.items() if tr(label)==view_choice.get()),view_mode))

def change_zoom():
    """Save the zoom chosen in the View menu in the library, and open the window again at that size."""
    zoom=float(zoom_var.get())
    if zoom==theme.zoom:
        return
    if import_running or switch_pending:
        zoom_var.set(str(theme.zoom))
        messagebox.showinfo(tr("Import in progress"),tr("Wait for the current import to finish before changing the zoom."),parent=root)
        return
    def switch():
        settings=read_settings(library)
        try:
            write_settings(library,{**settings,"zoom":zoom})
        except OSError as error:
            zoom_var.set(str(theme.zoom))
            messagebox.showerror(tr("Could not change the zoom"),str(error),parent=root)
            return
        def undo():
            zoom_var.set(str(theme.zoom))
            try:
                write_settings(library,settings)
            except OSError:
                pass
        reopen(library,False,tr("Opening the window again at {zoom}…",zoom=f"{zoom:.0%}"),tr("Could not change the zoom"),undo)
    if not finish_tasks(switch):
        zoom_var.set(str(theme.zoom))

def card_about(row):
    """What a card says about a row of the list, a library comic or a JM search result. A result has no
    tags until it is looked up, so its card shows the category the search gave."""
    about={"title":tree.set(row,"Title"),"author":tree.set(row,"Author"),"number":tree.set(row,"JM"),"status":tree.set(row,"Status"),"location":tree.set(row,"Location")}
    if row.startswith("jm:"):
        about.update(tags=jm_results.get("index",{}).get(row[3:],{}).get("category",""),usual=False)
    else:
        about.update(tags=sort_data.get(row,{}).get("tags",""),usual=about["status"]==tr("Ready"))
    if tasks.state(about["number"]) in ("running","waiting") and view_mode=="cards":
        about["status"]=task_text(about["number"]) or about["status"]
    return about

def card_picture(row,box):
    """The cover of a row for a card, as (picture or None, words for its place)."""
    if row.startswith("jm:"):
        number=row[3:]
        data=jm_cover_data.get(number)
        if data is None:
            if number in cover_state["failed"]:
                return None,tr("Cover unavailable for now")
            want_cover(number)
            return None,""
        key=("jm",number)
        load=lambda:Image.open(BytesIO(data))
    else:
        stored=sort_data.get(row,{}).get("cover")
        path=library_file(library,stored) if stored else None
        try:
            stamp=path.stat() if path else None
        except OSError:
            stamp=None
        if stamp is None:
            doc = cloud.books.get(row, {})
            if doc.get("cover"):
                identity = ("r2",cloud.identifier,row,doc.get("etag"))
                return thumbnails.get(identity,lambda:Image.open(BytesIO(base64.b64decode(doc["cover"]))),box),""
            return None,tr("No cover picture")
        # A replaced cover is another file, or the same one with another time or size.
        key=(str(path),stamp.st_mtime_ns,stamp.st_size)
        load=lambda:Image.open(path)
    photo=thumbnails.get(key,load,box)
    return photo,tr("Cover unavailable") if photo is None and (key,box) in thumbnails.failed else ""

thumbnails=Thumbnails(root,lambda:cards.changed())
saved_sort=read_settings(library)
sort_column=saved_sort.get("sort") if saved_sort.get("sort") in SORTS else "added"
sort_descending=bool(saved_sort.get("descending",sort_column in TIME_SORTS))

def sort_catalog(column=None):
    """Sort the list; choosing the current order again reverses it. The choice is kept in the library."""
    global sort_column,sort_descending
    if search_mode.get()!="library":
        return
    if column is not None:
        # Times start with the newest; columns start from A or the lowest number.
        sort_descending=not sort_descending if column==sort_column else column in TIME_SORTS
        sort_column=column
        try:
            write_settings(library,{**read_settings(library),"sort":sort_column,"descending":sort_descending})
        except OSError:
            pass
    items=tree.get_children()
    if sort_column in TIME_SORTS:
        # Comics never read (or without a time) stay at the end in either direction.
        known=sorted((item for item in items if sort_data[item][sort_column]),
                     key=lambda item:(sort_data[item][sort_column],sort_data[item]["rowid"]),reverse=sort_descending)
        ordered=known+sorted((item for item in items if not sort_data[item][sort_column]),key=lambda item:sort_data[item]["rowid"])
    else:
        def key(item):
            value=tree.set(item,sort_column)
            return int(value[2:]) if sort_column=="JM" else value.casefold()
        ordered=sorted(items,key=key,reverse=sort_descending)
    tree.set_children("", *ordered)
    arrow=" ▼" if sort_descending else " ▲"
    for name in COLUMN_LABELS:
        tree.heading(name,text=tr(COLUMN_LABELS[name])+(arrow if name==sort_column else ""))
    sort_choice.set(tr(SORTS[sort_column])+arrow)

def switch_library():
    """Keep this session until the next JMFolio window reports a usable catalog."""
    global switch_pending
    if switch_pending:
        return
    if import_running:
        messagebox.showinfo(tr("Import in progress"), tr("Wait for the current import to finish before switching libraries."),
                            parent=root)
        return
    target = choose_library_folder(library.parent)
    if target is None:
        return
    if target == library:
        messagebox.showinfo(tr("Switch library"), tr("This library is already open. To switch, choose another folder."),
                            parent=root)
        return
    create = not is_library(target)
    if create and not confirm_new_library(target):
        return
    # The download queue belongs to this library.
    finish_tasks(lambda: reopen(target, create, tr("Opening {path}…", path=target), tr("Could not switch libraries")))

def reopen(target, create, progress, failure_title, undo=None):
    """Open target in a new JMFolio window and close this one once that window reports a
    usable catalog. On failure this window stays as it was and undo() runs."""
    global switch_pending
    same_library = target == library
    # The new window opens at this one's size when it opens this library again, as for another language.
    remember_window()
    # A packaged build is its own executable; a source run needs the script path.
    arguments = [sys.executable] + ([] if FROZEN else [str(Path(__file__).resolve())]) + ["--switch", str(target)]
    if create:
        arguments.append("--create")
    if same_library:
        # The new window takes this library over, lock included.
        library_lock.release()

    def fail(error, child=None):
        if same_library:
            if child is not None:
                # The new window releases the lock when it exits.
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            try:
                library_lock.acquire()
            except LibraryError:
                messagebox.showerror(tr("Library in use"), tr("Another JMFolio window opened this library. "
                                                              "This window will close."), parent=root)
                root.destroy()
                return
        if undo is not None:
            undo()
        messagebox.showerror(failure_title, f"{target}\n\n{error}", parent=root)

    try:
        # The new window must not hang on this one's console. When JMFolio was started from a .cmd file, the
        # terminal closes as this process ends, and it would take everything still attached to it along: the
        # new window gets a console of its own, unseen, and writes nothing to this one's.
        apart = ({"stdin": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "creationflags": subprocess.CREATE_NO_WINDOW}
                 if os.name == "nt" else {})
        child = subprocess.Popen(arguments, stdout=subprocess.PIPE, **apart)
    except OSError as error:
        fail(error)
        return
    switch_pending = True
    set_actions()
    say(progress)
    reply = pool.submit(child.stdout.readline)

    def finish():
        global switch_pending
        if not reply.done():
            root.after(50, finish)
            return
        try:
            line = reply.result()
            error = json.loads(line) if line else tr("The new window closed before it finished opening the library.")
        except (OSError, ValueError) as failure:
            error = str(failure)
        finally:
            child.stdout.close()
        if error is None:
            for reader in list(readers.values()):
                reader.close_reader()
            root.destroy()
            return
        switch_pending = False
        set_actions()
        say(tr("Library: {path}", path=library))
        fail(error, child)

    root.after(50, finish)

def change_language(_=None):
    """Save the chosen language in the library and reopen the window in it."""
    code = next(code for code, name in LANGUAGES.items() if name == language_choice.get())
    current_language = i18n.language
    if code == current_language:
        return
    if import_running or switch_pending:
        language_choice.set(LANGUAGES[current_language])
        messagebox.showinfo(tr("Import in progress"),
                            tr("Wait for the current import to finish before changing the language."), parent=root)
        return

    def switch():
        settings = read_settings(library)
        try:
            write_settings(library, {**settings, "language": code})
        except OSError as error:
            language_choice.set(LANGUAGES[current_language])
            messagebox.showerror(tr("Could not change the language"), str(error), parent=root)
            return

        def undo():
            language_choice.set(LANGUAGES[current_language])
            try:
                write_settings(library, settings)
            except OSError:
                pass

        reopen(library, False, tr("Switching to {language}…", language=LANGUAGES[code]),
               tr("Could not change the language"), undo)

    if not finish_tasks(switch):
        language_choice.set(LANGUAGES[current_language])

def open_folder(path):
    try:
        if os.name=="nt":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(path)])
    except OSError as error:
        messagebox.showerror(tr("Could not open folder"),str(error),parent=root)

# The JM side of the search bar and the details. A tab that is not the library lists comics of JMComic in the
# library's place: Explore JMComic, and My favorites for an account that is logged in. Each of the two has a state
# of its own, so that one goes on loading and keeps what it shows while the other is looked at. jm_results is the
# state of the tab on screen, or of the one seen last while the library shows.
def empty_jm_results(details=None):
    # exclude: the hidden tags a search by words asked JMComic to leave out.
    return {"text":"","items":[],"total":0,"page":0,"busy":False,"error":"","login":False,
            "details":{} if details is None else details,"order":"latest","browse":"","exclude":[]}

def new_jm_results():
    """Fresh states for the two tabs. What was looked up about a comic holds in both, so they share it."""
    global explore_results,favorite_results
    looked_up={}
    explore_results,favorite_results=empty_jm_results(looked_up),empty_jm_results(looked_up)

new_jm_results()
jm_results=explore_results

def online_tab():
    """Whether the list shows comics of JMComic, in Explore JMComic or in My favorites, and not the library."""
    return search_mode.get()!="library"

def in_use(results):
    """Whether results is still the state of a tab: another account starts with new ones."""
    return results is explore_results or results is favorite_results

def in_library(key):
    return key in cloud.books or db.execute("SELECT 1 FROM books WHERE id=?",(key,)).fetchone() is not None

def result_status(key):
    """The status column of a comic of JMComic, in Explore's results or in My favorites: where its download
    is, or whether the library has it, and has its file."""
    cloud_status=cloud_task_status(key)
    if cloud_status:
        return cloud_status
    state=tasks.state(key)
    if state in ("running","waiting","cancelling"):
        return task_feedback.reader_caption(tasks.of(key),False)[0]
    listed=in_library(key)
    if listed and readable().get(key):
        return tr("In library")
    if state=="failed":
        return tr("Download failed")
    # The library may have a comic's details alone: it says No file there too, and the comic cannot be read from it yet.
    return tr("Ready") if cloud.books.get(key, {}).get("editions") and cloud.verified else tr("No file") if listed else tr("On JMComic")

def set_search_mode():
    """Show the chosen tab. What is typed in the search box stays."""
    global jm_results
    jm,favorites=search_mode.get()=="jm",search_mode.get()=="favorites"
    online=jm or favorites
    if online:
        jm_results=favorite_results if favorites else explore_results
    # What the box does is said inside it, in gray, until something is typed.
    dialogs.set_placeholder(search_box,query,tr("JM number or keywords · press Enter to search online") if jm else
                            tr("Filter your favorites by title, author or JM number") if favorites else
                            tr("Title, author, tag or JM number · filters as you type"))
    # One box sorts every list: by the library's own orders, or by the ones JMComic offers for what is shown.
    sort_box.configure(values=[tr(label) for label in (JM_SORTS if jm else FAVORITE_SORTS if favorites else SORTS).values()])
    if jm:
        sort_choice.set(tr(JM_SORTS[jm_sort]))
    elif favorites:
        sort_choice.set(tr(FAVORITE_SORTS[favorite_view["order"]]))
    update_search_button()
    # Comics of JMComic are handled one at a time.
    tree.configure(selectmode="browse" if online else "extended")
    multi_button.configure(state="disabled" if online else "normal")
    show_checkboxes()
    # Keep the library filters while looking at search results or favorites.
    if online:
        tag_panel.close()
        column_controls.pack_forget()
    else:
        column_controls.pack(side="left")
    show_tag_row()
    # Above the list: Explore's lists, with its search button beside the box, or the row of the favorites.
    for bar,shown in ((result_bar,jm),(favorite_bar,favorites)):
        if shown:
            bar.pack(side="top",fill="x",pady=(0,6),before=scroll)
        else:
            bar.pack_forget()
    if jm:
        search_button.pack(side="left",padx=(6,0),before=tags_button)
    else:
        search_button.pack_forget()
    if not online:
        forget_covers()
    # The other list starts at its top.
    cards.canvas.yview_moveto(0)
    refresh()
    if jm and not (jm_results["text"] or jm_results["browse"] or jm_results["busy"]):
        # Nothing was searched for yet: one of JMComic's own lists fills the page.
        browse_jm()
    elif favorites and not (jm_results["browse"] or jm_results["busy"]):
        show_favorites()
    search_box.focus_set()

def tag_label(name,spelling=""):
    return tr("(no tags)") if name==NO_TAGS else spelling or name

def toggle_tag(name):
    """Add a tag to the library's filter, or take it out. NO_TAGS chooses the comics without tags. A hidden tag
    that is chosen is shown again: its comics are the ones wanted."""
    if name in tag_filter:
        del tag_filter[name]
    else:
        tag_filter[name]=hidden_tags.get(name) or tag_counts.get(name,[name])[0]
        if name in hidden_tags:
            del hidden_tags[name]
            save_hidden_tags()
    show_tag_row()
    refresh()

def toggle_hidden(name,spelling=""):
    """Hide the comics with a tag, or show them again. A tag that is hidden is no longer chosen. The comics
    without tags cannot be hidden."""
    if name==NO_TAGS:
        return
    if name in hidden_tags:
        del hidden_tags[name]
    else:
        hidden_tags[name]=spelling or tag_filter.get(name) or tag_counts.get(name,[name])[0]
        tag_filter.pop(name,None)
    save_hidden_tags()
    show_tag_row()
    refresh()

def search_exclusions():
    """The hidden tags as a search of JMComic can leave them out, "-tag" after the words. A tag with a space in it,
    or one that starts with a sign, cannot be put so and is not sent."""
    return [spelling for spelling in hidden_tags.values()
            if spelling and not any(character.isspace() for character in spelling) and spelling[0] not in "+-"]

def save_hidden_tags():
    """Keep the hidden tags in the library for the next start."""
    try:
        write_settings(library,{**read_settings(library),HIDDEN_SETTING:list(hidden_tags.values())})
    except OSError as error:
        say(tr("Could not save the hidden tags: {error}",error=error),"failed")

def clear_tags():
    tag_filter.clear()
    show_tag_row()
    refresh()

def apply_column_filters():
    show_tag_row()
    refresh(notice=False)
    if tree.selection():
        tree.see(tree.selection()[0])
    else:
        list_area().yview_moveto(0)

def clear_column_filters(*variables):
    for variable in variables or (location_filter,status_filter):
        variable.set("")
    apply_column_filters()

def column_counts(variable):
    """How many books each choice would show, including the other filter and the search and tag rules."""
    if variable is location_filter:
        chosen=status_filter.get()
        counts=Counter(where for where,group in filter_rows.values() if not chosen or group==chosen)
    else:
        chosen=location_filter.get()
        counts=Counter(group for where,group in filter_rows.values() if not chosen or where==chosen)
    # Keep a way to identify the checked choice when the last matching book has just moved.
    if variable.get():
        counts.setdefault(variable.get(),0)
    return counts

def show_column_filter(button,variable):
    counts=column_counts(variable)
    all_label=tr("All locations") if variable is location_filter else tr("All statuses")
    filter_menu.delete(0,"end")
    # Tk replaces an empty radio value with its label, so clearing is a command.
    filter_menu.add_command(label=all_label,accelerator=str(sum(counts.values())),
                            command=lambda:clear_column_filters(variable))
    if counts:
        filter_menu.add_separator()
    for label,count in sorted(counts.items()):
        filter_menu.add_radiobutton(label=label,variable=variable,value=label,accelerator=str(count),
                                    command=apply_column_filters)
    return menus.popup(filter_menu,button.winfo_rootx(),button.winfo_rooty()+button.winfo_height())

def show_tag_row():
    """Show removable filters and hidden tags under the library search box."""
    for chip in tag_row.winfo_children():
        chip.destroy()
    in_library_tab=search_mode.get()=="library"
    tags_button.configure(text=tr("Tags ({count})",count=len(tag_filter)) if tag_filter else tr("Tags"),
                          state="normal" if in_library_tab else "disabled")
    if not (location_filter.get() or status_filter.get() or tag_filter or hidden_tags) or not in_library_tab:
        tag_row.pack_forget()
        return
    for column,variable in (("Location",location_filter),("Status",status_filter)):
        if variable.get():
            ttk.Label(tag_row,text=tr(COLUMN_LABELS[column]))
            ttk.Button(tag_row,text=variable.get()+" ×",style="Chip.TButton",
                       command=lambda variable=variable:clear_column_filters(variable))
    if tag_filter:
        ttk.Label(tag_row,text=tr("Tags:"))
        for name,spelling in tag_filter.items():
            chip=ttk.Button(tag_row,text=tag_label(name,spelling)+" ×",style="Chip.TButton",command=lambda name=name:toggle_tag(name))
            hint(chip,tr("Remove this tag from the filter"))
        ttk.Button(tag_row,text=tr("Clear tags"),style="Chip.TButton",command=clear_tags)
    # The hidden tags always show here, so that no comic is left out without a word.
    if hidden_tags:
        ttk.Label(tag_row,text=tr("Hidden:"))
        for name,spelling in hidden_tags.items():
            chip=ttk.Button(tag_row,text=tag_label(name,spelling)+" ×",style="Chip.TButton",command=lambda name=name:toggle_hidden(name))
            hint(chip,tr("Show the comics with this tag again"))
    if not tag_row.winfo_manager():
        tag_row.pack(fill="x",pady=(6,0))
    flow_tags()

def flow_tags(_=None):
    """Lay the chosen tags out from the left, on as many lines as the width needs."""
    width=tag_row.winfo_width() if tag_row.winfo_width()>1 else search.winfo_width()
    x=y=line=0
    for chip in tag_row.winfo_children():
        wide,high=chip.winfo_reqwidth(),chip.winfo_reqheight()
        if x and x+wide>width:
            x,y,line=0,y+line+4,0
        chip.place(x=x,y=y+(0 if isinstance(chip,ttk.Button) else 2))
        x+=wide+6
        line=max(line,high)
    if int(tag_row.cget("height"))!=y+line:
        tag_row.configure(height=y+line)

class TagPanel:
    """The library's tags, each with its number of comics; a click on one filters the list by it.

    A small window that stays open beside the list. The numbers follow the search box and the tags
    already chosen: they say how many comics would remain with that tag chosen as well. A tag no listed
    comic has is left out, unless it is one of the chosen."""

    def __init__(self):
        self.window=None
        self.by_name=False

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def show(self):
        if self.open():
            self.window.lift()
            self.window.focus_set()
            return
        # In the middle of the screen, as every window of JMFolio (see dialogs.Window).
        window=self.window=dialogs.Window(root)
        window.title(tr("Tags"))
        window.transient(root)
        window.geometry(f"{theme.px(380)}x{theme.px(460)}")
        window.minsize(theme.px(300),theme.px(280))
        frame=ttk.Frame(window,padding=12); frame.pack(fill="both",expand=True)
        WrapLabel(frame,350,text=tr("Click a tag to show only the comics that have it. With several tags chosen, a comic must have them all."),
                  justify="left").pack(anchor="w")
        WrapLabel(frame,350,text=tr("Tick Hide to leave out every comic that has the tag, in your library and in searches on JMComic. "
                                    "Hidden tags stay hidden after a restart."),
                  justify="left").pack(anchor="w",pady=(4,0))
        row=ttk.Frame(frame); row.pack(fill="x",pady=(8,6))
        ttk.Label(row,text=tr("Find a tag:")).pack(side="left",padx=(0,6))
        self.find=tk.StringVar(master=window)
        entry=ttk.Entry(row,textvariable=self.find); entry.pack(side="left",fill="x",expand=True)
        actions=ttk.Frame(frame); actions.pack(side="bottom",fill="x",pady=(8,0))
        self.clear_button=ttk.Button(actions,text=tr("Clear"),command=clear_tags)
        hint(self.clear_button,why=lambda:tr("No tag is chosen."))
        self.clear_button.pack(side="left")
        ttk.Button(actions,text=tr("Close"),command=self.close).pack(side="right")
        table=self.table=ttk.Treeview(frame,columns=("check","tag","count","hide"),show="headings",selectmode="browse")
        bar=ttk.Scrollbar(frame,command=table.yview); bar.pack(side="right",fill="y"); table.configure(yscrollcommand=bar.set)
        table.column("check",width=theme.px(34),minwidth=theme.px(34),stretch=False,anchor="center")
        table.column("tag",width=theme.px(160),minwidth=theme.px(80))
        table.column("count",width=theme.px(70),minwidth=theme.px(50),stretch=False,anchor="e")
        table.column("hide",width=theme.px(56),minwidth=theme.px(44),stretch=False,anchor="center")
        table.heading("tag",command=lambda:self.sort(True))
        table.heading("count",command=lambda:self.sort(False))
        table.heading("hide",text=tr("Hide"))
        # A hidden tag is listed in the quiet color, with the comics it keeps out.
        table.tag_configure("hidden",foreground=theme.color("muted"))
        table.pack(fill="both",expand=True)
        table.bind("<ButtonRelease-1>",self.clicked)
        for key_event in ("<space>","<Return>"):
            table.bind(key_event,self.pressed)
        self.find.trace_add("write",lambda *_:self.fill())
        window.bind("<Escape>",lambda _:self.close())
        window.protocol("WM_DELETE_WINDOW",self.close)
        self.fill()
        entry.focus_set()

    def close(self):
        if self.open():
            self.window.destroy()
        self.window=None

    def sort(self,by_name):
        self.by_name=by_name
        self.fill()

    def rows(self):
        """(key, label, comics) for the tags to list, in the chosen order; the comics without tags, then the hidden
        tags, last. A hidden tag counts the comics it keeps out of the list."""
        rows=[(name,tag_label(name,spelling),count) for name,(spelling,count) in tag_counts.items()]
        # A chosen tag that no listed comic has stays, so that it can be taken out here too.
        rows+=[(name,tag_label(name,spelling),0) for name,spelling in tag_filter.items() if name not in tag_counts]
        rows+=[(name,tag_label(name,spelling),hidden_counts.get(name,0)) for name,spelling in hidden_tags.items()
               if name not in tag_counts]
        wanted=tag_key(self.find.get())
        if wanted:
            rows=[row for row in rows if wanted in row[0] or wanted in tag_key(row[1])]
        return sorted(rows,key=lambda row:(row[0] in hidden_tags,row[0]==NO_TAGS,0 if self.by_name else -row[2],natural(row[0])))

    def fill(self):
        if not self.open():
            return
        table=self.table
        table.tag_configure("hidden",foreground=theme.color("muted"))
        top,chosen=table.yview()[0],table.selection()
        table.delete(*table.get_children())
        for name,label,count in self.rows():
            hidden=name in hidden_tags
            # The comics without tags cannot be hidden: their row has no box there.
            hide="" if name==NO_TAGS else CHECKED if hidden else UNCHECKED
            table.insert("","end",iid="t:"+name,values=(CHECKED if name in tag_filter else UNCHECKED,label,count,hide),
                         tags=("hidden",) if hidden else ())
        if chosen and table.exists(chosen[0]):
            table.selection_set(chosen[0])
            table.focus(chosen[0])
        table.yview_moveto(top)
        table.heading("tag",text=tr("Tag")+(" ▲" if self.by_name else ""))
        table.heading("count",text=tr("Comics")+("" if self.by_name else " ▼"))
        self.clear_button.configure(state="normal" if tag_filter else "disabled")

    def clicked(self,event):
        """A click in the Hide column hides the tag's comics or shows them again; anywhere else on the row, it
        chooses the tag or takes it out of the filter."""
        row=self.table.identify_row(event.y)
        if row and self.table.identify_region(event.x,event.y)=="cell":
            if self.table.column(self.table.identify_column(event.x),"id")=="hide":
                toggle_hidden(row[2:])
            else:
                toggle_tag(row[2:])

    def pressed(self,_=None):
        chosen=self.table.selection()
        if chosen:
            toggle_tag(chosen[0][2:])
        return "break"

tag_panel=TagPanel()

def show_checkboxes():
    """The list's column of boxes is there while Multi-select is on, in the library."""
    wanted=multi_select.get() and search_mode.get()=="library"
    columns=(("check",) if wanted else ())+tuple(COLUMN_LABELS)
    if tuple(tree["displaycolumns"])==columns:
        return
    # ttk leaves the other columns as they are, so the boxes take their width from them, and give it back.
    change=tree.column("check","width") if wanted else -tree.column("check","width")
    for name in ("Title","Author","JM","Status"):
        width=tree.column(name,"width")
        taken=min(change,width-tree.column(name,"minwidth"))
        tree.column(name,width=width-taken)
        change-=taken
        if not change:
            break
    tree.configure(displaycolumns=columns)
    list_boxes.fill()
    cards.changed()

def search_jm_for(text):
    """From the library's empty list: search JMComic for the same words."""
    search_mode.set("jm")
    query.set(text)
    set_search_mode()
    run_jm_search()

def go_to_library(key=None):
    """Back to the whole library, with key selected when it is given."""
    search_mode.set("library")
    query.set("")
    # "Show in library" should reveal this book without dropping unrelated filters or hidden tags.
    if key and key in filter_rows:
        for variable,value in zip((location_filter,status_filter),filter_rows[key]):
            if variable.get() and variable.get()!=value:
                variable.set("")
    set_search_mode()
    if key and tree.exists(key):
        tree.selection_set(key)
        tree.focus(key)
        tree.see(key)
    elif key:
        # The library has it, but a hidden tag keeps it out of the list: that is said, not left to guess.
        hiding=[spelling for name,spelling in split_tags(book(key).get("Tags")).items() if name in hidden_tags]
        if hiding:
            say(tr("{key} is not listed: it has a hidden tag ({tags}).",key=key,tags="、".join(hiding)),"stopped")

def update_search_button(*_):
    """Search JMComic can be clicked when there is something to search for and no search is running. While
    one runs its order cannot change."""
    search_button.configure(state="normal" if query.get().strip() and not jm_results["busy"] else "disabled")
    sort_box.configure(state="disabled" if search_mode.get()=="jm" and jm_results["busy"] else "readonly")

# Until something is searched for, Explore JMComic shows one of the site's own lists, the newest uploads first.
# The one looked at last is kept for this run, and so is what each list gave, so that going back to a list does
# not ask the site again.
BROWSE_LABELS={"latest":"Newest uploads","day":"Today's ranking","week":"This week's ranking","month":"This month's ranking"}
jm_browse="latest"
browse_kept={}

def browse_jm(kind=None,more=False,again=False):
    """Show one of JMComic's own lists where search results go: kind, or the one looked at last. more adds
    its next page; again asks the site for it anew."""
    global jm_browse
    if search_mode.get()!="jm" or jm_results["busy"]:
        return
    kind=jm_browse=kind or jm_results["browse"] or jm_browse
    kept=browse_kept.get(kind)
    if kept and not more and not again:
        jm_results.update(text="",browse=kind,items=list(kept["items"]),total=kept["total"],page=kept["page"],error="",login=False,
                          exclude=[])
        show_jm_results()
        return
    if not more:
        jm_results.update(text="",browse=kind,items=[],total=0,page=0,error="",login=False,exclude=[])
    page=jm_results["page"]+1
    session=JM
    def work():
        items,total=session.browse(kind,page)
        return items,total,{}
    def keep():
        browse_kept[kind]={"items":list(jm_results["items"]),"total":jm_results["total"],"page":jm_results["page"]}
    load_results(work,page,keep)

# My favorites lists the comics that the account which is logged in has marked on JMComic. The site gives
# them a page at a time, 20 comics. A page is fetched when the list on screen ends less than a screenful below
# what is seen: when the tab opens, and then as the list is scrolled toward its end. So scrolling down goes
# through every favorite, and the site is asked for no more than is looked at. Load all fetches the rest in one
# go, a page after another and a moment apart, for looking through the whole list with the search box. What was
# fetched is kept for this run, for each folder and order, as Explore's lists are. run counts the times the list
# was started anew: a page that arrives for an earlier start is dropped. all is set while Load all is at work,
# and check is the look at the end of the list that waits to be taken.
FAVORITE_SORTS={"added":"Date favorited","updated":"Date updated"}
FAVORITES_PAUSE=300
favorite_kept={}
favorite_view={"folder":"0","order":"added","folders":[],"run":0,"all":False,"check":None}

def show_favorites(reload_page=None):
    """Show the current folder and order. Keep its loaded rows visible while a requested page is fetched."""
    results=favorite_results
    if reload_page is not None and results["busy"]:
        return
    favorite_view["run"]+=1
    favorite_view["all"]=False
    place=(favorite_view["folder"],favorite_view["order"])
    kept=favorite_kept.get(place,{})
    results.update(text="",browse="favorites",items=list(kept.get("items",())),total=kept.get("total",0),page=kept.get("page",0),
                   error="",login=False,busy=False)
    results.pop("retry_page",None)
    if kept and reload_page is None:
        if results is jm_results and online_tab():
            show_jm_results()
        near_the_end()
    else:
        load_favorites(results,place,reload_page if kept else 1)

def load_favorites(results,place,page=None):
    """Fetch one page for this folder and order. Only a successful first page replaces the current list."""
    folder,order=place
    page=page or results["page"]+1
    run,session=favorite_view["run"],JM
    before=0 if page==1 else len(results["items"])
    got={}
    results.update(error="",login=False)
    def work():
        items,total,got["folders"]=session.favorites(page,order,folder)
        return items,total,{}
    def wanted():
        return run==favorite_view["run"]
    def done():
        results.pop("retry_page",None)
        favorite_view["folders"]=got["folders"]
        if len(results["items"])==before:
            # The site counts more than it gives: what has come is all there is.
            results["total"]=before
        favorite_kept[place]={"items":list(results["items"]),"total":results["total"],"page":results["page"]}
        if len(results["items"])>=results["total"]:
            favorite_view["all"]=False
        elif favorite_view["all"]:
            # Load all: the next page follows by itself, a moment later.
            root.after(FAVORITES_PAUSE,lambda:load_favorites(results,place) if wanted() and in_use(results) and favorite_view["all"]
                       and not results["busy"] else None)
        else:
            # The page may not have filled the window: then the next one is wanted at once.
            near_the_end()
    def failed(error):
        favorite_view["all"]=False
        results["retry_page"]=page
        if isinstance(error,jm_source.LoggedOut):
            results["login"]=True
            results["error"]=tr("The favorites request failed. Try logging in again.")
        elif isinstance(error,jm_source.Unreachable):
            results["error"]=tr("Could not load this favorites page. Your login was kept. Try again later.")
    load_results(work,page,done,results,failed,wanted,replace=page==1)

def near_the_end():
    """Look in a moment whether My favorites needs its next page: when the list was scrolled or changed its
    length, and when a page has arrived."""
    if favorite_view["check"] is None and search_mode.get()=="favorites":
        favorite_view["check"]=root.after(150,more_favorites)

def more_favorites():
    """Fetch the next page of My favorites when the list ends less than a screenful below what is seen. Not
    while the search box filters: the few comics it leaves would call for every page, which is what Load all
    is for. Not after a page failed either: Load the rest tries it again."""
    favorite_view["check"]=None
    results=favorite_results
    if (search_mode.get()!="favorites" or results is not jm_results or results["busy"] or results["error"] or favorite_view["all"]
            or results["browse"]!="favorites" or len(results["items"])>=results["total"] or query.get().strip()):
        return
    first,last=list_area().yview()
    if 1-last<last-first:
        load_favorites(results,(favorite_view["folder"],favorite_view["order"]))

def list_scrolled(first,last):
    """The list on screen was scrolled or changed its length: the scroll bar follows, and My favorites may
    need its next page."""
    scroll.set(first,last)
    near_the_end()

def favorite_action():
    """What the button at the right of the favorites' row does, by what it says: Load the rest tries the page
    that failed again, Load all fetches every page that has not come, Stop loading ends that."""
    results=favorite_results
    if len(results["items"])>=results["total"]:
        # Nothing is left to load: the button is not shown then.
        return
    if results["error"]:
        if not results["busy"]:
            load_favorites(results,(favorite_view["folder"],favorite_view["order"]),results["retry_page"])
        return
    favorite_view["all"]=not favorite_view["all"]
    if favorite_view["all"] and not results["busy"]:
        load_favorites(results,(favorite_view["folder"],favorite_view["order"]))
    else:
        show_jm_results()

def choose_folder(_=None):
    """Show the folder chosen in the box above My favorites: the first entry is every favorite."""
    index=folder_box.current()
    folder_box.selection_clear()
    folder="0" if index<=0 else favorite_view["folders"][index-1][0]
    if folder!=favorite_view["folder"]:
        favorite_view["folder"]=folder
        show_favorites()

def more_results():
    """The next page of what the list shows: of a search, or of one of JMComic's lists."""
    if jm_results["browse"]:
        browse_jm(more=True)
    else:
        run_jm_search(more=True)

def run_jm_search(event=None,more=False,again=False):
    """Search JMComic for what is in the search box: a whole JM number looks the comic up, anything else is a keyword.
    more adds the next page of the results shown; again searches their words anew, as for another order.
    With nothing in the box, Enter goes back to JMComic's own lists."""
    if search_mode.get()!="jm" or jm_results["busy"]:
        return "break"
    text=jm_results["text"] if more or again else query.get().strip()
    if not text:
        if not more and not again:
            browse_jm()
        return "break"
    if not more:
        # A search by words leaves out the comics with a hidden tag: JMComic does that itself, for "-tag" after
        # the words. A whole JM number is looked up as it is.
        jm_results.update(text=text,browse="",items=[],total=0,page=0,error="",login=False,order=jm_sort,
                          exclude=[] if canon(text) else search_exclusions())
    page=jm_results["page"]+1
    number=canon(text)
    order=jm_results["order"]
    words=" ".join([text]+["-"+tag for tag in jm_results["exclude"]])
    session=JM
    def work():
        if number and not more:
            found=session.lookup(number[2:])
            return [{"number":found["number"],"title":found["title"],"author":"、".join(found["authors"]),"category":""}],1,{found["number"]:found}
        items,total=session.search(words,page,order)
        return items,total,{}
    load_results(work,page)
    return "break"

def load_results(work,page,done=None,results=None,failed=None,wanted=None,*,replace=False):
    """Run work, which gives (results, total, details), in the background and add what it gives to results,
    the state of the tab on screen unless another is given. done() runs after results arrived, failed(error)
    when they did not. What arrives when wanted() says no is dropped: the list was started anew meanwhile."""
    results=jm_results if results is None else results
    session=JM
    results["busy"]=True
    if results is jm_results and online_tab():
        show_jm_results()
    future=jm_call(work)
    def finish():
        if not future.done():
            root.after(100,finish)
            return
        jm_futures.discard(future)
        if results is favorite_results and session is JM:
            keep_session(session)
        if not in_use(results) or (wanted is not None and not wanted()):
            return
        results["busy"]=False
        try:
            items,total,found=future.result()
        except Exception as error:
            results["error"]=jm_message(error)
            # A comic only accounts may see: the empty list offers to log in and search again.
            results["login"]=isinstance(error,jm_source.NotFound) and not JM.user
            if failed is not None:
                failed(error)
        else:
            if session is JM:
                connection["probed_session"] = session
            if replace:
                results["items"]=[]
            known={item["number"] for item in results["items"]}
            results["items"]+=[item for item in items if item["number"] not in known]
            results.update(total=total,page=page)
            results["details"].update(found)
            if done is not None:
                done()
        # Another tab on screen meanwhile: what arrived waits for its own tab.
        if results is jm_results and online_tab():
            show_jm_results()
    root.after(100,finish)

def show_jm_results():
    """Bring the list of an online tab, and the row above it, up to what its state holds."""
    update_search_button()
    items=jm_results["items"]
    words=query.get().strip().casefold() if jm_results is favorite_results else ""
    if words:
        # In My favorites the box filters what is loaded, as it filters the library: nothing is searched online.
        items=[item for item in items if words in f"JM{item['number']} {item['title']} {item['author']} {item['category']}".casefold()]
    # More results are added below the ones shown, which keep their place and selection.
    rows=["jm:"+item["number"] for item in items]
    shown_rows=list(tree.get_children())
    if shown_rows!=rows[:len(shown_rows)]:
        chosen=tree.selection()
        tree.delete(*shown_rows)
        shown_rows=[]
    else:
        chosen=()
    for index,item in enumerate(items):
        key="JM"+item["number"]
        values=(key,item["title"],item["author"],result_status(key),cloud_location(key))
        if index<len(shown_rows):
            tree.item(rows[index],values=values)
        else:
            tree.insert("","end",iid=rows[index],values=values)
    if chosen and all(tree.exists(row) for row in chosen):
        # The list was filled again with the same comic in it.
        tree.selection_set(chosen)
    jm_results["index"]={item["number"]:item for item in jm_results["items"]}
    if jm_results is favorite_results:
        show_favorite_bar(len(items))
        show_empty_state()
        detail()
        return
    shown=len(jm_results["items"])
    # Which of JMComic's lists this is, if it is one; the buttons above the list say so too.
    listed=tr(BROWSE_LABELS[jm_results["browse"]]) if jm_results["browse"] else ""
    browse_choice.set(jm_results["browse"])
    refresh_button.configure(state="normal" if listed and not jm_results["busy"] else "disabled")
    if jm_results["busy"]:
        result_text.set(tr("Loading {list}…",list=listed) if listed else tr("Searching JMComic for “{text}”…",text=jm_results["text"]))
    elif listed:
        result_text.set(tr("{list}: {shown} of {total}",list=listed,shown=shown,total=jm_results["total"]))
    elif jm_results["text"] and jm_results["exclude"]:
        result_text.set(tr("JMComic results for “{text}”, hidden tags left out: {shown} of {total}",text=jm_results["text"],
                           shown=shown,total=jm_results["total"]))
    elif jm_results["text"]:
        result_text.set(tr("JMComic results for “{text}”: {shown} of {total}",text=jm_results["text"],shown=shown,total=jm_results["total"]))
    else:
        result_text.set(tr("JMComic search"))
    if not jm_results["busy"] and 0<shown<jm_results["total"]:
        if not more_button.winfo_manager():
            more_button.pack(side="right",padx=6)
    else:
        more_button.pack_forget()
    show_empty_state()
    detail()

def show_favorite_bar(shown):
    """The row above My favorites: the account's folders when it has any, and how many favorites there are,
    how many of them are loaded, or how many the search box leaves, which is shown."""
    results=favorite_results
    loaded,total=len(results["items"]),results["total"]
    more,filtering=loaded<total,bool(query.get().strip())
    if results["busy"] and not loaded:
        words=tr("Loading your favorites…")
    elif results["error"]:
        words=tr("My favorites: {shown} of {total} loaded · {error}",shown=loaded,total=total,error=results["error"]) if loaded else tr("My favorites")
    elif filtering and more:
        # The box filters what is here: the favorites that have not come are not looked through.
        words=tr("My favorites: {shown} shown · only the {loaded} of {total} that are loaded are filtered",shown=shown,loaded=loaded,total=total)
    elif filtering:
        words=tr("My favorites: {shown} of {total} shown",shown=shown,total=loaded)
    elif results["busy"] or (more and favorite_view["all"]):
        words=tr("My favorites: {shown} of {total} loaded…",shown=loaded,total=total)
    elif more:
        words=tr("My favorites: {shown} of {total} loaded · scroll down for more",shown=loaded,total=total)
    else:
        words=tr("My favorites: {total} comics",total=loaded)
    favorite_text.set(words)
    favorite_refresh.configure(state="disabled" if results["busy"] else "normal")
    if results["login"]:
        if not favorite_relogin.winfo_manager():
            favorite_relogin.pack(side="left",before=favorite_refresh,padx=(0,6))
    else:
        favorite_relogin.pack_forget()
    folders=favorite_view["folders"]
    if folders:
        names=[tr("All favorites")]+[name or number for number,name in folders]
        if names!=getattr(folder_box,"names",None):
            folder_box.configure(values=names)
            folder_box.names=names
        numbers=[number for number,_ in folders]
        folder_box.current(1+numbers.index(favorite_view["folder"]) if favorite_view["folder"] in numbers else 0)
        if not folder_box.winfo_manager():
            folder_label.pack(side="left",padx=(0,4),before=favorite_refresh)
            folder_box.pack(side="left",padx=(0,10),before=favorite_refresh)
    else:
        folder_label.pack_forget()
        folder_box.pack_forget()
    # One button for what is not loaded yet: again after a page that failed, all of it, or no more of it.
    label=(tr("Load the rest") if results["error"] and more and results.get("retry_page",1)>1 else
           tr("Stop loading") if more and favorite_view["all"] else tr("Load all") if more and loaded and not results["error"] else "")
    if label:
        favorite_more.configure(text=label)
        if not favorite_more.winfo_manager():
            favorite_more.pack(side="right",padx=6)
    else:
        favorite_more.pack_forget()

# The cover of a JM result is fetched when the result is selected, shown from memory and never written to
# disk. The covers seen last stay, so going back to a result does not ask the site again.
COVERS_KEPT=20
# In the card views every result in view gets its cover: so many are kept as the site sent them, small files,
# and so many are asked for at a time.
COVER_FILES_KEPT=200
COVER_REQUESTS=3
# A selected result is looked up once the selection has rested this long, in milliseconds: stepping through
# the rows with the arrow keys asks the site about none of them.
DWELL=300
jm_covers={}
jm_cover_data=OrderedDict()
cover_pool=ThreadPoolExecutor(max_workers=COVER_REQUESTS)
cover_state={"generation":0,"loading":set(),"failed":set(),"selected":None,"job":None,"wanted":[],"wanted_job":None}

def forget_covers():
    """On leaving the JM results or changing the account: drop every cover, and those still on their way."""
    jm_covers.clear()
    jm_cover_data.clear()
    thumbnails.forget(keep=lambda key:key[0]!="jm")
    cover_state["generation"]+=1
    cover_state["loading"].clear()
    cover_state["failed"].clear()
    cover_state["wanted"].clear()
    result_selected(None)

def result_selected(number):
    """Note which JM result is selected, None for none, and look it up after it stayed selected for a moment."""
    if cover_state["selected"]==number:
        return
    cover_state["selected"]=number
    if cover_state["job"] is not None:
        root.after_cancel(cover_state["job"])
        cover_state["job"]=None
    if number is None:
        return
    # A cover that failed gets another try when its result is selected again.
    cover_state["failed"].discard(number)
    def load():
        cover_state["job"]=None
        if tree.selection()==("jm:"+number,):
            fetch_details(number)
            fetch_cover(number)
            detail()
    if number not in jm_results["details"] or number not in jm_cover_data:
        cover_state["job"]=root.after(DWELL,load)

def want_cover(number):
    """A card in view has no cover yet. It is asked for once the cards in view have stayed the same for a
    moment, so that scrolling past results asks the site about none of them."""
    if number in jm_cover_data or number in cover_state["loading"] or number in cover_state["wanted"]:
        return
    cover_state["wanted"].append(number)
    if cover_state["wanted_job"] is not None:
        root.after_cancel(cover_state["wanted_job"])
    cover_state["wanted_job"]=root.after(DWELL,fetch_wanted)

def fetch_wanted():
    """Ask for the covers of the cards still in view, a few at a time; the others wait until they show again."""
    cover_state["wanted_job"]=None
    in_view={row[3:] for row in cards.visible() if row.startswith("jm:")}
    cover_state["wanted"][:]=[number for number in cover_state["wanted"] if number in in_view]
    while cover_state["wanted"] and len(cover_state["loading"])<COVER_REQUESTS:
        fetch_cover(cover_state["wanted"].pop(0))

def detail_cover(number):
    """The cover of a result at the size of the details, from what was fetched; None while there is none."""
    photo=jm_covers.get(number)
    if photo is None and number in jm_cover_data:
        try:
            with Image.open(BytesIO(jm_cover_data[number])) as picture:
                picture.thumbnail((theme.px(SIDE_COVER[0]),theme.px(SIDE_COVER[1])))
                photo=jm_covers[number]=ImageTk.PhotoImage(picture)
        except Exception:
            # The text and the download do not depend on the picture.
            del jm_cover_data[number]
            cover_state["failed"].add(number)
            return None
        while len(jm_covers)>COVERS_KEPT:
            del jm_covers[next(iter(jm_covers))]
    return photo

def fetch_cover(number):
    """Read the small cover of a search result into memory, in the background."""
    if number in jm_cover_data or number in cover_state["loading"]:
        return
    cover_state["loading"].add(number)
    generation=cover_state["generation"]
    # Covers have threads of their own, so a page of cards does not hold up a search or a lookup.
    future=cover_pool.submit(JM.cover,number)
    jm_futures.add(future)
    def finish():
        if not future.done():
            root.after(150,finish)
            return
        jm_futures.discard(future)
        if generation!=cover_state["generation"]:
            return
        cover_state["loading"].discard(number)
        try:
            jm_cover_data[number]=bytes(future.result())
        except Exception:
            # The text and the download do not depend on the picture.
            cover_state["failed"].add(number)
        while len(jm_cover_data)>COVER_FILES_KEPT:
            jm_cover_data.popitem(last=False)
        # A cover that arrives late belongs to its own result: it shows only if that one is still selected.
        if tree.selection()==("jm:"+number,):
            detail()
        cards.changed()
        fetch_wanted()
    root.after(150,finish)

def fetch_details(number):
    """Look a search result up in the background, once, for its tags and the rest."""
    details=jm_results["details"]
    if number in details:
        return
    details[number]=None
    future=jm_call(JM.lookup,number)
    def finish():
        if not future.done():
            root.after(150,finish)
            return
        jm_futures.discard(future)
        if details is not jm_results["details"]:
            return
        try:
            details[number]=future.result()
        except Exception as error:
            details[number]={"error":jm_message(error)}
        if tree.selection()==("jm:"+number,):
            detail()
    root.after(150,finish)

def offer(frame,buttons,choices,across=False):
    """Show buttons for choices, (text, command) pairs, in order; reconfigured in place while they stay the same.
    They are stacked, or side by side with across."""
    signature=tuple(text for text,_ in choices)
    for button,(text,command) in zip(buttons,choices):
        button.configure(text=text,command=command)
    if getattr(frame,"signature",None)!=signature:
        for button in buttons:
            button.pack_forget()
        for button,_ in zip(buttons,choices):
            if across:
                button.pack(side="left",padx=(0,6))
            else:
                button.pack(fill="x",pady=2)
        frame.signature=signature

def show_panel(panel):
    """The buttons of one library comic, of several, or of a JM result, above the details."""
    # An empty grid keeps its previous requested height. Collapse the embedded window as well.
    panels.grid_propagate(panel is not None)
    if panel is None:
        panels.configure(width=1, height=1)
    for each in (single_panel,multi_panel,result_panel):
        if each is not panel:
            each.grid_remove()
        elif not each.winfo_manager():
            each.grid(row=0,column=0,sticky="ew")

def show_info(key,text,cover=None,load_cover=None,note="",links=()):
    """Fill the area below the buttons with a cover, or note in its place, and text.

    cover names the picture and load_cover() gives its PhotoImage. links are the tags in text, as
    (start, end, key): each can be clicked. The same content again changes nothing, so a refresh does
    not scroll the side back; the side of another key starts at the top, at its buttons.
    """
    signature=(key,text,cover,note,tuple(links),tuple(tag_filter))
    if signature==info["shown"]:
        return
    photo=None
    if load_cover is not None:
        try:
            photo=load_cover()
        except (OSError,ValueError):
            note=tr("Cover unavailable")
    top=info_text.yview()[0] if key is not None and key==info["key"] else 0.0
    info_text.configure(state="normal")
    # Up to the last newline: a deletion that takes it takes the newline before the mark instead.
    info_text.delete("details","end-1c")
    if photo is not None:
        info_text.image_create("end",image=photo)
        info_text.insert("end","\n")
        info_text.tag_add("cover","details","end-1c")
    elif note:
        info_text.insert("end",note+"\n","cover")
    position=0
    for start,end,name in links:
        info_text.insert("end",text[position:start])
        info_text.insert("end",text[start:end],("tag","tag-on" if name in tag_filter else "tag-off","tag:"+name))
        position=end
    info_text.insert("end",text[position:])
    info_text.configure(state="disabled")
    # The widget shows the picture only while something refers to it.
    info.update(shown=signature,key=key,photo=photo)
    info_text.yview_moveto(top)

def transfer_text(task):
    if task["state"]=="waiting":
        if tasks.paused and task["kind"]=="download":
            return tr("Queue paused")+" · "+tasks.paused
        return tr("In download queue · No. {position}",position=tasks.waiting(task["kind"]).index(task)+1)
    text=task_status(task)
    if task["kind"]=="cloud" and task["state"]=="running" and task["report"]:
        text=task["operation"]+" · "+text
    return task_feedback.with_percent(task,text)


def task_text(key):
    """What the download of key is doing or how it ended; "" without one."""
    task=tasks.of(key)
    if task is None or (task["state"]=="done" and not readable().get(key)):
        # Added once, but its ZIP is gone again: the download says nothing about the comic as it is now.
        return ""
    return transfer_text(task) if task["state"]=="running" else task_detail(task)

def download_choices_for(key,first):
    """The buttons for a comic without a ZIP, by its download: (text, command) pairs. first is the text of
    the button that starts a download."""
    task=tasks.of(key)
    if task is None or task["state"] not in ("running","waiting","cancelling","failed"):
        return [(first,lambda:tasks.download([key]))]
    return task_choices(task)

def update_download_panel():
    """Re-evaluate the single selection on task ticks, including saves from R2."""
    key = current()
    if key:
        selection = selection_for(key)
        if set(availability.get("hashes", {}).get(key, ())) != selection.local:
            forget_readable()
            # The selection itself may disappear under a filter. Finish drawing it before relisting.
            root.after_idle(lambda:refresh(announce=False))
        task, progress, choices = None, "", ()
        if not selection.local and selection.transfer in ("running", "waiting", "cancelling", "failed"):
            task = library_transfer(key)
            progress, choices = transfer_text(task), task_choices(task)
        single_panel.show(selection, busy=import_running or switch_pending or tasks.stopping,
                          pending=tasks.pending(key), progress=progress, choices=choices, task=task)
    selected = tree.selection()
    if len(selected) == 1 and selected[0].startswith("jm:"):
        update_result_actions(selected[0][3:])
    elif len(selected) > 1 and not online_tab():
        show_multi_progress(selected)


def download_one():
    key = current()
    if key and not tasks.pending(key):
        tasks.download([key], None if selection_for(key).can_write else "local")


def save_one():
    key = current()
    if key and not tasks.pending(key) and selection_for(key).verified and cloud.books.get(key, {}).get("editions"):
        receive_cloud(key, cloud.books[key])


def show_result_transfer(key,task):
    active=task and task["state"] in ("running","waiting","cancelling","failed")
    transfer_bar.show(task if active else None)
    if active:
        role={"failed":"error","waiting":"warning","cancelling":"warning"}.get(task["state"],"transfer")
        transfer_label.configure(foreground=theme.color(role))
        result_state.set(transfer_text(task))
        if task["state"]=="running":
            transfer_bar.pack(fill="x",pady=(theme.px(4),theme.px(8)))
        else:
            transfer_bar.pack_forget()
    else:
        transfer_bar.pack_forget()
        transfer_label.configure(foreground=theme.color("success" if task and task["state"]=="done" else "muted"))
        result_state.set(task_text(key))
    if result_state.get():
        if not result_feedback.winfo_manager():
            result_feedback.pack(fill="x",before=result_actions)
    else:
        result_feedback.pack_forget()


def update_result_actions(number):
    key="JM"+number
    task=library_transfer(key)
    active=task and task["state"] in ("running","waiting","cancelling")
    if active:
        choices=[]
    elif in_library(key):
        choices=[(tr("Show in library"),lambda:go_to_library(key))]
        if not readable().get(key):
            choices+=download_choices_for(key,tr("Download to library"))
    else:
        choices=download_choices_for(key,tr("Download and add"))
        choices.append((tr("Add to library"),lambda:add_to_library(number)))
    # What has its ZIP is read from the library; anything else can be read online without downloading it.
    if readable().get(key):
        choices.append((tr("Read"),lambda:read(key)))
        choices.append((tr("Upload to cloud"),lambda:upload_selected([key])))
    elif not active and cloud.books.get(key,{}).get("editions"):
        choices=[(tr("Show in library"),lambda:go_to_library(key))]
        if task and task["kind"]=="cloud" and task["state"]=="failed":
            choices+=task_choices(task)
        else:
            choices.append((tr("Save to this device"),lambda:receive_cloud(key,cloud.books[key])))
    choices.append((tr("Read online"),lambda:read_online(number)))
    choices.append((tr("Comments"),lambda:show_comments(number,comic_title(key))))
    if active:
        choices.extend(task_choices(task))
    offer(result_actions,result_choices,choices)
    for button,(text,_) in zip(result_choices,choices):
        if text==tr("Upload to cloud") and not cloud.writable:
            button.configure(state="disabled")
            continue
        if text==tr("Add to library"):
            button.configure(state="disabled" if number in adding or switch_pending else "normal")
            continue
        button.configure(state="disabled" if text not in (tr("Show in library"),tr("Cancel this download"),tr("Test connection…"),
                                                           tr("Read"),tr("Read online"),tr("Comments"))
                         and (switch_pending or tasks.stopping) else "normal")
    show_result_transfer(key,task)

# The JM numbers of the comics being added to the library without their files, while JMComic is asked.
adding=set()

def keep_in_library(key,details,picture=None):
    """Write a comic of JMComic into the catalog without its file: its details, and picture, the bytes of JMComic's
    cover, as its cover when it has none yet. What the library already holds of it stays."""
    image=None
    if picture:
        try:
            with Image.open(BytesIO(picture)) as opened:
                opened.load()
                image=opened.copy()
        except (OSError,ValueError,Image.DecompressionBombError):
            # The details are worth having without the picture.
            image=None
    with db:
        save(key,fill_details(book(key),catalog_fields(details,details.get("pages"))))
        if image is not None and not current_cover(db,library,key):
            thumb(key,image)

def add_to_library(number):
    """Keep a comic of JMComic in the library without downloading it: its details as JMComic gives them, and its
    cover. In the library it is listed without a file: it can be read online from there, and downloaded later."""
    key="JM"+number
    if number in adding or in_library(key):
        return
    found=jm_results["details"].get(number)
    known=found if found and "error" not in found else None
    # JMComic's details of one comic do not say when it was updated; the list it was chosen from did.
    updated=result_of(key).get("updated","")
    session=JM
    def fetch():
        # In a JM thread. The cover is the large one, as a check of the library's details takes it.
        details=known or session.lookup(number)
        try:
            picture=session.cover(number,small=False)
        except jm_source.JmError:
            picture=None
        return details,picture
    adding.add(number)
    say(tr("Adding {key} to the library…",key=key))
    update_download_panel()
    future=jm_call(fetch)
    def finish():
        if not future.done():
            root.after(150,finish)
            return
        jm_futures.discard(future)
        adding.discard(number)
        try:
            details,picture=future.result()
            keep_in_library(key,{**details,"updated":details.get("updated") or updated},picture)
        except jm_source.JmError as error:
            say(tr("Could not add {key} to the library: {reason}",key=key,reason=jm_message(error)),"failed")
        except (OSError,ValueError,sqlite3.Error) as error:
            say(tr("Could not add {key} to the library: {reason}",key=key,reason=error),"failed")
        else:
            say(tr("Added {key} to the library without downloading it",key=key),"ok")
        if search_mode.get()=="library":
            refresh(announce=False)
        else:
            if tree.exists("jm:"+number):
                tree.set("jm:"+number,"Status",result_status(key))
            cards.changed()
            update_download_panel()
    root.after(150,finish)

def show_result_detail(number):
    key="JM"+number
    item=next((item for item in jm_results["items"] if item["number"]==number),{})
    found=jm_results["details"].get(number)
    lines=[f"{key}\n{item.get('title','')}"]
    if found is None:
        # What the search itself gave shows at once; the rest follows once the result stayed selected.
        for field,value in (("Author",item.get("author")),("Updated",item.get("updated"))):
            if value:
                lines.append(f"{field_name(field)}\n{value}")
        lines.append(tr("Loading details…"))
    elif "error" in found:
        lines.append(found["error"])
    else:
        for label,value in ((field_name("Author"),"、".join(found["authors"])),(field_name("Tags"),"、".join(found["tags"])),
                            (field_name("Work / series"),"、".join(found["works"])),(field_name("Pages"),str(found["pages"] or "")),
                            (tr("Chapters"),str(found["chapters"])),(field_name("Listed"),found["published"]),
                            (field_name("Updated"),found.get("updated") or item.get("updated",""))):
            if value:
                lines.append(f"{label}\n{value}")
        # Rounded figures, as the site gives them, and the number of comments.
        popularity=[tr(text,count=found[field]) for text,field in (("Likes {count}","likes"),("Views {count}","views"),
                                                                   ("Comments {count}","comments")) if found.get(field)]
        if popularity:
            lines.append(" · ".join(popularity))
    result_details.set("\n\n".join(lines))
    photo=detail_cover(number)
    if photo is not None:
        # Shown last, dropped last.
        jm_covers[number]=jm_covers.pop(number)
        show_info("jm:"+number,result_details.get(),("jm",number),lambda:photo)
    else:
        show_info("jm:"+number,result_details.get(),
                  note=tr("Cover unavailable for now") if number in cover_state["failed"] else tr("Loading the cover…"))
    result_selected(number)
    update_result_actions(number)

def transfer_pending(key):
    task=library_transfer(key)
    return bool(task and task["state"] in ("running","waiting","cancelling"))


def show_multi_progress(keys):
    can_read=sum(1 for key in keys if readable().get(key))
    queued=sum(1 for key in keys if not readable().get(key) and transfer_pending(key))
    missing=len(keys)-can_read-queued
    multi_text.set(tr("{count} comics selected",count=len(keys))+"\n\n"+
                   tr("{readable} can be read · {missing} without a ZIP · {queued} downloading or waiting",
                      readable=can_read,missing=missing,queued=queued))
    multi_download.configure(text=tr("{count} downloads in progress or queued",count=queued) if queued and not missing else
                             tr("Download the missing ones ({count})",count=missing),
                             state="normal" if missing and not (switch_pending or tasks.stopping) else "disabled")


def show_multi_detail(keys):
    show_info(None,"")
    show_multi_progress(keys)
    multi_upload.configure(state="normal" if cloud.writable and any(readable().get(k) for k in keys) else "disabled")
    multi_verify.configure(text=tr("Verify and update selected details ({count})",count=len(keys)),
                           state="disabled" if switch_pending or tasks.stopping else "normal")
    for button in (multi_export,multi_trash):
        button.configure(state="disabled" if import_running or switch_pending else "normal")
    differing=sum(1 for key in keys if editions_differ(key))
    if differing:
        busy=import_running or switch_pending
        multi_use_cloud.configure(text=tr("Replace local with cloud editions ({count})",count=differing),
                                  state="normal" if cloud.store and not busy else "disabled")
        multi_use_local.configure(text=tr("Replace cloud with local editions ({count})",count=differing),
                                  state="normal" if cloud.writable and not busy else "disabled")
        if not multi_use_cloud.winfo_manager():
            multi_use_cloud.pack(fill="x",pady=2,after=multi_upload)
            multi_use_local.pack(fill="x",pady=2,after=multi_use_cloud)
    else:
        multi_use_cloud.pack_forget()
        multi_use_local.pack_forget()

def has_edition(key):
    return db.execute("SELECT 1 FROM editions WHERE id=?",(key,)).fetchone() is not None

def download_selected():
    """Queue the selected comics that have no readable ZIP; one queue, each JM number once."""
    keys=selected_keys()
    can_read=sum(1 for key in keys if readable().get(key))
    already=sum(1 for key in keys if not readable().get(key) and transfer_pending(key))
    destination = r2_ui.destination(root, cloud.writable)
    if destination is None:
        return
    jm_keys = []
    queued = 0
    for key in keys:
        if readable().get(key) or transfer_pending(key):
            continue
        versions = cloud.books.get(key, {}).get("editions", {})
        if not versions:
            jm_keys.append(key)
        elif destination != "cloud":
            for edition in versions.items():
                receive_cloud(key,cloud.books[key],edition=edition,batch=True)
                queued += 1
    # Render the whole batch once, even if every download is from R2.
    if jm_keys:
        queued += tasks.download(jm_keys,destination)
    else:
        show_tasks()
    if not queued:
        say(tr("Queued {count} downloads · skipped {readable} that can be read and {queued} already queued",
               count=queued,readable=can_read,queued=already),notice=False)

def update_login_button():
    """The login button says whether an account is logged in, and My favorites is a tab while one is. Without
    an account the tab goes, and Explore JMComic takes its place if it was on screen."""
    login_button.configure(text=tr("JM account ({name})",name=JM.user) if JM.user else tr("Log in to JMComic…"),
                           state="normal",command=log_in)
    favorites_tab.configure(state="normal")
    root.after_idle(arrange_header)
    if JM.user:
        if not favorites_tab.winfo_manager():
            favorites_tab.pack(side="left")
    else:
        favorites_tab.pack_forget()
        if search_mode.get()=="favorites":
            search_mode.set("jm")
            set_search_mode()

def use_jm_session(session):
    global JM,jm_results
    previous_id=JM.session_data().get("user_id")
    same_account=previous_id and previous_id==session.session_data().get("user_id")
    retry_page=favorite_results.get("retry_page") if same_account else None
    JM=session
    new_jm_results()
    jm_results=favorite_results if search_mode.get()=="favorites" else explore_results
    # Another account may see other covers.
    forget_covers()
    # Another account may be shown other lists, and has favorites and folders of its own.
    browse_kept.clear()
    if not same_account:
        favorite_kept.clear()
        favorite_view.update(folder="0",folders=[])
    favorite_view.update(run=favorite_view["run"]+1,all=False)
    update_login_button()
    account_window.session_changed()
    if search_mode.get()=="jm":
        show_jm_results()
        browse_jm()
    elif search_mode.get()=="favorites":
        show_favorites(reload_page=retry_page)

def log_out():
    """Log out of JMComic: the login of this session, and the one kept in the library. Returns whether it was done."""
    try:
        write_session(library,None)
    except OSError as error:
        messagebox.showerror(tr("Could not save the changes"),str(error),parent=root)
        return False
    JM.logout()
    use_jm_session(jm_source.Source())
    say(tr("Logged out of JMComic"),"ok")
    # A JM component that waited for the login to end.
    try_new_component()
    return True

def log_in(then=None,*,again=False,username=""):
    """Offer the remembered login. Only submitting the form starts a JM login and its pending action."""
    if JM.user and not again:
        if then is None:
            account_window.show()
        else:
            then()
        return
    window=dialogs.Window(root)
    window.title(tr("Log in to JMComic"))
    window.resizable(False,False)
    window.transient(root)
    frame=ttk.Frame(window,padding=16)
    frame.pack(fill="both",expand=True)
    status=WrapLabel(frame,340,justify="left")
    def show_error(message):
        status.set(message)
        status.grid(row=4,column=0,columnspan=2,sticky="w",pady=(6,0))
    credentials=saved=None
    try:
        credentials=JMLoginCredentials(library)
        saved=credentials.read()
    except Exception:
        show_error(tr("Could not read the saved login."))
    account=username or (saved[0] if saved else "")
    if again and JM.user:
        account=JM.user
    ttk.Label(frame,text=tr("Account")).grid(row=0,column=0,sticky="w",pady=4)
    name=ttk.Entry(frame,width=32)
    name.grid(row=0,column=1,pady=4)
    name.insert(0,account)
    ttk.Label(frame,text=tr("Password")).grid(row=1,column=0,sticky="w",pady=4,padx=(0,8))
    password=ttk.Entry(frame,width=32,show="•")
    password.grid(row=1,column=1,pady=4)
    autofilled=bool(saved and account==saved[0])
    if autofilled:
        password.insert(0,saved[1])
        def change_account(new_name):
            if new_name!=account:
                if saved and password.get()==saved[1]:
                    password.delete(0,"end")
                name.configure(validate="none")
            return True
        name.configure(validate="key",validatecommand=(name.register(change_account),"%P"))
    remember=tk.BooleanVar(master=window,value=not again or read_session(library) is not None)
    keep=ttk.Checkbutton(frame,text=tr("Keep me logged in"),variable=remember)
    keep.grid(row=2,column=0,columnspan=2,sticky="w")
    remember_credentials=tk.BooleanVar(master=window,value=autofilled)
    def toggle_credentials():
        nonlocal saved
        if remember_credentials.get() or not saved or saved[0]!=account:
            return
        try:
            credentials.forget()
        except Exception:
            remember_credentials.set(True)
            show_error(tr("Could not remove the saved login files."))
        else:
            if password.get()==saved[1]:
                password.delete(0,"end")
            saved=None
            status.grid_remove()
    save_login=ttk.Checkbutton(frame,text=tr("Remember account and password"),variable=remember_credentials,command=toggle_credentials)
    save_login.grid(row=3,column=0,columnspan=2,sticky="w")
    if credentials is None:
        save_login.configure(state="disabled")
    buttons=ttk.Frame(frame)
    buttons.grid(row=5,column=0,columnspan=2,sticky="e",pady=(8,0))
    def set_pending(pending):
        state="disabled" if pending else "normal"
        for widget in (name,password,keep,submit_button):
            widget.configure(state=state)
        submit_button.configure(text=tr("Logging in…") if pending else tr("Log in"))
        if credentials is not None:
            save_login.configure(state=state)
    def submit(_=None):
        if submit_button.instate(["disabled"]):
            return
        user,secret=name.get().strip(),password.get()
        if not user or not secret:
            show_error(tr("Enter the account name and the password."))
            return
        status.grid_remove()
        set_pending(True)
        previous=JM
        candidate=jm_source.Source()
        future=jm_call(candidate.login,user,secret)
        def finish():
            if not future.done():
                root.after(100,finish)
                return
            jm_futures.discard(future)
            if not window.winfo_exists():
                return
            if JM is not previous:
                show_error(tr("Enter the account name and the password."))
                set_pending(False)
                return
            try:
                future.result()
            except Exception as error:
                show_error(jm_message(error))
                set_pending(False)
                return
            try:
                write_session(library,candidate.session_data() if remember.get() else None)
            except (OSError,ValueError) as error:
                messagebox.showwarning(tr("Keep me logged in"),tr("Logged in for this session only. {reason}",reason=error),parent=window)
            if remember_credentials.get() and saved!=(user,secret):
                try:
                    credentials.save(user,secret)
                except Exception:
                    messagebox.showwarning(tr("Remember account and password"),
                                           tr("Logged in, but the login files could not be saved in this library."),parent=window)
            window.destroy()
            repeat_search=search_mode.get()=="jm" and query.get().strip()==jm_results["text"]
            use_jm_session(candidate)
            say(tr("Logged in to JMComic as {name}",name=user),"ok")
            if repeat_search:
                run_jm_search()
            if then is not None:
                then()
        root.after(100,finish)
    submit_button=ttk.Button(buttons,text=tr("Log in"),command=submit)
    submit_button.pack(side="right")
    ttk.Button(buttons,text=tr("Cancel"),command=window.destroy).pack(side="right",padx=(0,6))
    window.bind("<Return>",submit)
    window.bind("<Escape>",lambda _:window.destroy())
    if autofilled:
        submit_button.focus_set()
    else:
        (password if account else name).focus_set()
    try:
        window.grab_set()
    except tk.TclError:
        pass

def run_jm_probe(request, done):
    """Run a startup request without holding up the window or keeping the app alive on exit."""
    problem = None

    def probe():
        nonlocal problem
        try:
            request()
        except Exception as error:
            problem = error

    worker = threading.Thread(target=probe, daemon=True)
    worker.start()

    def finish():
        if worker.is_alive() or switch_pending or tasks.stopping:
            root.after(100, finish)
            return
        done(problem)
    root.after(100, finish)

def check_saved_login():
    """Check a kept session once. Only an explicit refusal warrants sending a remembered password."""
    session = JM
    if not session.user:
        return
    saved = session.session_data()
    username = saved["username"]
    login_button.configure(text=tr("Checking JM login…"), state="disabled")
    favorites_tab.configure(state="disabled")
    root.after_idle(arrange_header)

    def current():
        if JM is not session:
            return False
        if session.user != username or read_session(library) != saved:
            update_login_button()
            return False
        return True

    def prompt(message):
        use_jm_session(jm_source.Source())
        login_button.configure(text=tr("Log in again…"), command=lambda: log_in(username=username))
        say(message, "stopped")

    def checked(error):
        if not current():
            return
        if not isinstance(error, jm_source.LoggedOut):
            update_login_button()
            if error is None:
                keep_session(session)
            else:
                say(tr("Could not check your JM login. Your session was kept."), "stopped", notice=False)
            return
        try:
            pair = JMLoginCredentials(library).read()
        except (OSError, ValueError, ImportError):
            prompt(tr("Could not read the saved login."))
            return
        if not pair or pair[0] != username:
            prompt(tr("Your JM login expired. Log in again."))
            return

        # Use a fresh client, just as the login dialog does. Never retry a rejected password.
        candidate = jm_source.Source()
        login_button.configure(text=tr("Logging in…"))

        def signed_in(problem):
            if not current():
                return
            if problem is not None:
                prompt(jm_message(problem))
                return
            data = candidate.session_data()
            if data.get("username") != username or (saved["user_id"] and data.get("user_id") != saved["user_id"]):
                prompt(tr("Your JM login expired. Log in again."))
                return
            try:
                write_session(library, data)
            except ValueError:
                prompt(tr("JMComic did not return a reusable login."))
                return
            except OSError as error:
                say(tr("Logged in for this session only. {reason}", reason=error), "stopped")
            use_jm_session(candidate)

        run_jm_probe(lambda: candidate.login(*pair), signed_in)

    run_jm_probe(session.account, checked)

connection = {"catalog": "", "pages": "", "time": "", "probed_session": None}

def check_jm_connection(*, at_startup):
    """Check the reader's JM session off the UI thread. Resume any books requested meanwhile."""
    session = JM
    pending_jm_reads[session] = []

    def finish(problem):
        waiting = pending_jm_reads.pop(session)
        if session is JM:
            # Explore or a manual connection test may already have reached JM during the probe.
            reachable = problem is None or connection["probed_session"] is session
            connection["time"] = datetime.datetime.now().strftime("%H:%M:%S")
            connection["catalog"] = tr("The catalog is reachable") if reachable else jm_message(problem)
            if not reachable and at_startup:
                title = tr("Could not connect to JMComic")
                advice = tr("You can keep using your local library. To try again, choose Read online.")
                say(title, "failed", notice=False)
                messagebox.showwarning(title, f"{connection['catalog']}\n\n{advice}", parent=root)
                return
            connection["probed_session"] = session
        # An explicit retry can still open a specific comic if only the catalog endpoint is down.
        for number in waiting:
            read_jm_online(number)
    run_jm_probe(session.test_catalog, finish)

def test_connection():
    """Test the catalog service, and with one comic selected the pages of that comic, separately."""
    selection=tree.selection()
    key=current() or ("JM"+selection[0][3:] if len(selection)==1 and selection[0].startswith("jm:") else None)
    window=dialogs.Window(root)
    window.title(tr("Test connection"))
    window.resizable(False,False)
    window.transient(root)
    frame=ttk.Frame(window,padding=16)
    frame.pack(fill="both",expand=True)
    catalog=tk.StringVar(master=window,value=connection["catalog"] or tr("Not tested"))
    pages=tk.StringVar(master=window,value=connection["pages"] or tr("Not tested"))
    when=tk.StringVar(master=window,value=tr("Last test: {time}",time=connection["time"]) if connection["time"] else "")
    for row,(label,value) in enumerate(((tr("Catalog service"),catalog),(tr("Comic images"),pages))):
        ttk.Label(frame,text=label).grid(row=row,column=0,sticky="nw",pady=4,padx=(0,12))
        WrapLabel(frame,320,textvariable=value,justify="left").grid(row=row,column=1,sticky="w",pady=4)
    ttk.Label(frame,textvariable=when).grid(row=2,column=0,columnspan=2,sticky="w",pady=(8,0))
    def run():
        button.configure(state="disabled")
        catalog.set(tr("Testing…"))
        pages.set(tr("Testing…") if key else tr("Not tested · select one comic to test its images"))
        folder=Path(tempfile.mkdtemp(prefix="jm-test-",dir=temp_dir))
        session = JM
        def work():
            out={}
            try:
                out["catalog"] = session.test_catalog()
            except Exception as error:
                out["catalog error"]=error
            if key:
                try:
                    out["pages"] = session.test_images(key[2:], folder)
                except Exception as error:
                    out["pages error"]=error
            return out
        future=jm_call(work)
        def finish():
            if not future.done():
                root.after(150,finish)
                return
            shutil.rmtree(folder,ignore_errors=True)
            out=future.result()
            if session is JM and "catalog" in out:
                connection["probed_session"] = session
            connection["catalog"]=tr("The catalog is reachable") if "catalog" in out else jm_message(out["catalog error"])
            if key:
                connection["pages"]=(tr("Images of {key} can be loaded",key=key) if "pages" in out
                                     else jm_message(out["pages error"]))
            connection["time"]=datetime.datetime.now().strftime("%H:%M:%S")
            if window.winfo_exists():
                catalog.set(connection["catalog"])
                pages.set(connection["pages"] if key else tr("Not tested · select one comic to test its images"))
                when.set(tr("Last test: {time}",time=connection["time"]))
                button.configure(state="normal")
        root.after(150,finish)
    button=ttk.Button(frame,text=tr("Test this comic's connection") if key else tr("Test connection"),command=run)
    button.grid(row=3,column=1,sticky="e",pady=(12,0))
    window.bind("<Escape>",lambda _:window.destroy())

# The JM account window: the details of the account that is logged in, its daily check-in on the site, its page on
# the website, and logging out. What it shows is read from the site when the window first needs it in a run, and
# again with Refresh and after a check-in; nothing of it is saved. The site counts its days by China's time (see
# jm_source.site_day), which is not the computer's day everywhere.
class AccountWindow:
    PARTS=("profile","calendar")

    def __init__(self):
        self.window=None
        self.reset(None)

    def reset(self,session):
        """Forget what was read for another session. The answer to a login describes the account already."""
        self.session=session
        self.profile=getattr(session,"profile",None)
        self.profile_time=datetime.datetime.now().strftime("%H:%M:%S") if self.profile else ""
        self.calendar=None
        self.problem={"profile":"","calendar":""}
        self.busy=set()
        self.result=("","")

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def show(self):
        """Open the window, or bring it to the front. What it has not read yet in this run is read now."""
        if self.session is not JM:
            self.reset(JM)
        if not self.open():
            self.build()
        if self.profile is None and "profile" not in self.busy:
            self.read("profile")
        if self.calendar is None and "calendar" not in self.busy:
            self.read("calendar")
        self.fill()
        # Shown with all it holds: it is placed in the middle of the screen at its whole size.
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()

    def session_changed(self):
        """Update the window when the user logs in or out."""
        if not JM.user:
            self.close()
            self.reset(None)
        elif self.open() and self.session is not JM:
            self.show()

    def close(self):
        if self.open():
            self.window.destroy()
        self.window=None

    def build(self):
        window=self.window=dialogs.Window(root)
        window.title(tr("JMComic account"))
        window.resizable(False,False)
        window.transient(root)
        window.protocol("WM_DELETE_WINDOW",self.close)
        window.bind("<Escape>",lambda _:self.close())
        self.bold=tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold")
        frame=ttk.Frame(window,padding=16)
        frame.pack(fill="both",expand=True)
        # The account.
        self.values={}
        for row,(name,label) in enumerate((("name",tr("Account")),("level",tr("Level")),("exp",tr("Experience")),
                                           ("coins",tr("Coins")),("favorites",tr("Favorites")))):
            ttk.Label(frame,text=label).grid(row=row,column=0,sticky="w",pady=2,padx=(0,12))
            self.values[name]=tk.StringVar(master=window)
            ttk.Label(frame,textvariable=self.values[name]).grid(row=row,column=1,sticky="w",pady=2)
        self.exp_bar=ttk.Progressbar(frame,mode="determinate",length=theme.px(140),maximum=100)
        self.exp_bar.grid(row=2,column=2,sticky="w",padx=(12,0))
        self.when=tk.StringVar(master=window)
        WrapLabel(frame,400,textvariable=self.when,justify="left",foreground=theme.color("muted")).grid(
            row=5,column=0,columnspan=3,sticky="w",pady=(6,0))
        account_buttons=ttk.Frame(frame)
        account_buttons.grid(row=6,column=0,columnspan=3,sticky="w",pady=(8,0))
        self.refresh_button=ttk.Button(account_buttons,text=tr("Refresh"),command=self.refresh)
        self.refresh_button.pack(side="left")
        hint(self.refresh_button,tr("Read the account's details and this month's check-in from JMComic again."),
             lambda:tr("Reading from JMComic…"))
        self.website_button=ttk.Button(account_buttons,text=tr("Open on JMComic's website"),command=self.open_website)
        self.website_button.pack(side="left",padx=6)
        hint(self.website_button,tr("Open your page on JMComic's website in the browser. The browser logs in to the website on its own."),
             lambda:tr("Finding JMComic's website…"))
        ttk.Separator(frame).grid(row=7,column=0,columnspan=3,sticky="ew",pady=12)
        # The daily check-in.
        ttk.Label(frame,text=tr("Daily check-in"),font=self.bold).grid(row=8,column=0,columnspan=3,sticky="w")
        self.event=tk.StringVar(master=window)
        WrapLabel(frame,400,textvariable=self.event,justify="left").grid(row=9,column=0,columnspan=3,sticky="w",pady=(2,6))
        self.days=ttk.Frame(frame)
        self.days.grid(row=10,column=0,columnspan=3,sticky="w")
        WrapLabel(frame,400,justify="left",foreground=theme.color("muted"),
                  text=tr("✓ checked in · – missed · ★ bonus day · the boxed day is today on JMComic")).grid(
            row=11,column=0,columnspan=3,sticky="w",pady=(4,0))
        self.rewards=tk.StringVar(master=window)
        WrapLabel(frame,400,textvariable=self.rewards,justify="left").grid(row=12,column=0,columnspan=3,sticky="w",pady=(6,0))
        check_row=ttk.Frame(frame)
        check_row.grid(row=13,column=0,columnspan=3,sticky="w",pady=(10,0))
        self.check_button=ttk.Button(check_row,text=tr("Check in"),command=self.check_in)
        self.check_button.pack(side="left")
        hint(self.check_button,tr("Check in for today, for its coins and experience. The day is JMComic's, by China's time."),
             lambda:tr("Checking in…"))
        self.result_text=tk.StringVar(master=window)
        self.result_label=WrapLabel(check_row,300,textvariable=self.result_text,justify="left")
        self.result_label.pack(side="left",padx=(10,0))
        ttk.Separator(frame).grid(row=14,column=0,columnspan=3,sticky="ew",pady=12)
        bottom=ttk.Frame(frame)
        bottom.grid(row=15,column=0,columnspan=3,sticky="ew")
        logout_button=ttk.Button(bottom,text=tr("Log out of JMComic"),command=log_out)
        logout_button.pack(side="left")
        hint(logout_button,tr("End this JM session. An account and password you chose to remember stay available for the next login."))
        ttk.Button(bottom,text=tr("Log in again…"),command=lambda:log_in(again=True)).pack(side="left",padx=6)
        ttk.Button(bottom,text=tr("Close"),command=self.close).pack(side="right")

    def fill(self):
        """Show what is known of the account and of its check-in, and which buttons can be used."""
        if not self.open():
            return
        profile,dash=self.profile or {},"—"
        known=lambda value:dash if value is None else str(value)
        self.values["name"].set(profile.get("username") or JM.user or dash)
        level,level_name=profile.get("level"),profile.get("level_name")
        self.values["level"].set(tr("{name} · Lv.{level}",name=level_name,level=level) if level_name and level is not None else
                                 level_name or (f"Lv.{level}" if level is not None else dash))
        exp,next_exp,percent=profile.get("exp"),profile.get("next_exp"),profile.get("exp_percent")
        self.values["exp"].set(tr("{exp} of {next}",exp=exp,next=next_exp) if exp is not None and next_exp else known(exp))
        if percent is None and exp is not None and next_exp:
            percent=100*exp/next_exp
        self.exp_bar.configure(value=max(0,min(100,percent or 0)))
        self.values["coins"].set(known(profile.get("coins")))
        favorites,limit=profile.get("favorites"),profile.get("favorites_max")
        self.values["favorites"].set(tr("{count} of at most {limit}",count=favorites,limit=limit) if favorites is not None and limit
                                     else known(favorites))
        self.when.set(tr("Reading from JMComic…") if "profile" in self.busy else self.problem["profile"] or
                      (tr("Updated at {time}",time=self.profile_time) if self.profile_time else ""))
        reading=any(part in self.busy for part in self.PARTS)
        self.refresh_button.configure(state="disabled" if reading else "normal")
        self.website_button.configure(state="disabled" if "website" in self.busy else "normal")
        self.check_button.configure(state="disabled" if "check" in self.busy else "normal")
        text,kind=self.result
        self.result_text.set(text)
        self.result_label.configure(foreground=theme.color(STATUS_COLORS[kind]) if kind else "")
        self.fill_calendar()

    def fill_calendar(self):
        """This month on the site, a week to a row from Monday: what the site says of each day, and today boxed.
        The month is drawn while the site is asked too, and the rewards always take three lines, so that the
        window keeps its size, and its place in the middle of the screen, when the answer comes."""
        for cell in self.days.winfo_children():
            cell.destroy()
        calendar,problem=self.calendar,self.problem["calendar"]
        if calendar is None:
            self.event.set(tr("Reading from JMComic…") if "calendar" in self.busy else problem or tr("This month's check-in"))
        else:
            self.event.set(problem or calendar["event"] or tr("This month's check-in"))
        today=jm_source.site_day()
        first=today.replace(day=1)
        length=((first.replace(day=28)+datetime.timedelta(days=4)).replace(day=1)-first).days
        entries={entry["day"]:entry for week in calendar["weeks"] for entry in week} if calendar else {}
        background=theme.color("frame")
        for column,name in enumerate((tr("Mon"),tr("Tue"),tr("Wed"),tr("Thu"),tr("Fri"),tr("Sat"),tr("Sun"))):
            tk.Label(self.days,text=name,width=4,fg=theme.color("muted"),bg=background).grid(row=0,column=column,padx=1)
        for day in range(1,length+1):
            entry=entries.get(day,{})
            signed,bonus=entry.get("signed"),entry.get("bonus",False)
            mark=("✓" if signed else "–" if signed is False else "")+("★" if bonus else "")
            color=theme.color("success") if signed else theme.color("muted") if signed is False else theme.color("text")
            today_cell=day==today.day
            row,column=divmod(first.weekday()+day-1,7)
            tk.Label(self.days,text=f"{day}\n{mark}",width=4,height=2,justify="center",fg=color,
                     bg=theme.color("window") if today_cell else background,relief="solid" if today_cell else "flat",
                     bd=1 if today_cell else 0,font=self.bold if today_cell else "TkDefaultFont").grid(row=row+1,column=column,padx=1,pady=1)
        lines=["","",""]
        if calendar and calendar["progress"]:
            lines[0]=tr("Progress: {progress}",progress=calendar["progress"])
        for line,(days,(coins,exp)) in enumerate(sorted(calendar["rewards"].items())[:2] if calendar else (),1):
            lines[line]=tr("{days} days in a row: {coins} coins and {exp} experience",days=days,coins=coins,exp=exp)
        self.rewards.set("\n".join(lines))

    def refresh(self):
        for part in self.PARTS:
            if part not in self.busy:
                self.read(part)

    def read(self,part):
        """Read part, the account's details or the check-in, from the site in the background."""
        session=JM
        self.busy.add(part)
        self.problem[part]=""
        self.fill()
        future=jm_call(session.account if part=="profile" else session.calendar)
        def finish():
            if not future.done():
                root.after(150,finish)
                return
            jm_futures.discard(future)
            if session is not JM or session is not self.session:
                return
            self.busy.discard(part)
            try:
                value=future.result()
            except Exception as error:
                self.problem[part]=jm_message(error)
            else:
                if part=="profile":
                    self.profile,self.profile_time=value,datetime.datetime.now().strftime("%H:%M:%S")
                    keep_session(session)
                else:
                    self.calendar=value
            self.fill()
        root.after(150,finish)

    def check_in(self):
        """Check the account in for today. What it brought shows beside the button and in the status line, and
        the account's details and the calendar are read again."""
        if "check" in self.busy:
            return
        session=JM
        self.busy.add("check")
        self.result=(tr("Checking in…"),"")
        self.fill()
        future=jm_call(session.check_in,(self.calendar or {}).get("id"))
        def finish():
            if not future.done():
                root.after(150,finish)
                return
            jm_futures.discard(future)
            if session is not JM or session is not self.session:
                return
            self.busy.discard("check")
            try:
                outcome=future.result()
            except jm_source.CheckInFailed as error:
                # The site said why, in its own words.
                self.result=(tr("The check-in did not work: {reason}",reason=str(error)),"failed")
            except Exception:
                # A login the site no longer takes fails here as often as a network that is down, and logging in
                # again is what usually helps.
                self.result=(tr("The check-in did not work. Try logging in again or check the network."),"failed")
            else:
                if outcome["state"]=="done":
                    self.result=(tr("Checked in: {coins} coins and {exp} experience",coins=outcome["coins"],exp=outcome["exp"])
                                 if outcome["coins"] or outcome["exp"] else tr("Checked in"),"ok")
                    self.read("profile")
                else:
                    self.result=(tr("Already checked in today"),"stopped")
                self.read("calendar")
            if self.result[0]:
                say(self.result[0],self.result[1])
            self.fill()
        root.after(150,finish)

    def open_website(self):
        """Open the account's page on JMComic's website in the browser; without its address, the website's home."""
        if "website" in self.busy:
            return
        session=JM
        self.busy.add("website")
        say(tr("Finding JMComic's website…"))
        self.fill()
        future=jm_call(session.website)
        def finish():
            if not future.done():
                root.after(150,finish)
                return
            jm_futures.discard(future)
            self.busy.discard("website")
            try:
                address=future.result()
            except Exception as error:
                home=jm_source.permanent_website()
                if home:
                    webbrowser.open(home)
                    say(tr("Could not find the address of your page, so JMComic's website opened on its home page"),"stopped")
                else:
                    say(tr("Could not open JMComic's website: {reason}",reason=jm_message(error)),"failed")
            else:
                webbrowser.open(address)
                say(tr("Opened your page on JMComic's website in the browser"),"ok")
            self.fill()
        root.after(150,finish)

account_window=AccountWindow()

class CommentsWindow:
    """The comments on one JM comic as JMComic has them, newest first, each with its replies. A page of ten is read
    when the list ends less than a screenful below what is seen, one request at a time. Read only: the text can be
    selected and copied. A comment its writer marked as giving the story away shows when clicked. What was read
    stays for the run, until Refresh reads it anew."""

    def __init__(self,number,title):
        self.number,self.title=str(number),title
        self.window=None
        self.check=self.popup=None
        # The comments that give the story away which were clicked to show, by id, and the ones still hidden in the
        # text, by their tag, with their words.
        self.revealed,self.hidden=set(),{}
        self.reset()

    def reset(self):
        """Nothing read yet."""
        self.comments,self.ids,self.total,self.page=[],set(),None,0
        self.busy,self.problem,self.ended,self.shown=False,"",False,0

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def more_to_read(self):
        """Whether the site has comments not read yet: until a page brings none that is new, or as many as the
        site counts have come."""
        return not self.ended and (self.total is None or len(self.comments)<self.total)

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
        self.window=None

    def build(self):
        window=self.window=dialogs.Window(root)
        window.title(tr("Comments · {key} {title}",key="JM"+self.number,title=self.title[:60]).strip())
        window.geometry(f"{theme.px(560)}x{theme.px(640)}")
        window.minsize(theme.px(360),theme.px(280))
        window.protocol("WM_DELETE_WINDOW",self.close)
        window.bind("<Escape>",lambda _:self.close())
        self.shown,self.hidden=0,{}
        frame=ttk.Frame(window,padding=12)
        frame.pack(fill="both",expand=True)
        top=ttk.Frame(frame)
        top.pack(fill="x")
        self.summary=tk.StringVar(master=window)
        ttk.Label(top,textvariable=self.summary).pack(side="left")
        self.refresh_button=ttk.Button(top,text=tr("Refresh"),command=self.refresh)
        self.refresh_button.pack(side="right")
        hint(self.refresh_button,tr("Read the comments from JMComic again, from the newest."),lambda:tr("Reading comments from JMComic…"))
        bottom=ttk.Frame(frame)
        bottom.pack(side="bottom",fill="x")
        self.state_text=tk.StringVar(master=window)
        self.state_label=WrapLabel(bottom,330,textvariable=self.state_text,justify="left")
        self.state_label.pack(side="left")
        ttk.Button(bottom,text=tr("Close"),command=self.close).pack(side="right")
        self.retry_button=ttk.Button(bottom,text=tr("Try again"),command=self.read)
        area=ttk.Frame(frame)
        area.pack(fill="both",expand=True,pady=8)
        text=self.text=tk.Text(area,wrap="word",width=1,height=1,relief="flat",borderwidth=0,highlightthickness=0,padx=10,
                               pady=4,spacing2=2,font="TkDefaultFont",takefocus=False,state="disabled")
        self.bar=ttk.Scrollbar(area,command=text.yview)
        text.configure(yscrollcommand=self.scrolled)
        self.bar.pack(side="right",fill="y")
        text.pack(side="left",fill="both",expand=True)
        self.bold=tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold")
        text.tag_configure("name",font=self.bold)
        # A comment's first line stands apart from the comment above; a reply's less, and replies are set in.
        text.tag_configure("first",spacing1=theme.px(14))
        text.tag_configure("reply-first",spacing1=theme.px(8))
        text.tag_configure("reply",lmargin1=theme.px(24),lmargin2=theme.px(24))
        self.colors()
        text.tag_bind("spoiler","<Enter>",lambda _:text.configure(cursor="hand2"))
        text.tag_bind("spoiler","<Leave>",lambda _:text.configure(cursor="xterm"))
        text.tag_bind("spoiler","<ButtonRelease-1>",self.reveal)
        menu=tk.Menu(text,tearoff=False)
        menu.add_command(label=tr("Copy"),command=lambda:text.event_generate("<<Copy>>"))
        menu.add_command(label=tr("Select all"),command=self.select_all)
        def context(event):
            text.focus_set()
            menu.entryconfigure(0,state="normal" if text.tag_ranges("sel") else "disabled")
            self.popup=menus.popup(menu,event.x_root,event.y_root)
            return "break"
        # Tk gives a read-only text the focus on a click on Windows only; without it the selection does not show.
        text.bind("<Button-1>",lambda _:text.focus_set(),add="+")
        for key_event in (f"<{MOD}-a>",f"<{MOD}-A>"):
            text.bind(key_event,self.select_all)
        for button_event in ("<Button-3>",)+(("<Button-2>","<Control-Button-1>") if WINDOWING=="aqua" else ()):
            text.bind(button_event,context)

    def colors(self):
        """The colors of parts of the text, which are not options of the widget, in the palette in use."""
        self.text.tag_configure("meta",foreground=theme.color("muted"))
        self.text.tag_configure("spoiler",foreground=theme.color("accent"),underline=True)

    def select_all(self,_=None):
        self.text.tag_add("sel","1.0","end-1c")
        return "break"

    def read(self):
        """Read the next page from the site in the background."""
        if self.busy:
            return
        session,page=JM,self.page+1
        self.busy,self.problem=True,""
        self.fill()
        future=jm_call(session.comments,self.number,page)
        def finish():
            if not future.done():
                root.after(150,finish)
                return
            jm_futures.discard(future)
            self.busy=False
            try:
                comments,total=future.result()
            except Exception as error:
                self.problem=jm_message(error)
            else:
                self.page=page
                if total is not None:
                    self.total=total
                # A comment posted meanwhile moves the others to the next page: what came already comes once.
                fresh=[each for each in comments if not each["id"] or each["id"] not in self.ids]
                self.ids.update(each["id"] for each in fresh)
                self.comments+=fresh
                self.ended=not fresh
            self.fill()
        root.after(150,finish)

    def refresh(self):
        """Read the comments anew, from the newest."""
        if not self.busy:
            self.reset()
            self.read()

    def add(self,comment,reply=False):
        """Put comment, and its replies after it, at the end of the text."""
        text,margin=self.text,(("reply",) if reply else ())
        text.insert("end",comment["name"] or "—",("name","reply-first" if reply else "first")+margin)
        meta=" · ".join(each for each in (comment["day"],tr("Likes {count}",count=comment["likes"]) if comment["likes"] else "") if each)
        if meta:
            text.insert("end","   "+meta,("meta",)+margin)
        text.insert("end","\n",margin)
        key=comment["id"] or str(id(comment))
        words=comment["text"] or tr("(no text)")
        if comment["spoiler"] and key not in self.revealed:
            tag="spoiler:"+key
            self.hidden[tag]=(words,margin)
            text.insert("end",tr("This comment gives the story away. Click to show it."),("spoiler",tag)+margin)
        else:
            text.insert("end",words,margin)
        text.insert("end","\n",margin)
        for each in comment["replies"]:
            self.add(each,True)

    def reveal(self,event):
        """Show the comment whose notice was clicked; not at the end of dragging a selection over it."""
        if self.text.tag_ranges("sel"):
            return
        tag=next((each for each in self.text.tag_names(f"@{event.x},{event.y}") if each.startswith("spoiler:")),None)
        if tag not in self.hidden:
            return
        words,margin=self.hidden.pop(tag)
        start,end=(str(index) for index in self.text.tag_ranges(tag)[:2])
        self.text.configure(state="normal",cursor="xterm")
        self.text.delete(start,end)
        self.text.insert(start,words,margin)
        self.text.configure(state="disabled")
        self.revealed.add(tag[len("spoiler:"):])

    def fill(self):
        """Show what has been read that the text does not show yet, and how far the reading is."""
        if not self.open():
            return
        text=self.text
        text.configure(state="normal")
        if self.shown==0:
            text.delete("1.0","end")
            self.hidden={}
        for comment in self.comments[self.shown:]:
            self.add(comment)
        self.shown=len(self.comments)
        text.configure(state="disabled")
        count=len(self.comments)
        if not count:
            self.summary.set("")
        elif self.total is not None and count<self.total:
            self.summary.set(tr("{total} comments, {shown} shown",total=self.total,shown=count))
        else:
            self.summary.set(tr("{count} comments",count=max(count,self.total or 0)))
        kind=""
        if self.busy:
            state=tr("Reading comments from JMComic…")
        elif self.problem:
            state,kind=tr("Could not read the comments: {reason}",reason=self.problem),"failed"
        elif self.more_to_read():
            state=tr("Scroll down for more.")
        else:
            state=tr("That is every comment.") if count else tr("No one has commented on this comic yet.")
        self.state_text.set(state)
        self.state_label.configure(foreground=theme.color(STATUS_COLORS[kind]) if kind else "")
        if self.problem and not self.busy:
            self.retry_button.pack(side="right",padx=(0,6))
        else:
            self.retry_button.pack_forget()
        self.refresh_button.configure(state="disabled" if self.busy else "normal")
        self.near_the_end()

    def scrolled(self,first,last):
        self.bar.set(first,last)
        self.near_the_end()

    def near_the_end(self):
        """Look in a moment whether the next page is needed: when the text was scrolled or grew, and when a page
        has arrived."""
        if self.check is None and self.open():
            self.check=self.window.after(150,self.more)

    def more(self):
        """Read the next page when the list ends less than a screenful below what is seen. Not after a page failed:
        Try again reads it."""
        self.check=None
        if not self.open() or self.busy or self.problem or not self.more_to_read():
            return
        first,last=self.text.yview()
        if 1-last<last-first:
            self.read()

# The comments read in this run, by comic number, each with its window while that is open.
comment_windows={}

def show_comments(number,title=""):
    """Open the window of the comments on JM comic number, or bring it to the front."""
    number=str(number)
    window=comment_windows.get(number)
    if window is None:
        window=comment_windows[number]=CommentsWindow(number,title)
    elif title:
        window.title=title
    window.show()

def recolor_comments():
    for each in comment_windows.values():
        if each.open():
            each.colors()
theme.listeners.append(recolor_comments)

def keep_session(session):
    """Save renewed cookies or a recovered account number for the current kept session."""
    saved=read_session(library)
    data=session.session_data()
    if (session is JM and saved and saved["username"]==data.get("username")
            and (not saved["user_id"] or saved["user_id"]==data.get("user_id")) and data.get("cookies") and saved!=data):
        try:
            write_session(library,data)
        except (OSError,ValueError):
            # The kept login stays as it was; it is checked when JMFolio next starts.
            pass

# Hints: resting the pointer on a button says what it does; while it is gray it also says why, and a click on it
# says so in a dialog (see dialogs.Hint).
def button_help(text):
    """What a button does, by what it says: for the buttons whose text alone tells them apart."""
    return {
        tr("Test JMComic connection…"): tr("Check whether JMComic's catalog and its pictures can be reached from this computer."),
        tr("Search JMComic"): tr("Search JMComic for what is in the box. A whole JM number looks up that one comic."),
        tr("Edit details…"): tr("Change this comic's title, author, tags and other details yourself."),
        tr("Verify and update details"): tr("Check this comic's details and local ZIPs against JMComic. Its saved screenshot can supply missing details."),
        tr("Update details…"): tr("Edit manually or check for updated details and ZIPs on JM."),
        tr("Delete…"): tr("Choose what to remove from this device or the cloud."),
        tr("Resolve editions…"): tr("Compare editions and choose which side to keep."),
        tr("Manage files…"): tr("This comic's ZIPs, cover and screenshots: rename, move, replace or remove them."),
        tr("Move to Recently Deleted"): tr("Take this out of the library. It can be put back from Library → Recently Deleted."),
        tr("Download to library"): tr("Download this comic from JMComic and keep it in the library."),
        tr("Download and add"): tr("Download this comic from JMComic and add it to the library."),
        tr("Add to library"): tr("Keep this comic in your library without downloading it: its details and cover are saved. "
                                 "Read it online from the library, or download it later."),
        tr("Import ZIP…"): tr("Choose this comic's ZIP on this computer; it is copied into the library."),
        tr("Read online"): tr("Read this comic from JMComic now, without downloading it. Nothing is added to the library."),
        tr("Read"): tr("Open the reader on this comic."),
        tr("Comments"): tr("Read what people say about this comic on JMComic. JMFolio only shows the comments; it does not post any."),
        tr("Show in library"): tr("Go to this comic in your library."),
        tr("Replace local with cloud editions"): tr("Download the cloud's editions that are not on this computer, then move "
                                                    "the ones here that the cloud does not have to Recently Deleted."),
        tr("Replace cloud with local editions"): tr("Upload the editions on this computer that the cloud does not have, then "
                                                    "delete the cloud's editions that are not here from R2, for everyone who "
                                                    "uses the bucket."),
        tr("Cancel this download"): tr("Stop this download. The pages it has fetched are removed."),
        tr("Cancel this check"): tr("Stop checking this comic's details."),
        tr("Try again"): tr("Start this again."),
        tr("Test connection…"): tr("Check whether JMComic can be reached from this computer."),
        tr("Log in and try again"): tr("Log in to JMComic, then start this again."),
        tr("Export selected to Excel…"): tr("Write the selected comics to an Excel workbook, with their covers."),
        tr("Move selected to Recently Deleted"): tr("Take the selected comics out of the library. They can be put back from Library → Recently Deleted."),
        tr("Back to library"): tr("Leave JMComic and show your own comics again."),
        tr("More results"): tr("Show the next page."),
        tr("Check for updates"): tr("Look for a newer JMFolio. It downloads in the background and installs when JMFolio next starts."),
        tr("Verify from screenshots only"): tr("Stop asking JMComic, and check the waiting comics from their saved screenshots."),
        tr("Only unfinished and failed"): tr("Hide the tasks that finished or were canceled."),
        tr("Cancel selected"): tr("Stop the ticked tasks that are running or waiting."),
        tr("Retry selected"): tr("Start the ticked tasks that failed or were canceled again."),
        tr("Remove selected"): tr("Take the ticked tasks that are over off this list, also the ones that failed. Nothing in the library changes."),
        tr("Clear finished"): tr("Take finished and canceled tasks off this list. Nothing in the library changes."),
        tr("Close"): tr("Close this window."),
        tr("Cancel"): tr("Close this window and change nothing."),
        tr("Restore"): tr("Put the ticked items back where they were, with their details and reading position."),
        tr("Delete permanently…"): tr("Delete the ticked items from the disk to free space. This cannot be undone."),
        tr("Show in folder"): tr("Open the folder in the file manager."),
        tr("Rename…"): tr("Give this edition a name, to choose it by when reading."),
        tr("Move…"): tr("Move this file to another JM number."),
        tr("Replace…"): tr("Put another picture or ZIP in its place. An edition keeps its name and reading position."),
        tr("Select all"): tr("Tick every file that can be imported."),
        tr("Select none"): tr("Untick every file."),
        tr("Add files…"): tr("Add more files to this list."),
        tr("Save changes"): tr("Save what you changed and close this window."),
        tr("First"): tr("Go to the first page."),
        tr("Previous"): tr("Go back one page."),
        tr("Next"): tr("Go on one page."),
        tr("Last"): tr("Go to the last page."),
        tr("Previous chapter"): tr("Go to the start of the chapter before this one."),
        tr("Next chapter"): tr("Go to the start of the next chapter."),
        tr("Single page"): tr("Show one page at a time."),
        tr("Scroll"): tr("Show the pages one under another and scroll through them."),
        "−": tr("Make the page smaller."),
        "+": tr("Make the page larger."),
        tr("Fit to window"): tr("Show the whole page in the window."),
        tr("Full screen"): tr("Fill the screen with the reader. Shortcut: F11."),
        tr("Exit full screen"): tr("Go back to a window. Shortcut: Esc or F11."),
        tr("Downloading…"): tr("This comic is being downloaded into your library."),
        tr("In library"): tr("This comic is in your library now."),
        tr("Clear"): tr("Take out every chosen tag."),
        tr("Log in"): tr("Send the account name and the password to JMComic."),
        tr("Test connection"): tr("Run the test now."),
        tr("Test this comic's connection"): tr("Run the test now, with this comic's pictures."),
        tr("Restart and update"): tr("Close JMFolio, install the version that was downloaded and open it again."),
        tr("Check again"): tr("Look for a newer version now."),
        tr("Releases page"): tr("Open JMFolio's download page in the browser."),
        tr("Check for updates when JMFolio starts"): tr("Look for a newer version a few seconds after each start."),
        tr("Keep saved values"): tr("Leave the saved details as they are and drop what was recognized."),
        tr("Later"): tr("Close this window and decide another time."),
        tr("Apply selected"): tr("Save the ticked values in place of the saved ones."),
        tr("Apply this value"): tr("Tick to save this value."),
        tr("Use as cover"): tr("Make the marked part of the screenshot this comic's cover."),
        tr("No cover"): tr("Leave the comic without a cover."),
    }.get(text,"")

def hint(widget,what=None,why=None):
    """Give widget its hint, or change the one it has. Without what, the hint is found by what the button says."""
    if what is None:
        what=lambda:button_help(str(widget.cget("text")))
    if getattr(widget,"hint",None) is None:
        widget.hint=dialogs.Hint(widget,what,why)
    else:
        widget.hint.what,widget.hint.why=what,why if why is not None else widget.hint.why
    return widget

def explain(window):
    """Give every button of window that has no hint yet the one that goes with what it says."""
    for widget in window.winfo_children():
        if isinstance(widget,(ttk.Button,ttk.Checkbutton,ttk.Radiobutton)) and getattr(widget,"hint",None) is None:
            hint(widget,why=waiting_reason)
        explain(widget)

def waiting_reason():
    """Why most buttons are gray when nothing else explains it: JMFolio is in the middle of something."""
    return busy_reason() or (tr("JMFolio is finishing its downloads or opening another window. Try again in a moment.")
                             if switch_pending or tasks.stopping else "")

def set_actions():
    busy = import_running or switch_pending
    library_menu.entryconfigure(MENU_SWITCH, state="disabled" if switch_pending else "normal")
    library_menu.entryconfigure(MENU_EXPORT, state="disabled" if busy else "normal")
    library_menu.entryconfigure(MENU_TRASH, state="disabled" if busy else "normal")
    language_box.configure(state="disabled" if busy else "readonly")
    for button in import_buttons:
        button.configure(state="disabled" if busy else "normal")
    library_check_button.configure(state="disabled" if library_check_reason() else "normal")
    update_download_panel()

def download_settings():
    window=dialogs.Window(root)
    window.title(tr("Download settings…"))
    window.transient(root)
    window.resizable(False,False)
    frame=ttk.Frame(window,padding=16)
    frame.pack(fill="both",expand=True)
    ttk.Label(frame,text=tr("Images to download at once")).grid(row=0,column=0,sticky="w",padx=(0,8))
    box=ttk.Combobox(frame,values=(4,8,12,16),width=6)
    box.set(str(download_threads))
    box.grid(row=0,column=1,sticky="e")
    help_text=tr("Choose a preset or enter a number from 1 to 32. It applies from the next comic.")
    hint(box,help_text)
    WrapLabel(frame,340,text=help_text,justify="left").grid(row=1,column=0,columnspan=2,sticky="w",pady=8)
    buttons=ttk.Frame(frame)
    buttons.grid(row=2,column=0,columnspan=2,sticky="e")
    def save_limit(_=None):
        global download_threads
        value=image_threads(box.get())
        if value is None:
            messagebox.showinfo(window.title(),help_text,parent=window)
            box.focus_set()
            return
        try:
            write_settings(library,{**read_settings(library),"image_threads":value})
        except OSError as error:
            messagebox.showerror(tr("Could not save the changes"),str(error),parent=window)
            return
        download_threads=value
        window.destroy()
    ttk.Button(buttons,text=tr("Cancel"),command=window.destroy).pack(side="left",padx=(0,6))
    ttk.Button(buttons,text=tr("OK"),command=save_limit).pack(side="left")
    window.bind("<Return>",save_limit)
    window.bind("<Escape>",lambda _:window.destroy())
    window.grab_set()
    box.focus_set()

style.configure("Treeview",rowheight=theme.px(34))
# Occasional library actions live in the Library menu; the toolbar keeps the two ways to add comics.
menubar=tk.Menu(root)
library_menu=tk.Menu(menubar,tearoff=False)
library_menu.add_command(label=tr("Switch library…"),command=switch_library)
library_menu.add_command(label=tr("Export to Excel…"),command=export)
library_menu.add_command(label=tr("Recently Deleted…"),command=recently_deleted)
library_menu.add_command(label=tr("Task list…"),command=task_list.show)
library_menu.add_command(label=tr("Download settings…"),command=download_settings)
library_menu.add_separator()
library_menu.add_command(label=tr("Connect to database…"),command=cloud.show)
library_menu.add_command(label=tr("Show in folder"),command=lambda:open_folder(library))
MENU_SWITCH,MENU_EXPORT,MENU_TRASH=0,1,2
# View: how the list looks, and the zoom of the whole interface, from half the usual size to twice.
view_menu=tk.Menu(menubar,tearoff=False)
view_var=tk.StringVar(value=view_mode)
zoom_var=tk.StringVar(value=str(theme.zoom))
for mode,label in VIEW_LABELS.items():
    view_menu.add_radiobutton(label=tr(label),variable=view_var,value=mode,command=lambda:set_view(view_var.get()))
view_menu.add_separator()
view_menu.add_command(label=tr("Zoom (the window opens again)"),state="disabled")
for zoom in ZOOMS:
    view_menu.add_radiobutton(label=f"{zoom:.0%}",variable=zoom_var,value=str(zoom),command=change_zoom)
if menus.OWN:
    # The system's menu bar cannot follow the appearance: a row of JMFolio's own stands in for it, with the same menus.
    menu_row=menus.MenuBar(root)
    menu_row.pack(fill="x")
    menu_row.add(tr("Library"),library_menu)
    menu_row.add(tr("View"),view_menu)
else:
    menubar.add_cascade(label=tr("Library"),menu=library_menu)
    menubar.add_cascade(label=tr("View"),menu=view_menu)
    root.configure(menu=menubar)
header=ttk.Frame(root,padding=14); header.pack(fill="x")
header.columnconfigure(0,weight=1)
brand=ttk.Frame(header)
brand.grid(row=0,column=0,sticky="w")
# The name is set in Comic Sans MS where the system has it, as Windows and macOS do, else in the serif it had.
heading_family="Comic Sans MS" if "Comic Sans MS" in tkfont.families() else "Georgia"
heading_font=tkfont.Font(family=heading_family,size=14,weight="bold")
# The program's icon stands before its name, as tall as the name's line.
try:
    with Image.open(resource_dir()/"assets"/"JMFolio-128.png") as picture:
        heading_icon=ImageTk.PhotoImage(picture.convert("RGBA").resize((heading_font.metrics("linespace"),)*2,Image.Resampling.LANCZOS))
except OSError:
    heading_icon=None
if heading_icon is not None:
    ttk.Label(brand,image=heading_icon).pack(side="left",padx=(0,8))
heading=ttk.Label(brand,text="JMFolio",font=heading_font)
heading.pack(side="left")
file_actions=ttk.Frame(header)
file_actions.grid(row=0,column=2,sticky="e")
library_check_button=ttk.Button(file_actions,text=tr("Check library for updates"),command=lambda:verify_selected(whole=True))
import_button=ttk.Button(file_actions,text=tr("Import files…"),command=choose)
recognize_button=ttk.Button(file_actions,text=tr("Recognize clipboard screenshot"),command=paste_screenshot)
library_check_button.grid(row=0,column=0,padx=3)
import_button.grid(row=0,column=1,padx=3)
recognize_button.grid(row=0,column=2,padx=3)
import_buttons=[import_button,recognize_button]
account_actions=ttk.Frame(header)
account_actions.grid(row=0,column=1,sticky="e")
login_button=ttk.Button(account_actions,text=tr("Log in to JMComic…"),command=log_in)
connection_button=ttk.Button(account_actions,text=tr("Test JMComic connection…"),command=test_connection)
login_button.grid(row=0,column=0,padx=3)
connection_button.grid(row=0,column=1,padx=(3,14))

def arrange_header(_=None):
    """Keep the toolbar actions reachable in a narrow window or with larger interface text."""
    width=header.winfo_width()-28
    if width<=0:
        return
    brand_width=brand.winfo_reqwidth()
    files=sum(b.winfo_reqwidth()+6 for b in (library_check_button,import_button,recognize_button))
    accounts=login_button.winfo_reqwidth()+connection_button.winfo_reqwidth()+23
    if files<=width:
        recognize_button.grid(row=0,column=2,columnspan=1,sticky="e")
    else:
        recognize_button.grid(row=1,column=0,columnspan=2,sticky="e")
    if brand_width+files+accounts<=width:
        account_actions.grid(row=0,column=1,columnspan=1)
        file_actions.grid(row=0,column=2,columnspan=1)
    elif brand_width+files<=width:
        file_actions.grid(row=0,column=1,columnspan=2)
        account_actions.grid(row=1,column=0,columnspan=3)
    else:
        separate=brand_width+accounts>width
        account_actions.grid(row=int(separate),column=0 if separate else 1,columnspan=3 if separate else 2)
        file_actions.grid(row=2 if separate else 1,column=0,columnspan=3)

header.bind("<Configure>",arrange_header)
query=tk.StringVar(); status=tk.StringVar(); details=tk.StringVar()
search=ttk.Frame(root,padding=(14,0)); search.pack(fill="x")
# Two tabs above the search box say where it searches. My library filters the catalog while you type and
# never goes online; Explore JMComic searches on Enter or with the button. The current tab is bold and underlined.
tabs=ttk.Frame(search); tabs.pack(fill="x",pady=(0,8))
# Large enough to be seen as the two places to look in, not as a caption of the box.
tab_font=tkfont.nametofont("TkDefaultFont").copy()
tab_font.configure(size=tab_font.cget("size")+5)
current_tab_font=tab_font.copy()
current_tab_font.configure(weight="bold",underline=True)
style.layout("Tab.TRadiobutton",[("Radiobutton.padding",{"sticky":"nswe","children":[("Radiobutton.label",{"sticky":"nswe"})]})])
style.configure("Tab.TRadiobutton",font=tab_font,padding=(0,4,32,6),foreground=theme.color("muted"))
style.map("Tab.TRadiobutton",font=[("selected",current_tab_font)],
          foreground=[("selected",theme.color("strong")),("active",theme.color("strong"))])
search_mode=tk.StringVar(value="library")
tab_buttons=[]
for value,label in (("library",tr("My library")),("jm",tr("Explore JMComic")),("favorites",tr("My favorites"))):
    # The current tab is bold, which is wider: each tab has the room of its bold name, so that none is cut short.
    tab_buttons.append(ttk.Radiobutton(tabs,text=label,value=value,variable=search_mode,command=set_search_mode,
                                       style="Tab.TRadiobutton",cursor="hand2",
                                       width=-(-current_tab_font.measure(label)//max(tab_font.measure("0"),1))+1))
    if value!="favorites":
        tab_buttons[-1].pack(side="left")
# Shown while an account is logged in (see update_login_button).
favorites_tab=tab_buttons[-1]
search_row=ttk.Frame(search); search_row.pack(fill="x",pady=(0,4))
# Keep view and sort together. On narrow windows they can move below the search field.
order_controls=ttk.Frame(search_row)
order_controls.pack(side="right",anchor="e")
multi_select=tk.BooleanVar(value=False)
multi_button=ttk.Checkbutton(order_controls,text=tr("Multi-select"),variable=multi_select,command=show_checkboxes)
multi_button.pack(side="right",padx=(12,0))
sort_choice=tk.StringVar()
def choice_width(labels,minimum,suffix=""):
    """ttk measures a combobox in digits, so include room for translated labels and the sort arrow."""
    font=tkfont.nametofont("TkTextFont")
    widest=max(font.measure(tr(label)+suffix) for label in labels)
    return max(minimum,-(-widest//max(font.measure("0"),1)))
sort_width=choice_width(SORTS.values(),14," ▼")
sort_box=ttk.Combobox(order_controls,textvariable=sort_choice,values=[tr(label) for label in SORTS.values()],state="readonly",width=sort_width)
sort_box.pack(side="right")
ttk.Label(order_controls,text=tr("Sort:")).pack(side="right",padx=(12,4))
view_choice=tk.StringVar(value=tr(VIEW_LABELS[view_mode]))
view_box=ttk.Combobox(order_controls,textvariable=view_choice,values=[tr(label) for label in VIEW_LABELS.values()],
                      state="readonly",width=choice_width(VIEW_LABELS.values(),8))
view_box.pack(side="right")
ttk.Label(order_controls,text=tr("View:")).pack(side="right",padx=(12,4))
view_box.bind("<<ComboboxSelected>>",choose_view)
filter_controls=ttk.Frame(search_row)
filter_controls.pack(side="right")
tags_button=ttk.Button(filter_controls,text=tr("Tags"),command=lambda:tag_panel.show(),width=0)
tags_button.pack(side="left",padx=(12,0))
column_controls=ttk.Frame(filter_controls)
column_controls.pack(side="left")
filter_menu=tk.Menu(column_controls,tearoff=False)
def filter_button(label,variable):
    button=ttk.Button(column_controls,text=label+" ▾",width=0,command=lambda:show_column_filter(button,variable))
    button.pack(side="left",padx=(6,0))
    button.bind("<Down>",lambda _:button.invoke())
    return button
location_button=filter_button(tr("Storage location"),location_filter)
status_button=filter_button(tr("Status"),status_filter)
style.configure("Chip.TButton",padding=(6,1),width=0)
tag_row=ttk.Frame(search,height=1)
tag_row.bind("<Configure>",flow_tags)
def choose_sort(_=None):
    global jm_sort
    chosen=sort_choice.get()
    if search_mode.get()=="favorites":
        order=next((name for name,label in FAVORITE_SORTS.items() if tr(label)==chosen),favorite_view["order"])
        if order!=favorite_view["order"]:
            # JMComic sorts them: the same folder again, from its first page.
            favorite_view["order"]=order
            show_favorites()
        return
    if search_mode.get()=="jm":
        order=next((name for name,label in JM_SORTS.items() if tr(label)==chosen),jm_sort)
        if order!=jm_sort:
            jm_sort=order
            # The same words again, from the first page. A JM number names one comic: there is nothing to sort.
            if jm_results["text"] and not canon(jm_results["text"]):
                run_jm_search(again=True)
        return
    sort_catalog(next((column for column,label in SORTS.items() if tr(label)==chosen),sort_column))
sort_box.bind("<<ComboboxSelected>>",choose_sort)
# Next to the box in the JMComic tab only.
search_button=ttk.Button(filter_controls,text=tr("Search JMComic"),command=run_jm_search)
# The box is what this row is for: taller than a plain entry, with room above and below what is typed.
style.configure("Search.TEntry",padding=(theme.px(8),theme.px(8)))
search_box=ttk.Entry(search_row,textvariable=query,style="Search.TEntry")
search_box.pack(side="left",fill="x",expand=True)
def arrange_search(_=None):
    narrow=search_row.winfo_width()<order_controls.winfo_reqwidth()+filter_controls.winfo_reqwidth()+theme.px(180)
    side="bottom" if narrow else "right"
    if order_controls.pack_info()["side"]!=side:
        order_controls.pack_configure(side=side,pady=(4,0) if narrow else 0)
for controls in (search_row,filter_controls,order_controls):
    controls.bind("<Configure>",arrange_search)
dialogs.set_placeholder(search_box,query,tr("Title, author, tag or JM number · filters as you type"))
search_box.bind("<Return>",run_jm_search)
root.bind(f"<{MOD}-v>", paste_screenshot)
def paste_into_search(event):
    if paste_screenshot(event) != "break":
        search_box.event_generate("<<Paste>>")
    return "break"

search_box.bind(f"<{MOD}-v>", paste_into_search)
body=ttk.Frame(root,padding=14); body.pack(fill="both",expand=True)
side=ttk.Frame(body,width=theme.px(SIDE_WIDTH),padding=8); side.pack(side="right",fill="y"); side.pack_propagate(False)
# The side is one read-only text that scrolls as a whole when it does not fit: at its top the buttons of one library
# comic, of several, or of a JM search result (one of three panels, in a frame put into the text), below them the
# cover and the details. The details can be selected and copied. details and result_details keep the same words for
# whoever reads them back.
info_frame=ttk.Frame(side); info_frame.pack(fill="both",expand=True)
info={"shown":None,"key":None,"photo":None,"menu":None}
info_text=tk.Text(info_frame,wrap="word",width=1,height=1,relief="flat",borderwidth=0,highlightthickness=0,padx=0,pady=0,
                  font="TkDefaultFont",background=style.lookup("TFrame","background"),takefocus=False,state="disabled")
# Over the buttons the pointer is a window's, not the text's.
panels=ttk.Frame(info_text,padding=(0,0,0,10),cursor="left_ptr" if WINDOWING=="x11" else "arrow")
panels.columnconfigure(0,weight=1)
single_panel = LibraryPanel(panels, {
    "read": read, "download": download_one, "save": save_one, "import": lambda: import_zip_for(current()),
    "comments": lambda: show_comments(current()[2:], comic_title(current())) if current() else None,
    "edit": edit, "verify": verify_selected, "manage": manage_files, "delete": delete_entry, "review": review_ocr,
    "upload": lambda: upload_selected([current()]) if current() and selection_for(current()).can_write else None,
    "compare": resolve_editions,
}, PANEL_WRAP)
multi_panel=ttk.Frame(panels)
multi_text=tk.StringVar()
WrapLabel(multi_panel,PANEL_WRAP,textvariable=multi_text,justify="left").pack(anchor="w",pady=(0,8))
# Each batch action takes the selection of the moment it is clicked.
multi_download=ttk.Button(multi_panel,command=lambda:download_selected())
multi_download.pack(fill="x",pady=2)
multi_upload=ttk.Button(multi_panel,text=tr("Upload selected to cloud"),command=lambda:upload_selected(selected_keys()))
multi_upload.pack(fill="x",pady=2)
# Shown while some of the selected comics have different editions here and in the cloud.
multi_use_cloud=ttk.Button(multi_panel,command=lambda:use_cloud_editions(selected_keys()))
multi_use_local=ttk.Button(multi_panel,command=lambda:use_local_editions(selected_keys()))
hint(multi_use_cloud,tr("Download the cloud's editions that are not on this computer, then move the ones here that the cloud "
                        "does not have to Recently Deleted."),waiting_reason)
hint(multi_use_local,tr("Upload the editions on this computer that the cloud does not have, then delete the cloud's editions "
                        "that are not here from R2, for everyone who uses the bucket."),
     lambda:tr("Connect with cloud write access to upload.") if not cloud.writable else waiting_reason())
multi_verify=ttk.Button(multi_panel,command=verify_selected)
multi_verify.pack(fill="x",pady=2)
multi_export=ttk.Button(multi_panel,text=tr("Export selected to Excel…"),command=lambda:export(selected_keys()))
multi_export.pack(fill="x",pady=2)
multi_trash=ttk.Button(multi_panel,text=tr("Move selected to Recently Deleted"),command=lambda:delete_entries(selected_keys()))
multi_trash.pack(fill="x",pady=2)
result_panel=ttk.Frame(panels)
result_actions=ttk.Frame(result_panel); result_actions.pack(fill="x")
result_choices=[ttk.Button(result_actions) for _ in range(8)]
result_state=tk.StringVar(); result_details=tk.StringVar()
result_feedback=ttk.Frame(result_panel)
transfer_label=WrapLabel(result_feedback,PANEL_WRAP,textvariable=result_state,justify="left",font="TkHeadingFont")
transfer_label.pack(anchor="w",pady=(theme.px(4),theme.px(4)))
transfer_bar=task_feedback.ProgressBar(result_feedback)
# The panels stay at the top of the text, as wide as it; show_info replaces what follows the mark details.
info_text.configure(state="normal")
info_text.window_create("1.0",window=panels)
info_text.insert("end","\n")
info_text.mark_set("details","end-1c"); info_text.mark_gravity("details","left")
info_text.configure(state="disabled")
info_text.bind("<Configure>",lambda event:panels.columnconfigure(0,minsize=event.width),add="+")
info_text.tag_configure("cover",justify="center",spacing3=8)
# A tag in the details filters the library by it when clicked; the ones the filter has are underlined.
info_text.tag_configure("tag",foreground=theme.color("accent"))
info_text.tag_configure("tag-on",underline=True)
# The color of a part of the text is not an option of the widget, so the change of appearance is told here.
theme.listeners.append(lambda:info_text.tag_configure("tag",foreground=theme.color("accent")))
def click_tag(event):
    """A click on a tag, not the end of dragging a selection over it."""
    if info_text.tag_ranges("sel") or search_mode.get()!="library":
        return
    name=next((each[4:] for each in info_text.tag_names(f"@{event.x},{event.y}") if each.startswith("tag:")),None)
    if name is not None:
        toggle_tag(name)
info_text.tag_bind("tag","<Enter>",lambda _:info_text.configure(cursor="hand2"))
info_text.tag_bind("tag","<Leave>",lambda _:info_text.configure(cursor=""))
info_text.tag_bind("tag","<ButtonRelease-1>",click_tag)
# A thin bar without arrows, shown only while there is more than fits. Its place stays reserved, so the text
# does not wrap differently when it appears.
style.layout("Info.Vertical.TScrollbar",[("Vertical.Scrollbar.trough",{"sticky":"ns","children":[
    ("Vertical.Scrollbar.thumb",{"expand":"1","sticky":"nswe"})]})])
style.configure("Info.Vertical.TScrollbar",arrowsize=8,gripcount=0)
info_bar=ttk.Scrollbar(info_frame,style="Info.Vertical.TScrollbar",command=info_text.yview)
def info_scrolled(first,last):
    info_bar.set(first,last)
    if float(first)<=0 and float(last)>=1:
        info_bar.grid_remove()
    else:
        info_bar.grid()
info_text.configure(yscrollcommand=info_scrolled)
info_text.grid(row=0,column=0,sticky="nsew")
info_bar.grid(row=0,column=1,sticky="ns",padx=(2,0)); info_bar.grid_remove()
info_frame.columnconfigure(0,weight=1); info_frame.columnconfigure(1,minsize=info_bar.winfo_reqwidth()+2)
info_frame.rowconfigure(0,weight=1)
def select_info(_=None):
    info_text.tag_add("sel","details","end-1c")
    return "break"
info_menu=tk.Menu(info_text,tearoff=False)
info_menu.add_command(label=tr("Copy"),command=lambda:info_text.event_generate("<<Copy>>"))
info_menu.add_command(label=tr("Select all"),command=select_info)
def info_context(event):
    info_text.focus_set()
    info_menu.entryconfigure(0,state="normal" if info_text.tag_ranges("sel") else "disabled")
    # Over a tag of a library comic, the menu also hides the comics that have it.
    if info_menu.index("end")>1:
        info_menu.delete(2,"end")
    name=next((each[4:] for each in info_text.tag_names(f"@{event.x},{event.y}") if each.startswith("tag:")),None)
    if name and name!=NO_TAGS and search_mode.get()=="library":
        start,end=info_text.tag_ranges("tag:"+name)[:2]
        spelling=info_text.get(start,end)
        info_menu.add_separator()
        info_menu.add_command(label=tr("Hide comics tagged “{tag}”",tag=spelling),command=lambda:toggle_hidden(name,spelling))
    info["menu"]=menus.popup(info_menu,event.x_root,event.y_root)
    return "break"
# Tk gives a read-only text the focus on a click on Windows only; without it the selection does not show
# and the copy shortcut goes elsewhere.
info_text.bind("<Button-1>",lambda _:info_text.focus_set(),add="+")
for key_event in (f"<{MOD}-a>",f"<{MOD}-A>"):
    info_text.bind(key_event,select_info)
for button_event in ("<Button-3>",)+(("<Button-2>","<Control-Button-1>") if WINDOWING=="aqua" else ()):
    info_text.bind(button_event,info_context)
# The wheel scrolls the side from anywhere on it, over its buttons too.
root.bind_class("InfoWheel","<MouseWheel>",lambda event:info_text.event_generate("<MouseWheel>",delta=event.delta))
if tk.TkVersion>=9:
    root.bind_class("InfoWheel","<TouchpadScroll>",lambda event:info_text.event_generate("<TouchpadScroll>",delta=event.delta))
elif WINDOWING=="x11":
    root.bind_class("InfoWheel","<Button-4>",lambda _:info_text.yview_scroll(-3,"units"))
    root.bind_class("InfoWheel","<Button-5>",lambda _:info_text.yview_scroll(3,"units"))
def wheel_scrolls_info(widget):
    widget.bindtags(("InfoWheel",)+widget.bindtags())
    for child in widget.winfo_children():
        if child not in (info_text,info_bar):
            wheel_scrolls_info(child)
wheel_scrolls_info(side)
wheel_scrolls_info(panels)
# Above the list in JM mode.
result_bar=ttk.Frame(body)
result_text=tk.StringVar()
ttk.Button(result_bar,text=tr("Back to library"),command=lambda:go_to_library(None)).pack(side="right")
more_button=ttk.Button(result_bar,text=tr("More results"),command=more_results)
# JMComic's own lists, one of which fills the page until something is searched for. None is marked while the
# page shows search results.
browse_choice=tk.StringVar()
for kind,label in BROWSE_LABELS.items():
    hint(ttk.Radiobutton(result_bar,text=tr(label),value=kind,variable=browse_choice,style="Toolbutton",
                         command=lambda:browse_jm(browse_choice.get())),
         tr({"day":"The comics viewed most on JMComic today.","week":"The comics viewed most on JMComic this week.",
             "month":"The comics viewed most on JMComic this month.","latest":"The comics added to JMComic last."}[kind]),
         lambda:tr("A search is running. Wait for it to finish.")).pack(side="left",padx=(0,4))
refresh_button=ttk.Button(result_bar,text=tr("Refresh"),command=lambda:browse_jm(again=True))
refresh_button.pack(side="left",padx=(4,10))
hint(refresh_button,tr("Ask JMComic for this list again."),
     lambda:tr("Only JMComic's own lists are refreshed. To search again, press Enter in the search box."))
result_label=ttk.Label(result_bar,textvariable=result_text)
result_label.pack(side="left")
# Which hidden tags a search left out, while the pointer rests on what it found.
Tooltip(result_label,lambda:tr("JMComic left out the comics with these hidden tags: {tags}. Rankings and the newest uploads "
                               "are not filtered.",tags="、".join(jm_results["exclude"]))
        if search_mode.get()=="jm" and jm_results["text"] and jm_results["exclude"] else "")
# Above the list in My favorites.
favorite_bar=ttk.Frame(body)
favorite_text=tk.StringVar()
ttk.Button(favorite_bar,text=tr("Back to library"),command=lambda:go_to_library(None)).pack(side="right")
favorite_more=ttk.Button(favorite_bar,text=tr("Load all"),command=favorite_action)
hint(favorite_more,lambda:{tr("Load the rest"):tr("Try the page that failed again. Scrolling down goes on from there."),
                           tr("Stop loading"):tr("Stop after the page that is on its way."),
                           tr("Load all"):tr("Fetch every favorite that is not loaded yet, a page after another. With many favorites "
                                             "this asks JMComic many times.")}.get(str(favorite_more.cget("text")),""))
# The account's folders, shown once it is known to have any (see show_favorite_bar).
folder_label=ttk.Label(favorite_bar,text=tr("Folder:"))
folder_box=ttk.Combobox(favorite_bar,state="readonly",width=18)
folder_box.bind("<<ComboboxSelected>>",choose_folder)
hint(folder_box,tr("Show one of the account's folders of favorites, or all favorites."))
favorite_relogin=ttk.Button(favorite_bar,text=tr("Log in again…"),command=lambda:log_in(again=True))
favorite_refresh=ttk.Button(favorite_bar,text=tr("Refresh"),command=lambda:show_favorites(reload_page=1))
favorite_refresh.pack(side="left",padx=(0,10))
hint(favorite_refresh,tr("Ask JMComic for your favorites again."))
ttk.Label(favorite_bar,textvariable=favorite_text).pack(side="left")
# The column of boxes that Multi-select shows is the last one, so the values of the others keep their places.
tree=Catalog(body,columns=(*COLUMN_LABELS,"check"),displaycolumns=tuple(COLUMN_LABELS),show="headings",selectmode="extended")
scroll=ttk.Scrollbar(body,command=tree.yview); scroll.pack(side="right",fill="y"); tree.configure(yscrollcommand=list_scrolled)
# The window's width goes to the title and the author; the JM number and the status keep theirs.
for c,w,narrowest in zip(COLUMN_LABELS,(100,225,112,85,126),(80,90,50,70,98)):
    tree.heading(c,text=tr(COLUMN_LABELS[c]),command=lambda name=c:sort_catalog(name))
    tree.column(c,width=theme.px(w),minwidth=theme.px(narrowest),stretch=c in ("Title","Author"))
list_boxes=Checkboxes(tree)
trade_column_widths(tree,fixed=("check",))
def copy_jm(event):
    """A click on a JM number copies it, when the click selected just that row."""
    if tree.identify_region(event.x,event.y)!="cell" or tree.column(tree.identify_column(event.x),"id")!="JM":
        return
    row=tree.identify_row(event.y)
    if row and tree.selection()==(row,):
        key=tree.set(row,"JM")
        root.clipboard_clear()
        root.clipboard_append(key)
        say(tr("Copied {key}", key=key),"ok")

def open_selected(_=None):
    """Enter or a double click: read the comic. A JM result is read from the library when its ZIP is there,
    else online, without downloading it."""
    selection=tree.selection()
    if len(selection)==1 and selection[0].startswith("jm:"):
        key="JM"+selection[0][3:]
        if readable().get(key):
            read(key)
        else:
            read_online(selection[0][3:])
    elif len(selection)==1:
        read(confirm_online=True)
    return "break"

def select_all(_=None):
    """Select every row the list shows now, the filtered ones only. JM results are chosen one at a time."""
    if search_mode.get()=="library":
        tree.selection_set(tree.get_children())
    return "break"

tree.bind("<ButtonRelease-1>",copy_jm,add="+"); tree.bind("<<TreeviewSelect>>",detail,add="+")
# The same rows as cards or as a grid of covers, in place of the table (see set_view).
cards=CardView(body,tree,card_about,card_picture,open_selected,delete_selection,select_all,MOD)
cards.scrolled=list_scrolled
tree.watcher=cards
tree.bind("<Double-1>",lambda event:open_selected() if tree.identify_row(event.y) else None)
tree.bind("<Return>",open_selected)
tree.bind(f"<{MOD}-a>",select_all)
tree.bind(f"<{MOD}-A>",select_all)
tree.bind("<Delete>",delete_selection)
# Shown over the list when it is empty (see show_empty_state).
style.configure("Empty.TLabel",background=theme.color("window"),foreground=theme.color("muted"))
empty_label=WrapLabel(body,440,style="Empty.TLabel",anchor="center",justify="center",padding=12)
jm_hint=ttk.Button(body)
# Placed before the list, so a short window shrinks the list and keeps the footer.
footer=ttk.Frame(root,padding=(6,6)); footer.pack(side="bottom",fill="x",before=body)
# Clip long status text to the space left by the settings. Keep room for two lines of feedback at every zoom.
status_area=ttk.Frame(footer, width=theme.px(220), height=tkfont.nametofont("TkDefaultFont").metrics("linespace")*2+theme.px(14))
status_area.pack(side="left",fill="both",expand=True,padx=(0,theme.px(8)))
status_area.pack_propagate(False)
status_font=tkfont.nametofont("TkDefaultFont").copy()
status_font.configure(size=round(status_font.cget("size")*1.5))
status_label=ttk.Label(status_area,textvariable=status,padding=8,font=status_font)
status_label.pack(fill="both",expand=True)
status_notice=WrapLabel(root,360,font=status_font,anchor="center",justify="center",takefocus=False,
                        background=theme.color("tooltip"),relief="solid",borderwidth=1,padding=(theme.px(20),theme.px(10)))
status_notice_timer=None

def hide_status_notice():
    global status_notice_timer
    status_notice.place_forget()
    status_notice_timer=None

def show_status(*_):
    global status_kind,status_notice_timer
    foreground=theme.color(STATUS_COLORS[status_kind]) if status_kind else ""
    status_kind=""
    status_label.configure(foreground=foreground)
    if not status_popup:
        return
    if status_notice_timer is not None:
        root.after_cancel(status_notice_timer)
    if not status.get():
        hide_status_notice()
        return
    status_notice.configure(foreground=foreground,text=status.get())
    status_notice.place(relx=0.5,rely=0.5,anchor="center")
    status_notice.lift()
    status_notice_timer=root.after(2000,hide_status_notice)

status.trace_add("write",show_status)
# Reserve the same space while idle. Register this side first so long settings cannot hide progress.
task_summary=task_feedback.TaskStrip(status_area,task_list.show,task_status,task_operation)
# Updates come from the signed list on the releases page (see updater.py). A newer version downloads
# in the background and installs when JMFolio restarts; copies that cannot update themselves open the page.
updates={"found":None,"ready":updater.pending(),"error":"","progress":None,"busy":False,"checked":False,"window":None}

def check_for_updates():
    """Look for a newer version and download it in the background. Errors wait in the update window."""
    if updates["busy"]:
        return
    updates.update(busy=True,error="",progress=None)
    result={}
    # The JM component in use, or the one waiting to be used.
    waiting=component_update["pending"]
    current=max((jm_component or {}).get("version") or jm_source.version() or "0",
                waiting[0]["version"] if waiting else "0",key=components.numbers)
    def explain(error):
        return str(error) if isinstance(error,(updater.UpdateError,OSError)) else f"{type(error).__name__}: {error}"
    def work():
        try:
            manifest=updater.check_list()
            found=updater.check(manifest=manifest)
            result["found"]=found
            ready=updates["ready"]
            if found and not (ready and ready["version"]==found["version"]):
                updates["progress"]=(0,found["package"]["size"])
                result["ready"]=updater.download(found,lambda done,total:updates.__setitem__("progress",(done,total)))
        except Exception as error:
            # A quiet check keeps the error for the update window instead of showing it.
            result["error"]=explain(error)
            return
        try:
            entry=updater.component_update(manifest,current)
            if entry:
                result["component"]=(entry,updater.download_component(entry))
        except Exception as error:
            result["error"]=tr("Could not update the JM component: {error}",error=explain(error))
    worker=threading.Thread(target=work,daemon=True)
    worker.start()
    def finish():
        if worker.is_alive():
            show_update_state()
            root.after(250,finish)
            return
        updates.update(busy=False,progress=None,found=result.get("found"),checked="error" not in result,
                       error=result.get("error",""))
        if result.get("ready"):
            updates["ready"]=result["ready"]
            say(tr("JMFolio {version} is ready. It installs the next time JMFolio starts; Check for updates can restart now.",
                   version=updates["ready"]["version"]),"ok")
        if result.get("component"):
            component_update["pending"]=result["component"]
            if JM.user:
                say(tr("JM component {version} is ready. JMFolio uses it once you log out of JMComic, or the next time it starts.",
                       version=result["component"][0]["version"]),"ok")
            try_new_component()
        show_update_state()
    root.after(250,finish)

def show_update_state():
    window=updates["window"]
    if window is None or not window.winfo_exists():
        return
    ready,bar=updates["ready"],updates["bar"]
    bar.configure(value=0,maximum=1)
    if updates["progress"]:
        done,total=updates["progress"]
        found=updates["found"] or {}
        bar.configure(maximum=max(total,1),value=done)
        text=tr("Downloading JMFolio {version}… {done} of {total} MB",version=found.get("version","")or"",
                done=f"{done/1048576:.1f}",total=f"{total/1048576:.1f}")
    elif updates["busy"]:
        text=tr("Checking for updates…")
    elif ready:
        text=tr("JMFolio {version} is downloaded. Restart to update, or keep working: it installs the next time JMFolio starts.",
                version=ready["version"])
    elif updates["error"]:
        text=tr("Could not check for updates: {error}",error=updates["error"])
    elif updates["checked"]:
        text=tr("JMFolio is up to date.")
    else:
        text=""
    updates["text"].set(text)
    updates["component"].configure(text=jm_component_text())
    updates["restart"].configure(state="normal" if ready and not updates["busy"] else "disabled")
    updates["check"].configure(state="disabled" if updates["busy"] else "normal")

def restart_to_update():
    note=updater.pending()
    parent=updates["window"] or root
    if not note:
        return
    if import_running or switch_pending:
        messagebox.showinfo(tr("Check for updates"),tr("Wait for the current import to finish, then restart to update."),parent=parent)
        return
    def restart():
        try:
            updater.install_after_exit(note)
        except (OSError,updater.UpdateError) as error:
            updater.discard()
            updates["ready"]=None
            messagebox.showerror(tr("Could not update"),str(error),parent=updates["window"] or root)
            show_update_state()
            return
        request_close()
    finish_tasks(restart)

def open_updates():
    reason=updater.why_not_updatable()
    if reason:
        if messagebox.askyesno(tr("Check for updates"),tr("{reason}\n\nOpen the releases page?",reason=reason),parent=root):
            webbrowser.open(RELEASES_URL)
        return
    if updates["window"] is not None and updates["window"].winfo_exists():
        updates["window"].lift()
        return
    window=updates["window"]=dialogs.Window(root)
    window.title(tr("Check for updates"))
    window.resizable(False,False)
    window.transient(root)
    frame=ttk.Frame(window,padding=16)
    frame.pack(fill="both",expand=True)
    ttk.Label(frame,text=tr("Installed version: {version}",version=VERSION)).pack(anchor="w")
    updates["component"]=ttk.Label(frame,text=jm_component_text())
    updates["component"].pack(anchor="w")
    updates["text"]=tk.StringVar(master=window)
    WrapLabel(frame,400,textvariable=updates["text"],justify="left").pack(anchor="w",pady=(8,4))
    updates["bar"]=ttk.Progressbar(frame,length=400,mode="determinate")
    updates["bar"].pack(fill="x",pady=(0,8))
    automatic=tk.BooleanVar(master=window,value=read_settings(library).get("check_updates",True))
    def remember():
        settings=read_settings(library)
        settings["check_updates"]=automatic.get()
        try:
            write_settings(library,settings)
        except OSError:
            pass
    ttk.Checkbutton(frame,text=tr("Check for updates when JMFolio starts"),variable=automatic,command=remember).pack(anchor="w")
    buttons=ttk.Frame(frame)
    buttons.pack(fill="x",pady=(12,0))
    updates["restart"]=ttk.Button(buttons,text=tr("Restart and update"),command=restart_to_update)
    updates["restart"].pack(side="right")
    updates["check"]=ttk.Button(buttons,text=tr("Check again"),command=check_for_updates)
    hint(updates["restart"],why=lambda:tr("No newer version has been downloaded yet."))
    hint(updates["check"],why=lambda:tr("A check is running."))
    updates["check"].pack(side="right",padx=6)
    ttk.Button(buttons,text=tr("Releases page"),command=lambda:webbrowser.open(RELEASES_URL)).pack(side="left")
    window.bind("<Escape>",lambda _:window.destroy())
    show_update_state()
    if not updates["busy"] and not updates["ready"]:
        check_for_updates()

update_button=ttk.Button(footer,text=tr("Check for updates"),command=open_updates)
update_button.pack(side="right",padx=8,pady=4)
version_label=ttk.Label(footer,text=tr("Version {version}",version=VERSION))
version_label.pack(side="right")
# The language is saved in the library; the window reopens to show it.
language_choice=tk.StringVar(value=LANGUAGES[i18n.language])
language_box=ttk.Combobox(footer,textvariable=language_choice,values=list(LANGUAGES.values()),state="readonly",width=8)
language_box.pack(side="right",padx=(0,10))
language_label=ttk.Label(footer,text=tr("Language:"))
language_label.pack(side="right",padx=(0,4))
language_box.bind("<<ComboboxSelected>>",change_language)
# The appearance is saved in the library too, and changes at once: light, dark, or whichever the system uses.
theme_choice=tk.StringVar(value=tr(THEMES[theme_setting]))
theme_box=ttk.Combobox(footer,textvariable=theme_choice,values=[tr(label) for label in THEMES.values()],state="readonly",width=12)
theme_box.pack(side="right",padx=(0,10))
theme_label=ttk.Label(footer,text=tr("Appearance:"))
theme_label.pack(side="right",padx=(0,4))

def arrange_footer(event):
    # Keep all controls accessible. Wrap only on resize, never in response to a task.
    controls=sum(w.winfo_reqwidth() for w in (update_button,language_box,theme_box))+36
    labels=sum(w.winfo_reqwidth() for w in (theme_label,language_label,version_label))+8
    room=event.width-controls-theme.px(275)-12
    for label,control,gap in ((version_label,update_button,0),(language_label,language_box,4),(theme_label,theme_box,4)):
        if room<labels and label.winfo_manager():
            label.pack_forget()
        elif room>=labels and not label.winfo_manager():
            label.pack(side="right",after=control,padx=(0,gap))
    side="top" if room<0 else "left"
    if status_area.pack_info()["side"]!=side:
        status_area.pack_configure(side=side)

footer.bind("<Configure>",arrange_footer,add="+")

def change_theme(_=None):
    """Use the chosen appearance now and save it in the library."""
    global theme_setting
    theme_setting=next((name for name,label in THEMES.items() if tr(label)==theme_choice.get()),theme_setting)
    theme_box.selection_clear()
    theme.apply(root,theme.resolve(theme_setting,root))
    try:
        write_settings(library,{**read_settings(library),"theme":theme_setting})
    except OSError as error:
        say(tr("The appearance could not be saved, so it lasts until JMFolio closes: {error}",error=error),"failed")
theme_box.bind("<<ComboboxSelected>>",change_theme)
def follow_system(event):
    """With Follow system: when the window comes to the front, take the system's setting as it is now."""
    if event.widget is root and theme_setting=="system":
        theme.apply(root,theme.resolve("system",root))
root.bind("<FocusIn>",follow_system,add="+")
# Why a button cannot be used right now, for its hint.
def busy_reason():
    if import_running:
        return tr("Importing. Try again when it finishes.")
    if switch_pending:
        return tr("Opening the other window. Please wait.")
    return ""
def selection_reason():
    return busy_reason() or ("" if current() else tr("Select a comic first"))
def action_reason():
    key = current()
    if key and tasks.pending(key):
        return tr("A task for this comic is in progress. See the task list.")
    return selection_reason() or waiting_reason()


def search_reason():
    if jm_results["busy"]:
        return tr("A search is running. Wait for it to finish.")
    return "" if query.get().strip() else tr("Type a JM number or keywords in the box first.")
def missing_reason():
    """Why Download the missing ones is gray."""
    keys=selected_keys()
    if keys and not any(not readable().get(key) and tasks.state(key) not in ("waiting","running") for key in keys):
        return tr("Every selected comic can already be read, or is downloading or waiting.")
    return waiting_reason()

def library_check_reason():
    if import_running or switch_pending or tasks.stopping:
        return busy_reason() or waiting_reason()
    if tasks.library_checks is not None:
        return tr("A library check is already running. See the task list for its progress.")
    if not cloud.books and not db.execute("SELECT 1 FROM books LIMIT 1").fetchone():
        return tr("Add a comic to this library first.")
    return ""

hint(library_check_button,tr("Check every comic in this library, including those hidden by filters. Progress is in the task list."),
     library_check_reason)
hint(import_button,lambda:tr("Add ZIPs, an Excel catalog or listing screenshots to the library. The originals stay where they are.")+
     (" "+tr("You can also drag files into the window.") if DROPS else ""),busy_reason)
hint(recognize_button,lambda:tr("Read a comic's details from a listing screenshot. Copy the screenshot first; you can also press {shortcut} in the main window.",
                                shortcut="Command+V" if WINDOWING=="aqua" else "Ctrl+V"),busy_reason)
hint(login_button,lambda:tr("Your JMComic account: its level and coins, the daily check-in, its page on the website, and logging out.") if JM.user else
     tr("Log in for account-only comics. You can keep your login in this library."))
for button in single_panel.buttons.values():
    hint(button, why=action_reason)
hint(single_panel.buttons["read"], lambda: tr("Open the reader on this comic, at the page you stopped at.")
     if current() and readable().get(current()) else tr("Read from the cloud if available, otherwise from JMComic."))
hint(single_panel.buttons["review"], tr("Go through what was recognized from the screenshot where it differs from the saved details."))
for button in single_panel.controls + result_choices:
    hint(button, why=waiting_reason)
hint(multi_download,tr("Download every selected comic that has no file yet. Those that can be read or are downloading are skipped."),missing_reason)
hint(multi_verify,tr("Check the details and ZIPs of each selected comic, one after another."),waiting_reason)
hint(multi_export,why=busy_reason)
hint(multi_trash,why=busy_reason)
hint(search_button,why=search_reason)
hint(tags_button,tr("Show only the comics that have the tags you choose, or hide the comics with tags you do not want."),
     lambda:tr("Tags filter your library. A search on JMComic also leaves out the comics with hidden tags."))
hint(location_button,tr("Filter by where the files are stored. The numbers show how many comics match."))
hint(status_button,tr("Filter by reading availability, pending transfers or failed downloads."))
hint(multi_button,tr("Tick several comics to act on them together: a click on a comic ticks or unticks it. Without it, hold {key} and click, "
                     "or hold Shift and click to select a range.",key="Command" if WINDOWING=="aqua" else "Ctrl"),
     lambda:tr("Results on JMComic are handled one at a time."))
hint(view_box,tr("How the list looks: a table, a card to a row, or a grid of covers."))
hint(sort_box,lambda:tr("The order of the results. JMComic does the sorting, so another order searches again.") if search_mode.get()=="jm" else
     tr("The order of your favorites. JMComic does the sorting, so another order loads them again.") if search_mode.get()=="favorites" else
     tr("The order of the list. Choosing the same order again turns it around. Date updated is the comic's own date on "
        "JMComic: the day it was updated, or the day it was listed when that is not known."),
     lambda:tr("A search is running. Wait for it to finish."))
for button,words in zip(tab_buttons,(tr("Your own comics. Typing in the box filters them, and nothing goes online."),
                                     tr("Rankings and searches on JMComic. This tab goes online."),
                                     tr("The comics that the account you are logged in with has marked as favorites on JMComic. This tab goes online."))):
    hint(button,words)
hint(language_box,tr("The language of the interface. The window opens again in it."),busy_reason)
hint(theme_box,tr("Light or dark colors, or whichever the system uses."))
def status_hint():
    """All of the status when its line is too short for it, and where the library is."""
    whole=status.get() if status_font.measure(status.get())>status_label.winfo_width()-16 else ""
    return "\n\n".join(part for part in (whole,str(library)) if part)
Tooltip(status_label,status_hint)
explain(root)
# A window that opens later gets its hints when it comes on screen.
root.bind_class("Toplevel","<Map>",lambda event:explain(event.widget) if isinstance(event.widget,tk.Toplevel) else None,add="+")
accept_drops(root)
set_view()
# Tags hidden in an earlier run show under the search box from the start.
show_tag_row()
query.trace_add("write",refresh); query.trace_add("write",update_search_button); refresh()
update_login_button()
if not (SELF_TEST or SELF_TEST_CHILD):
    check_saved_login()
if not (SELF_TEST or SELF_TEST_CHILD or SWITCH_CHILD):
    check_jm_connection(at_startup=True)
if AFTER_UPDATE:
    say(tr("Updated to JMFolio {version}",version=VERSION),"ok")
# A quiet check a few seconds after start, unless it is turned off in the update window.
if (read_settings(library).get("check_updates",True) and not (SELF_TEST or SELF_TEST_CHILD or SWITCH_CHILD)
        and not updates["ready"] and not updater.why_not_updatable()):
    root.after(4000,check_for_updates)
# The main window's size while it is neither maximized nor minimized: the size it goes back to.
window_size={"normal":None}
def window_maximized():
    return root.tk.getboolean(root.attributes("-zoomed")) if WINDOWING=="x11" else root.state()=="zoomed"
def window_resized(event):
    if event.widget is root and root.state()=="normal" and not window_maximized():
        window_size["normal"]=(event.width,event.height)
root.bind("<Configure>",window_resized,add="+")

def remember_window():
    """Save the main window's size in the library, and whether it is maximized, so that it opens so next time.
    A maximized window keeps the size it goes back to."""
    if SELF_TEST or SELF_TEST_CHILD:
        return
    task_list.remember()
    try:
        if root.state()=="withdrawn":
            return
        maximized=window_maximized()
        if window_size["normal"]:
            width,height=window_size["normal"]
        elif maximized and last_window is not None:
            # Maximized since it opened: it goes back to the size it had before.
            width,height=last_window[:2]
        else:
            width,height=root.winfo_width(),root.winfo_height()
        settings=read_settings(library)
        settings[WINDOW_SETTING]={"width":width,"height":height,"maximized":maximized}
        write_settings(library,settings)
    except (OSError,tk.TclError):
        # The window still closes; it opens at its usual size next time.
        pass

def request_close():
    if import_running:
        messagebox.showinfo(tr("Import in progress"),tr("Wait for the current import to finish before closing JMFolio."),parent=root)
        return
    remember_window()
    finish_tasks(root.destroy)
root.protocol("WM_DELETE_WINDOW",request_close)
if WINDOWING == "aqua":
    # Command-Q and the app menu's Quit go through the same check as the close button.
    root.createcommand("::tk::mac::Quit", request_close)

def run_self_test():
    """--self-test <folder>: exercise a built package without dialogs.

    The folder becomes a test library; the result goes to <folder>/self-test.json and
    the exit status. Nothing is written outside the folder, and no pointer is saved.
    """
    global self_test_status
    from PIL import ImageDraw, ImageFont
    from listing_ocr import tessdata_dir

    def import_archive():
        source = temp_dir / "123456.zip"
        with zipfile.ZipFile(source, "w") as archive:
            for index in (1, 2):
                page = BytesIO()
                Image.new("RGB", (60, 90), (90 * index, 40, 140)).save(page, "PNG")
                archive.writestr(f"{index:03d}.png", page.getvalue())
        try:
            previewed = prepare_import(source)
            with zipfile.ZipFile(source, "a") as archive:
                archive.comment = b"changed after preview"
            try:
                apply_import(source, previewed)
            except ValueError:
                pass
            else:
                raise RuntimeError("The import accepted a ZIP that changed after preview")
            apply_import(source, prepare_import(source))
        finally:
            source.unlink(missing_ok=True)
        path, pages = db.execute("SELECT path, pages FROM editions WHERE id='JM123456'").fetchone()
        names = json.loads(pages)
        return f"{len(names)} pages; first page decodes to {page_image(library_file(library, path), names[0], (60, 90)).size}"

    def recognize():
        picture = Image.new("RGB", (900, 260), "white")
        draw = ImageDraw.Draw(picture)
        font = ImageFont.load_default(size=48)
        draw.text((30, 40), "JM123456", fill="black", font=font)
        draw.text((30, 150), "Pages: 38", fill="black", font=font)
        listing = verify_listing_metadata(picture, None)
        if listing.numbers != {"JM123456"}:
            raise RuntimeError(listing.warning or f"Expected JM123456, read {sorted(listing.numbers)}")
        return sorted(listing.numbers)

    def export_workbook():
        target = library / "self-test.xlsx"
        write_workbook(target)
        workbook = load_workbook(target, read_only=True)
        try:
            return f"{workbook.active.max_row} rows"
        finally:
            workbook.close()

    def excel_round_trip():
        # A workbook exported with Chinese headers reads back in English with the same entry.
        with db:
            save("JM123456", {**book("JM123456"), "Clean title": "自检 Self-test", "Author": "作者",
                              "Tag coverage": "All shown"})
        target = library / "self-test-zh.xlsx"
        interface = i18n.language
        try:
            set_language("zh")
            write_workbook(target)
            set_language("en")
            rows = read_catalog(target)
        finally:
            set_language(interface)
        key, data, cover = next(row for row in rows if row[0] == "JM123456")
        if data != book(key) or not cover:
            raise RuntimeError(f"Read back {data} and cover={bool(cover)}; stored {book(key)}")
        previous=current_cover(db,library,key)
        original=previous.read_bytes()
        saved_items={item["path"] for item in trash_items(library)}
        blue=cover_jpeg(Image.new("RGB",(48,64),"navy"))
        changed=[(key,data,blue)]
        keep=CatalogImport(changed)
        keep.advance()
        if keep.covers!={"kept":1} or previous.read_bytes()!=original:
            raise RuntimeError("An Excel import replaced an existing cover by default")
        replace=CatalogImport(changed+[(key,data,b"broken cover")]+changed,replace_existing=True)
        replace.advance()
        if replace.covers!={"replaced":1,"failed":1,"kept":1} or key not in replace.warnings[0]:
            raise RuntimeError(f"Unexpected Excel cover results: {replace.covers}, {replace.warnings}")
        [backup]=[item for item in trash_items(library) if item["path"] not in saved_items]
        if (backup["path"]/backup["name"]).read_bytes()!=original:
            raise RuntimeError("The original Excel cover was not retained")
        test_cover=trash_file(db,library,key,cover=True)
        restore(db,library,backup["path"])
        delete_item(library,test_cover)
        return "Chinese headers, tag coverage, kept and replaced covers, and a row with a broken image"

    def chinese_text():
        interface = i18n.language
        try:
            set_language("zh")
            sample = (tr("Import files…"), field_name("JM number"))
        finally:
            set_language(interface)
        if sample != ("导入文件…", "车牌号"):
            raise RuntimeError(f"Chinese text is missing: {sample}")
        return f"interface {interface}; Chinese text available"

    def switch_handshake():
        target = library / "switch-target"
        target.mkdir(exist_ok=True)
        # The new window should open in the language saved in its library.
        write_settings(target, {"language": "zh"})
        command = ([sys.executable] + ([] if FROZEN else [str(Path(__file__).resolve())])
                   + ["--switch", str(target), "--create", "--self-test-child"])
        child = subprocess.Popen(command, stdout=subprocess.PIPE)
        try:
            output, _ = child.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        lines = output.splitlines()
        reply = json.loads(lines[0]) if lines else "The new window sent no reply."
        if reply is not None:
            raise RuntimeError(reply)
        language = json.loads(lines[1]) if len(lines) > 1 else ""
        if language != "zh":
            raise RuntimeError(f"The new window did not open in Chinese: {language!r}")
        return f"ready in Chinese; the new window exited with {child.returncode}"

    def manage_edition():
        # Rename the edition, move it to Recently Deleted and restore it; it keeps its name and page.
        fingerprint = db.execute("SELECT hash FROM editions WHERE id='JM123456'").fetchone()[0]
        with db:
            db.execute("UPDATE editions SET position=1 WHERE id='JM123456'")
        renamed = rename_edition(db, library, "JM123456", fingerprint, "自检 Self-test")
        restore(db, library, trash_file(db, library, "JM123456", fingerprint=fingerprint))
        row = db.execute("SELECT path, position FROM editions WHERE id='JM123456'").fetchone()
        if row != (stored_path(library, renamed), 1) or not renamed.is_file() or trash_items(library):
            raise RuntimeError(f"After restoring: {row}; file present={renamed.is_file()}")
        return f"renamed to {renamed.name}, deleted and restored"

    def drop_file():
        # A real drag needs a desktop session, so the drop goes through TkDnD's handlers that every platform shares.
        if not DROPS:
            import platform
            if sys.platform == "darwin" and platform.machine() == "x86_64" and tk.TclVersion >= 9:
                return "unavailable: tkinterdnd2 has no TkDnD for Tcl 9 on Intel Macs; Import files… still works"
            raise RuntimeError("TkDnD did not load")
        note = library / "self-test-drop.txt"
        note.write_text("drag and drop", encoding="utf-8")
        if Path(str(root.tk.call("tkdnd::GetDropFileTempDirectory"))) != temp_dir:
            raise RuntimeError("Dropped files would be staged outside the library")
        types = root.tk.call("tkdnd::platform_specific_types", (DND_FILES,))
        root.tk.call("tkdnd::generic::SetDroppedData", root.tk.call("list", str(note)))
        root.tk.call("tkdnd::generic::HandleEnter", root._w, 0, types, types, ("copy",), ())
        root.tk.call("tkdnd::generic::HandlePosition", root._w, "", (), 0, 0)
        action = str(root.tk.call("tkdnd::generic::HandleDrop", root._w, "", (), 0, 0, 0))
        root.tk.call("tkdnd::generic::HandleLeave")
        root.update()
        rows = [(preview.rows[iid]["path"], preview.rows[iid]["state"]) for iid in preview.order] if preview.window else []
        if preview.window is not None:
            preview.close()
        if action != "copy" or rows != [(note, "unsupported")]:
            raise RuntimeError(f"Drop returned {action}; the Import preview listed {rows}")
        return f"TkDnD {TkinterDnD.TkdndVersion}; a dropped file reached the Import preview"

    def update_flow():
        # A release made in the self-test folder and signed with a key made for this check: the real
        # list, signature check, download and unpacking run; nothing is installed.
        import base64
        from Crypto.PublicKey import ECC
        system = updater.platform_key()
        if system is None:
            return "no update packages for this system"
        key = ECC.generate(curve="Ed25519")
        release = library / "update-test"
        release.mkdir(exist_ok=True)
        if system.startswith("macos"):
            package = release / f"JMFolio-99.0.0-{system}.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("JMFolio.app/Contents/Info.plist", b"test")
        elif system.startswith("linux"):
            import tarfile
            package = release / f"JMFolio-99.0.0-{system}.tar.gz"
            with tarfile.open(package, "w:gz") as archive:
                for entry in updater.ENTRIES[system]:
                    source = release / "entry"
                    source.write_bytes(b"test")
                    archive.add(source, f"JMFolio/{entry}/marker" if entry in ("_internal", "licenses") else f"JMFolio/{entry}")
                    source.unlink()
        else:
            package = release / f"JMFolio-99.0.0-{system}.zip"
            with zipfile.ZipFile(package, "w") as archive:
                for entry in updater.ENTRIES[system]:
                    archive.writestr(f"JMFolio/{entry}/marker" if entry in ("_internal", "licenses") else f"JMFolio/{entry}", b"test")
        # A JM component in the same list, downloaded and unpacked into the test folder, not used.
        part = release / "jm-component-99.0.0.zip"
        with zipfile.ZipFile(part, "w") as archive:
            archive.writestr("jm_source.py", f"INTERFACE = {components.INTERFACE}\n")
            archive.writestr("jmcomic/__init__.py", "__version__ = '99.0.0'\n")
        data = json.dumps({"format": 1, "version": "99.0.0", "packages": {system: {
            "file": package.name, "url": package.as_uri(), "size": package.stat().st_size,
            "sha256": hashlib.sha256(package.read_bytes()).hexdigest()}},
            "components": {"jm": {"version": "99.0.0", "interface": components.INTERFACE, "file": part.name,
                                  "url": part.as_uri(), "size": part.stat().st_size,
                                  "sha256": hashlib.sha256(part.read_bytes()).hexdigest()}}}).encode()
        (release / "update.json").write_bytes(data)
        (release / "update.json.sig").write_bytes(updater.sign(data, base64.b64encode(key.seed).decode()))
        test_key = base64.b64encode(key.public_key().export_key(format="raw")).decode()
        try:
            manifest = updater.check_list(url=(release / "update.json").as_uri(), key=test_key)
            found = updater.check(manifest=manifest)
            note = updater.download(found, folder=release)
            if not system.startswith("macos"):
                new = updater.stage(note, release)
                missing = [entry for entry in updater.ENTRIES[system] if not (new / entry).exists()]
                if missing:
                    raise RuntimeError(f"Unpacked update lacks {missing}")
            unpacked = updater.download_component(updater.component_update(manifest, "0", release), release)
            if not (unpacked / "jm_source.py").is_file():
                raise RuntimeError(f"The JM component was not unpacked into {unpacked}")
        finally:
            shutil.rmtree(release, ignore_errors=True)
        return f"checked, downloaded and unpacked a signed test update and JM component for {system}"

    def jm_pipeline():
        # jmcomic and the native library under it load in this package, and a comic goes the way a
        # download does, without going online: pages in the temporary folder, packed, imported with details.
        if not jm_source.version():
            raise RuntimeError(f"jmcomic did not load: {jm_source.MISSING}")
        import curl_cffi
        from curl_cffi import requests as curl_requests
        curl_requests.Session().close()
        work = Path(tempfile.mkdtemp(prefix="jm-self-test-", dir=temp_dir))
        try:
            pages = []
            for chapter, count in ((1, 2), (2, 1)):
                for page in range(1, count + 1):
                    target = work / "pages" / str(chapter) / f"{page:05d}.png"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGB", (40, 60), (chapter * 60, page * 50, 120)).save(target)
                    pages.append(target)
            archive = pack_pages(pages, work / "JM999001.zip")
            apply_import(archive, prepare_import(archive), confirmed="JM999001",
                         details=catalog_fields({"title": "自检 Self-test", "authors": ["JMFolio"], "tags": ["test"]}, len(pages)))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        names = json.loads(db.execute("SELECT pages FROM editions WHERE id='JM999001'").fetchone()[0])
        if names != ["00001/000001.png", "00001/000002.png", "00002/000001.png"] or book("JM999001").get("Tags") != "test":
            raise RuntimeError(f"Imported {names} with {book('JM999001')}")
        where = f"component {jm_component['version']}" if jm_component else "built in"
        return (f"jm_source {jm_source.INTERFACE} ({where}), jmcomic {jm_source.version()}, curl_cffi {curl_cffi.__version__}; "
                "a packed comic was imported")

    def appearances_and_views():
        """Both appearances and the three views draw, and the tags of the imported comic are counted. The
        appearance and the view the window had are put back."""
        if sys.platform.startswith("linux") and root.winfo_class() != LINUX_WINDOW_CLASS:
            raise RuntimeError(f"The Linux launcher expects {LINUX_WINDOW_CLASS}, got {root.winfo_class()}")
        appearance, view = theme.name, view_mode
        # The steps before this one imported without listing.
        refresh()
        try:
            for palette in ("dark", "light"):
                theme.apply(root, palette)
                if ttk.Style().lookup(".", "background") != theme.color("frame"):
                    raise RuntimeError(f"The {palette} appearance did not reach the styles")
                for mode in VIEWS:
                    set_view(mode)
                    root.update()
                    if list_area().winfo_manager() == "" or (mode != "list" and not cards.rows):
                        raise RuntimeError(f"The {mode} view shows nothing")
            if menus.OWN:
                shown = menu_row.open(0)
                root.update()
                entries = len(shown.rows)
                shown.close()
                if not entries:
                    raise RuntimeError("The Library menu opened empty")
        finally:
            theme.apply(root, appearance)
            set_view(view)
            root.update()
        if "test" not in tag_counts:
            raise RuntimeError(f"The tags of the library were not counted: {sorted(tag_counts)}")
        return f"{len(theme.PALETTES)} appearances, {len(VIEWS)} views, {len(tag_counts)} tags"

    def r2_support():
        # Exercise the SDK's packaged service model and the credential cipher without contacting R2.
        sample = {"name":"Self-test","endpoint":"https://"+"0"*32+".r2.cloudflarestorage.com","bucket":"books",
                  "prefix":"JMFolio","access":"test","secret":"test"}
        record = r2_library.pack(sample, "test")
        client = r2_library.Store(r2_library.unpack(record, "test")).client
        try:
            members = client.meta.service_model.operation_model("PutObject").input_shape.members
            if not {"IfMatch", "IfNoneMatch"} <= set(members):
                raise RuntimeError("R2 conditional writes are unavailable")
        finally:
            client.close()
        # Draw a cloud-only book through the actual catalog and its two canvas views.
        key = "JM99876543210"
        previous = cloud.books
        doc = r2_library.empty_book(key)
        doc["meta"] = {"Clean title":"R2 self-test"}
        doc["editions"]["a"*64] = {"name":"edition", "object":"0"*32, "size":1}
        old_view = view_mode
        try:
            cloud.books = {**previous, key:doc}
            refresh(announce=False)
            tree.selection_set(key)
            detail()
            if tree.set(key,"Location") != tr("Cloud only") or card_about(key)["location"] != tr("Cloud only"):
                raise RuntimeError("Cloud-only storage location not shown")
            for mode in VIEWS:
                set_view(mode)
                root.update_idletasks()
                if not tree.exists(key):
                    raise RuntimeError("Cloud book disappeared when switching views")
        finally:
            cloud.books = previous
            set_view(old_view)
            refresh(announce=False)
        return "R2 client, credentials and storage location in three views"

    def temp_is_empty():
        leftovers = sorted(path.name for path in temp_dir.iterdir())
        if leftovers:
            raise RuntimeError(f"Left in {temp_dir}: {leftovers}")
        return "empty"

    checks = {}
    for name, step in (("import", import_archive), ("ocr", recognize), ("export", export_workbook),
                       ("excel", excel_round_trip), ("files", manage_edition), ("drop", drop_file),
                       ("update", update_flow), ("r2", r2_support), ("jm", jm_pipeline), ("chinese", chinese_text),
                       ("interface", appearances_and_views), ("switch", switch_handshake), ("temp", temp_is_empty)):
        try:
            checks[name] = {"ok": True, "detail": step()}
        except Exception as error:
            checks[name] = {"ok": False, "detail": f"{type(error).__name__}: {error}"}
    report = {"version": VERSION, "frozen": FROZEN, "platform": sys.platform, "program_dir": str(program_dir()),
              "pointer": str(POINTER), "tessdata": str(tessdata_dir()), "language": i18n.language,
              "tk": str(tk.TkVersion), "checks": checks, "ok": all(check["ok"] for check in checks.values())}
    (library / "self-test.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    self_test_status = 0 if report["ok"] else 1
    root.destroy()

if SWITCH_CHILD and not SELF_TEST_CHILD:
    root.deiconify()
    if last_window is not None and last_window[2]:
        maximize(root)
    root.update_idletasks()
if POINTER is not None and not (SELF_TEST or SELF_TEST_CHILD):
    write_pointer(POINTER, library)
if SWITCH_CHILD:
    reply_to_switch()
if SELF_TEST_CHILD:
    # Tell the self-test which language this window was built in.
    try:
        sys.stdout.buffer.write(json.dumps(i18n.language).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()
    except OSError:
        pass
if not (SELF_TEST or SELF_TEST_CHILD):
    root.after_idle(cloud.restore)
if SELF_TEST:
    root.after(100, run_self_test)
if SELF_TEST_CHILD:
    root.destroy()
else:
    if AFTER_UPDATE:
        # Only confirm the update once the catalog and main window have reached the event loop.
        root.after_idle(updater.mark_started)
    root.mainloop()
imports.shutdown(wait=False,cancel_futures=True)
thumbnails.close()
cover_pool.shutdown(wait=False,cancel_futures=True)
for volume in list(online_volumes):
    # Pages read online go with the window; what a fetch still writes is cleared when the library next opens.
    volume.shut=True
    volume.pool.shutdown(wait=False,cancel_futures=True)
    shutil.rmtree(volume.folder,ignore_errors=True)
for volume in list(cloud_volumes):
    volume.closed()
pool.shutdown(wait=False,cancel_futures=True)
db.close()
library_lock.release()
if SELF_TEST or SELF_TEST_CHILD:
    sys.exit(self_test_status)
