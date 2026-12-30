"""Edition management, recovery and deletion of library entries."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps

from jmfolio.desktop.constants import IMAGE_FORMATS
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.images import cover_bounds, page_image
from jmfolio.desktop.metadata import canon, file_facts, local_date
from jmfolio.desktop.table import Checkboxes, trade_column_widths
from jmfolio.external import system_environment
from jmfolio.i18n import (
    tr,
)
from jmfolio.library.library_files import (
    SCREENSHOT,
    TRASH,
    clear_deleted,
    current_cover,
    delete_item,
    edition_path,
    move_to_comic,
    rename_edition,
    replace_edition,
    restore,
    trash_comic,
    trash_file,
    trash_items,
)
from jmfolio.library.library_store import (
    library_file,
)
from jmfolio.ui import dialogs, theme
from jmfolio.ui.dialogs import ask_text
from jmfolio.ui.library_panel import (
    choose_deletion,
    confirm_cloud_deletion,
)


class Files(Controller):
    def delete_entry(self, event=None):
        """The Delete key and the single-comic button have exactly the same scope."""
        app = self.app
        key = app.catalog.current()
        if (
            not key
            or app.import_running
            or app.switch_pending
            or app.tasks.stopping
            or app.root.grab_current() is not None
        ):
            return "break"
        selection = app.catalog.selection_for(key)
        if not selection.delete_options:
            if selection.cloud_block:
                messagebox.showinfo(tr("Delete comic"), selection.cloud_block, parent=app.root)
            return "break"
        if app.tasks.pending(key):
            messagebox.showinfo(
                tr("Task in progress"),
                tr("{key} still has a task running or waiting. Cancel it in the task list first.", key=key),
                parent=app.root,
            )
            return "break"
        title = app.catalog.book(key).get("Clean title")
        name = f"{title} · {key}" if title else key
        doc = app.cloud.books.get(key)
        chosen = choose_deletion(app.root, selection, name)
        if not chosen:
            return "break"
        # The dialog runs Tk's event loop. A transfer or a refresh may have changed what was confirmed.
        if (
            app.catalog.current() != key
            or app.import_running
            or app.switch_pending
            or app.tasks.stopping
            or app.tasks.pending(key)
            or app.catalog.selection_for(key) != selection
            or app.cloud.books.get(key) != doc
        ):
            messagebox.showinfo(
                tr("Delete comic"),
                tr("The selection changed. Check the comic and try again."),
                parent=app.root,
            )
            return "break"
        local = "entry" in chosen or "files" in chosen
        if local and any(entry == key for entry, _ in app.readers):
            messagebox.showinfo(
                tr("Comic is open"),
                tr("Close its reader window before moving it to Recently Deleted."),
                parent=app.root,
            )
            return "break"
        if local:
            try:
                if "entry" in chosen:
                    self.trash_one(key)
                else:
                    for digest in sorted(selection.local):
                        trash_file(app.db, app.library, key, fingerprint=digest)
            except (OSError, ValueError, sqlite3.Error) as error:
                # Some ZIPs might be in Recently Deleted already. Do not attempt a permanent operation.
                app.catalog.refresh(announce=False)
                app.tasks.problem(
                    tr("Move to Recently Deleted"), name, tr("Could not move to Recently Deleted"), error, key=key
                )
                return "break"
            app.catalog.refresh(announce=False)
            if "cloud" not in chosen:
                app.footer.say(
                    tr("Moved {name} to Recently Deleted", name=name)
                    if "entry" in chosen
                    else tr("Moved the local ZIPs of {key} to Recently Deleted.", key=key),
                    "ok",
                )
        if "cloud" in chosen:
            self.delete_cloud_editions(key, name, doc, local)
        return "break"

    def delete_cloud_editions(self, key, name, doc, local_removed):
        """Only the R2 step is queued or retried. The confirmed document guards against concurrent edits."""
        app = self.app

        def work(store, folder, check, progress):
            check()
            return store.remove(key, doc)

        def done(new):
            app.cloud.updated(key, new)
            app.footer.say(tr("Deleted the cloud copies of {key}.", key=key), "ok")

        def failed(error):
            if local_removed:
                app.footer.say(
                    tr(
                        "Local items moved to Recently Deleted. Cloud deletion did not finish. Check the task list."
                    ),
                    "failed" if not isinstance(error, app.jm_source.Cancelled) else "stopped",
                )

        def retry():
            if (
                not app.cloud.verified
                or not app.cloud.writable
                or app.cloud.pending
                or app.cloud.books.get(key) != doc
            ):
                app.footer.say(tr("The cloud copy changed on another device. Refresh and try again."), "stopped")
                return False
            return confirm_cloud_deletion(app.root, name, len(doc["editions"]))

        task = app.tasks.cloud_job(key, tr("Delete cloud copy…"), work, done, failed)
        task["confirm_retry"] = retry

    def trash_one(self, key):
        """Move one comic to Recently Deleted. The list is refreshed by whoever calls."""
        trash_comic(self.app.db, self.app.library, key)
        self.app.ocr_reviews.pop(key, None)

    def delete_entries(self, keys):
        """Move several comics to Recently Deleted after one confirmation, and report what happened."""
        app = self.app
        if not keys or app.import_running or app.switch_pending or app.root.grab_current() is not None:
            return
        keys = [k for k in keys if app.db.execute("SELECT 1 FROM books WHERE id=?", (k,)).fetchone()]
        if not keys:
            return
        queued = [key for key in keys if app.tasks.pending(key)]
        if queued:
            messagebox.showinfo(
                tr("Task in progress"),
                tr(
                    "{keys} still have tasks running or waiting. Cancel them in the task list first.",
                    keys=", ".join(queued[:8]),
                ),
                parent=app.root,
            )
            return
        open_ = [key for key in keys if any(entry == key for entry, _ in app.readers)]
        if open_:
            messagebox.showinfo(
                tr("Comic is open"),
                tr("Close the reader windows of {keys} first.", keys=", ".join(open_[:8])),
                parent=app.root,
            )
            return
        listed = ", ".join(keys[:10]) + ("…" if len(keys) > 10 else "")
        if not messagebox.askyesno(
            tr("Move to Recently Deleted"),
            tr(
                "Move {count} comics to Recently Deleted?\n{keys}\n\nYou can restore them later from "
                "Library → Recently Deleted.",
                count=len(keys),
                keys=listed,
            ),
            parent=app.root,
            default="no",
        ):
            return
        moved, failed = [], []
        for key in keys:
            title = app.catalog.book(key).get("Clean title") or ""
            try:
                self.trash_one(key)
                moved.append(key)
            except (OSError, ValueError, sqlite3.Error) as error:
                # The ones that stayed are listed, with the reason, where they can be tried again.
                failed.append(
                    app.tasks.problem(
                        tr("Move to Recently Deleted"),
                        f"{key} · {title}" if title else key,
                        tr("Could not move to Recently Deleted"),
                        error,
                        retry=lambda key=key: self.trash_one(key),
                        key=key,
                        show=False,
                    )
                )
        app.catalog.refresh()
        app.footer.say(
            tr("Moved {count} comics to Recently Deleted", count=len(moved))
            + (" · " + tr("{count} could not be moved", count=len(failed)) if failed else ""),
            "failed" if failed else "ok",
        )

    def delete_selection(self, event=None):
        keys = self.app.catalog.selected_keys()
        if len(keys) > 1:
            self.delete_entries(keys)
            return "break"
        return self.delete_entry(event)

    def recently_deleted(self):
        """What was moved to Recently Deleted, with a way to put it back or to delete it for good."""
        app = self.app
        if app.import_running or app.switch_pending or app.root.grab_current() is not None:
            return
        # What an earlier permanent delete could not remove goes now.
        clear_deleted(app.library)
        window = dialogs.Window(app.root)
        window.title(tr("Recently Deleted"))
        window.geometry(f"{theme.px(720)}x{theme.px(400)}")
        window.transient(app.root)
        actions = ttk.Frame(window, padding=(12, 0, 12, 12))
        actions.pack(side="bottom", fill="x")
        frame = ttk.Frame(window, padding=(12, 12, 12, 8))
        frame.pack(fill="both", expand=True)
        # The boxes come first on screen; they are the last column, so the other values keep their places.
        table = ttk.Treeview(
            frame,
            columns=("item", "kind", "deleted", "check"),
            show="headings",
            selectmode="extended",
            displaycolumns=("check", "item", "kind", "deleted"),
        )
        for column, label, width in (
            ("item", tr("Item"), 366),
            ("kind", tr("Kind"), 110),
            ("deleted", tr("Deleted on"), 120),
        ):
            table.heading(column, text=label)
            table.column(column, width=theme.px(width), minwidth=theme.px(160 if column == "item" else 80),
                         stretch=column == "item")
        boxes = Checkboxes(table)
        trade_column_widths(table, fixed=("check",))
        scrollbar = ttk.Scrollbar(frame, command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        empty = ttk.Label(frame, text=tr("Recently Deleted is empty."), style="Empty.TLabel", padding=12)
        kinds = {
            "comic": tr("Comic"),
            "edition": tr("Edition"),
            "cover": tr("Cover"),
            "screenshot": tr("Screenshot"),
        }
        items = {}

        def describe(item):
            if item["kind"] == "comic":
                return f"{item['id']} · {item['title']}" if item["title"] else item["id"]
            return f"{item['id']} · {item['name']}"

        def fill():
            table.delete(*table.get_children())
            items.clear()
            for number, item in enumerate(trash_items(app.library)):
                items[f"item{number}"] = item
                table.insert(
                    "",
                    "end",
                    iid=f"item{number}",
                    values=(describe(item), kinds[item["kind"]], local_date(item["deleted"])),
                )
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
                    restored.append(restore(app.db, app.library, item["path"]))
                except (OSError, ValueError, sqlite3.Error) as error:
                    failed.append(
                        app.tasks.problem(
                            tr("Restore"),
                            describe(item),
                            tr("Could not restore"),
                            error,
                            retry=lambda item=item: restore(app.db, app.library, item["path"]),
                            show=False,
                        )
                    )
            fill()
            app.catalog.refresh()
            if failed:
                app.footer.say(
                    tr("{count} items could not be restored. See the task list.", count=len(failed)), "failed"
                )
            elif restored:
                if app.tree.exists(restored[0]):
                    app.tree.selection_set(restored[0])
                    app.tree.see(restored[0])
                app.footer.say(
                    tr("Restored {name}", name=describe(chosen[0]))
                    if len(restored) == 1
                    else tr("Restored {count} items", count=len(restored)),
                    "ok",
                )

        def delete_for_good():
            chosen = [items[iid] for iid in table.selection()]
            if not chosen:
                return
            names = "\n".join(describe(item) for item in chosen[:10]) + ("\n…" if len(chosen) > 10 else "")
            question = (
                tr(
                    "Delete {name} permanently?\n\nIt is removed from the disk and cannot be restored.",
                    name=describe(chosen[0]),
                )
                if len(chosen) == 1
                else tr(
                    "Delete these {count} items permanently?\n{names}\n\nThey are removed from the disk and cannot be restored.",
                    count=len(chosen),
                    names=names,
                )
            )
            if not messagebox.askokcancel(
                tr("Delete permanently"), question, parent=window, default="cancel", icon="warning"
            ):
                return
            deleted, failed = [], []
            for item in chosen:
                try:
                    delete_item(app.library, item["path"])
                    deleted.append(item)
                except (OSError, ValueError) as error:
                    # It is still whole in Recently Deleted, and listed with the reason where it can be tried again.
                    failed.append(
                        app.tasks.problem(
                            tr("Delete permanently"),
                            describe(item),
                            tr("Could not delete"),
                            error,
                            retry=lambda item=item: delete_item(app.library, item["path"]),
                            show=False,
                        )
                    )
            fill()
            app.footer.say(
                " · ".join(
                    part
                    for part in (
                        tr("Deleted {name} permanently", name=describe(deleted[0]))
                        if len(deleted) == 1
                        else tr("Deleted {count} items permanently", count=len(deleted))
                        if deleted
                        else "",
                        tr("{count} could not be deleted", count=len(failed)) if failed else "",
                    )
                    if part
                ),
                "failed" if failed else "ok",
            )

        def show():
            chosen = table.selection()
            if len(chosen) == 1:
                self.reveal(items[chosen[0]]["path"])
            else:
                (app.library / TRASH).mkdir(exist_ok=True)
                self.open_folder(app.library / TRASH)

        select_all_button = ttk.Button(
            actions, text=tr("Select all"), command=lambda: table.selection_set(table.get_children())
        )
        select_all_button.pack(side="left", padx=(0, 6))
        hint(
            select_all_button,
            tr("Select every item in Recently Deleted."),
            why=lambda: tr("Recently Deleted is empty."),
        )
        restore_button = ttk.Button(actions, text=tr("Restore"), command=put_back)
        restore_button.pack(side="left")
        hint(restore_button, why=lambda: tr("Select what to restore first"))
        delete_button = ttk.Button(actions, text=tr("Delete permanently…"), command=delete_for_good)
        delete_button.pack(side="left", padx=(6, 0))
        hint(delete_button, why=lambda: tr("Select what to delete first"))
        ttk.Button(actions, text=tr("Show in folder"), command=show).pack(side="left", padx=6)

        def close():
            if app.trash_window["fill"] is fill:
                app.trash_window["fill"] = None
            window.destroy()

        ttk.Button(actions, text=tr("Close"), command=close).pack(side="right")
        table.bind("<<TreeviewSelect>>", update, add="+")
        window.bind("<Escape>", lambda _: close())
        window.protocol("WM_DELETE_WINDOW", close)
        app.trash_window["fill"] = fill
        fill()
        window.update_idletasks()
        window.minsize(max(theme.px(520), actions.winfo_reqwidth()), theme.px(280))
        try:
            window.grab_set()
        except tk.TclError:
            pass

    def reveal(self, path):
        """Open the folder that holds path, with path selected where the file manager can do that."""
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                self.open_folder(path.parent)
        except OSError as error:
            messagebox.showerror(tr("Could not open folder"), str(error), parent=self.app.root)

    def forget_review(self, key, screenshot):
        """Drop a pending recognition review whose screenshot left the comic."""
        if self.app.ocr_reviews.get(key, (None,))[0] == screenshot:
            self.app.ocr_reviews.pop(key)

    def cover_from(self, key, kind, path):
        """Give key a cover from a file moved into it, as importing the file would have, unless it has one."""
        app = self.app
        if current_cover(app.db, app.library, key) is not None:
            return
        try:
            if kind == "edition":
                image = page_image(path, app.catalog.index_zip(path)[0], (460, 460))
            else:
                with Image.open(path) as source:
                    picture = ImageOps.exif_transpose(source).convert("RGB")
                bounds = cover_bounds(picture)
                if not bounds:
                    return
                image = picture.crop(bounds)
            with app.db:
                app.imports.thumb(key, image)
        except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error):
            pass  # The comic stays without a cover; Replace… in Manage files can add one.

    def stage_zip(self, path):
        """Copy and hash a ZIP, then index the same bytes that will go into the library."""
        fingerprint = hashlib.sha256()
        staged = tempfile.NamedTemporaryFile(dir=self.app.temp_dir, delete=False)
        try:
            with staged, path.open("rb") as source:
                for chunk in iter(lambda: source.read(1048576), b""):
                    fingerprint.update(chunk)
                    staged.write(chunk)
            pages = self.app.catalog.index_zip(staged.name)
        except BaseException:
            Path(staged.name).unlink(missing_ok=True)
            raise
        return pages, fingerprint.hexdigest(), Path(staged.name)

    def manage_files(self):
        """The comic's editions, cover and screenshots, and what can be done with each."""
        app = self.app
        key = app.catalog.current()
        if not key or app.import_running or app.switch_pending or app.root.grab_current() is not None:
            return
        if any(entry == key for entry, _ in app.readers):
            messagebox.showinfo(
                tr("Comic is open"),
                tr("Close the reader of {key} first, then manage its files.", key=key),
                parent=app.root,
            )
            return
        window = dialogs.Window(app.root)
        window.title(tr("Manage files · {key}", key=key))
        window.geometry(f"{theme.px(800)}x{theme.px(440)}")
        window.minsize(theme.px(680), theme.px(320))
        window.transient(app.root)
        working = False
        # Packed from the bottom first, so a small window shrinks the list and keeps the buttons.
        actions = ttk.Frame(window, padding=(12, 0, 12, 12))
        actions.pack(side="bottom", fill="x")
        note = tk.StringVar(master=window)
        ttk.Label(window, textvariable=note, padding=(12, 2)).pack(side="bottom", fill="x")
        frame = ttk.Frame(window, padding=(12, 12, 12, 4))
        frame.pack(fill="both", expand=True)
        table = ttk.Treeview(frame, columns=("details", "date"), selectmode="browse")
        for column, label, width in (
            ("#0", tr("File"), 340),
            ("details", tr("Details"), 250),
            ("date", tr("Modified"), 110),
        ):
            table.heading(column, text=label)
            table.column(column, width=theme.px(width), minwidth=theme.px(160 if column == "#0" else 90),
                         stretch=column != "date")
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
                return edition_path(app.db, app.library, key, name)
            if kind == "cover":
                return current_cover(app.db, app.library, key)
            return app.books / key / name if kind == "screenshot" else None

        def describe(kind, name):
            path = path_of(kind, name)
            return tr("the cover") if kind == "cover" else path.name if path else name

        def fill(select=None):
            table.delete(*table.get_children())
            editions = app.db.execute(
                "SELECT hash,path,pages FROM editions WHERE id=? ORDER BY rowid", (key,)
            ).fetchall()
            table.insert("", "end", iid="editions", text=tr("Editions ({count})", count=len(editions)), open=True)
            for fingerprint, stored, pages in editions:
                path = library_file(app.library, stored)
                size, day = file_facts(path)
                details = (
                    tr("{pages} pages · {size}", pages=len(json.loads(pages)), size=size)
                    if path.is_file()
                    else tr("ZIP missing")
                )
                table.insert(
                    "editions", "end", iid="edition:" + fingerprint, text=path.name, values=(details, day)
                )
            table.insert("", "end", iid="covers", text=tr("Cover"), open=True)
            cover = current_cover(app.db, app.library, key)
            if cover is None:
                table.insert("covers", "end", iid="cover:none", text=tr("No cover yet"), values=("", ""))
            else:
                table.insert("covers", "end", iid="cover:", text=cover.name, values=file_facts(cover))
            home = app.books / key
            shots = (
                sorted(
                    path
                    for path in home.glob(SCREENSHOT + "*")
                    if path.suffix.lower() in IMAGE_FORMATS and path.is_file()
                )
                if home.is_dir()
                else []
            )
            table.insert(
                "", "end", iid="screenshots", text=tr("Screenshots ({count})", count=len(shots)), open=True
            )
            for path in shots:
                table.insert(
                    "screenshots", "end", iid="screenshot:" + path.name, text=path.name, values=file_facts(path)
                )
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
            app.catalog.refresh()
            note.set(message)
            app.footer.say(message, "ok")

        def failed(title, error):
            messagebox.showerror(title, str(error), parent=window)
            fill()
            app.catalog.refresh()

        def rename():
            _, fingerprint = selected()
            path = path_of("edition", fingerprint)
            text = ask_text(window, tr("Rename edition"), tr("New name for {name}:", name=path.name), path.stem)
            regrab()
            if text is None:
                return
            try:
                target = rename_edition(app.db, app.library, key, fingerprint, text)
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
                messagebox.showwarning(
                    tr("Move to another comic"),
                    tr("A JM number is digits only, such as 350234 or JM350234."),
                    parent=window,
                )
                return
            if target == key:
                return
            if not app.db.execute(
                "SELECT 1 FROM books WHERE id=?", (target,)
            ).fetchone() and not messagebox.askyesno(
                tr("Move to another comic"),
                tr("{key} is not in your library yet. Add it and move the file there?", key=target),
                parent=window,
            ):
                return
            try:
                destination = move_to_comic(
                    app.db,
                    app.library,
                    key,
                    target,
                    **{"fingerprint" if kind == "edition" else "screenshot": name},
                )
            except (OSError, ValueError, sqlite3.Error) as error:
                return failed(tr("Could not move the file"), error)
            if kind == "screenshot":
                self.forget_review(key, old)
            self.cover_from(target, kind, destination)
            finish(tr("Moved {name} to {key}", name=label, key=target))

        def replace():
            kind, name = selected()
            if kind == "cover":
                replace_cover()
            else:
                replace_zip(name)

        def replace_cover():
            chosen = filedialog.askopenfilename(
                parent=window,
                title=tr("Choose a cover image"),
                filetypes=[(tr("Images"), "*.png *.jpg *.jpeg *.webp *.gif")],
            )
            regrab()
            if not chosen:
                return
            try:
                with Image.open(chosen) as source:
                    picture = ImageOps.exif_transpose(source).convert("RGB")
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                return failed(tr("Could not use this image"), error)
            previous = current_cover(app.db, app.library, key)
            try:
                app.imports.replace_cover_image(key, picture, previous)
            except (OSError, ValueError, sqlite3.Error) as error:
                return failed(tr("Could not replace the cover"), error)
            finish(
                tr("Replaced the cover. The old one is in Recently Deleted.") if previous else tr("Added a cover"),
                "cover:",
            )

        def replace_zip(fingerprint):
            nonlocal working
            chosen = filedialog.askopenfilename(
                parent=window, title=tr("Choose the new ZIP"), filetypes=[("ZIP / CBZ", "*.zip *.cbz")]
            )
            regrab()
            if not chosen:
                return
            working = True
            update()
            note.set(tr("Reading {name}…", name=Path(chosen).name))
            future = app.import_pool.submit(self.stage_zip, Path(chosen))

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
                    replace_edition(app.db, app.library, key, fingerprint, copy, new_fingerprint, pages)
                except (OSError, ValueError, sqlite3.Error) as error:
                    copy.unlink(missing_ok=True)
                    return failed(tr("Could not replace the edition"), error)
                finish(
                    tr("Replaced the edition. The old ZIP is in Recently Deleted."), "edition:" + new_fingerprint
                )

            window.after(60, staged)

        def discard():
            kind, name = selected()
            label, old = describe(kind, name), path_of(kind, name)
            if not messagebox.askyesno(
                tr("Move to Recently Deleted"),
                tr(
                    "Move {name} to Recently Deleted?\n\nYou can restore it later from Library → Recently Deleted.",
                    name=label,
                ),
                parent=window,
                default="no",
            ):
                return
            try:
                if kind == "edition":
                    trash_file(app.db, app.library, key, fingerprint=name)
                elif kind == "cover":
                    trash_file(app.db, app.library, key, cover=True)
                else:
                    trash_file(app.db, app.library, key, screenshot=name)
            except (OSError, ValueError, sqlite3.Error) as error:
                return failed(tr("Could not move to Recently Deleted"), error)
            if kind == "screenshot":
                self.forget_review(key, old)
            finish(tr("Moved {name} to Recently Deleted", name=label))

        def show():
            kind, name = selected()
            path = path_of(kind, name)
            if path is not None and path.is_file():
                self.reveal(path)
            else:
                self.open_folder(app.catalog.directory(key))

        def close():
            if not working:
                window.destroy()

        buttons = {
            "rename": ttk.Button(actions, text=tr("Rename…"), command=rename),
            "move": ttk.Button(actions, text=tr("Move…"), command=move),
            "replace": ttk.Button(actions, text=tr("Replace…"), command=replace),
            "trash": ttk.Button(actions, text=tr("Move to Recently Deleted"), command=discard),
            "show": ttk.Button(actions, text=tr("Show in folder"), command=show),
        }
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

    def open_folder(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                command = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([command, str(path)], env=system_environment())
        except OSError as error:
            messagebox.showerror(tr("Could not open folder"), str(error), parent=self.app.root)
