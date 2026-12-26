"""Library opening, saved preferences, process handoff and shutdown."""

import datetime
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

from jmfolio import i18n
from jmfolio.app_paths import (
    FROZEN,
    VERSION,
    default_library,
    program_dir,
)
from jmfolio.desktop.constants import FLAGS, WINDOW_SETTING, ZOOMS
from jmfolio.desktop.controller import Controller
from jmfolio.i18n import (
    LANGUAGES,
    tr,
)
from jmfolio.library.library_store import (
    CATALOG,
    LibraryError,
    LibraryInUse,
    LibraryLock,
    check_catalog,
    is_library,
    open_catalog,
    read_pointer,
    read_settings,
    write_settings,
)
from jmfolio.ui import dialogs, theme


def window_title():
    """The main window's title, which the taskbar shows too: the program's name first."""
    return "JMFolio · " + tr("JM Library")


def fit_window(window, wide, high, *, minimum):
    """Fit logical window dimensions and minimum size inside the available physical screen."""
    room = (max(1, window.winfo_screenwidth() - theme.display_px(40)),
            max(1, window.winfo_screenheight() - theme.display_px(110)))
    least = tuple(min(theme.display_px(n), limit) for n, limit in zip(minimum, room))
    width, height = (min(max(theme.display_px(n), low), limit)
                     for n, low, limit in zip((wide, high), least, room))
    window.minsize(*least)
    window.geometry(f"{width}x{height}")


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


class Startup(Controller):
    def requested_library(self):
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
        return folder, "--create" in arguments or self.app.SELF_TEST

    def choose_library_folder(self, path):
        while path is not None:
            try:
                if path.is_dir():
                    break
            except OSError:
                pass
            path = path.parent if path.parent != path else None
        picked = filedialog.askdirectory(
            parent=self.app.root,
            title=tr("Choose or create a JMFolio library folder"),
            initialdir=str(path) if path else None,
            mustexist=True,
        )
        return Path(picked) if picked else None

    def confirm_new_library(self, folder):
        return messagebox.askyesno(
            tr("Create library"),
            tr(
                "Create a new library in this folder?\n{folder}\n\nFiles already in it are left as they are.",
                folder=folder,
            ),
            parent=self.app.root,
        )

    def open_library(self):
        """Open the requested or remembered library, asking for a folder when neither works."""
        app = self.app
        folder, confirmed = self.requested_library()
        chosen = folder is not None
        if not chosen and app.POINTER is not None:
            folder = read_pointer(app.POINTER)
        # A true first start: nothing requested and nothing remembered.
        first_start = folder is None and not chosen and (app.POINTER is None or not app.POINTER.exists())
        if first_start and is_library(default_library()):
            # Nothing is remembered, as in a copy that cannot save where its library is, but the usual place has one.
            folder, first_start = default_library(), False
        hint = folder
        while True:
            if folder is None:
                if first_start:
                    # One dialog says what a library is and where it goes; using its folder needs no second question.
                    # The main window is still empty and would lie over the dialog, so it waits out of sight.
                    shown = app.root.state() != "withdrawn"
                    app.root.withdraw()
                    folder = dialogs.choose_first_library(app.root, offered_library())
                    if folder is None:
                        raise SystemExit
                    if shown:
                        app.root.deiconify()
                    chosen, confirmed = True, True
                else:
                    folder = self.choose_library_folder(hint)
                    if folder is None:
                        raise SystemExit
                    chosen, confirmed = True, False
            lock = LibraryLock(folder)
            try:
                create = not is_library(folder)
                if create:
                    if not folder.is_dir():
                        raise LibraryError(
                            tr("This folder is unavailable. Connect its drive or choose another folder.")
                        )
                    if not chosen or (app.SWITCH_CHILD and not confirmed):
                        raise LibraryError(tr("This folder no longer contains a JMFolio library."))
                    if not confirmed and not self.confirm_new_library(folder):
                        hint, folder = folder, None
                        continue
                else:
                    check_catalog(folder)
                lock.acquire()
                return folder, lock, open_catalog(folder, create, initialize_temp=True)
            except (OSError, sqlite3.Error, LibraryError) as error:
                lock.release()
                if app.SWITCH_CHILD:
                    reply_to_switch(str(error))
                    raise SystemExit(1)
                if app.SELF_TEST:
                    raise SystemExit(f"Self-test could not open {folder}: {error}")
                if isinstance(error, LibraryInUse):
                    messagebox.showwarning(tr("Library in use"), f"{folder}\n\n{error}", parent=app.root)
                else:
                    messagebox.showerror(tr("Could not open library"), f"{folder}\n\n{error}", parent=app.root)
            hint, folder = folder, None

    def settings_ahead(self):
        """The settings of the library that is about to open, for what Tk has to be told before anything is drawn:
        they are read ahead of opening it. A first start, and a library that is chosen in a dialog instead, have
        none."""
        folder, _ = self.requested_library()
        if folder is None and self.app.POINTER is not None:
            folder = read_pointer(self.app.POINTER)
        try:
            return read_settings(folder) if folder is not None and is_library(folder) else {}
        except (OSError, ValueError):
            return {}

    def saved_zoom(self):
        """The zoom saved in the library that is about to open; without one, 100 %."""
        value = self.settings_ahead().get("zoom")
        return float(value) if value in ZOOMS else 1.0

    def saved_window(self):
        """(width, height, maximized) of the main window when the library about to open was last closed, or None."""
        value = self.settings_ahead().get(WINDOW_SETTING)
        try:
            width, height = int(value["width"]), int(value["height"])
        except (KeyError, TypeError, ValueError):
            return None
        return (width, height, value.get("maximized") is True) if width > 0 and height > 0 else None

    def maximize(self, window):
        try:
            if self.app.WINDOWING == "x11":
                window.attributes("-zoomed", True)
            else:
                window.state("zoomed")
        except tk.TclError:
            pass

    def report_callback_error(self, kind, value, trace):
        """Show unexpected errors and keep the details; a packaged build has no console."""
        app = self.app
        details = "".join(traceback.format_exception(kind, value, trace))
        if sys.stderr is not None:
            sys.stderr.write(details)
        saved = None
        try:
            previous = app.ERROR_LOG.read_text(encoding="utf-8")[-200_000:] if app.ERROR_LOG.exists() else ""
            app.ERROR_LOG.write_text(
                f"{previous}[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] JMFolio {VERSION}\n{details}\n",
                encoding="utf-8",
            )
            saved = app.ERROR_LOG
        except (OSError, UnicodeError):
            pass
        if app.SELF_TEST or app.SELF_TEST_CHILD:
            app.self_test_status = 1
            app.destroy()
            return
        if app.closing:
            return
        try:
            messagebox.showerror(
                tr("Unexpected error"),
                f"{value}" + ("\n\n" + tr("Details were saved to {path}", path=saved) if saved else ""),
                parent=app.root,
            )
        except tk.TclError:
            pass

    def change_zoom(self):
        """Save the zoom chosen in the View menu in the library, and open the window again at that size."""
        app = self.app
        zoom = float(app.zoom_var.get())
        if zoom == theme.zoom:
            return
        if app.import_running or app.switch_pending:
            app.zoom_var.set(str(theme.zoom))
            messagebox.showinfo(
                tr("Import in progress"),
                tr("Wait for the current import to finish before changing the zoom."),
                parent=app.root,
            )
            return

        def switch():
            settings = read_settings(app.library)
            try:
                write_settings(app.library, {**settings, "zoom": zoom})
            except OSError as error:
                app.zoom_var.set(str(theme.zoom))
                messagebox.showerror(tr("Could not change the zoom"), str(error), parent=app.root)
                return

            def undo():
                app.zoom_var.set(str(theme.zoom))
                try:
                    write_settings(app.library, settings)
                except OSError:
                    pass

            self.reopen(
                app.library,
                False,
                tr("Opening the window again at {zoom}…", zoom=f"{zoom:.0%}"),
                tr("Could not change the zoom"),
                undo,
            )

        if not app.progress.finish_tasks(switch):
            app.zoom_var.set(str(theme.zoom))

    def switch_library(self):
        """Keep this session until the next JMFolio window reports a usable catalog."""
        app = self.app

        if app.switch_pending:
            return
        if app.import_running:
            messagebox.showinfo(
                tr("Import in progress"),
                tr("Wait for the current import to finish before switching libraries."),
                parent=app.root,
            )
            return
        target = self.choose_library_folder(app.library.parent)
        if target is None:
            return
        if target == app.library:
            messagebox.showinfo(
                tr("Switch library"),
                tr("This library is already open. To switch, choose another folder."),
                parent=app.root,
            )
            return
        create = not is_library(target)
        if create and not self.confirm_new_library(target):
            return
        # The download queue belongs to this library.
        app.progress.finish_tasks(
            lambda: self.reopen(
                target, create, tr("Opening {path}…", path=target), tr("Could not switch libraries")
            )
        )

    def reopen(self, target, create, progress, failure_title, undo=None):
        """Open target in a new JMFolio window and close this one once that window reports a
        usable catalog. On failure this window stays as it was and undo() runs."""
        app = self.app

        same_library = target == app.library
        # The new window opens at this one's size when it opens this library again, as for another language.
        self.remember_window()
        # A packaged build is its own executable; a source run needs the script path.
        arguments = (
            [sys.executable] + ([] if FROZEN else [str(program_dir() / "folio.py")]) + ["--switch", str(target)]
        )
        if create:
            arguments.append("--create")
        if same_library:
            # The new window takes this library over, lock included.
            app.library_lock.release()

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
                    app.library_lock.acquire()
                except LibraryError:
                    messagebox.showerror(
                        tr("Library in use"),
                        tr("Another JMFolio window opened this library. This window will close."),
                        parent=app.root,
                    )
                    app.destroy()
                    return
            if undo is not None:
                undo()
            messagebox.showerror(failure_title, f"{target}\n\n{error}", parent=app.root)

        try:
            # The new window must not hang on this one's console. When JMFolio was started from a .cmd file, the
            # terminal closes as this process ends, and it would take everything still attached to it along: the
            # new window gets a console of its own, unseen, and writes nothing to this one's.
            apart = (
                {
                    "stdin": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                    "creationflags": subprocess.CREATE_NO_WINDOW,
                }
                if os.name == "nt"
                else {}
            )
            child = subprocess.Popen(arguments, stdout=subprocess.PIPE, **apart)
        except OSError as error:
            fail(error)
            return
        app.switch_pending = True
        app.window.set_actions()
        app.footer.say(progress)
        reply = app.pool.submit(child.stdout.readline)

        def finish():

            if not reply.done():
                app.root.after(50, finish)
                return
            try:
                line = reply.result()
                error = (
                    json.loads(line)
                    if line
                    else tr("The new window closed before it finished opening the library.")
                )
            except (OSError, ValueError) as failure:
                error = str(failure)
            finally:
                child.stdout.close()
            if error is None:
                for reader in list(app.readers.values()):
                    reader.close_reader()
                app.destroy()
                return
            app.switch_pending = False
            app.window.set_actions()
            app.footer.say(tr("Library: {path}", path=app.library))
            fail(error, child)

        app.root.after(50, finish)

    def change_language(self, _=None):
        """Save the chosen language in the library and reopen the window in it."""
        app = self.app
        code = next(code for code, name in LANGUAGES.items() if name == app.language_choice.get())
        current_language = i18n.language
        if code == current_language:
            return
        if app.import_running or app.switch_pending:
            app.language_choice.set(LANGUAGES[current_language])
            messagebox.showinfo(
                tr("Import in progress"),
                tr("Wait for the current import to finish before changing the language."),
                parent=app.root,
            )
            return

        def switch():
            settings = read_settings(app.library)
            try:
                write_settings(app.library, {**settings, "language": code})
            except OSError as error:
                app.language_choice.set(LANGUAGES[current_language])
                messagebox.showerror(tr("Could not change the language"), str(error), parent=app.root)
                return

            def undo():
                app.language_choice.set(LANGUAGES[current_language])
                try:
                    write_settings(app.library, settings)
                except OSError:
                    pass

            self.reopen(
                app.library,
                False,
                tr("Switching to {language}…", language=LANGUAGES[code]),
                tr("Could not change the language"),
                undo,
            )

        if not app.progress.finish_tasks(switch):
            app.language_choice.set(LANGUAGES[current_language])

    def window_maximized(self):
        app = self.app
        return (
            app.root.tk.getboolean(app.root.attributes("-zoomed"))
            if app.WINDOWING == "x11"
            else app.root.state() == "zoomed"
        )

    def window_resized(self, event):
        if event.widget is self.app.root and self.app.root.state() == "normal" and not self.window_maximized():
            self.app.window_size["normal"] = (theme.logical_px(event.width), theme.logical_px(event.height))

    def remember_window(self):
        """Save the main window's size in the library, and whether it is maximized, so that it opens so next time.
        A maximized window keeps the size it goes back to."""
        app = self.app
        if app.SELF_TEST or app.SELF_TEST_CHILD:
            return
        app.task_list.remember()
        app.tag_panel.remember()
        try:
            if app.root.state() == "withdrawn":
                return
            maximized = self.window_maximized()
            if app.window_size["normal"]:
                width, height = app.window_size["normal"]
            elif maximized and app.last_window is not None:
                # Maximized since it opened: it goes back to the size it had before.
                width, height = app.last_window[:2]
            else:
                width, height = theme.logical_px(app.root.winfo_width()), theme.logical_px(app.root.winfo_height())
            settings = read_settings(app.library)
            settings[WINDOW_SETTING] = {"width": width, "height": height, "maximized": maximized}
            write_settings(app.library, settings)
        except (OSError, tk.TclError):
            # The window still closes; it opens at its usual size next time.
            pass

    def request_close(self):
        app = self.app
        if app.closing:
            return
        if app.import_running:
            messagebox.showinfo(
                tr("Import in progress"),
                tr("Wait for the current import to finish before closing JMFolio."),
                parent=app.root,
            )
            return
        self.remember_window()
        app.progress.finish_tasks(app.destroy)
