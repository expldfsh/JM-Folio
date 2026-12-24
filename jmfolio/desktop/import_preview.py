"""Preview rows and batch selection before applying imports."""

import time
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import messagebox, ttk

from jmfolio.cloud import r2_library
from jmfolio.desktop.constants import IMAGE_FORMATS
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.imports import CatalogImport
from jmfolio.desktop.metadata import canon, catalog_fields, fill_details
from jmfolio.desktop.remote import public_fields
from jmfolio.desktop.table import trade_column_widths
from jmfolio.desktop.workbook import catalog_cover_summary
from jmfolio.i18n import (
    tr,
)
from jmfolio.library.library_files import (
    edition_path,
)
from jmfolio.ui import dialogs, r2_ui, theme
from jmfolio.ui.dialogs import ask_text


class ImportPreview:
    """Files are read first and listed; only the rows the user checks are written to the library.

    Reading never writes anything, so closing the preview before importing leaves the library as it was.
    """

    IMPORTABLE = IMAGE_FORMATS | {".zip", ".cbz", ".xlsx"}
    # States a row can be checked in.
    CHOOSABLE = ("ready", "in library")

    def __init__(self, app):
        self.app = app
        self.window = None

    def reset(self):
        self.rows = {}
        self.order = []
        self.queue = []
        self.reading = None
        self.batch = []
        self.importing = False

    def build(self):
        app = self.app
        self.reset()
        window = self.window = dialogs.Window(app.root)
        window.title(tr("Import preview"))
        window.geometry(f"{theme.px(860)}x{theme.px(420)}")
        window.minsize(theme.px(640), theme.px(300))
        window.transient(app.root)
        window.protocol("WM_DELETE_WINDOW", self.close)
        # Packed from the bottom first, so a short window shrinks the list and keeps the buttons.
        footer = ttk.Frame(window, padding=(12, 0, 12, 12))
        footer.pack(side="bottom", fill="x")
        actions = ttk.Frame(footer)
        actions.pack(side="bottom", fill="x")
        self.replace_existing = tk.BooleanVar(master=window, value=False)
        self.cover_option = ttk.Checkbutton(
            footer, text=tr("Replace existing covers with Excel covers"), variable=self.replace_existing
        )
        hint(
            self.cover_option,
            tr(
                "Apply to all selected Excel catalogs. Missing covers are always added. "
                "Replaced covers go to Recently Deleted."
            ),
        )
        self.cover_summary = ttk.Label(footer)
        self.cover_errors = ttk.Frame(footer)
        self.error_list = ttk.Treeview(self.cover_errors, columns=("problem",), show="", height=3)
        dialogs.CellTips(self.error_list)
        scroll = ttk.Scrollbar(self.cover_errors, command=self.error_list.yview)
        self.error_list.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.error_list.pack(fill="both", expand=True)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        columns = ("check", "file", "result", "number", "status")
        self.table = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        dialogs.CellTips(self.table)
        for column, label, width in (
            ("check", "", 34),
            ("file", tr("File"), 230),
            ("result", tr("Recognized"), 200),
            ("number", tr("JM number"), 100),
            ("status", tr("Status"), 260),
        ):
            self.table.heading(column, text=label)
            self.table.column(
                column,
                width=width,
                minwidth=34 if column == "check" else 90,
                stretch=column in ("file", "status"),
                anchor="center" if column == "check" else "w",
            )
        trade_column_widths(self.table, fixed=("check",))
        scrollbar = ttk.Scrollbar(frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<ButtonRelease-1>", self.clicked)
        self.table.bind("<Double-1>", self.double_clicked)
        self.table.bind("<space>", lambda _: self.toggle(self.table.focus()) or "break")
        ttk.Button(actions, text=tr("Select all"), command=lambda: self.select_all(True)).pack(side="left")
        ttk.Button(actions, text=tr("Select none"), command=lambda: self.select_all(False)).pack(
            side="left", padx=6
        )
        ttk.Button(actions, text=tr("Add files…"), command=lambda: app.imports.choose(window)).pack(side="left")
        self.close_button = ttk.Button(actions, text=tr("Cancel"), command=self.close)
        self.close_button.pack(side="right")
        self.import_button = ttk.Button(actions, command=self.import_selected)
        hint(
            self.import_button,
            tr("Copy the ticked files into the library. The originals stay where they are."),
            lambda: tr(
                "Tick at least one file that can be imported first, and wait for a running import to finish."
            ),
        )
        self.import_button.pack(side="right", padx=6)
        self.update_buttons()
        app.imports.accept_drops(window)

    def add(self, paths, key=None):
        """List paths and read them. key is the JM number of a comic the ZIPs are meant for."""
        paths = list(map(Path, paths))
        for path in paths:
            if path.suffix.lower() == r2_library.EXT:
                self.app.cloud.import_file(path)
        paths = [path for path in paths if path.suffix.lower() != r2_library.EXT]
        if not paths:
            return
        if self.window is None or not self.window.winfo_exists():
            self.build()
        known = {row["path"] for row in self.rows.values()}
        for path in map(Path, paths):
            if path in known:
                continue
            known.add(path)
            iid = f"row{len(self.order)}"
            supported = path.suffix.lower() in self.IMPORTABLE and not path.is_dir()
            self.rows[iid] = {
                "path": path,
                "state": "reading" if supported else "unsupported",
                "checked": False,
                "key": "",
                "prepared": None,
                "result": "",
                "detail": "",
                "for": key,
            }
            self.order.append(iid)
            self.table.insert("", "end", iid=iid, values=self.values(iid))
            if supported:
                self.queue.append(iid)
        self.read_next()
        self.update_buttons()
        self.window.deiconify()
        self.window.lift()

    def values(self, iid):
        row = self.rows[iid]
        texts = {
            "reading": tr("Reading…"),
            "ready": tr("Ready to import"),
            "needs number": tr("JM number needed: double-click to enter"),
            "in library": tr("Already in the library"),
            "unsupported": tr("Unsupported format"),
            "waiting": tr("Waiting to import"),
            "importing": tr("Importing…"),
            "skipped": tr("Skipped"),
        }
        state = row["state"]
        if state == "damaged":
            text = tr("Damaged file: {reason}", reason=row["detail"])
        elif state == "failed":
            text = tr("Import failed: {reason}", reason=row["detail"])
        elif state == "importing" and row["detail"]:
            text = row["detail"]
        elif state == "imported":
            text = tr("Imported · {note}", note=row["detail"]) if row["detail"] else tr("Imported")
        elif state == "unsupported" and row["path"].is_dir():
            text = tr("No ZIP, CBZ or Excel catalog directly in this folder")
        else:
            text = texts[state]
        check = ("☑" if row["checked"] else "☐") if state in self.CHOOSABLE + ("needs number",) else ""
        return (check, row["path"].name, row["result"], row["key"] or "—", text)

    def refresh_row(self, iid):
        if self.table.exists(iid):
            self.table.item(iid, values=self.values(iid))

    def read_next(self):
        if self.reading is not None or not self.queue:
            return
        iid = self.queue.pop(0)
        self.reading = (iid, self.app.import_pool.submit(self.app.imports.prepare_preview, self.rows[iid]["path"]))
        self.window.after(40, self.poll)

    def poll(self):
        if self.window is None or not self.window.winfo_exists() or self.reading is None:
            return
        iid, future = self.reading
        if not future.done():
            self.window.after(40, self.poll)
            return
        self.reading = None
        self.analyzed(iid, future)
        self.read_next()

    def analyzed(self, iid, future):
        row = self.rows[iid]
        path = row["path"]
        try:
            prepared, metadata = future.result()
        except Exception as error:
            row.update(state="damaged", detail=str(error))
        else:
            row["prepared"] = prepared
            extension = path.suffix.lower()
            if extension == ".xlsx":
                row.update(
                    result=tr("Excel · {count} rows", count=len(prepared)),
                    state="ready",
                    checked=True,
                    has_covers=any(cover is not None for _, _, cover in prepared),
                )
            elif extension in (".zip", ".cbz"):
                row["result"] = tr("ZIP · {pages} pages", pages=len(prepared[0])).replace("ZIP", extension[1:].upper())
                named, detected = row.get("for") or canon(path.stem), canon(metadata.get("number"))
                row["embedded"] = metadata
                if metadata:
                    summary = [metadata.get(k, "") for k in ("title", "chapter")]
                    summary += ["、".join(metadata.get("authors", []))]
                    row["result"] += "".join(" · " + part for part in dict.fromkeys(summary) if part)
                if named and detected and named != detected:
                    row.update(state="needs number", key=named)
                    row["result"] += tr(" · Metadata says {key}", key=detected)
                else:
                    self.settle(iid, named or detected)
            else:
                listing = prepared[2]
                title = listing.fields.get("Clean title") or listing.fields.get("Listing title") or ""
                row["result"] = tr("Screenshot · {title}", title=title) if title else tr("Screenshot")
                named, detected = canon(path.stem), listing.key
                if listing.warning or (named and detected and named != detected):
                    row.update(state="needs number", key=detected or named or "")
                else:
                    self.settle(iid, detected or named)
        self.refresh_row(iid)
        self.update_buttons()

    def settle(self, iid, key):
        """Use key for a row: ready to import, unless that ZIP is already this comic's edition."""
        row = self.rows[iid]
        if not key:
            row.update(state="needs number", key="")
            return
        row["key"] = key
        existing = (
            edition_path(self.app.db, self.app.library, key, row["prepared"][1])
            if row["path"].suffix.lower() in (".zip", ".cbz")
            else None
        )
        if existing is not None and existing.is_file():
            row.update(state="in library", checked=False)
        else:
            row.update(state="ready", checked=True)

    def clicked(self, event):
        if self.table.identify_region(event.x, event.y) == "cell" and self.table.identify_column(event.x) == "#1":
            self.toggle(self.table.identify_row(event.y))

    def double_clicked(self, event):
        iid = self.table.identify_row(event.y)
        if (
            iid
            and self.table.identify_column(event.x) != "#1"
            and self.rows[iid]["state"] in self.CHOOSABLE + ("needs number",)
        ):
            self.enter_number(iid)

    def toggle(self, iid):
        if not iid or iid not in self.rows or self.importing and iid in self.batch:
            return
        row = self.rows[iid]
        if row["state"] == "needs number":
            self.enter_number(iid)
        elif row["state"] in self.CHOOSABLE:
            row["checked"] = not row["checked"]
            self.refresh_row(iid)
            self.update_buttons()

    def enter_number(self, iid):
        row = self.rows[iid]
        if row["path"].suffix.lower() == ".xlsx":
            return
        entry = ask_text(
            self.window,
            tr("Confirm JM number"),
            tr("Which JM number is this file?\n{name}", name=row["path"].name),
            row["key"],
        )
        if entry is None:
            return
        key = canon(entry)
        if not key:
            messagebox.showwarning(
                tr("Confirm JM number"),
                tr("A JM number is digits only, such as 350234 or JM350234."),
                parent=self.window,
            )
            return
        self.settle(iid, key)
        self.refresh_row(iid)
        self.update_buttons()

    def select_all(self, checked):
        for iid, row in self.rows.items():
            if row["state"] in self.CHOOSABLE:
                row["checked"] = checked
                self.refresh_row(iid)
        self.update_buttons()

    def chosen(self):
        return [
            iid for iid in self.order if self.rows[iid]["checked"] and self.rows[iid]["state"] in self.CHOOSABLE
        ]

    def update_buttons(self):
        if self.window is None or not self.window.winfo_exists():
            return
        chosen = self.chosen()
        count = len(chosen)
        if not self.importing and any(self.rows[iid].get("has_covers") for iid in chosen):
            self.cover_option.pack(anchor="w", pady=(0, 6))
        else:
            self.cover_option.pack_forget()
            self.replace_existing.set(False)
        self.import_button.configure(
            text=tr("Import selected ({count})", count=count),
            state="normal" if count and not self.importing and not self.app.switch_pending else "disabled",
        )

    def confirm_metadata(self, row):
        """Confirm conflicts before any copy or cloud change. Never replace personal edits."""
        row["details"] = None
        data = row.get("embedded")
        if not data:
            return True
        key = row["key"]
        if canon(data.get("number")) not in (None, key):
            return messagebox.askokcancel(tr("Confirm JM number"),
                tr("Use {key} and ignore the different number and details in this archive?", key=key),
                parent=self.window)
        saved = self.app.catalog.book(key)
        fields = catalog_fields(data, len(row["prepared"][0]))
        # Third-party metadata need not contain the complete set of tags.
        fields.pop("Tag coverage", None)
        conflicts = [name for name, value in fields.items() if saved.get(name) and saved[name] != value]
        if conflicts:
            from jmfolio.i18n import field_name
            diff = "\n".join(f"{field_name(name)} · {str(saved[name])[:72]} / {str(fields[name])[:72]}" for name in conflicts)
            answer = messagebox.askyesnocancel(tr("Review archive details"),
                tr("{key} has different details. Each line shows library / archive. Keep your edits and fill empty fields? Choose No to import pages only.", key=key)
                + "\n\n" + diff, parent=self.window)
            if answer is None:
                return False
            if not answer:
                return True
        row["details"] = fields
        return True

    def import_selected(self):

        app = self.app
        if self.importing or app.import_running or app.switch_pending:
            return
        # The batch is fixed now; files added while it runs wait for the next confirmation.
        self.batch = self.chosen()
        if not self.batch:
            return
        self.destination = "local"
        if any(self.rows[i]["path"].suffix.lower() in (".zip", ".cbz") for i in self.batch):
            self.destination = r2_ui.destination(self.window, app.cloud.writable)
            if not self.destination:
                return
        if not all(self.confirm_metadata(self.rows[i]) for i in self.batch):
            return
        self.batch_replace = self.replace_existing.get()
        self.batch_covers = Counter()
        self.cover_summary.pack_forget()
        self.cover_errors.pack_forget()
        self.error_list.delete(*self.error_list.get_children())
        for iid in self.batch:
            self.rows[iid].update(state="waiting", checked=False)
            self.refresh_row(iid)
        self.importing = True
        app.import_running = True
        self.done = self.failed = 0
        app.window.set_actions()
        self.update_buttons()
        self.window.after(30, self.import_next)

    def import_next(self):

        app = self.app
        if not self.batch:
            self.importing = False
            app.import_running = False
            app.catalog.refresh()
            app.window.set_actions()
            self.update_buttons()
            if self.window is not None and self.window.winfo_exists():
                self.close_button.configure(text=tr("Close"))
            if self.batch_covers:
                self.cover_summary.configure(text=catalog_cover_summary(self.batch_covers))
                self.cover_summary.pack(anchor="w", pady=(0, 4))
            if self.error_list.get_children():
                self.cover_errors.pack(fill="x", pady=(0, 6))
            # Red when a file failed, yellow when none came in because all were skipped.
            app.footer.say(
                tr("Imported {count} file(s)", count=self.done),
                "failed" if self.failed else "stopped" if self.batch_covers["failed"] or not self.done else "ok",
            )
            return
        iid = self.batch.pop(0)
        row = self.rows[iid]
        row["state"] = "importing"
        self.refresh_row(iid)
        self.window.update_idletasks()
        if row["path"].suffix.lower() == ".xlsx":
            self.import_excel(iid, CatalogImport(self.app, row["prepared"], self.batch_replace))
            return
        try:
            if row["path"].suffix.lower() in (".zip", ".cbz") and self.destination in ("cloud", "both"):
                path = row["path"]
                key = row["key"] or canon(path.stem)
                if not key:
                    raise ValueError(tr("Confirm JM number"))
                pages, digest = row["prepared"]
                if self.destination == "both":
                    app.imports.apply_import(path, row["prepared"], confirmed=key, details=row.get("details"))

                # Take the user back to this row exactly once, including after cancellation or a retry.
                def settled(error=None):
                    if row["state"] == "importing":
                        self.finish_row(iid, "", error=error)

                entries = [(path, digest, pages, None, path.name)]
                app.remote.upload_files(
                    key, entries, public_fields(fill_details(app.catalog.book(key), row.get("details") or {})), done=settled, failed=settled
                )
                return
            note = app.imports.apply_import(row["path"], row["prepared"], confirmed=row["key"] or None, details=row.get("details"))
        except Exception as error:
            self.finish_row(iid, error=error)
        else:
            self.finish_row(iid, note)

    def import_excel(self, iid, catalog):
        row = self.rows[iid]
        try:
            finished = catalog.advance(time.monotonic() + 0.025)
        except Exception as error:
            self.finish_row(iid, error=error)
        else:
            row["detail"] = tr("Processed {done}/{total}", done=catalog.processed, total=len(catalog.rows))
            if not finished:
                self.refresh_row(iid)
                self.window.after(1, lambda: self.import_excel(iid, catalog))
                return
            note = row["detail"]
            if catalog.covers:
                note += " · " + catalog_cover_summary(catalog.covers)
            self.finish_row(iid, note)
        self.batch_covers.update(catalog.covers)
        for warning in catalog.warnings:
            self.error_list.insert("", "end", values=(f"{row['path'].name} · {warning}",))

    def finish_row(self, iid, note=None, error=None):
        row = self.rows[iid]
        if error is not None:
            row.update(state="failed", detail=str(error))
            self.failed += 1
        elif note is None:
            row.update(state="skipped")
        else:
            row.update(state="imported", detail=note)
            self.done += 1
        self.refresh_row(iid)
        self.window.after(30, self.import_next)

    def close(self):
        if self.importing:
            messagebox.showinfo(
                tr("Import in progress"), tr("Importing. Try again when it finishes."), parent=self.window
            )
            return
        if self.reading is not None:
            self.reading[1].cancel()
        self.window.destroy()
        self.window = None
