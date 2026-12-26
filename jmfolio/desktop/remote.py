"""Cloud transfers, edition comparison and conflict resolution."""

import base64
import os
import re
import tempfile
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image

from jmfolio.cloud import r2_library
from jmfolio.desktop.constants import HEAD
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.images import cover_jpeg, page_image
from jmfolio.desktop.metadata import canon
from jmfolio.desktop.volumes import CloudVolume
from jmfolio.i18n import (
    tr,
)
from jmfolio.library import library_sync
from jmfolio.library.library_files import (
    current_cover,
    edition_label,
    file_digest,
    trash_file,
)
from jmfolio.ui import dialogs, r2_ui
from jmfolio.ui.dialogs import ask_number, ask_text
from jmfolio.ui.library_panel import (
    choose_editions,
)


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


class CloudActions(Controller):
    def import_bucket_archives(self):
        app = self.app
        store, generation = app.cloud.store, app.cloud.generation
        if not store or not app.cloud.writable:
            if app.cloud.pending:
                app.cloud.view_task(app.cloud.task)
            else:
                app.cloud.report(tr("Connect with cloud write access to upload."))
            return
        app.cloud.report(tr("Looking for ZIPs in the selected bucket folder…"))

        def scan():
            result = []
            for obj in store.objects(""):
                relative = obj["Key"][len(store.prefix) :]
                if relative.lower().endswith(".zip") and not relative.startswith(("files/", "books/", "probes/")):
                    result.append(obj["Key"])
            return result

        def preview_rows(paths, error):
            if generation != app.cloud.generation:
                return
            if error or not paths:
                app.cloud.report(str(error) if error else tr("No ZIPs found in this bucket folder."))
                return
            window = dialogs.Window(app.root)
            window.title(tr("Import existing bucket ZIPs…"))
            window.transient(app.cloud.window or app.root)
            frame = ttk.Frame(window, padding=10)
            frame.pack(fill="both", expand=True)
            listing = tk.Listbox(frame, selectmode="extended", width=65, height=12, exportselection=False)
            listing.pack(fill="both", expand=True)
            for path in paths:
                listing.insert("end", path)

            def submit():
                if generation != app.cloud.generation:
                    window.destroy()
                    return
                chosen = []
                for i in listing.curselection():
                    obj = paths[i]
                    found = re.search(r"(?i)JM([0-9]+)", Path(obj).stem)
                    key = canon(found[0]) if found else canon(Path(obj).stem)
                    if not key:
                        value = ask_text(
                            window, tr("Confirm JM number"), tr("Which JM number belongs to this archive?\n{name}", name=obj)
                        )
                        if not value:
                            return
                        key = canon(value)
                        if not key:
                            messagebox.showerror(
                                tr("Confirm JM number"),
                                tr("A JM number is digits only, such as 350234 or JM350234."),
                                parent=window,
                            )
                            return
                    chosen.append((obj, key, public_fields(app.catalog.book(key))))
                window.destroy()
                for obj, key, meta in chosen:

                    def work(remote, folder, check, progress, obj=obj, key=key, meta=meta):
                        staging = folder / "archive.zip"
                        with staging.open("wb") as target:
                            digest, _ = remote.stream(obj, target, check, progress)
                        pages = app.catalog.index_zip(staging)
                        return remote.publish(
                            key,
                            staging,
                            digest,
                            Path(obj).name,
                            meta,
                            cloud_cover(staging, pages),
                            check,
                            progress=progress,
                        )

                    app.tasks.cloud_job(
                        key,
                        tr("Import existing bucket ZIPs…"),
                        work,
                        lambda doc, k=key: app.cloud.updated(k, doc),
                    )

            ttk.Button(frame, text=tr("Select all"), command=lambda: listing.selection_set(0, "end")).pack(
                side="left"
            )
            ttk.Button(frame, text=tr("Import selected"), command=submit).pack(side="right")

        app.cloud.background(scan, preview_rows)

    def cloud_location(self, key, *, listed=None):
        app = self.app
        app.catalog.readable()
        local = app.availability["hashes"].get(key, set())
        doc = app.cloud.books.get(key, {})
        # Library rows are already known to be listed. Only online results need a separate lookup.
        if listed is None:
            listed = app.catalog.in_library(key)
        return r2_library.location(
            local, set(doc.get("editions", {})), listed, app.cloud.identifier, app.cloud.verified
        )

    def local_entries(self, key):
        """The editions of key whose ZIPs are here, as publish_entries takes them."""
        return [
            (e.path, e.fingerprint, e.pages, e.manifest, edition_label(str(e.path), e.fingerprint))
            for e in library_sync.editions_for(self.app.db, self.app.library, key)
            if e.path.is_file()
        ]

    def upload_files(self, key, entries, meta, *, done=None, failed=None):
        app = self.app
        if not app.cloud.store or not app.cloud.writable:
            raise ValueError(tr("Connect with cloud write access to upload."))
        cover = current_cover(app.db, app.library, key)

        def work(store, folder, check, progress):
            return publish_entries(store, key, entries, meta, cover, check, progress)

        def finish(doc):
            app.cloud.updated(key, doc)
            if done:
                done()

        return app.tasks.cloud_job(key, tr("Upload to cloud"), work, finish, failed)

    def upload_selected(self, keys):
        if not self.app.cloud.writable:
            self.app.cloud.show()
            return
        for key in keys:
            entries = self.local_entries(key)
            if entries:
                self.upload_files(key, entries, public_fields(self.app.catalog.book(key)))

    def choose_cloud_edition(self, doc):
        versions = list(doc["editions"].items())
        if len(versions) == 1:
            return versions[0]
        if versions:
            choices = "\n".join(f"{i}. {e['name']} · {h[:10]}" for i, (h, e) in enumerate(versions, 1))
            number = ask_number(self.app.root, tr("Choose edition"), choices, 1, len(versions), 1)
            if number:
                return versions[number - 1]
        return None

    def receive_cloud(self, key, doc, *, reading=False, edition=None, batch=False):
        app = self.app
        selected = edition or self.choose_cloud_edition(doc)
        if not selected:
            if reading:
                app.footer.say(tr("Canceled"), notice=False)
            return
        digest, item = selected
        identity = ("r2:" + app.cloud.identifier + ":" + key, digest)
        if reading and identity in app.readers:
            app.readers[identity].lift()
            app.footer.say(tr("Reading {key} from R2.", key=key), notice=False)
            return

        def work(store, folder, check, progress):
            path = folder / "book.zip"
            store.fetch(key, digest, item, path, check, progress)
            return path, app.catalog.index_zip(path)

        def finish(result):
            path, pages = result
            if reading:
                app.footer.say(tr("Reading {key} from R2.", key=key), notice=False)
                if identity in app.readers:
                    app.readers[identity].lift()
                    return
                fd, filename = tempfile.mkstemp(suffix=".zip", dir=app.temp_dir, prefix="reading-r2-")
                os.close(fd)
                target = Path(filename)
                path.replace(target)
                try:
                    app.viewer.open_reader(
                        CloudVolume(
                            self.app, key, digest, target, pages, identity, doc["meta"], item.get("manifest")
                        )
                    )
                except Exception:
                    target.unlink(missing_ok=True)
                    raise
            else:
                app.imports.apply_import(
                    path, (pages, digest), confirmed=key, details=doc["meta"], manifest=item.get("manifest")
                )

        def failure(error):
            if not reading or app.tasks.stopping:
                return
            if isinstance(error, app.jm_source.Cancelled):
                app.footer.say(tr("Canceled"), notice=False)
            else:
                self.cloud_read_error(key, error)

        if reading:
            app.footer.say(tr("Loading {key} from R2…", key=key), notice=False)
        app.tasks.cloud_job(
            key,
            tr("Read from cloud") if reading else tr("Save to this device"),
            work,
            finish,
            failure,
            save_to_device=not reading,
            batch=batch,
        )

    def resolve_editions(self):
        app = self.app
        key = app.catalog.current()
        if not key or app.tasks.pending(key):
            return
        selection = app.catalog.selection_for(key)
        if not selection.mismatch:
            return
        choice = choose_editions(app.root, selection)
        if not choice:
            return
        if app.catalog.current() != key or app.catalog.selection_for(key) != selection or app.tasks.pending(key):
            app.footer.say(tr("The selection changed. Check the comic and try again."), "stopped")
            return
        if choice == "cloud":
            self.use_cloud_editions([key])
        elif choice == "local" and selection.can_write:
            self.use_local_editions([key])

    # When this computer and the cloud have different editions of a comic, one side can be made the same as the other.
    # Nothing is taken away before the other side has what it lacked: first the missing editions are copied over, then
    # the ones the other side does not have are removed.

    def edition_sets(self, key):
        """The editions of key, by digest: those whose ZIPs are on this computer, and those in the cloud."""
        self.app.catalog.readable()
        return set(self.app.availability["hashes"].get(key, set())), set(
            self.app.cloud.books.get(key, {}).get("editions", {})
        )

    def editions_differ(self, key):
        """Whether this computer and the cloud both have editions of key, but not the same ones."""
        local, remote = self.edition_sets(key)
        return bool(self.app.cloud.verified and local and remote and local != remote)

    def confirm_replacement(self, title, question, consequences):
        return messagebox.askyesno(title, question + "\n\n" + consequences, parent=self.app.root, default="no")

    def say_replacements(self, queued, skipped):
        if skipped:
            self.app.footer.say(
                tr(
                    "Started for {count} comics · {skipped} skipped: a task of theirs is still running, or an edition to remove is open",
                    count=queued,
                    skipped=", ".join(skipped),
                ),
                "stopped",
            )
        elif queued > 1:
            self.app.footer.say(tr("Started for {count} comics · see the task list", count=queued))

    def use_cloud_editions(self, keys):
        """Make the editions on this computer those of the cloud, for each of keys whose editions differ: the cloud's
        editions that are not here are downloaded, then the ones here that the cloud does not have go to Recently
        Deleted. A task each."""
        keys = [key for key in keys if self.editions_differ(key)]
        if not keys or not self.app.cloud.store:
            return
        if not self.confirm_replacement(
            tr("Replace local with cloud editions"),
            tr("Replace the editions of {key} on this computer with the cloud's?", key=keys[0])
            if len(keys) == 1
            else tr("Replace the editions of {count} comics on this computer with the cloud's?", count=len(keys)),
            tr(
                "The cloud's editions that are not on this computer are downloaded first. Then the "
                "editions on this computer that the cloud does not have go to Recently Deleted, where "
                "they can be restored with their reading position."
            ),
        ):
            return
        skipped = []
        for key in keys:
            local, remote = self.edition_sets(key)
            extra = local - remote
            if self.app.tasks.pending(key) or any((key, digest) in self.app.readers for digest in extra):
                skipped.append(key)
                continue
            self.replace_local_editions(key, local, extra)
        self.say_replacements(len(keys) - len(skipped), skipped)

    def replace_local_editions(self, key, local, extra):
        """The task of use_cloud_editions for key: local are the digests of its editions here, extra the ones of them
        the cloud did not have when this was asked for."""
        app = self.app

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
                fetched.append((path, digest, app.catalog.index_zip(path), edition.get("manifest")))
            return doc, fetched

        def done(result):
            doc, fetched = result
            for path, digest, pages, manifest in fetched:
                app.imports.apply_import(
                    path, (pages, digest), confirmed=key, details=doc["meta"], manifest=manifest
                )
            # Only now that the cloud's editions are here do the others go; one opened meanwhile stays.
            for digest in extra - set(doc["editions"]):
                if (key, digest) not in app.readers:
                    trash_file(app.db, app.library, key, fingerprint=digest)
            app.cloud.updated(key, doc)
            app.footer.say(tr("{key} on this computer now has the cloud's editions", key=key), "ok")

        app.tasks.cloud_job(key, tr("Replace local with cloud editions"), work, done)

    def use_local_editions(self, keys):
        """Make the cloud's editions those of this computer, for each of keys whose editions differ: the editions here
        that the cloud does not have are uploaded, then the cloud's that are not here are deleted from R2, for everyone
        who uses the bucket. A task each."""
        keys = [key for key in keys if self.editions_differ(key)]
        if not keys or not self.app.cloud.writable:
            return
        if not self.confirm_replacement(
            tr("Replace cloud with local editions"),
            tr("Replace the cloud's editions of {key} with the ones on this computer?", key=keys[0])
            if len(keys) == 1
            else tr(
                "Replace the cloud's editions of {count} comics with the ones on this computer?", count=len(keys)
            ),
            tr(
                "The editions on this computer that the cloud does not have are uploaded first. Then the "
                "cloud's editions that are not on this computer are deleted from R2, for everyone who "
                "uses this bucket. This cannot be undone."
            ),
        ):
            return
        skipped = []
        for key in keys:
            if self.app.tasks.pending(key):
                skipped.append(key)
                continue
            local, remote = self.edition_sets(key)
            self.replace_cloud_editions(key, self.local_entries(key), remote - local)
        self.say_replacements(len(keys) - len(skipped), skipped)

    def replace_cloud_editions(self, key, entries, extra):
        """The task of use_local_editions for key: entries are its editions here, as publish_entries takes them, and
        extra the digests of the cloud's editions that were not here when this was asked for."""
        app = self.app
        meta = public_fields(app.catalog.book(key))
        cover = current_cover(app.db, app.library, key)
        mine = {entry[1] for entry in entries}

        def work(store, folder, check, progress):
            doc, _ = store.record(key)
            present = set(doc["editions"]) if r2_library.has_book(doc) else set()
            publish_entries(
                store, key, [entry for entry in entries if entry[1] not in present], meta, cover, check, progress
            )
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
            app.cloud.updated(key, doc)
            app.footer.say(tr("The cloud now has the editions of {key} that are on this computer", key=key), "ok")

        app.tasks.cloud_job(key, tr("Replace cloud with local editions"), work, done)

    def cloud_read_error(self, key, error):
        app = self.app
        app.footer.say(tr("Could not read from R2"), "failed", notice=False)
        choice = r2_ui.choose_action(
            app.root,
            tr("Could not read from R2"),
            (("retry", tr("Retry R2")), ("jm", tr("Read from JMComic"))),
            str(error),
        )
        if choice == "retry":
            if app.cloud.store:
                app.reading.read_online(key[2:])
            elif app.cloud.identifier:
                app.cloud.connect(app.cloud.identifier, after=lambda: app.reading.read_online(key[2:]))
        elif choice == "jm":
            app.reading.read_jm_online(key[2:])
