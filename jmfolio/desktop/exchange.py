"""Export a selection using the most recently read local edition of each book."""

import json
import tkinter as tk
from tkinter import messagebox, ttk

from jmfolio.i18n import tr
from jmfolio.library.exchange import export_comic, METADATA
from jmfolio.library.library_files import current_cover
from jmfolio.library.library_store import library_file
from jmfolio.ui import dialogs, theme


def choose_export(app):
    title = tr("Export comics…")
    if app.import_running or app.switch_pending:
        app.footer.say(tr("Wait until the current import or export finishes."), "stopped")
        return
    keys = app.catalog.selected_keys()
    if not keys or app.browser.online_tab():
        messagebox.showinfo(title, tr("Select one or more comics in My library first."), parent=app.root)
        return
    win = dialogs.Window(app.root)
    win.title(title)
    win.transient(app.root)
    win.grab_set()
    win.bind("<Escape>", lambda _: win.destroy())
    frame = ttk.Frame(win, padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, wraplength=theme.px(450), text=tr("Export {count} selected comics to Exports in this library. Each copy uses the most recently read local edition. The originals stay unchanged.", count=len(keys))).pack(anchor="w", pady=(0, 10))
    kind = tk.StringVar(win, "cbz")
    for value, label in (("cbz", tr("CBZ with ComicInfo.xml")),
                         ("zip", tr("Original ZIP, unchanged")),
                         ("metadata", tr("Metadata only, no comic pages"))):
        ttk.Radiobutton(frame, value=value, text=label, variable=kind).pack(anchor="w", pady=2)
    ttk.Separator(frame).pack(fill="x", pady=8)
    ttk.Label(frame, text=tr("Additional files in each book’s folder")).pack(anchor="w")
    selected = {}
    for fmt, name in METADATA.items():
        selected[fmt] = tk.BooleanVar(win, False)
        ttk.Checkbutton(frame, variable=selected[fmt], text=name).pack(anchor="w")
    with_cover = tk.BooleanVar(win, True)
    ttk.Checkbutton(frame, variable=with_cover, text=tr("Include the local cover if available")).pack(anchor="w")
    def suggest(*_):
        if kind.get() == "metadata" and not any(v.get() for v in selected.values()):
            selected["comicinfo"].set(True)
    kind.trace_add("write", suggest)

    def start():
        formats = [fmt for fmt, flag in selected.items() if flag.get()]
        if kind.get() == "metadata" and not formats:
            messagebox.showinfo(title, tr("Choose at least one metadata format."), parent=win)
            return
        plan = kind.get(), formats, with_cover.get()
        win.destroy()
        export_batch(app, keys, *plan)

    ttk.Button(frame, text=tr("Export selected comics"), command=start).pack(side="right", pady=(10, 0))
    ttk.Button(frame, text=tr("Cancel"), command=win.destroy).pack(side="left", pady=(10, 0))


def export_batch(app, keys, kind, formats, with_cover):
    # Take snapshots of catalog data on the Tk thread. Never share the SQLite connection.
    output = app.library / "Exports"
    changes = []
    failures = []
    app.import_running = True
    app.window.set_actions()

    def advance():
        index = len(changes) + len(failures)
        if index == len(keys):
            app.import_running = False
            app.window.set_actions()
            summary = tr("Exported {count} of {total} comics to {path}", count=len(changes), total=len(keys), path=output)
            app.footer.say(summary, "failed" if failures else "ok")
            if failures:
                messagebox.showwarning(tr("Export comics…"), summary + "\n\n" + "\n".join(failures[:12]), parent=app.root)
            elif messagebox.askyesno(tr("Export comics…"), summary + "\n\n" + tr("Open the export folder?"), parent=app.root):
                app.files.open_folder(output)
            return
        key = keys[index]
        app.footer.say(tr("Exporting {key} · {current}/{total}", key=key, current=index + 1, total=len(keys)), notice=False)
        try:
            rows = app.catalog.readable_editions(key)
            edition = (library_file(app.library, rows[0][1]), json.loads(rows[0][2])) if rows else None
            cover = current_cover(app.db, app.library, key) if with_cover else None
            future = app.import_pool.submit(export_comic, app.library, key, app.catalog.book(key),
                                            edition, cover, kind, formats, app.jm_source.serialize_metadata)
        except Exception as error:
            failures.append(f"{key} · {error}")
            app.root.after_idle(advance)
            return

        def done():
            if not future.done():
                app.root.after(80, done)
                return
            try:
                changes.append(future.result())
            except Exception as error:
                failures.append(f"{key} · {error}")
            app.root.after_idle(advance)
        app.root.after(80, done)
    advance()
