"""ZIP, workbook and screenshot import and export."""

import base64
import json
import os
import tempfile
import time
import tkinter as tk
import zipfile
from collections import Counter
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from PIL import Image, ImageGrab, ImageOps, ImageTk, UnidentifiedImageError

from jmfolio.desktop.constants import HEAD, IMAGE_FORMATS
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.images import (
    cover_jpeg,
    page_image,
    prepare_clipboard,
    prepare_screenshot,
)
from jmfolio.desktop.metadata import canon, fill_details, natural
from jmfolio.desktop.workbook import coverage_label, read_catalog
from jmfolio.i18n import (
    field_name,
    tr,
)
from jmfolio.library.library_files import (
    current_cover,
    edition_path,
    file_digest,
    free_path,
    restore,
    track_edition,
    trash_file,
)
from jmfolio.library.library_store import (
    install_note,
    library_file,
    stored_path,
)
from jmfolio.ui import dialogs
from jmfolio.ui.dialogs import ask_text


class CatalogImport:
    """Import Excel rows in order. The preview yields to Tk between groups of rows."""

    def __init__(self, app, rows, replace_existing=False):
        self.app = app
        self.rows = rows
        self.replace_existing = replace_existing
        self.processed = 0
        self.covers = Counter()
        self.warnings = []

    def advance(self, deadline=None):
        app = self.app
        while self.processed < len(self.rows):
            key, data, illustration = self.rows[self.processed]
            with app.db:
                app.catalog.save(key, {**app.catalog.book(key), **data})
            if illustration is not None:
                try:
                    outcome = app.imports.import_catalog_cover(key, illustration, self.replace_existing)
                except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as error:
                    reason = (
                        tr("The embedded picture could not be read.")
                        if isinstance(error, UnidentifiedImageError)
                        else str(error)
                    )
                    self.warnings.append(tr("{key} cover could not be imported: {error}", key=key, error=reason))
                    outcome = "failed"
                self.covers[outcome] += 1
            self.processed += 1
            if deadline is not None and time.monotonic() >= deadline:
                break
        return self.processed == len(self.rows)


def dropped_paths(items):
    """The files of a drop. A folder brings the ZIPs and Excel catalogs directly inside it, but not its
    pictures: a folder of extracted pages would otherwise be read as screenshots one by one."""
    paths = []
    for item in map(Path, items):
        inside = []
        if item.is_dir():
            try:
                inside = sorted(
                    (p for p in item.iterdir() if p.suffix.lower() in (".zip", ".cbz", ".xlsx") and p.is_file()),
                    key=lambda p: natural(p.name),
                )
            except OSError:
                pass
        paths.extend(inside or [item])
    return paths


class Imports(Controller):
    def thumb(self, key, image, destination=None):
        app = self.app
        f = destination or app.catalog.directory(key) / "cover.jpg"
        with tempfile.NamedTemporaryFile(dir=app.temp_dir, delete=False) as temp:
            staging = Path(temp.name)
        try:
            staging.write_bytes(cover_jpeg(image))
            app.db.execute("UPDATE books SET cover=? WHERE id=?", (stored_path(app.library, f), key))
            app.catalog.touch(key)
            staging.replace(f)
        finally:
            staging.unlink(missing_ok=True)
        return f

    def replace_cover_image(self, key, image, previous):
        app = self.app
        backup = trash_file(app.db, app.library, key, cover=True) if previous else None
        written = None
        try:
            with app.db:
                written = self.thumb(key, image, previous)
        except Exception:
            if written is not None:
                written.unlink(missing_ok=True)
            if backup is not None:
                restore(app.db, app.library, backup)
            raise

    def choose_crop(self, pic, bounds):
        app = self.app
        dialog = dialogs.Window(app.root)
        dialog.title(tr("Choose the cover"))
        preview = pic.copy()
        preview.thumbnail(
            (min(1050, app.root.winfo_screenwidth() - 90), min(680, app.root.winfo_screenheight() - 170))
        )
        canvas = tk.Canvas(dialog, width=preview.width, height=preview.height, highlightthickness=0)
        canvas.pack()
        photo = ImageTk.PhotoImage(preview)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        sx, sy = pic.width / preview.width, pic.height / preview.height
        rect = canvas.create_rectangle(
            *(bounds[0] / sx, bounds[1] / sy, bounds[2] / sx, bounds[3] / sy) if bounds else (0, 0, 0, 0),
            outline="#eebb36",
            width=3,
        )
        start = []
        result = []

        def press(event):
            start[:] = [event.x, event.y]

        def drag(event):
            if start:
                canvas.coords(rect, *start, event.x, event.y)

        def use():
            x, y, a, b = canvas.coords(rect)
            x, a = sorted((max(0, min(x, preview.width)), max(0, min(a, preview.width))))
            y, b = sorted((max(0, min(y, preview.height)), max(0, min(b, preview.height))))
            if a - x < min(8, preview.width) or b - y < min(8, preview.height):
                messagebox.showinfo(
                    tr("Choose the cover"), tr("Drag a rectangle around the cover first."), parent=dialog
                )
                return
            result.append(pic.crop((round(x * sx), round(y * sy), round(a * sx), round(b * sy))))
            dialog.destroy()

        canvas.bind("<Button-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", drag)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.bind("<Return>", lambda _: use())
        ttk.Label(dialog, text=tr("Adjust the rectangle by dragging over the full cover.")).pack(pady=5)
        ttk.Button(dialog, text=tr("Use as cover"), command=use).pack(side="right", padx=8, pady=6)
        ttk.Button(dialog, text=tr("No cover"), command=dialog.destroy).pack(side="right")
        dialog.transient(app.root)
        dialog.grab_set()
        app.root.wait_window(dialog)
        return result[0] if result else None

    def prepare_preview(self, path):
        from jmfolio.library.exchange import embedded_details
        prepared = self.prepare_import(path)
        if path.suffix.lower() in (".zip", ".cbz"):
            return prepared, embedded_details(path, self.app.jm_source.parse_metadata)
        return prepared, {}

    def prepare_import(self, path):
        extension = path.suffix.lower()
        if extension == ".xlsx":
            return read_catalog(path)
        if extension in IMAGE_FORMATS:
            with Image.open(path) as original:
                picture = ImageOps.exif_transpose(original)
            return prepare_screenshot(picture)
        if extension in (".zip", ".cbz"):
            return self.app.catalog.index_zip(path), file_digest(path)
        raise ValueError(tr("Choose a ZIP, CBZ, XLSX, PNG, JPEG or WebP file"))

    def paste_screenshot(self, event=None):
        app = self.app
        if app.root.grab_current() is not None:
            return
        if event is not None and getattr(event.widget, "winfo_toplevel", lambda: None)() != app.root:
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
            if missing_tool and (event is None or event.widget is not app.search_box):
                hint = tr(
                    "Pasting screenshots on Linux needs wl-clipboard (Wayland) or xclip (X11). "
                    "Install one of them with your package manager."
                )
                if event is None:
                    messagebox.showinfo(tr("Recognize clipboard screenshot"), hint, parent=app.root)
                else:
                    app.footer.say(hint, "failed")
            elif event is None:
                # The button was clicked and nothing can happen: say so where it is seen. The shortcut stays
                # silent, since it may only have been meant to paste text.
                messagebox.showinfo(
                    tr("Recognize clipboard screenshot"),
                    tr(
                        "There is no picture on the clipboard. Copy a listing screenshot first, then click "
                        "Recognize clipboard screenshot. You can also press {shortcut} in the main window.",
                        shortcut="Command+V" if app.WINDOWING == "aqua" else "Ctrl+V",
                    ),
                    parent=app.root,
                )
            return
        if app.import_running:
            app.footer.say(tr("JMFolio is importing. Try again when it finishes."), "stopped")
            return "break"
        self.ingest([], picture=picture.convert("RGB"))
        return "break"

    def import_catalog_cover(self, key, illustration, replace_existing):
        previous = current_cover(self.app.db, self.app.library, key)
        with Image.open(BytesIO(illustration)) as image:
            image.load()  # Report a damaged picture even when the existing cover will be kept.
            if previous:
                if not replace_existing:
                    return "kept"
                old = previous.read_bytes()
                if old == illustration or old == cover_jpeg(image):
                    return "kept"
            self.replace_cover_image(key, image, previous)
        return "replaced" if previous else "added"

    def apply_import(self, path, prepared, confirmed=None, details=None, manifest=None):
        """Write a prepared file into the library. confirmed is a JM number settled in the import preview.
        details are catalog fields from JMComic: they fill the comic's empty fields in the same transaction."""
        app = self.app
        extension = path.suffix.lower()
        key = confirmed or canon(path.stem)
        if extension == ".xlsx":
            catalog = CatalogImport(self.app, prepared)
            catalog.advance()
            return "\n".join(catalog.warnings)
        if extension in IMAGE_FORMATS:
            return "" if app.review.apply_screenshot(prepared, path=path, confirmed=confirmed) else None
        if not key:
            entry = ask_text(
                app.root, tr("Confirm JM number"), tr("Which JM number belongs to this archive?\n{name}", name=path.name)
            )
            if entry is None:
                return None
            key = canon(entry)
            if not key:
                raise ValueError(tr("A JM number is digits only, such as 350234 or JM350234."))
        # Downloaded archives were just packed and indexed in our private task folder.
        if manifest is not None:
            pages, fingerprint = prepared
            staged = path
        else:
            pages, fingerprint, staged = app.files.stage_zip(path)
        installed = None
        try:
            if (pages, fingerprint) != prepared:
                raise ValueError(tr("This archive changed after preview. Close the preview and add the file again."))
            try:
                cover = page_image(staged, pages[0], (460, 460))
            except (OSError, ValueError, zipfile.BadZipFile):
                cover = None
            known = edition_path(app.db, app.library, key, fingerprint)
            destination = known or app.catalog.directory(key) / (fingerprint + ".zip")
            if os.path.lexists(destination) and (
                not destination.is_file() or file_digest(destination) != fingerprint
            ):
                destination = free_path(destination.parent, destination.name)
            note = None
            with app.db:
                app.catalog.save(
                    key,
                    fill_details(app.catalog.book(key), details) if details else app.catalog.book(key),
                )
                if not destination.is_file():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    # Should JMFolio stop before the catalog is saved, the next start removes the new ZIP.
                    note = install_note(app.library, key, fingerprint, stored_path(app.library, destination))
                    staged.replace(destination)
                    installed = destination
                app.db.execute(
                    "INSERT INTO editions(id,hash,path,pages) VALUES(?,?,?,?) ON CONFLICT(id,hash) DO UPDATE SET path=excluded.path,pages=excluded.pages",
                    (key, fingerprint, stored_path(app.library, destination), json.dumps(pages)),
                )
                if manifest:
                    track_edition(app.db, key, fingerprint, manifest)
                if known is None or installed is not None:
                    app.catalog.touch(key)
                if cover and not app.db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()[0]:
                    self.thumb(key, cover)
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
        return (
            "" if cover is not None else tr("The first page did not decode. The other pages can still be opened.")
        )

    def ingest(self, paths, picture=None):

        app = self.app
        if app.import_running or app.switch_pending:
            return
        paths = iter(paths)
        problems = []
        completed = 0
        clipboard_pending = picture is not None
        pasted_key = None
        app.import_running = True
        app.window.set_actions()

        def advance():
            nonlocal clipboard_pending, completed, pasted_key

            from_clipboard = clipboard_pending
            clipboard_pending = False
            path = None if from_clipboard else next(paths, None)
            if not from_clipboard and path is None:
                app.import_running = False
                app.catalog.refresh()
                if pasted_key:
                    if app.tree.exists(pasted_key):
                        app.tree.selection_set(pasted_key)
                        app.tree.see(pasted_key)
                    app.footer.say(
                        tr("Added {key}", key=pasted_key)
                        + (" · " + tr("recognition to review") if pasted_key in app.ocr_reviews else ""),
                        "ok",
                    )
                elif picture is not None:
                    app.footer.say(
                        tr("Screenshot import canceled")
                        if not problems
                        else tr("Screenshot could not be imported"),
                        "failed" if problems else "stopped",
                    )
                else:
                    app.footer.say(
                        tr(
                            "Processed {count} file(s) · {visible} comics shown",
                            count=completed,
                            visible=len(app.tree.get_children()),
                        ),
                        "failed" if problems else "ok",
                    )
                if problems:
                    messagebox.showwarning(tr("Import report"), "\n".join(problems[:15]), parent=app.root)
                return
            name = tr("clipboard screenshot") if from_clipboard else path.name
            app.footer.say(tr("Importing {name}…", name=name))
            future = (
                app.import_pool.submit(prepare_clipboard, picture)
                if from_clipboard
                else app.import_pool.submit(self.prepare_import, path)
            )

            def finish():
                nonlocal completed, pasted_key
                if not future.done():
                    app.root.after(45, finish)
                    return
                try:
                    if from_clipboard:
                        prepared, contents = future.result()
                        pasted_key = app.review.apply_screenshot(prepared, contents=contents)
                    else:
                        warning = self.apply_import(path, future.result())
                        if warning is not None:
                            completed += 1
                        if warning:
                            problems.append(f"{name}: {warning}")
                except Exception as error:
                    problems.append(f"{name}: {error}")
                app.root.after_idle(advance)

            app.root.after(30, finish)

        advance()

    def choose(self, parent=None):
        paths = filedialog.askopenfilenames(
            parent=parent or self.app.root,
            filetypes=[
                (tr("Catalog files"), "*.zip *.cbz *.xlsx *.png *.jpg *.jpeg *.webp *.jmfolio-r2"),
                (tr("All files"), "*.*"),
            ],
        )
        if paths:
            self.app.preview.add(paths)

    def accept_drops(self, window):
        """Files dropped anywhere on window go to the Import preview, unless a dialog is open or a library is opening."""
        app = self.app
        if not app.DROPS:
            return

        def allowed():
            return not app.switch_pending and app.root.grab_current() is None

        def drop(data):
            if not allowed():
                return "refuse_drop"
            items = window.tk.splitlist(data)
            # Return first: the program the files come from waits for the drop to finish.
            app.root.after_idle(lambda: app.preview.add(dropped_paths(items)))
            return "copy"

        window.tk.call("tkdnd::drop_target", "register", window._w, (app.dnd_files,))
        window.tk.call(
            "bind", window._w, "<<DropPosition>>", window.register(lambda: "copy" if allowed() else "refuse_drop")
        )
        window.tk.call("bind", window._w, "<<Drop:DND_Files>>", window.register(drop) + " %D")

    def export(self, keys=None):
        """Save the catalog, or only the comics in keys, as an Excel workbook."""
        name = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile=tr("Comic catalog.xlsx"))
        if not name:
            return
        target = Path(name)
        try:
            self.write_workbook(target, keys)
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Export failed"), str(error), parent=self.app.root)
            return
        self.app.footer.say(tr("Exported {name}", name=target.name), "ok")

    def write_workbook(self, target, keys=None):
        # Headers and tag coverage follow the interface language; importing reads either language.
        app = self.app
        w = Workbook()
        s = w.active
        s.title = tr("Catalog")
        s.append([field_name(k) for k in HEAD])
        local = {
            key: (json.loads(meta), cover)
            for key, meta, cover in app.db.execute("SELECT id,meta,cover FROM books")
        }
        selected = set(local) | set(app.cloud.books)
        if keys is not None:
            selected.intersection_update(keys)
        for n, key in enumerate(sorted(selected), 2):
            meta, cover = local.get(key, ({}, None))
            remote = app.cloud.books.get(key, {})
            data = {**remote.get("meta", {}), **meta, "JM number": key}
            if "Tag coverage" in data:
                data["Tag coverage"] = coverage_label(data["Tag coverage"])
            s.append([data.get(k, "") for k in HEAD])
            for cell in s[n]:
                if cell.data_type == "f":
                    cell.data_type = "s"
            image = library_file(app.library, cover) if cover else None
            if image is None or not image.is_file():
                image = BytesIO(base64.b64decode(remote["cover"])) if remote.get("cover") else None
            if image:
                im = ExcelImage(image)
                factor = min(106 / im.width, 106 / im.height)
                im.width = round(im.width * factor)
                im.height = round(im.height * factor)
                s.add_image(im, "D" + str(n))
                s.row_dimensions[n].height = 84
        s.freeze_panes = "A2"
        s.auto_filter.ref = s.dimensions
        for c, width in zip("ABCDEFGHIJKLMNO", [16, 44, 22, 18, 55, 15, 10, 18, 18, 20, 65, 50, 35, 40, 35]):
            s.column_dimensions[c].width = width
        pending = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".xlsx") as temp:
                pending = Path(temp.name)
            w.save(pending)
            pending.replace(target)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
            w.close()

    def import_zip_for(self, key):
        """Import a ZIP as an edition of key, through the Import preview."""
        path = filedialog.askopenfilename(
            parent=self.app.root, title=tr("Choose a ZIP or CBZ to import into {key}", key=key), filetypes=[("ZIP / CBZ", "*.zip *.cbz")]
        )
        if path:
            self.app.preview.add([path], key=key)
