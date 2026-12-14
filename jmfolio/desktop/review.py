"""OCR review and checking saved comics against JM."""

import hashlib
import json
import sqlite3
import tempfile
import tkinter as tk
from io import BytesIO
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from jmfolio.cloud import r2_library
from jmfolio.desktop.constants import COVERAGE, IMAGE_FORMATS
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.images import cover_jpeg
from jmfolio.desktop.metadata import canon, catalog_fields
from jmfolio.desktop.workbook import coverage_label, coverage_value
from jmfolio.i18n import (
    field_name,
    tr,
)
from jmfolio.library.library_files import (
    SCREENSHOT,
    current_cover,
    file_digest,
)
from jmfolio.library.library_store import (
    library_file,
)
from jmfolio.library.listing_ocr import comparable
from jmfolio.ui import dialogs, theme
from jmfolio.ui.dialogs import WrapLabel, ask_text


class VerifyProblem(Exception):
    """Why a comic's details could not be verified; the text is already in the interface language."""


class Review(Controller):
    def apply_screenshot(self, prepared, path=None, contents=None, confirmed=None):
        """Catalog a listing screenshot. confirmed is a JM number the user already settled, as in the import preview."""
        app = self.app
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
            entry = ask_text(
                app.root,
                tr("Confirm JM number"),
                tr("{reason}\nJM number (JM is optional):", reason=reason),
                detected or named or "",
            )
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
                    parent=app.root,
                ):
                    return None
        crop = app.imports.choose_crop(picture, bounds) if path else None
        extension = path.suffix.lower() if path else ".png"
        fingerprint = file_digest(path) if path else hashlib.sha256(contents).hexdigest()
        destination = app.catalog.directory(key) / ("listing-" + fingerprint[:16] + extension)
        if path:
            app.catalog.copy_atomic(path, destination)
        elif not destination.exists():
            with tempfile.NamedTemporaryFile(dir=app.temp_dir, delete=False) as staged:
                staging = Path(staged.name)
                try:
                    staged.write(contents)
                    staged.close()
                    staging.replace(destination)
                finally:
                    staging.unlink(missing_ok=True)
        with app.db:
            meta = app.catalog.book(key)
            for field, value in fields.items():
                if not meta.get(field):
                    meta[field] = value
            for field, candidate in candidates.items():
                if candidate.verified and len(listing.numbers) <= 1 and not meta.get(field):
                    meta[field] = candidate.value
                    if field == "Tags":
                        meta["Tag coverage"] = candidate.coverage
            app.catalog.save(key, meta)
            cover = app.db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()[0]
            if crop is not None:
                app.imports.thumb(key, crop)
            elif not path and bounds and not (cover and library_file(app.library, cover).is_file()):
                app.imports.thumb(key, picture.crop(bounds))
        self.queue_ocr_review(key, destination, candidates)
        return key

    def queue_ocr_review(self, key, screenshot, candidates):
        meta = self.app.catalog.book(key)
        pending = {}
        for field, candidate in candidates.items():
            current_value = meta.get(field, "")
            same_value = comparable(current_value) == comparable(candidate.value)
            same_coverage = field != "Tags" or meta.get("Tag coverage", "") == candidate.coverage
            if not candidate.verified or not same_value or not same_coverage:
                pending[field] = candidate
        if pending:
            self.app.ocr_reviews[key] = (screenshot, pending)
        else:
            self.app.ocr_reviews.pop(key, None)

    def review_ocr(self):
        app = self.app
        key = app.catalog.current()
        if not key or key not in app.ocr_reviews:
            return
        screenshot, candidates = app.ocr_reviews[key]
        before = app.catalog.book(key)
        try:
            with Image.open(screenshot) as source:
                picture = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Screenshot unavailable"), str(error), parent=app.root)
            return

        window = dialogs.Window(app.root)
        window.title(tr("Review recognition · {key}", key=key))
        window.geometry(f"{theme.px(720)}x{theme.px(480)}")
        window.minsize(theme.px(630), theme.px(420))
        window.transient(app.root)
        notebook = ttk.Notebook(window)
        notebook.pack(expand=True, fill="both", padx=12, pady=12)
        choices = {}
        for field, candidate in candidates.items():
            panel = ttk.Frame(notebook, padding=12)
            notebook.add(panel, text=field_name(field))
            crop = picture.crop(candidate.box)
            scale = min(2, 640 / crop.width, 180 / crop.height)
            crop = crop.resize(
                (max(1, round(crop.width * scale)), max(1, round(crop.height * scale))), Image.Resampling.LANCZOS
            )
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
                ttk.Label(
                    panel,
                    text=tr(
                        "Tag coverage · saved: {value}", value=coverage_label(before.get("Tag coverage")) or "—"
                    ),
                ).pack(anchor="w")
                ttk.Combobox(
                    panel,
                    textvariable=coverage,
                    values=[coverage_label(value) for value in COVERAGE],
                    state="readonly",
                ).pack(anchor="w", pady=4)
            apply = tk.BooleanVar(value=False)
            ttk.Checkbutton(panel, text=tr("Apply this value"), variable=apply).pack(anchor="w")
            choices[field] = (apply, entry, coverage)

        def close():
            window.destroy()

        def keep():
            app.ocr_reviews.pop(key, None)
            close()
            app.window.set_actions()
            app.footer.say(tr("Kept the saved details of {key}", key=key), "ok")

        def commit():
            selected = {
                field: (entry.get().strip(), coverage_value(coverage.get()))
                for field, (apply, entry, coverage) in choices.items()
                if apply.get()
            }
            if not selected:
                messagebox.showinfo(
                    tr("Choose a field"), tr("Select Apply on each field you want to change."), parent=window
                )
                return
            if any(not value for value, _ in selected.values()):
                messagebox.showinfo(
                    tr("Enter a value"),
                    tr("Enter the text from the screenshot for each selected field."),
                    parent=window,
                )
                return
            try:
                # Read and update under one SQLite write transaction, including across instances.
                app.db.execute("BEGIN IMMEDIATE")
                with app.db:
                    row = app.db.execute("SELECT meta FROM books WHERE id=?", (key,)).fetchone()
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
                        app.catalog.save(key, metadata)
                if stale:
                    messagebox.showwarning(
                        tr("Details changed"),
                        tr("Open Review recognition again to see the latest values."),
                        parent=window,
                    )
                    close()
                    return
            except sqlite3.Error as error:
                messagebox.showerror(tr("Could not save the changes"), str(error), parent=window)
                return
            remaining = {field: candidate for field, candidate in candidates.items() if field not in selected}
            if remaining:
                app.ocr_reviews[key] = (screenshot, remaining)
            else:
                app.ocr_reviews.pop(key, None)
            close()
            app.catalog.refresh()
            app.footer.say(tr("Updated the details of {key}", key=key), "ok")

        actions = ttk.Frame(window, padding=(12, 0, 12, 12))
        actions.pack(fill="x")
        ttk.Button(actions, text=tr("Keep saved values"), command=keep).pack(side="left")
        ttk.Button(actions, text=tr("Later"), command=close).pack(side="right")
        ttk.Button(actions, text=tr("Apply selected"), command=commit).pack(side="right", padx=6)
        window.bind("<Escape>", lambda _: close())
        window.grab_set()

    def newest_screenshot(self, key):
        """The comic's saved listing screenshot that was added last, or None."""
        found = []
        for path in (self.app.books / key).glob(SCREENSHOT + "*"):
            try:
                if path.suffix.lower() in IMAGE_FORMATS and path.is_file():
                    found.append((path.stat().st_mtime, path))
            except OSError:
                continue
        return max(found)[1] if found else None

    def apply_jm_details(self, key, details, cover=None):
        """Replace the details of key with what JMComic says, and its cover with JMComic's picture.

        Fields JMComic leaves empty stay, and so do the notes, the uploader, the files and the reading
        progress. The old cover goes to Recently Deleted. Returns the changes as (field, old, new).
        """
        app = self.app
        before = app.catalog.book(key)
        after = {**before, **catalog_fields(details, details.get("pages"))}
        changes = [
            (field, before.get(field, ""), value)
            for field, value in after.items()
            if before.get(field, "") != value
        ]
        if changes:
            with app.db:
                app.catalog.save(key, after)
        if cover:
            with Image.open(BytesIO(cover)) as picture:
                picture.load()
                previous = current_cover(app.db, app.library, key)
                # The same picture again is not a change, and would only fill Recently Deleted.
                if previous is None or previous.read_bytes() != cover_jpeg(picture):
                    app.imports.replace_cover_image(key, picture, previous)
                    changes.append(
                        (
                            "Cover",
                            "",
                            tr("replaced; the old one is in Recently Deleted") if previous else tr("added"),
                        )
                    )
        # What a screenshot suggested is settled by JMComic's own details.
        app.ocr_reviews.pop(key, None)
        return changes

    def apply_listing(self, key, screenshot, listing):
        """Update key from its recognized screenshot, when JMComic gave nothing.

        Readings that were confirmed replace what is saved; the other readings only fill empty fields, and
        what could not be confirmed waits in Review recognition. Returns the changes as (field, old, new).
        """
        if listing.numbers and listing.numbers != {key}:
            raise VerifyProblem(
                tr("the saved screenshot shows {numbers}", numbers=", ".join(sorted(listing.numbers)))
            )
        before = self.app.catalog.book(key)
        after = dict(before)
        for field, value in listing.fields.items():
            if not after.get(field):
                after[field] = value
        for field, candidate in listing.candidates.items():
            if candidate.verified and candidate.value:
                after[field] = candidate.value
                if field == "Tags":
                    after["Tag coverage"] = candidate.coverage
        changes = [
            (field, before.get(field, ""), value)
            for field, value in after.items()
            if before.get(field, "") != value
        ]
        if changes:
            with self.app.db:
                self.app.catalog.save(key, after)
        self.queue_ocr_review(key, screenshot, listing.candidates)
        return changes

    def verify_selected(self, whole=False, *, fresh=False, local_only=False, requested=None):
        """Check each distinct book once, after obtaining a complete cloud catalog for a whole-library check."""
        app = self.app
        requested = app.catalog.selected_keys() if requested is None else requested
        if app.cloud.identifier and (whole or requested) and not fresh and not local_only:
            if app.cloud.pending:
                app.cloud.view_task(app.cloud.task)
                return
            if app.switch_pending or app.tasks.library_checks is not None:
                return
            target, revision = app.cloud.identifier, app.cloud.revision
            store, previous = app.cloud.store, dict(app.cloud.books)

            def complete(catalog, error):
                if target != app.cloud.identifier or app.switch_pending or app.tasks.stopping:
                    return
                if error:
                    app.cloud.verified = False
                    app.catalog.refresh(announce=False)
                    if messagebox.askyesno(
                        tr("Cloud unverified"),
                        tr("{reason}\n\nCheck only the local library now?", reason=error),
                        parent=app.root,
                    ):
                        self.verify_selected(whole=whole, local_only=True, requested=requested)
                    return
                if revision != app.cloud.revision:
                    app.footer.say(tr("The library changed. Refresh the cloud catalog again."), "stopped")
                    return
                app.cloud.books = catalog
                if whole:
                    app.cloud.verified = True
                app.cloud.revision += 1
                app.cloud.cache()
                self.verify_selected(whole=whole, fresh=True, requested=requested)

            def latest():
                if whole:
                    return store.catalog(previous)
                for key in requested:
                    doc, _ = store.record(key)
                    if r2_library.has_book(doc):
                        previous[key] = doc
                    else:
                        previous.pop(key, None)
                return previous

            if store:
                app.cloud.background(latest, complete)
            else:
                complete(None, tr("Reconnect to the same cloud library and retry."))
            return
        if whole:
            keys = [row[0] for row in app.db.execute("SELECT id FROM books ORDER BY rowid")]
            if not local_only:
                keys = list(dict.fromkeys((*keys, *app.cloud.books)))
        else:
            keys = [
                k
                for k in requested
                if not local_only or app.db.execute("SELECT 1 FROM books WHERE id=?", (k,)).fetchone()
            ]
        if not keys or app.switch_pending or app.root.grab_current() is not None:
            return

        def queue():
            queued = app.tasks.verify(keys, whole=whole, local_only=local_only)
            if whole or not queued:
                return
            app.footer.say(
                tr("Verifying the details of {count} comics · see the task list", count=queued)
                if queued != 1
                else tr("Verifying the details of {key} · see the task list", key=keys[0])
            )

        if whole:
            title = tr("Update all comics from JM…")
            question = (
                tr("Check all {count} local comics against JM, including hidden ones?", count=len(keys))
                if local_only
                else tr("Check all {count} comics against JM, including hidden ones?", count=len(keys))
            )
            explanation = tr(
                "New details and matching ZIPs are applied automatically. Replaced local ZIPs go to Recently Deleted. Notes and reading progress stay intact."
            )
            if not local_only and app.cloud.books and app.cloud.writable:
                explanation += "\n\n" + tr(
                    "Matching files and details in the shared cloud library may also change."
                )
        elif len(keys) > 1:
            title = tr("Verify and update details")
            question = tr("Check the {count} selected comics?", count=len(keys))
            explanation = tr(
                "JM details and matching ZIPs will be updated. Old ZIPs go to Recently Deleted. Notes and reading progress are kept."
            )
        else:
            queue()
            return
        prompt = question + "\n\n" + explanation
        if not app.session.connected:
            app.session.request(tr("Connect and check"), prompt, queue, neutral=True)
        elif dialogs.confirm_action(app.root, title, prompt, tr("Check and update"), neutral=True):
            queue()
