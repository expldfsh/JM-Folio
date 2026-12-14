"""Download acknowledgments, transfer progress and explicit task-window activation."""

import errno
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from desktop_support import patch_for_test

from jmfolio import i18n
from jmfolio.desktop.app import Application
from jmfolio.desktop.queue import Tasks
from jmfolio.jm import jm_source
from jmfolio.ui import task_feedback as ui
from jmfolio.ui import theme


def download(number=1, **changes):
    task = dict(
        id=number,
        title=f"Book {number}",
        key=f"JM{number}",
        kind="download",
        state="running",
        report={"step": "pages", "pages": 32, "total": 120},
    )
    task.update(changes)
    return task


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "en")

    def test_pages_bytes_and_unknown_totals(self):
        task = download()
        self.assertEqual(ui.progress(task), 27)
        self.assertEqual(ui.reader_caption(task, False), ("Downloading · 27%", "transfer"))
        for step in ("details", "slot", "chapter", "packing"):
            task["report"]["step"] = step
            self.assertIsNone(ui.progress(task))
        self.assertEqual(ui.reader_caption(task, False)[0], "Packing the pages…")
        task["report"] = dict(step="upload", bytes=740, total=1000)
        self.assertEqual(ui.progress(task), 74)
        self.assertIn("Uploading", ui.reader_caption(task, False)[0])
        for total in (0, None):
            self.assertIsNone(ui.progress(download(report=dict(step="pages", pages=12, total=total))))
        self.assertEqual(ui.progress(download(kind="cloud", report=(999, 1000))), 99)
        self.assertEqual(ui.progress(download(kind="cloud", report=(203, 200))), 100)
        self.assertIsNone(ui.progress(download(kind="connection", report="Testing…")))

    def test_cloud_size_keeps_small_archives_and_unknown_lengths_legible(self):
        self.assertEqual(ui.byte_counts(42, 100), "42 / 100 B")
        self.assertEqual(ui.byte_counts(2048, None), "2.0 KiB transferred")
        self.assertEqual(ui.byte_counts(2**19, 2**20), "0.5 / 1.0 MiB")

    def test_reader_wait_cancel_retry_and_local_success_with_cloud_failure(self):
        for state, label in (
            ("waiting", "Waiting to download"),
            ("cancelling", "Canceling…"),
            ("failed", "Download failed · Retry"),
            ("cancelled", "Download to library"),
        ):
            self.assertEqual(ui.reader_caption(download(state=state), False)[0], label)
        self.assertEqual(ui.reader_caption(download(state="done"), True), ("In library", "success"))
        self.assertEqual(
            ui.reader_caption(download(state="failed", local_saved="hash"), True),
            ("Upload failed · Retry", "error"),
        )

    def test_new_queue_entry_does_not_replace_the_running_progress(self):
        for language, label in (("en", "Added to download queue"), ("zh", "已加入下载队列")):
            i18n.set_language(language)
            first = download()
            second = download(2, state="waiting", report=None)
            activity = ui.Activity()
            self.assertEqual(activity.changed([first])[0], label)
            notice = activity.changed([first, second])
            message = ui.describe([first, second], [], "", notice, lambda t: "Working", lambda t: "Download")
            self.assertIs(message.task, first)
            self.assertIn("Book 1", message.title)
            self.assertIn("Book 2", message.detail)
            self.assertIn("1", message.counts)
            self.assertEqual(message.value, 27)
            self.assertIsNone(activity.changed([first, second]))

    def test_mixed_download_summary_ignores_independent_verification(self):
        a, b = download(), download(2, kind="cloud", save_to_device=True, report=(20, 100))
        verify = download(3, kind="verify")
        activity = ui.Activity()
        self.assertEqual(activity.changed([a, b, verify])[0], "2 downloads queued")
        a["state"] = "done"
        self.assertIsNone(activity.changed([b, verify]))
        b["state"] = "done"
        self.assertEqual(activity.changed([verify]), ("2 downloads complete", b, "success"))
        self.assertIsNone(activity.changed([verify]))

    def test_retry_after_pause_replaces_failure_and_keeps_cloud_editions_separate(self):
        first = download()
        cloud1 = download(2, key="JM2", kind="cloud", save_to_device=True, report=(0, 100))
        cloud2 = download(3, key="JM2", kind="cloud", save_to_device=True, report=(0, 100))
        activity = ui.Activity()
        activity.changed([first, cloud1, cloud2])
        first["state"] = cloud1["state"] = "failed"
        activity.changed([cloud2])
        retry = download(4, key=first["key"])
        cloud1["state"] = "waiting"
        activity.changed([cloud1, cloud2, retry])
        cloud1["state"] = cloud2["state"] = retry["state"] = "done"
        self.assertEqual(activity.changed([]), ("3 downloads complete", retry, "success"))

    def test_paused_queue_and_failure_remain_actionable_after_notices_expire(self):
        failed, queued = download(state="failed"), download(2, state="waiting")

        def message(active, errors, reason):
            return ui.describe(active, errors, reason, None, lambda t: "Failed · offline", lambda t: "Download")

        paused = message([queued], [failed], "offline")
        self.assertEqual((paused.tone, paused.detail, paused.task), ("warning", "offline", failed))
        failure = message([], [failed], "")
        self.assertEqual((failure.tone, failure.title, failure.detail), ("error", "Download failed", "offline"))
        self.assertIsNone(message([], [], "offline"))

    def test_failed_and_cancelled_transfers_do_not_count_as_success(self):
        activity = ui.Activity()
        tasks = [download(), download(2)]
        activity.changed(tasks)
        tasks[0]["state"] = "cancelled"
        tasks[1]["state"] = "failed"
        text, _, tone = activity.changed([])
        self.assertEqual(tone, "error")
        self.assertIn("0 added, 1 failed, 1 canceled", text)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.cloud = SimpleNamespace(identifier="test", books={}, writable=True, pending=False)
        self.app = Application()
        self.app.session.connected = True
        self.app.root = Mock()
        self.app.task_list = Mock()
        self.app.task_summary = Mock()
        self.app.jm_source = jm_source
        self.app.cloud = self.cloud
        self.app.catalog.readable = dict
        self.app.help_text.library_check_reason = lambda: ""
        self.app.selection.update_download_panel = Mock()
        self.app.tree = Mock()
        self.app.search_mode = Mock()
        self.app.browser.online_tab = lambda: False
        self.app.switch_pending = False
        self.app.catalog.comic_title = str
        self.app.catalog.result_of = lambda key: {}
        self.mock_r2_ui = patch_for_test(self, "jmfolio.desktop.selection.r2_ui", Mock())
        self.app.footer.say = Mock()
        self.tasks = self.app.tasks = Tasks(self.app)

        def run(task):
            self.tasks.running[task["kind"]] = task
            task["state"] = "running"

        self.tasks.run_download = self.tasks.run_cloud = self.tasks.run_verify = run

    def test_offline_download_and_check_wait_for_confirmation(self):
        self.app.session.connected = False
        self.app.session.request = Mock()
        self.assertEqual(self.tasks.download(["JM1"], "local"), 0)
        self.assertEqual(self.tasks.verify(["JM2"], local_only=True), 0)
        self.assertEqual(self.app.session.request.call_count, 2)
        self.assertFalse(self.tasks.rows)
        self.app.session.connected = True
        for request in self.app.session.request.call_args_list:
            request.args[2]()
        self.assertEqual(self.tasks.state("JM1"), "running")
        self.assertEqual(self.tasks.state("JM2", "verify"), "running")

    def test_offline_bulk_retry_asks_once_and_does_not_queue_before_connecting(self):
        self.app.session.connected = False
        self.app.session.request = Mock()
        for key in ("JM1", "JM2"):
            self.tasks.new("download", key)["state"] = "failed"
        self.tasks.retry_failed()
        self.app.session.request.assert_called_once()
        self.assertEqual(self.tasks.state("JM1"), "failed")
        self.assertEqual(self.tasks.state("JM2"), "failed")

    def test_immediate_refresh_on_download_retry_and_check_without_a_window(self):
        tasks = self.tasks
        self.assertEqual(tasks.download(["JM1", "JM1", "JM2"], "local"), 2)
        self.app.task_summary.set.assert_called_once()
        self.app.selection.update_download_panel.assert_called_once()
        self.assertEqual(tasks.state("JM1"), "running")
        self.assertEqual(self.app.progress.transfer_text(tasks.of("JM2")), "In download queue · No. 1")
        self.assertEqual(tasks.download(["JM2"], "local"), 0)
        tasks.paused = "offline"
        self.assertIn("offline", self.app.progress.transfer_text(tasks.of("JM2")))
        tasks.cancel(tasks.of("JM2"))
        tasks.retry(tasks.of("JM2"))
        self.assertEqual(tasks.state("JM2"), "waiting")
        tasks.verify(["JM3"])
        self.app.task_list.show.assert_not_called()
        self.assertGreater(self.app.task_list.refresh.call_count, 1)

    def test_mixed_selection_refreshes_once_and_skips_duplicates(self):
        self.cloud.books = {"JM1": {"editions": {"a": {}, "b": {}}}}
        self.app.catalog.selected_keys = lambda: ["JM1", "JM2", "JM3"]
        self.app.catalog.readable = lambda: {"JM3": True}
        self.mock_r2_ui.destination.return_value = "local"
        self.app.selection.download_selected()
        self.app.task_summary.set.assert_called_once()
        self.assertEqual([t["kind"] for t in self.tasks.rows.values()], ["cloud", "cloud", "download"])
        self.assertTrue(self.app.progress.transfer_pending("JM1"))
        self.app.selection.download_selected()
        self.assertEqual(len(self.tasks.rows), 3)
        self.app.task_list.show.assert_not_called()
        self.assertFalse(self.app.footer.say.call_args.kwargs["notice"])

    def test_filtered_tasks_relist_on_category_change_but_not_percentage_ticks(self):
        filters = {"JM1": ("Catalog only", "No file")}
        self.app.filter_rows = filters
        self.app.status_filter = Mock()
        self.app.sort_column = "added"
        self.app.catalog.refresh = Mock()
        self.app.search_mode.get.return_value = "library"
        self.app.status_filter.get.return_value = "Transfers"
        self.app.tree.exists.return_value = False
        self.tasks.download(["JM1"], "local")
        self.app.catalog.refresh.assert_called_once_with(announce=False)
        self.assertEqual(filters["JM1"][1], "Transfers")
        self.app.tree.exists.return_value = True
        task = self.tasks.of("JM1")
        task.update(report={"step": "pages", "pages": 8, "total": 10})
        self.app.progress.show_tasks()
        self.app.tree.set.assert_called_with("JM1", "Status", "Downloading · 80%")
        self.assertEqual(self.app.catalog.refresh.call_count, 1)
        task["state"] = "failed"
        self.app.progress.show_tasks()
        self.assertEqual(self.app.catalog.refresh.call_count, 2)
        self.app.status_filter.get.return_value = "Download failed"
        self.tasks.remove([task])
        self.assertEqual(filters["JM1"][1], "No file")
        self.assertEqual(self.app.catalog.refresh.call_count, 3)

    def test_disk_full_is_actionable_and_localized(self):
        for lang, words in (("zh", "磁盘空间不足"), ("en", "disk space")):
            i18n.set_language(lang)
            self.addCleanup(i18n.set_language, "en")
            self.assertIn(words, self.app.progress.failure_reason(OSError(errno.ENOSPC, "no space")))


class FooterWidgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        theme.start(self.root)
        self.root.geometry("400x80")
        self.open = Mock()
        self.strip = ui.TaskStrip(self.root, self.open, lambda t: "Working", lambda t: "Download")
        self.addCleanup(theme.listeners.remove, self.strip.draw)
        self.root.update()

    def test_only_a_click_opens_the_list_and_old_timers_cannot_hide_new_work(self):
        first, next_one = download(), download(2)
        self.strip.set("", {1: first}, "")
        self.root.update()
        self.assertTrue(self.strip.winfo_ismapped())
        self.open.assert_not_called()
        self.strip.event_generate("<Button-1>", x=40, y=30)
        self.open.assert_called_once_with(first)
        first["state"] = "done"
        self.strip.set("", {1: first}, "")
        timer = self.strip.timer
        self.assertEqual(self.strip.message.tone, "success")
        self.strip.set("", {1: first, 2: next_one}, "")
        self.assertNotIn(timer, self.root.tk.call("after", "info"))
        self.assertIs(self.strip.message.task, next_one)
        next_one["state"] = "failed"
        self.strip.set("", {2: next_one}, "")
        self.strip.expire()
        self.assertEqual(self.strip.message.tone, "error")
        self.strip.set("", {}, "")
        self.assertFalse(self.strip.winfo_manager())
        self.open.assert_called_once()

    def test_indeterminate_motion_stops_on_progress_or_deselection(self):
        bar = ui.ProgressBar(self.root)
        bar.pack()
        bar.show(download(report={"step": "packing"}))
        self.assertTrue(bar.busy)
        bar.show(download())
        self.assertFalse(bar.busy)
        self.assertEqual(bar["value"], 27)
        bar.show(download(report={"step": "details"}))
        bar.show(None)
        self.assertFalse(bar.busy)
        self.assertEqual(bar["value"], 0)


if __name__ == "__main__":
    unittest.main()
