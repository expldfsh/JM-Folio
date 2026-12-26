"""Task status, queue commands and transfer feedback."""

import errno
import time
from tkinter import messagebox

from jmfolio.desktop.constants import RESULTS
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.metadata import changed_fields
from jmfolio.desktop.review import VerifyProblem
from jmfolio.desktop.workbook import coverage_label
from jmfolio.i18n import field_name, tr
from jmfolio.ui import task_feedback


def download_status(task, report=None):
    report = report or task["report"]
    if report["step"] == "slot":
        return tr("Waiting for the image download…")
    if report["step"] == "details":
        return tr("Reading the comic's details…")
    if report["step"] == "packing":
        return tr("Packing the pages…")
    if report["step"] == "upload":
        return tr("Uploading to cloud…")
    if report["step"] == "chapter":
        return tr("Reading the page list…")
    if not report["pages"]:
        return tr("Waiting for page 1 ({seconds} s)", seconds=int(time.monotonic() - task["since"]))
    if report["total"]:
        return tr("Downloaded {pages} of {total} pages", pages=report["pages"], total=report["total"])
    return tr("Downloaded {pages} pages", pages=report["pages"])


def task_operation(task):
    return (
        task["operation"]
        if "operation" in task
        else tr("Verify and update details")
        if task["kind"] == "verify"
        else tr("Download")
    )


def task_item(task):
    """The comic or file of a task, for the list."""
    if task["kind"] in ("problem", "connection"):
        return task["title"]
    return f"{task['key']} · {task['title']}" if task["title"] else task["key"]


class Progress(Controller):
    def cloud_busy_reason(self):
        if self.app.import_running:
            return tr("Importing…")
        if self.app.switch_pending:
            return tr("Opening the other window. Please wait.")
        return tr("Library tasks are running or waiting. See the task list.") if self.app.tasks.busy() else ""

    def failure_reason(self, error):
        """Why a download failed, in a few words, by what jm_source says about the error."""
        app = self.app
        if isinstance(error, OSError) and (error.errno == errno.ENOSPC or getattr(error, "winerror", None) == 112):
            return tr("Not enough disk space. Free up space and retry.")
        if isinstance(error, app.jm_source.NotFound):
            return (
                tr("The comic does not exist, or this account cannot see it")
                if app.JM.user
                else tr("The comic does not exist, or only logged-in accounts can see it")
            )
        if isinstance(error, app.jm_source.FormatExcluded):
            return tr("A .{ext} page is blocked. Check Download settings and retry.", ext=error)
        if getattr(error, "place", None):
            chapter, page = error.place
            reason = (tr("damaged image") if error.damaged else
                      tr("no response") if error.no_response else tr("download failed"))
            return tr("Chapter {chapter}, page {page} · {reason}",
                      chapter=chapter, page=page, reason=reason)
        if isinstance(error, app.jm_source.Incomplete):
            counts = {"received": error.received, "total": error.total}
            if error.no_response:
                return (
                    tr("Received {received} of {total} pages, then the site stopped responding", **counts)
                    if error.total
                    else tr("Received {received} pages, then the site stopped responding", received=error.received)
                )
            return (
                tr(
                    "Received {received} of {total} pages; the others did not download, and the reason is not known",
                    **counts,
                )
                if error.total
                else tr(
                    "Received {received} pages; the others did not download, and the reason is not known",
                    received=error.received,
                )
            )
        if isinstance(error, app.jm_source.Unreachable) and error.no_response:
            return {
                "details": tr("The site did not respond while reading the comic's details"),
                "chapter": tr("The site did not respond while reading the page list"),
            }.get(error.step, tr("The site did not respond while waiting for page 1"))
        if isinstance(error, app.jm_source.JmError):
            return app.session.jm_message(error)
        return str(error)

    def verify_reason(self, error):
        """Why JMComic gave no details, in a few words."""
        if isinstance(error, self.app.jm_source.NotFound):
            return (
                tr("JMComic has no such comic for this account")
                if self.app.JM.user
                else tr("JMComic has no such comic, or it needs a login")
            )
        if isinstance(error, self.app.jm_source.Unavailable):
            return tr("JM features are not available")
        return tr("JMComic did not respond") if error.no_response else tr("JMComic could not be reached")

    def verify_status(self, task):
        """What a check of details is doing, or what came of it: task_status puts the word for how it ended in front."""
        state, why = task["state"], task["why"]
        if state == "running":
            report = task["report"]
            step = report["step"]
            if step == "screenshot":
                return tr("Recognizing the screenshot…")
            if step == "local":
                return tr("Checking the local ZIP files…")
            if step == "manifest":
                return tr("Comparing chapters and pages…")
            return tr("Getting the details from JMComic…") if step == "jm" else download_status(task, report)
        if state == "cancelled":
            return tr("The details are as they were")
        because = self.verify_reason(why) if why is not None else tr("Screenshots only")
        if state == "failed":
            error = task["error"]
            if isinstance(error, VerifyProblem) and (why is not None or task["screenshots only"]):
                return tr("{reason}, and {problem} · the details are as they were", reason=because, problem=error)
            if isinstance(error, VerifyProblem):
                return str(error)
            if isinstance(error, self.app.jm_source.JmError):
                return self.failure_reason(error)
            return tr("Could not verify the details: {error}", error=error)
        waiting = len(self.app.ocr_reviews.get(task["key"], (None, {}))[1])
        review = " · " + tr("{count} to review", count=waiting) if waiting else ""
        if task["source"] == "jm":
            return (
                tr("Updated from JMComic: {fields}", fields=changed_fields(task))
                if task["changes"]
                else tr("The details match JMComic")
            )
        if task["changes"]:
            return (
                tr("{reason} · updated from the screenshot: {fields}", reason=because, fields=changed_fields(task))
                + review
            )
        return tr("{reason} · the screenshot gives nothing new", reason=because) + review

    def task_status(self, task, positions=None):
        """What a task is doing or how it ended, in one line. A task that is over starts with the word for how it
        ended: Succeeded, Canceled or Failed (see RESULTS). The same words go wherever the task is shown."""
        state = task["state"]
        if task["kind"] == "connection":
            if state in ("cancelling", "cancelled"):
                return tr("Canceling…") if state == "cancelling" else tr("Canceled")
            if state in RESULTS:
                return tr(RESULTS[state][0]) + " · " + task["report"]
            return task["report"]
        if state == "waiting":
            position = (
                positions[task["id"]]
                if positions is not None
                else self.app.tasks.waiting(task["kind"]).index(task) + 1
            )
            return tr("Waiting, number {position} in line", position=position)
        if task["kind"] == "cloud":
            if state in RESULTS:
                return tr(RESULTS[state][0]) + (f" · {task['error']}" if task.get("error") else "")
            if state == "running" and task["report"]:
                done, total = task["report"]
                return task_feedback.byte_counts(done, total)
            return tr("Canceling…") if state == "cancelling" else task["operation"]
        if state == "cancelling":
            return tr("Canceling…")
        if state == "running":
            return self.verify_status(task) if task["kind"] == "verify" else download_status(task)
        # Over. What follows the word says what that means for the comic or the file.
        if task["kind"] == "problem":
            words = (
                "" if state == "done" else tr("{problem}: {reason}", problem=task["problem"], reason=task["error"])
            )
        elif task["kind"] == "verify":
            words = self.verify_status(task)
            if task.get("archive") and state != "cancelled":
                words += " · " + task["archive"]
            if task.get("warnings"):
                words += " · " + tr("Missing or damaged editions: {names}", names=", ".join(task["warnings"]))
        elif state == "done":
            words = tr("Added to the library")
        elif state == "failed":
            words = self.failure_reason(task["error"])
        elif task["left"] is not None:
            words = tr("Temporary files are still in {path}", path=task["left"])
        elif task["pages"]:
            words = tr("Removed the {pages} downloaded pages", pages=task["pages"])
        else:
            words = ""
        word = tr(RESULTS[state][0])
        return f"{word} · {words}" if words else word

    def task_detail(self, task):
        """task_status with what it means for the comic, for the details beside the list."""
        text = self.task_status(task)
        if task.get("resume"):
            text += "\n" + tr("{count} verified pages kept for retry until this task is removed or the library closes.", count=len(task["resume"][1]))
        if task["kind"] == "download" and task["state"] == "cancelled" and task["left"] is None:
            text += tr(". Nothing was added to the library; downloading again starts from the beginning.")
        return text

    def task_explanation(self, task):
        """Everything known about a task, for the area below the task list."""
        text = f"{task_operation(task)} · {task_item(task)}\n{self.task_detail(task)}"
        error = task.get("error")
        if (
            task["state"] == "failed"
            and task["kind"] in ("download", "verify")
            and str(error or "")
            and str(error) not in text
        ):
            # What jmcomic or the system said, for whoever has to find out more.
            text += "\n" + tr("Details: {error}", error=f"{type(error).__name__}: {error}")
        if task["kind"] == "verify" and task["state"] == "done":
            # Each changed field, as it was and as it is.
            for field, old, new in task["changes"]:
                if field == "Tag coverage":
                    old, new = coverage_label(old), coverage_label(new)
                text += "\n" + (
                    tr("{field}: {new}", field=field_name(field), new=new)
                    if field == "Cover"
                    else tr("{field}: {old} → {new}", field=field_name(field), old=old or "—", new=new)
                )
        return text

    def task_choices(self, task):
        """What can be done about a task, as (text, command) pairs."""
        app = self.app
        state = task["state"]
        if task["kind"] in ("cloud", "connection"):
            if state in ("waiting", "running"):
                return [(tr("Cancel"), lambda: app.tasks.cancel(task))]
            return [(tr("Try again"), lambda: app.tasks.retry(task))] if state in ("failed", "cancelled") else []
        if task["kind"] == "problem":
            return (
                [(tr("Try again"), lambda: app.tasks.retry(task))]
                if state == "failed" and task["retry"] is not None
                else []
            )
        if state in ("running", "waiting"):
            return [
                (
                    tr("Cancel this download") if task["kind"] == "download" else tr("Cancel this check"),
                    lambda: app.tasks.cancel(task),
                )
            ]
        if state == "cancelled":
            return [(tr("Try again"), lambda: app.tasks.retry(task))]
        if state != "failed":
            return []
        # For a check, what matters is why JMComic gave nothing.
        error = task.get("why") or task["error"]
        if isinstance(error, app.jm_source.NotFound) and not app.JM.user:
            # It may be a comic that only accounts can see.
            return [
                (
                    tr("Log in and try again"),
                    lambda: app.account.log_in(then=lambda: app.tasks.retry(task)),
                )
            ]
        choices = [(tr("Retry missing pages") if task.get("resume") else tr("Try again"), lambda: app.tasks.retry(task))]
        if isinstance(error, app.jm_source.Unreachable) or getattr(error, "no_response", False):
            choices.append((tr("Test connection…"), app.account.test_connection))
        return choices

    def task_counts(self):
        """How many tasks are in each state."""
        counts = dict.fromkeys(("running", "waiting", "failed", "done", "cancelled"), 0)
        for task in self.app.tasks.rows.values():
            counts["running" if task["state"] == "cancelling" else task["state"]] += 1
        return counts

    def cloud_task_status(self, key):
        active = self.app.tasks.running["cloud"]
        task = active if active and active["key"] == key else self.app.tasks.of(key, "cloud")
        if task and task["state"] in ("waiting", "running", "cancelling"):
            words = self.task_status(task)
            return words if words == task["operation"] else task["operation"] + " · " + words
        return ""

    def row_status(self, key):
        """The status caption and its stable filter category, independent of percentages and queue positions."""
        app = self.app
        cloud_status = self.cloud_task_status(key)
        if cloud_status:
            return cloud_status, tr("Transfers")
        state = app.tasks.state(key)
        if state in ("running", "waiting", "cancelling"):
            return task_feedback.reader_caption(app.tasks.of(key), False)[0], tr("Transfers")
        if app.catalog.readable().get(key) or app.cloud.books.get(key, {}).get("editions") and app.cloud.verified:
            caption = tr("Ready")
        else:
            caption = tr("Download failed") if state == "failed" else tr("No file")
        return caption, caption

    def show_tasks(self, removed=()):
        """Bring what shows tasks up to date: the count in the footer, the rows of their comics, the selected
        comic's details and the task list."""
        app = self.app
        counts = self.task_counts()
        parts = [
            tr(text, count=counts[state])
            for state, text in (
                ("running", "{count} running"),
                ("waiting", "{count} waiting"),
                ("failed", "{count} failed"),
            )
            if counts[state]
        ]
        summary = tr("Tasks: {summary}", summary=tr(", ").join(parts)) if parts else ""
        if app.cloud.pending:
            summary += " · " + app.cloud.task["operation"]
            app.cloud.show_progress()
        app.task_summary.set(summary, app.tasks.rows, app.tasks.paused)
        # A retry or a cleared failure can bring a filtered-out row back. Progress ticks within
        # one category only update the caption, without rebuilding the whole catalog.
        keys = {task["key"] for task in app.tasks.rows.values()}.union(removed)
        for key in keys - {None}:
            if app.search_mode.get() == "library" and key in app.filter_rows:
                caption, group = self.row_status(key)
                location, previous = app.filter_rows[key]
                if previous != group:
                    app.filter_rows[key] = (location, group)
                    if app.status_filter.get() in (previous, group) or app.sort_column == "Status":
                        app.catalog.refresh(announce=False)
                        break
                if app.tree.exists(key):
                    app.tree.set(key, "Status", caption)
            elif app.browser.online_tab() and app.tree.exists("jm:" + key[2:]):
                app.tree.set("jm:" + key[2:], "Status", app.browser.result_status(key))
        app.selection.update_download_panel()
        app.task_list.refresh()

    def finish_tasks(self, then):
        """Before quitting or switching: offer to cancel the tasks of this library, wait for the running ones to
        stop, then run then(). Returns False when the user keeps them, or is already waiting."""
        app = self.app
        if app.tasks.stopping:
            return False
        unfinished = [
            task for task in app.tasks.rows.values() if task["state"] in ("waiting", "running", "cancelling")
        ]
        if not unfinished:
            then()
            return True
        if not messagebox.askyesno(
            tr("Tasks in progress"),
            tr("{count} tasks are still running or waiting. Cancel them and continue?", count=len(unfinished)),
            parent=app.root,
            default="no",
        ):
            return False
        app.tasks.stopping = True
        app.tasks.cancel_all()
        app.footer.say(tr("Canceling…"))
        started = time.monotonic()

        def wait():
            # A request that does not come back is not waited for: what it leaves in the library's temporary
            # folder is removed the next time the library opens.
            if (app.tasks.workers or app.cloud.pending) and time.monotonic() - started < 3:
                app.root.after(100, wait)
                return
            app.tasks.stopping = False
            then()

        wait()
        return True

    def library_transfer(self, key):
        """An R2 save is a download too. Opening a temporary cloud reader is not."""
        app = self.app
        active = app.tasks.running["cloud"]
        latest = app.tasks.of(key, "cloud")
        download = app.tasks.of(key)
        candidates = [
            task
            for task in (active, latest)
            if task
            and task["key"] == key
            and task.get("save_to_device")
            and task["target"] == app.cloud.identifier
        ]
        if download:
            candidates.append(download)
        for task in candidates:
            if task["state"] in ("waiting", "running", "cancelling"):
                return task
        return max(candidates, key=lambda task: task["id"], default=None)

    def transfer_text(self, task):
        if task["state"] == "waiting":
            if self.app.tasks.paused and task["kind"] == "download":
                return tr("Queue paused") + " · " + self.app.tasks.paused
            return tr(
                "In download queue · No. {position}", position=self.app.tasks.waiting(task["kind"]).index(task) + 1
            )
        text = self.task_status(task)
        if task["kind"] == "cloud" and task["state"] == "running" and task["report"]:
            text = task["operation"] + " · " + text
        return task_feedback.with_percent(task, text)

    def task_text(self, key):
        """What the download of key is doing or how it ended; "" without one."""
        task = self.app.tasks.of(key)
        if task is None or (task["state"] == "done" and not self.app.catalog.readable().get(key)):
            # Added once, but its ZIP is gone again: the download says nothing about the comic as it is now.
            return ""
        return self.transfer_text(task) if task["state"] == "running" else self.task_detail(task)

    def transfer_pending(self, key):
        task = self.library_transfer(key)
        return bool(task and task["state"] in ("running", "waiting", "cancelling"))
