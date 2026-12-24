"""Explicit composition and one application lifetime. Importing this module does not start Tk."""

import json
import os
import shutil
import sys
import tempfile
import tkinter as tk
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from jmfolio import i18n
from jmfolio.app_paths import (
    VERSION,
    pointer_file,
    program_dir,
    resource_dir,
)
from jmfolio.desktop.account import Account
from jmfolio.desktop.discovery import Discovery
from jmfolio.desktop.jm_actions import JMTools
from jmfolio.desktop.account_window import AccountWindow
from jmfolio.desktop.browser import Browser
from jmfolio.desktop.catalog import CatalogActions
from jmfolio.desktop.constants import (
    COVER_REQUESTS,
    HIDDEN_SETTING,
    SORTS,
    THEMES,
    TIME_SORTS,
    VIEW_SETTING,
)
from jmfolio.desktop.diagnostics import SelfTest
from jmfolio.desktop.files import Files
from jmfolio.desktop.filters import Filters
from jmfolio.desktop.footer import Footer
from jmfolio.desktop.help_text import Hints
from jmfolio.desktop.import_preview import ImportPreview
from jmfolio.desktop.imports import Imports
from jmfolio.desktop.layout import (
    bind_hints,
    build_details,
    build_footer,
    build_header,
    build_menus,
    build_results,
    build_search,
)
from jmfolio.desktop.progress import Progress
from jmfolio.desktop.queue import Tasks
from jmfolio.desktop.reading import Reading
from jmfolio.desktop.remote import CloudActions
from jmfolio.desktop.review import Review
from jmfolio.desktop.route_panel import RoutePanel
from jmfolio.desktop.selection import SelectionActions
from jmfolio.desktop.session import JMSession
from jmfolio.desktop.startup import (
    Startup,
    fit_window,
    reply_to_switch,
    window_title,
)
from jmfolio.desktop.task_window import TaskList
from jmfolio.desktop.viewer import ReaderWindow
from jmfolio.desktop.window import MainWindow
from jmfolio.i18n import set_language, system_language, tr
from jmfolio.library.library_store import (
    DEFAULT_IMAGE_THREADS,
    TEMP,
    image_threads,
    read_settings,
    remove_abandoned_check_copies,
    write_pointer,
)
from jmfolio.library.tags import tag_key
from jmfolio.ui import dialogs, r2_ui, theme
from jmfolio.ui.card_view import VIEWS, Thumbnails
from jmfolio.updates import components, updater


class Application:
    """One set of controllers per open desktop. Widgets and connections are created by run()."""

    def __init__(self):
        self.closing = False
        self.startup = Startup(self)
        self.catalog = CatalogActions(self)
        self.imports = Imports(self)
        self.review = Review(self)
        self.files = Files(self)
        self.session = JMSession(self)
        self.route_panel = RoutePanel(self)
        self.progress = Progress(self)
        self.reading = Reading(self)
        self.remote = CloudActions(self)
        self.viewer = ReaderWindow(self)
        self.filters = Filters(self)
        self.discovery = Discovery(self)
        self.browser = Browser(self)
        self.selection = SelectionActions(self)
        self.account = Account(self)
        self.jm_tools = JMTools(self)
        self.window = MainWindow(self)
        self.footer = Footer(self)
        self.help_text = Hints(self)
        self.diagnostics = SelfTest(self)

    def destroy(self):
        """Tk can still deliver resize events while it destroys the root's children."""
        if self.closing:
            return
        self.closing = True
        self.session.stopped.set()
        self.root.destroy()


def open_desktop(app: Application):
    # The JM interface, from the newest working component in the program folder or the copy built in.
    # The client is lazy. Only a user-initiated connection may restore a saved JM login.
    app.jm_source, app.jm_component = components.load()
    app.JM = app.jm_source.Source()

    # Every window, the system's message boxes and file dialogs among them, opens in the middle of the screen.
    dialogs.center_system_dialogs(app.root)
    # Until a library is open, the interface follows the system language and the system's light or dark colors.
    set_language(system_language())
    app.WINDOWING = app.root.tk.call("tk", "windowingsystem")
    if app.WINDOWING == "win32":
        app.root.iconbitmap(default=str(resource_dir() / "assets" / "JMFolio.ico"))
    elif app.WINDOWING == "x11":
        app.root.iconphoto(
            True, tk.PhotoImage(master=app.root, file=str(resource_dir() / "assets" / "JMFolio-128.png"))
        )
    # Shortcuts use Command on macOS and Control elsewhere.
    app.MOD = "Command" if app.WINDOWING == "aqua" else "Control"
    app.SWITCH_CHILD = "--switch" in sys.argv[1:]
    # Hidden options for automated checks of a built package (see run_self_test).
    app.SELF_TEST = "--self-test" in sys.argv[1:]
    app.SELF_TEST_CHILD = "--self-test-child" in sys.argv[1:]
    # Set by the update helper when it starts a newly installed version.
    app.AFTER_UPDATE = "--after-update" in sys.argv[1:]
    if not (app.AFTER_UPDATE or app.SWITCH_CHILD or app.SELF_TEST or app.SELF_TEST_CHILD):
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
    app.self_test_status = 0
    if app.SWITCH_CHILD or app.SELF_TEST:
        app.root.withdraw()
    app.root.title(window_title())
    fit_window(app.root, 1680, 1050)
    app.root.minsize(820, 520)
    # The last library is remembered next to the program, so deleting the program folder
    # and the library leaves nothing behind. None means this copy saves no pointer.
    app.POINTER = pointer_file()

    theme.zoom = app.startup.saved_zoom()
    if theme.zoom != 1.0:
        # Everything measured in points follows: the text and the theme's own spacing. Sizes written in pixels
        # go through theme.px().
        app.root.tk.call("tk", "scaling", float(app.root.tk.call("tk", "scaling")) * theme.zoom)

    app.last_window = app.startup.saved_window()
    if app.last_window is not None:
        # The size it had, or as much of it as the screen has room for, and never less than the least size.
        app.least = app.root.minsize()
        fit_window(app.root, max(app.last_window[0], app.least[0]), max(app.last_window[1], app.least[1]))
        # A window that opens hidden and is shown later is maximized then (see the end of this file).
        if app.last_window[2] and not app.SWITCH_CHILD:
            app.startup.maximize(app.root)
    # Until a library is open, the colors are the system's light or dark ones.
    app.style = theme.start(app.root)
    theme.apply(app.root, theme.resolve("system", app.root))
    # library_lock stays referenced for the whole session; the lock ends with the process.
    app.library, app.library_lock, app.db = app.startup.open_library()
    settings = read_settings(app.library)
    app.session.load_routes(settings)
    app.download_threads = image_threads(settings.get("image_threads")) or DEFAULT_IMAGE_THREADS
    # A language chosen in this library wins over the system language.
    set_language(settings.get("language") or system_language())
    app.root.title(window_title())
    app.theme_setting = settings.get("theme") if settings.get("theme") in THEMES else "system"
    theme.apply(app.root, theme.resolve(app.theme_setting, app.root))
    if os.name == "nt":
        # OCR then reaches its language data by an ASCII-only relative path (listing_ocr.tessdata_dir).
        try:
            os.chdir(program_dir())
        except OSError:
            pass
    app.books = app.library / "Books"
    # Import copies, cover and screenshot staging and openpyxl's worksheet files stay in the
    # library. Whatever a crash left there is removed now.
    app.temp_dir = app.library / TEMP
    tempfile.tempdir = str(app.temp_dir)
    for variable in ("TMPDIR", "TEMP", "TMP", "SQLITE_TMPDIR", "TKDND_TEMP_DIR"):
        os.environ[variable] = str(app.temp_dir)
    # Virtual files from a drag may be materialized by TkDnD itself.
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD

        TkinterDnD.require(app.root)
        app.dnd_files, app.dnd_version = DND_FILES, TkinterDnD.TkdndVersion
        app.root.tk.call("tkdnd::SetDropFileTempDirectory", str(app.temp_dir))
        app.DROPS = True
    except (ImportError, RuntimeError, tk.TclError):
        app.DROPS = False
    remove_abandoned_check_copies(app.library)
    app.ERROR_LOG = app.library / ".jmfolio-errors.log"

    app.root.report_callback_exception = app.startup.report_callback_error
    return settings


def init_services(app: Application, settings):
    app.pool = ThreadPoolExecutor(max_workers=2)
    app.import_pool = ThreadPoolExecutor(max_workers=1)
    app.import_running = False
    app.switch_pending = False
    app.readers = {}
    app.ocr_reviews = {}
    app.status_kind = ""
    app.status_popup = True

    app.preview = ImportPreview(app)
    # The tags chosen to filter the library, {key: spelling} (see tags.tag_key); NO_TAGS stands for the comics
    # without any. A comic is listed when it has all of them. The choice lasts for this run.
    app.tag_filter = {}
    # For the tag panel, {key: [spelling, comics]} over the comics the list shows: with that tag chosen as well,
    # so many would remain.
    app.tag_counts = {}
    app.hidden_tags = {
        tag_key(spelling): " ".join(spelling.split())
        for spelling in settings.get(HIDDEN_SETTING) or []
        if isinstance(spelling, str) and tag_key(spelling)
    }
    # For the tag panel, {key: comics}: how many comics that would be listed each hidden tag keeps out.
    app.hidden_counts = {}
    # The two quick filters apply to all library views for this session. Keep the candidates before
    # either filter so each menu can count the alternatives even when a filter is already selected.
    app.location_filter = tk.StringVar()
    app.status_filter = tk.StringVar()
    app.filter_rows = {}

    # The open Recently Deleted window's way to list its items again, after a retry from the task list.
    app.trash_window = {"fill": None}

    # JM calls run in threads of their own, so a slow site never holds up the reader's pages. A new JM
    # component is used only while none of them runs.
    app.jm_pool = ThreadPoolExecutor(max_workers=2)
    app.jm_futures = set()

    # A JM component downloaded by the update check, as (its entry in the update list, its folder).
    app.component_update = {"pending": None, "waiting": False}

    # Which comics have an edition ZIP on disk, looked up again only when the catalog has changed:
    # the list refreshes on every keystroke in the search box.
    app.availability = {"changes": None, "keys": {}}

    app.tasks = Tasks(app)

    app.cloud = r2_ui.Cloud(
        app.root,
        app.library,
        lambda: app.catalog.refresh(announce=False),
        app.progress.cloud_busy_reason,
        lambda: app.remote.import_bucket_archives(),
        app.tasks.track_connection,
        lambda task: app.task_list.show(task),
    )

    app.task_list = TaskList(app)

    # Reading a JM comic without downloading it. Where reading stopped is kept by JM number for this run only: a
    # comic that is not in the library has nowhere to keep it.
    app.online_positions = {}
    app.online_opening = set()
    app.online_volumes = set()

    app.cloud_volumes = set()
    app.jm_sort = "latest"
    app.sort_data = {}
    app.view_mode = settings.get(VIEW_SETTING) if settings.get(VIEW_SETTING) in VIEWS else "tiles"

    app.thumbnails = Thumbnails(app.root, lambda: app.cards.changed())
    app.sort_column = settings.get("sort") if settings.get("sort") in SORTS else "added"
    app.sort_descending = bool(settings.get("descending", app.sort_column in TIME_SORTS))

    app.browser.new_jm_results()
    app.jm_results = app.explore_results
    app.jm_browse = "latest"
    app.browse_kept = {}
    app.favorite_kept = {}
    app.favorite_view = {"folder": "0", "order": "added", "folders": [], "run": 0, "all": False, "check": None}
    app.jm_covers = {}
    app.jm_cover_data = OrderedDict()
    app.cover_pool = ThreadPoolExecutor(max_workers=COVER_REQUESTS)
    app.cover_state = {
        "generation": 0,
        "loading": set(),
        "failed": set(),
        "selected": None,
        "job": None,
        "wanted": [],
        "wanted_job": None,
    }

    # The JM numbers of the comics being added to the library without their files, while JMComic is asked.
    app.adding = set()

    app.connection = {"catalog": "", "pages": "", "time": ""}

    app.account_window = AccountWindow(app)

    # The comments read in this run, by comic number, each with its window while that is open.
    app.comment_windows = {}
    theme.listeners.append(app.selection.recolor_comments)

    app.style.configure("Treeview", rowheight=theme.px(34))


def activate(app: Application, settings):
    app.imports.accept_drops(app.root)
    app.catalog.set_view()
    # Tags hidden in an earlier run show under the search box from the start.
    app.filters.show_tag_row()
    app.query.trace_add("write", app.catalog.refresh)
    app.query.trace_add("write", app.browser.update_search_button)
    app.catalog.refresh()
    app.account.update_login_button()
    app.browser.show_connection()
    if app.AFTER_UPDATE:
        app.footer.say(tr("Updated to JMFolio {version}", version=VERSION), "ok")
    # A quiet check a few seconds after start, unless it is turned off in the update window.
    if (
        settings.get("check_updates", True)
        and not (app.SELF_TEST or app.SELF_TEST_CHILD or app.SWITCH_CHILD)
        and not app.updates["ready"]
        and not updater.why_not_updatable()
    ):
        app.root.after(4000, app.footer.check_for_updates)
    # The main window's size while it is neither maximized nor minimized: the size it goes back to.
    app.window_size = {"normal": None}
    app.root.bind("<Configure>", app.startup.window_resized, add="+")
    app.root.protocol("WM_DELETE_WINDOW", app.startup.request_close)
    if app.WINDOWING == "aqua":
        # Command-Q and the app menu's Quit go through the same check as the close button.
        app.root.createcommand("::tk::mac::Quit", app.startup.request_close)


def run_loop(app: Application):
    if app.SWITCH_CHILD and not app.SELF_TEST_CHILD:
        app.root.deiconify()
        if app.last_window is not None and app.last_window[2]:
            app.startup.maximize(app.root)
        app.root.update_idletasks()
    if app.POINTER is not None and not (app.SELF_TEST or app.SELF_TEST_CHILD):
        write_pointer(app.POINTER, app.library)
    if app.SWITCH_CHILD:
        reply_to_switch()
    if app.SELF_TEST_CHILD:
        # Tell the self-test which language this window was built in.
        try:
            sys.stdout.buffer.write(json.dumps(i18n.language).encode("ascii") + b"\n")
            sys.stdout.buffer.flush()
        except OSError:
            pass
    if not (app.SELF_TEST or app.SELF_TEST_CHILD):
        app.root.after_idle(app.cloud.restore)
    if app.SELF_TEST:
        app.root.after(100, app.diagnostics.run_self_test)
    if app.SELF_TEST_CHILD:
        app.destroy()
    else:
        if app.AFTER_UPDATE:
            # Only confirm the update once the catalog and main window have reached the event loop.
            app.root.after_idle(updater.mark_started)
        app.root.mainloop()


def shutdown(app: Application):
    app.import_pool.shutdown(wait=False, cancel_futures=True)
    app.thumbnails.close()
    app.cover_pool.shutdown(wait=False, cancel_futures=True)
    for volume in list(app.online_volumes):
        # Pages read online go with the window; what a fetch still writes is cleared when the library next opens.
        volume.shut = True
        volume.pool.shutdown(wait=False, cancel_futures=True)
        shutil.rmtree(volume.folder, ignore_errors=True)
    for volume in list(app.cloud_volumes):
        volume.closed()
    app.pool.shutdown(wait=False, cancel_futures=True)
    app.jm_pool.shutdown(wait=False, cancel_futures=True)
    app.db.close()
    app.library_lock.release()


def run(root):
    app = Application()
    app.root = root
    settings = open_desktop(app)
    init_services(app, settings)
    try:
        build_menus(app)
        build_header(app)
        build_search(app)
        build_details(app)
        build_results(app)
        build_footer(app)
        bind_hints(app)
        activate(app, settings)
        run_loop(app)
    finally:
        shutdown(app)
    if app.SELF_TEST or app.SELF_TEST_CHILD:
        raise SystemExit(app.self_test_status)
