"""Serial work queues, background executors and completion on the Tk thread."""

import json
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from jmfolio.cloud.r2_verify import verify_cloud
from jmfolio.desktop.constants import RESULTS
from jmfolio.desktop.metadata import catalog_fields, fill_details
from jmfolio.desktop.remote import cloud_cover, public_fields
from jmfolio.desktop.review import VerifyProblem
from jmfolio.i18n import (
    tr,
)
from jmfolio.library import library_sync
from jmfolio.library.library_files import (
    edition_label,
    pack_pages,
    replace_edition,
    track_edition,
    trash_file,
)
from jmfolio.ui import r2_ui


class Tasks:
    """Work that takes long and may fail, one task for each comic: downloads and checks of details, one of
    each kind at a time, for the library that was open when they were queued. The task list, the details
    beside the list and JM results read the same tasks."""

    KINDS = ("download", "verify", "cloud")

    def __init__(self, app):
        # id -> task, in the order they were added. A task is a dict: kind, key, title, state (waiting,
        # running, cancelling, done, failed or cancelled) and what its kind adds.
        self.app = app
        self.rows = {}
        self.last = 0
        # The newest task of each (kind, comic).
        self.newest = {}
        self.running = {kind: None for kind in self.KINDS}
        # Threads that still run, also those of tasks that are over for the user.
        self.workers = set()
        # Both kinds of task fetch complete ZIPs. One album owns the image threads at a time.
        self.download_slot = threading.Lock()
        # Set while JMFolio waits for running tasks to stop before it closes or switches.
        self.stopping = False
        # Why waiting tasks do not start: the site cannot be reached or the disk is full. A retry continues.
        self.paused = ""
        self.ticking = False
        self.library_checks = None

    def new(self, kind, key):
        old = self.newest.get((kind, key))
        if old is not None:
            # One row for each comic: a new try replaces the old result.
            self.rows.pop(old["id"], None)
        self.last += 1
        # updated: the day the comic was updated, which only the list it was found in says (see finish_download).
        task = {
            "id": self.last,
            "kind": kind,
            "key": key,
            "title": self.app.catalog.comic_title(key),
            "state": "waiting",
            "report": None,
            "since": 0.0,
            "error": None,
            "pages": 0,
            "left": None,
            "control": None,
            "source": None,
            "changes": [],
            "why": None,
            "screenshots only": False,
            "updated": self.app.catalog.result_of(key).get("updated", ""),
        }
        if old and old.get("resume"):
            task["resume"] = old.pop("resume")
        self.rows[task["id"]] = self.newest[(kind, key)] = task
        return task

    def problem(self, operation, item, problem, error, retry=None, key=None, show=True):
        """Record that a quick operation did not work on item: what it was, the words for the failure
        (problem), why, and retry() to do it again. The row is all that is kept of such an operation."""
        self.last += 1
        task = {
            "id": self.last,
            "kind": "problem",
            "key": key,
            "title": item,
            "state": "failed",
            "operation": operation,
            "problem": problem,
            "error": error,
            "retry": retry,
        }
        self.rows[task["id"]] = task
        self.app.progress.show_tasks()
        if show:
            self.app.footer.say(tr("{problem}: {reason}", problem=problem, reason=error), "failed")
        return task

    def retry(self, task):
        """Try a failed or canceled task again."""
        app = self.app
        if task["state"] not in ("failed", "cancelled"):
            return
        if task["kind"] == "connection":
            app.cloud.connect(task["identifier"], test=task["test"], task=task)
        elif task["kind"] == "cloud":
            if task.get("confirm_retry"):
                if task["target"] != app.cloud.identifier or self.pending(task["key"]):
                    app.footer.say(
                        tr("Check the connection and finish this comic’s other tasks before retrying."), "stopped"
                    )
                    return
                if not task["confirm_retry"]():
                    return
            task["state"] = "waiting"
            self.start_next()
            app.progress.show_tasks()
        elif task["kind"] == "download":
            self.paused = ""
            if task.get("target") and task["target"] != app.cloud.identifier:
                app.footer.say(tr("Reconnect to the same cloud library and retry."), "failed")
                return
            if task.get("local_saved"):
                saved = next(
                    (
                        e
                        for e in library_sync.editions_for(app.db, app.library, task["key"])
                        if e.fingerprint == task["local_saved"] and e.path.is_file()
                    ),
                    None,
                )
                if saved:
                    if not app.cloud.writable:
                        app.footer.say(tr("Connect with cloud write access to upload."), "failed")
                        return
                    entries = [
                        (
                            saved.path,
                            saved.fingerprint,
                            saved.pages,
                            saved.manifest,
                            edition_label(str(saved.path), saved.fingerprint),
                        )
                    ]
                    app.remote.upload_files(task["key"], entries, public_fields(app.catalog.book(task["key"])))
                    self.remove([task])
                    return
            self.download([task["key"]], task.get("destination", "local"))
        elif task["kind"] == "verify":
            self.paused = ""
            if task.get("target") and task["target"] != app.cloud.identifier:
                app.footer.say(tr("Reconnect to the same cloud library and retry."), "failed")
                return
            self.verify([task["key"]], local_only=task.get("local_only", False))
        elif task["kind"] == "problem" and task["retry"] is not None:
            try:
                task["retry"]()
            except (OSError, ValueError, sqlite3.Error) as error:
                task["error"] = error
            else:
                task["state"] = "done"
            app.catalog.refresh()
            if app.trash_window["fill"] is not None:
                # Recently Deleted is open: what was restored or deleted there leaves its list.
                app.trash_window["fill"]()
            app.progress.show_tasks()

    @staticmethod
    def forget_pages(task):
        resume = task.pop("resume", None)
        if resume:
            shutil.rmtree(resume[0], ignore_errors=True)

    def discard_partial_downloads(self):
        """Do not reuse an account's private pages in a different session."""
        for task in self.rows.values():
            self.forget_pages(task)

    def remove(self, chosen):
        """Take the rows of the tasks in chosen that are over off the list, the failed ones too. The library is
        not touched. A task that waits or runs stays: it has to be canceled first."""
        removed = set()
        for task in chosen:
            if task["state"] in RESULTS and task["id"] in self.rows:
                self.forget_pages(task)
                del self.rows[task["id"]]
                removed.add(task["key"])
                if self.newest.get((task["kind"], task["key"])) is task:
                    del self.newest[(task["kind"], task["key"])]
        self.app.progress.show_tasks(removed)

    def clear_finished(self):
        """Take the rows of finished and canceled tasks off the list. Failed ones stay until they are removed
        themselves, so that one click does not lose what went wrong."""
        self.remove([task for task in list(self.rows.values()) if task["state"] in ("done", "cancelled")])

    def of(self, key, kind="download"):
        return self.newest.get((kind, key))

    def state(self, key, kind="download"):
        task = self.newest.get((kind, key))
        return task["state"] if task else None

    def waiting(self, kind="download"):
        return [task for task in self.rows.values() if task["kind"] == kind and task["state"] == "waiting"]

    def pending(self, key):
        """Whether a task of key still waits or runs: such a comic cannot be deleted."""
        return any(
            task["key"] == key and task["state"] in ("waiting", "running", "cancelling")
            for task in self.rows.values()
        )

    def busy(self):
        # Comic tasks can change the library during a catalog refresh. The refresh checks its own state separately.
        return any(
            task["kind"] in self.KINDS and task["state"] in ("waiting", "running", "cancelling")
            for task in self.rows.values()
        )

    def track_connection(self, task):
        """Publish the R2 connection's progress in one row across cancellation and retry."""
        if "id" not in task:
            self.last += 1
            task["id"] = self.last
        self.rows[task["id"]] = task
        self.app.progress.show_tasks()
        if task["state"] == "running":
            self.tick()

    def download(self, keys, destination=None):
        """Queue downloads of keys. Comics that can be read already, and those queued or downloading, are skipped.
        Returns how many were queued."""
        app = self.app
        if self.stopping:
            return 0
        if keys and not app.session.connected:
            app.session.request(
                tr("Connect and download"),
                tr("Download {key} from JMComic?", key=keys[0]) if len(keys) == 1
                else tr("Download {count} comics from JMComic?", count=len(keys)),
                lambda: self.download(keys, destination),
            )
            return 0
        if destination is None:
            destination = r2_ui.destination(app.root, app.cloud.writable)
        if not destination:
            return 0
        queued = 0
        for key in keys:
            if app.catalog.readable().get(key) or self.state(key) in ("waiting", "running", "cancelling"):
                continue
            task = self.new("download", key)
            task.update(destination=destination, target=app.cloud.identifier if destination != "local" else "")
            queued += 1
        if queued:
            self.paused = ""
        self.start_next()
        app.progress.show_tasks()
        return queued

    def verify(self, keys, *, whole=False, local_only=False):
        """Queue checks of the details of keys; comics whose check waits or runs are skipped. Returns how many
        were queued."""
        if self.stopping:
            return 0
        if keys and not self.app.session.connected:
            self.app.session.request(
                tr("Connect and check"),
                tr("Check {key} against JMComic and update matching details and files?", key=keys[0]) if len(keys) == 1
                else tr("Check {count} comics against JMComic and update matching details and files?", count=len(keys)),
                lambda: self.verify(keys, whole=whole, local_only=local_only),
            )
            return 0
        if whole:
            if self.library_checks is not None:
                return 0
            self.library_checks = {}
        queued = 0
        for key in keys:
            if self.state(key, "verify") in ("waiting", "running"):
                if whole:
                    self.library_checks[key] = self.of(key, "verify")
                    self.library_checks[key]["quiet"] = True
                continue
            task = self.new("verify", key)
            task["local_only"] = local_only
            task["target"] = self.app.cloud.identifier
            task["quiet"] = whole or (self.library_checks is not None and key in self.library_checks)
            if task["quiet"]:
                self.library_checks[key] = task
            queued += 1
        self.start_next()
        if whole:
            self.library_progress()
        self.app.progress.show_tasks()
        return queued

    def library_progress(self):
        if self.library_checks is None:
            return
        batch = list(self.library_checks.values())
        finished = [t for t in batch if t["state"] in RESULTS]
        if len(finished) < len(batch):
            self.app.footer.say(
                tr("Checking library · {done} of {total} finished", done=len(finished), total=len(batch)),
                notice=False,
            )
            return
        failed = sum(t["state"] == "failed" for t in batch)
        cancelled = sum(t["state"] == "cancelled" for t in batch)
        done = [t for t in batch if t["state"] == "done"]
        partial = sum(t["source"] != "jm" or bool(t.get("warnings")) for t in done)
        updated = sum(
            bool(t["changes"] or t.get("archive_changed"))
            for t in done
            if t["source"] == "jm" and not t.get("warnings")
        )
        self.app.footer.say(
            tr(
                "Library check · {total} comics · {updated} updated · {current} current · {partial} to review · "
                "{failed} failed · {cancelled} canceled",
                total=len(batch),
                updated=updated,
                current=len(done) - partial - updated,
                partial=partial,
                failed=failed,
                cancelled=cancelled,
            ),
            "failed" if failed else "stopped" if cancelled or partial else "ok",
            notice=False,
        )
        self.library_checks = None

    def screenshots_only(self):
        """While the site cannot be reached: let the waiting checks go on with the saved screenshots alone."""
        for task in self.waiting("verify"):
            task["screenshots only"] = True
        self.start_next()
        self.app.progress.show_tasks()

    def earlier(self, task):
        """Whether the comic has an earlier task that is not over: a comic gets one thing done at a time."""
        return any(
            other["key"] == task["key"]
            and other["id"] < task["id"]
            and other["state"] in ("waiting", "running", "cancelling")
            for other in self.rows.values()
        )

    def start_next(self):
        if self.app.switch_pending or self.stopping:
            return
        for kind in self.KINDS:
            if self.running[kind] is not None:
                continue
            # While the site cannot be reached, only what does not need it starts.
            task = next(
                (
                    task
                    for task in self.waiting(kind)
                    if not self.earlier(task) and (
                        kind == "cloud" or task["screenshots only"] or (self.app.session.connected and not self.paused)
                    )
                ),
                None,
            )
            if task is not None:
                getattr(self, "run_" + kind)(task)
        self.tick()

    def tick(self):
        """While something runs, show its progress, and the seconds a download has waited for a page."""
        if self.ticking:
            return

        def again():
            self.ticking = False
            if any(task["state"] in ("running", "cancelling") for task in self.rows.values()):
                self.app.progress.show_tasks()
                self.tick()

        self.ticking = True
        self.app.root.after(400, again)

    def prepare_download(self, task, session, folder):
        app = self.app
        control = task["control"]
        task["report"] = {"step": "slot", "pages": 0, "total": 0}

        def report(update):
            before = task["report"]
            if before["step"] != update["step"] or before["pages"] != update["pages"]:
                task["since"] = time.monotonic()
            task["report"] = update

        while not self.download_slot.acquire(timeout=0.1):
            if control.is_cancelled:
                raise app.jm_source.Cancelled()
        try:
            if control.is_cancelled:
                raise app.jm_source.Cancelled()
            details, pages = session.download(
                task["key"][2:], folder / "pages", control=control, progress=report, image_threads=task["threads"],
                verified=task.setdefault("verified", {}), suffixes=task.get("suffixes", ())
            )
        finally:
            self.download_slot.release()
        if control.is_cancelled:
            raise app.jm_source.Cancelled()
        task["report"] = {**task["report"], "step": "packing"}
        archive = pack_pages(pages, folder / (task["key"] + ".zip"))
        with zipfile.ZipFile(archive) as packed:
            if len(packed.infolist()) != len(pages) or packed.testzip() is not None:
                raise VerifyProblem(tr("The downloaded ZIP did not pass its page check."))
        prepared = app.imports.prepare_import(archive)
        if len(prepared[0]) != len(pages):
            raise VerifyProblem(tr("The downloaded ZIP did not pass its page check."))
        return dict(details=details, zip=archive, prepared=prepared, pages=len(pages))

    def cloud_job(self, key, label, work, done, failed=None, *, save_to_device=False, batch=False):
        # Several editions of the same book can be queued. Every operation keeps its own row and target.
        self.last += 1
        task = {
            "id": self.last,
            "kind": "cloud",
            "key": key,
            "title": self.app.catalog.comic_title(key),
            "state": "waiting",
            "operation": label,
            "work": work,
            "done": done,
            "failed": failed,
            "target": self.app.cloud.identifier,
            "save_to_device": save_to_device,
            "report": None,
            "error": None,
            "screenshots only": False,
            "since": 0,
            "control": None,
        }
        self.rows[self.last] = self.newest[("cloud", key)] = task
        self.start_next()
        if not batch:
            self.app.progress.show_tasks()
        return task

    def run_cloud(self, task):
        app = self.app
        task.update(state="running", error=None, report=None, control=app.jm_source.new_control())
        self.running["cloud"] = task
        result = {}

        def check():
            if task["control"].is_cancelled:
                raise app.jm_source.Cancelled()

        def progress(done, total):
            check()
            task["report"] = (done, total)

        def work():
            try:
                if not app.cloud.store or app.cloud.identifier != task["target"]:
                    raise ValueError(tr("Reconnect to the same cloud library and retry."))
                folder = result["folder"] = Path(tempfile.mkdtemp(dir=app.temp_dir, prefix="r2-"))
                result["value"] = task["work"](app.cloud.store, folder, check, progress)
            except Exception as error:
                result["error"] = error

        worker = threading.Thread(target=work, daemon=True)
        self.workers.add(worker)
        worker.start()

        def finish():
            if worker.is_alive():
                app.root.after(100, finish)
                return
            self.workers.discard(worker)
            self.running["cloud"] = None
            try:
                if "error" in result:
                    raise result["error"]
                task["done"](result["value"])
                task["state"] = "done"
            except Exception as error:
                task.update(
                    state="cancelled" if isinstance(error, app.jm_source.Cancelled) else "failed", error=error
                )
                if task["failed"]:
                    task["failed"](error)
            finally:
                if result.get("folder"):
                    shutil.rmtree(result["folder"], ignore_errors=True)
            app.catalog.refresh(announce=False)
            self.start_next()
            app.progress.show_tasks()

        app.root.after(100, finish)

    def run_download(self, task):
        app = self.app
        key = task["key"]
        task.update(
            state="running",
            report={"step": "details", "pages": 0, "total": 0},
            since=time.monotonic(),
            error=None,
            pages=0,
            left=None,
            threads=app.download_threads, suffixes=app.download_suffixes,
        )
        self.running["download"] = task
        task["control"] = app.jm_source.new_control()
        session = app.JM
        result = {"session": session}
        remote = app.cloud.store if task.get("destination") in ("both", "cloud") else None
        public_meta = public_fields(app.catalog.book(key))

        def work():
            try:
                resume = task.pop("resume", None)
                if resume:
                    folder, task["verified"] = resume
                else:
                    folder = Path(tempfile.mkdtemp(prefix=f"jm-{key}-", dir=app.temp_dir))
                result["folder"] = folder
                result.update(self.prepare_download(task, session, folder))
                if task.get("destination") in ("both", "cloud"):
                    if not remote or task["target"] != app.cloud.identifier:
                        raise ValueError(tr("Reconnect to the same cloud library and retry."))

                    def check():
                        if task["control"].is_cancelled:
                            raise app.jm_source.Cancelled()

                    pages, digest = result["prepared"]
                    data = {**result["details"], "updated": result["details"].get("updated") or task["updated"]}
                    try:

                        def upload_progress(sent, total):
                            task["report"] = {"step": "upload", "bytes": sent, "total": total}

                        upload_progress(0, 0)
                        result["cloud"] = remote.publish(
                            key,
                            result["zip"],
                            digest,
                            key + ".zip",
                            fill_details(public_meta, catalog_fields(data, len(pages))),
                            cloud_cover(result["zip"], pages),
                            check,
                            manifest=data["manifest"],
                            progress=upload_progress,
                        )
                    except app.jm_source.Cancelled:
                        raise
                    except Exception as error:
                        if task.get("destination") != "both":
                            raise
                        result["cloud_error"] = error
            except Exception as error:
                result["error"] = error

        worker = threading.Thread(target=work, daemon=True)
        self.workers.add(worker)
        worker.start()

        def watch():
            if worker.is_alive():
                app.root.after(200, watch)
                return
            self.workers.discard(worker)
            self.finish_download(task, result)

        app.root.after(200, watch)

    def finish_download(self, task, result):
        """In the main thread, once the download's thread is over: add the comic, or say why not, and clean up."""
        app = self.app
        key = task["key"]
        if self.running["download"] is task:
            self.running["download"] = None
        try:
            if task["state"] == "cancelling":
                raise app.jm_source.Cancelled()
            if "error" in result:
                raise result["error"]
            # The comic is saved with its details only now, after every page arrived. JMComic's details of one
            # comic do not say when it was updated; the list it was chosen from did.
            details = {**result["details"], "updated": result["details"].get("updated") or task["updated"]}
            if result.get("cloud"):
                app.cloud.updated(key, result["cloud"])
            if task.get("destination") != "cloud":
                app.imports.apply_import(
                    result["zip"],
                    result["prepared"],
                    confirmed=key,
                    details=catalog_fields(details, result["pages"]),
                    manifest=details["manifest"],
                )
            if "cloud_error" in result:
                task["local_saved"] = result["prepared"][1]
                raise ValueError(tr("Saved locally; cloud upload failed: {reason}", reason=result["cloud_error"]))
            task["state"] = "done"
        except app.jm_source.Cancelled:
            task["state"] = "cancelled"
        except Exception as error:
            task.update(state="failed", error=error)
            if isinstance(error, (app.jm_source.Unreachable, OSError)) or getattr(error, "no_response", False):
                # The next comics would fail the same way: wait until the user retries.
                self.paused = app.progress.failure_reason(error)
        finally:
            folder = result.get("folder")
            if folder is not None:
                # What the download leaves behind is counted before it is removed, for the report.
                pages = folder / "pages"
                task["pages"] = sum(1 for page in pages.rglob("*") if page.is_file()) if pages.is_dir() else 0
                verified = task.pop("verified", {})
                if (task["state"] == "failed" and verified and not self.stopping
                        and result.get("session") is app.JM
                        and getattr(task.get("error"), "step", None) == "pages"):
                    task["resume"] = (folder, verified)
                else:
                    shutil.rmtree(folder, ignore_errors=True)
                    task["left"] = folder if folder.exists() else None
        app.catalog.refresh(notice=False)
        # Between two comics: a JM component that arrived meanwhile takes over from here.
        app.session.try_new_component()
        self.start_next()
        app.progress.show_tasks()

    def run_verify(self, task):
        app = self.app
        key = task["key"]
        task.update(
            state="running",
            report={"step": "screenshot" if task["screenshots only"] else "jm"},
            error=None,
            source=None,
            changes=[],
            why=None,
            archive="",
            warnings=[],
            threads=app.download_threads,
            since=time.monotonic(),
        )
        editions = library_sync.editions_for(app.db, app.library, key)
        tracked = next((edition for edition in editions if edition.manifest), None)
        self.running["verify"] = task
        control = task["control"] = app.jm_source.new_control()
        session = app.JM
        result = {}

        def check():
            if control.is_cancelled:
                raise app.jm_source.Cancelled()

        def work():
            try:
                if editions:
                    task["report"] = {"step": "local"}
                    result["states"] = [library_sync.file_state(edition.path) for edition in editions]
                    result["healthy"] = library_sync.inspect_editions(editions, check)
                    task["warnings"] = [
                        edition.path.name
                        for edition in editions
                        if edition.fingerprint not in result["healthy"] and edition != tracked
                    ]
                    task["archive"] = tr("ZIP not checked against JMComic")
                if not task["screenshots only"]:
                    task["report"] = {"step": "jm"}
                    try:
                        reading = session.open_comic(key[2:]) if editions else None
                        result["details"] = reading.details if reading else session.lookup(key[2:])
                    except app.jm_source.JmError as error:
                        # Without JMComic's details the saved screenshot is read again.
                        result["why"] = error
                    else:
                        try:
                            result["cover"] = session.cover(key[2:], small=False)
                        except app.jm_source.JmError:
                            # The details are worth having without the picture.
                            pass
                        if reading:
                            check()
                            task["report"] = {"step": "manifest"}
                            manifest = reading.manifest(control)
                            result["details"]["pages"] = sum(len(names) for _, names in manifest)
                            if (
                                tracked
                                and tracked.manifest == manifest
                                and tracked.fingerprint in result["healthy"]
                            ):
                                result["archive_status"] = tr("ZIP matches JMComic")
                            elif (
                                not tracked
                                and len(result["healthy"]) == len(editions)
                                and all(e.observed == manifest for e in editions)
                            ):
                                result["archive_status"] = tr(
                                    "The JM page list has not changed since the last check"
                                )
                            else:
                                folder = result["folder"] = Path(
                                    tempfile.mkdtemp(prefix=f"check-{key}-", dir=app.temp_dir)
                                )
                                archive = result["download"] = self.prepare_download(task, session, folder)
                                check()
                                names, fingerprint = archive["prepared"]
                                task["report"] = {"step": "local"}
                                result["match"] = library_sync.matching_edition(
                                    editions, result["healthy"], archive["zip"], names, fingerprint, check
                                )
                                if not tracked and not result["match"]:
                                    old, extended = library_sync.earlier_edition(
                                        editions, result["healthy"], archive["zip"], names, check
                                    )
                                    result["previous"] = old
                                    changed = any(
                                        e.observed and e.observed != archive["details"]["manifest"]
                                        for e in editions
                                    )
                                    result["baseline_only"] = not (
                                        extended or changed or len(result["healthy"]) < len(editions)
                                    )
                                result["details"] = dict(archive["details"], pages=archive["pages"])
                        return
                if control.is_cancelled:
                    return
                task["report"] = {"step": "screenshot"}
                screenshot = app.review.newest_screenshot(key)
                if screenshot is None:
                    raise VerifyProblem(tr("this comic has no saved screenshot"))
                # One recognition at a time, also with the imports.
                result.update(
                    screenshot=screenshot,
                    listing=app.import_pool.submit(app.imports.prepare_import, screenshot).result()[2],
                )
            except Exception as error:
                result["error"] = error

        if key in app.cloud.books and not task.get("local_only") and not task["screenshots only"]:
            remote, writable = app.cloud.store, app.cloud.writable
            editions = [e for e in editions if e.path.is_file()]
            tracked = next((e for e in editions if e.manifest), None)

            def work():
                try:
                    if not remote:
                        raise ValueError(tr("Reconnect to the same cloud library and retry."))
                    folder = result["folder"] = Path(tempfile.mkdtemp(dir=app.temp_dir, prefix="verify-r2-"))
                    result["states"] = [library_sync.file_state(e.path) for e in editions]
                    result.update(
                        verify_cloud(
                            remote,
                            key,
                            editions,
                            session,
                            folder,
                            lambda: self.prepare_download(task, session, folder),
                            app.catalog.index_zip,
                            catalog_fields,
                            writable,
                            check,
                            control,
                        )
                    )
                    if result.get("notice"):
                        task["archive"] = result["notice"]
                except Exception as error:
                    result["error"] = error

        worker = threading.Thread(target=work, daemon=True)
        self.workers.add(worker)
        worker.start()

        def watch():
            if worker.is_alive():
                app.root.after(200, watch)
                return
            self.workers.discard(worker)
            self.finish_verify(task, result, editions, tracked)

        app.root.after(200, watch)

    def install_verified(self, task, result, tracked):
        app = self.app
        key = task["key"]
        archive = result["download"]
        names, fingerprint = archive["prepared"]
        manifest = archive["details"]["manifest"]
        match = result["match"]
        if result.get("baseline_only"):
            # A translation or personal edit is not evidence that the site released an update.
            with app.db:
                app.db.execute("UPDATE editions SET jm_observed=? WHERE id=?", (json.dumps(manifest), key))
            return tr("Kept imported editions and recorded the JM page list"), False
        tracked = tracked or result.get("previous")
        if tracked and match and tracked != match and match.fingerprint != fingerprint:
            # This second ZIP was repacked. Update the managed file and leave the other edition intact.
            match = None
        affected = set()
        if tracked and tracked != match:
            affected.add(tracked.fingerprint)
        if match and match.fingerprint not in result["healthy"]:
            affected.add(match.fingerprint)
        if any((key, h) in app.readers for h in affected):
            raise VerifyProblem(tr("Close the reader of {key}, then retry the check.", key=key))
        if match:
            if match.fingerprint not in result["healthy"]:
                replace_edition(
                    app.db,
                    app.library,
                    key,
                    match.fingerprint,
                    archive["zip"],
                    fingerprint,
                    names,
                    repair=True,
                )
                task["warnings"] = [name for name in task["warnings"] if name != match.path.name]
                outcome = tr("Repaired the JM edition")
            else:
                outcome = tr("Matched the local edition to JMComic")
            if tracked and tracked != match:
                old = app.db.execute(
                    "SELECT position FROM editions WHERE id=? AND hash=?", (key, tracked.fingerprint)
                ).fetchone()[0]
                position = library_sync.reading_position(tracked.manifest, manifest, old or 0)
                trash_file(
                    app.db,
                    app.library,
                    key,
                    fingerprint=tracked.fingerprint,
                    successor=(match.fingerprint, manifest, min(position, len(names) - 1)),
                )
                outcome = tr("Updated the JM edition")
            else:
                with app.db:
                    track_edition(app.db, key, match.fingerprint, manifest)
            changed = (tracked is not None and tracked != match) or match.fingerprint not in result["healthy"]
            return outcome, changed
        if tracked:
            saved = app.db.execute(
                "SELECT position FROM editions WHERE id=? AND hash=?", (key, tracked.fingerprint)
            ).fetchone()[0]
            position = library_sync.reading_position(tracked.manifest, manifest, saved or 0)
            replace_edition(
                app.db,
                app.library,
                key,
                tracked.fingerprint,
                archive["zip"],
                fingerprint,
                names,
                manifest=manifest,
                position=position,
            )
            return tr("Updated the JM edition"), True
        app.imports.apply_import(archive["zip"], archive["prepared"], confirmed=key, manifest=manifest)
        return tr("Added a JM edition alongside the imported files"), True

    def finish_verify(self, task, result, editions, tracked):
        """In the main thread, once the check's thread is over: save what it found, or say why nothing changed."""
        app = self.app
        key = task["key"]
        if self.running["verify"] is task:
            self.running["verify"] = None
        why = task["why"] = result.get("why")
        try:
            if task["state"] == "cancelling":
                raise app.jm_source.Cancelled()
            if not app.catalog.in_library(key):
                raise VerifyProblem(tr("{key} is no longer in the library.", key=key))
            if "error" in result:
                raise result["error"]
            if "doc" in result:
                app.cloud.updated(key, result["doc"])
                task["archive"] = result["archive_status"]
            if "details" in result:
                if editions:
                    live = library_sync.editions_for(app.db, app.library, key)
                    if "doc" in result:
                        live = [e for e in live if e.path.is_file()]
                    if live != editions or result["states"] != [
                        library_sync.file_state(edition.path) for edition in editions
                    ]:
                        raise VerifyProblem(tr("The library files changed during the check. Try again."))
                    if "download" in result:
                        task["archive"], task["archive_changed"] = self.install_verified(task, result, tracked)
                    else:
                        task["archive"] = result["archive_status"]
                listed = app.db.execute("SELECT 1 FROM books WHERE id=?", (key,)).fetchone()
                changed = (
                    app.review.apply_jm_details(key, result["details"], result.get("cover"))
                    if listed or "doc" not in result
                    else []
                )
                task.update(source="jm", changes=changed)
                if result.get("notice"):
                    task["archive"] = result["notice"]
            else:
                task.update(
                    source="screenshot",
                    changes=app.review.apply_listing(key, result["screenshot"], result["listing"]),
                )
            task["state"] = "done"
        except app.jm_source.Cancelled:
            task["state"] = "cancelled"
        except Exception as error:
            task.update(state="failed", error=error)
            if isinstance(error, (app.jm_source.Unreachable, OSError)) or getattr(error, "no_response", False):
                self.paused = app.progress.failure_reason(error)
        finally:
            if "folder" in result:
                shutil.rmtree(result["folder"], ignore_errors=True)
        if why is not None and (isinstance(why, app.jm_source.Unreachable) or why.no_response) and not self.paused:
            # The next ones would wait for the same time-out: they stay waiting until the user decides.
            self.paused = app.progress.verify_reason(why)
        app.catalog.refresh(announce=not task.get("quiet"), notice=False)
        if self.library_checks is not None and self.library_checks.get(key) is task:
            self.library_progress()
        app.session.try_new_component()
        self.start_next()
        app.progress.show_tasks()

    def cancel(self, task):
        if task["kind"] == "connection":
            self.app.cloud.cancel_task(task)
            return
        if task["state"] == "waiting":
            self.forget_pages(task)
            task["state"] = "cancelled"
            if task["kind"] == "cloud" and task["failed"]:
                task["failed"](self.app.jm_source.Cancelled())
            if self.library_checks is not None and self.library_checks.get(task["key"]) is task:
                self.library_progress()
        elif task["state"] == "running":
            task["state"] = "cancelling"
            task["control"].cancel()
            # A request that is under way cannot be interrupted and may take a while to come back. The next
            # comic does not wait for it; this one is cleaned up when its thread ends.
            if task["kind"] != "cloud" and self.running[task["kind"]] is task:
                self.running[task["kind"]] = None
            self.start_next()
        self.app.progress.show_tasks()

    def cancel_waiting(self):
        for task in self.waiting():
            self.forget_pages(task)
            task["state"] = "cancelled"
            if task["kind"] == "cloud" and task["failed"]:
                task["failed"](self.app.jm_source.Cancelled())
        self.paused = ""
        self.app.progress.show_tasks()

    def cancel_all(self):
        self.cancel_waiting()
        for task in list(self.rows.values()):
            if task["state"] in ("waiting", "running"):
                self.cancel(task)

    def retry_failed(self):
        """Queue the failed comics again, and continue a paused queue."""
        failed = [task for task in self.rows.values() if task["state"] == "failed"]
        if not self.app.session.connected and any(
            task["kind"] == "verify" or (task["kind"] == "download" and not task.get("local_saved"))
            for task in failed
        ):
            self.app.session.request(
                tr("Connect and retry"), tr("Some failed downloads or checks need JMComic. Retry all failed tasks?"),
                self.retry_failed,
            )
            return
        self.paused = ""
        for task in failed:
            if task["kind"] in ("download", "cloud"):
                self.retry(task)
        for task in failed:
            if task["kind"] == "verify":
                self.retry(task)
        self.start_next()
        self.app.progress.show_tasks()
