"""Visible background work in the existing footer, without taking focus from the user."""
from collections import Counter
from dataclasses import dataclass
import time
import tkinter as tk
from tkinter import font as tkfont, ttk

from jmfolio.ui import dialogs
from jmfolio.ui import theme
from jmfolio.ui.card_view import clip
from jmfolio.i18n import tr


def transfer(task):
    return task["kind"] == "download" or task.get("save_to_device", False)


def byte_counts(amount, total):
    """Keep a small file or an unknown length from looking like 0.0 / 0.0 MiB."""
    for scale, unit in ((1 << 30, "GiB"), (1 << 20, "MiB"), (1 << 10, "KiB"), (1, "B")):
        if max(amount, total or 0) >= scale or scale == 1:
            received = f"{amount / scale:.1f}" if scale > 1 else str(amount)
            if total:
                size = f"{total / scale:.1f}" if scale > 1 else str(total)
                return f"{received} / {size} {unit}"
            return tr("{amount} transferred", amount=f"{received} {unit}")


def progress(task):
    """One snapshot of worker progress. None means the stage has no meaningful percentage."""
    report = task.get("report")
    if task["state"] != "running" or not report:
        return None
    if task["kind"] == "cloud":
        amount, total = report
    elif task["kind"] in ("download", "verify") and report["step"] in ("pages", "upload"):
        amount, total = report["bytes" if report["step"] == "upload" else "pages"], report["total"]
    else:
        return None
    if not total:
        return None
    return min(99, round(100 * amount / total)) if amount < total else 100


def with_percent(task, text):
    value = progress(task)
    return text if value is None else f"{text} · {value}%"


def reader_caption(task, ready):
    """The button doubles as a transfer status, even if the library window is behind the reader."""
    if task:
        state = task["state"]
        if state == "waiting":
            return tr("Waiting to download"), "warning"
        if state == "cancelling":
            return tr("Canceling…"), "warning"
        if state == "running":
            report = task.get("report")
            if task["kind"] == "cloud":
                return with_percent(task, tr("Saving…")), "transfer"
            if report and report["step"] == "packing":
                return tr("Packing the pages…"), "transfer"
            if report and report["step"] == "upload":
                return with_percent(task, tr("Uploading…")), "transfer"
            value = progress(task)
            return (tr("Downloading · {value}%", value=value) if value is not None else tr("Downloading…")), "transfer"
        if state == "failed" and (not ready or task.get("local_saved")):
            return (tr("Upload failed · Retry") if task.get("local_saved") else tr("Download failed · Retry")), "error"
    if ready:
        return tr("In library"), "success"
    return tr("Download to library"), ""


class ProgressBar(ttk.Progressbar):
    """A busy indicator until the page or byte count is known. Never animate a hidden bar."""
    def __init__(self, parent):
        super().__init__(parent, style="Transfer.Horizontal.TProgressbar", length=1)
        self.busy = False
        self.bind("<Unmap>", lambda _: self.stop_motion())
        self.bind("<Destroy>", lambda _: self.stop_motion())

    def stop_motion(self):
        if self.busy:
            self.stop()
            self.busy = False

    def show(self, task):
        value = progress(task) if task else None
        busy = bool(task and task["state"] == "running" and value is None)
        if not busy:
            self.stop_motion()
            self.configure(mode="determinate", value=value or 0)
        elif not self.busy:
            self.configure(mode="indeterminate", value=0)
            self.start(35)
            self.busy = True


@dataclass(frozen=True)
class Message:
    task: dict
    title: str
    detail: str
    tone: str
    value: int | None = None
    counts: str = ""


class Activity:
    """Group overlapping JM downloads and R2 saves, independently of other long-running checks."""
    def __init__(self):
        self.previous = {}
        self.batch = {}

    def changed(self, active):
        """Return a short acknowledgment on enqueue and a single outcome when the batch ends."""
        current = {t["id"]: t for t in active}
        added = [t for i, t in current.items() if i not in self.previous]
        ended = [t for i, t in self.previous.items() if i not in current]
        self.previous = current
        # JM retries replace a comic's row. Cloud retries reuse a row, and different editions
        # of the same comic must remain distinct. Count each final result only once.
        for task in added:
            if transfer(task):
                identity = task["key"] if task["kind"] == "download" else task["id"]
                self.batch[identity] = task
        if self.batch and not any(transfer(t) for t in active):
            totals = Counter(t["state"] for t in self.batch.values())
            self.batch.clear()
            last = next(t for t in reversed(ended) if transfer(t))
            if totals["cancelled"] == 1 and sum(totals.values()) == 1:
                return tr("Download canceled"), last, "warning"
            if totals["failed"] or totals["cancelled"]:
                outcome = tr("Downloads finished: {added} added, {failed} failed, {cancelled} canceled",
                             added=totals["done"], failed=totals["failed"], cancelled=totals["cancelled"])
                return outcome, last, "error" if totals["failed"] else "warning"
            return (tr("Download complete · Added to library") if totals["done"] == 1 else
                    tr("{count} downloads complete", count=totals["done"])), last, "success"
        if added:
            downloads = [t for t in added if transfer(t)]
            if downloads:
                return (tr("Added to download queue") if len(downloads) == 1 else
                        tr("{count} downloads queued", count=len(downloads))), downloads[-1], "transfer"
            return tr("Task started"), added[-1], "transfer"
        if ended and not active:
            last = ended[-1]
            if last["state"] == "done":
                return tr("Succeeded"), last, "success"
            if last["state"] == "cancelled":
                return tr("Canceled"), last, "warning"
        return None


def describe(active, failed, paused, notice, status, operation):
    """Keep the live page count visible even when a different comic just joined the queue."""
    def name(task):
        return task.get("title") or task.get("key") or operation(task)

    waiting = sum(t["state"] == "waiting" for t in active)
    running = len(active) - waiting
    counts = " · ".join(text for text in (
        tr("{count} running", count=running) if running > 1 else "",
        tr("{count} waiting", count=waiting) if waiting else "",
        tr("{count} failed", count=len(failed)) if failed else "") if text)
    held = next((t for t in active if t["state"] == "waiting" and t["kind"] in ("download", "verify")
                 and not t.get("screenshots only")), None)
    if paused and held:
        return Message(failed[-1] if failed else held, tr("Queue paused"), paused, "warning", counts=counts)
    if active:
        task = min(active, key=lambda t: (t["state"] != "running", not transfer(t), t["state"] == "waiting"))
        label = operation(task)
        words = status(task)
        report = task.get("report")
        if (task["kind"] == "download" and task["state"] == "running" and report and
                report["step"] == "pages" and report["total"] and report["pages"]):
            title = tr("Downloading · {pages}/{total} pages", pages=report["pages"], total=report["total"])
        else:
            title = label if label == words else f"{label} · {words}"
        detail = name(task)
        if notice:
            text, recent, _ = notice
            if recent["state"] in ("waiting", "running") or notice[2] != "transfer":
                if recent is not task or len(active) > 1:
                    title += " · " + name(task)
                detail = f"{text} · {name(recent)}"
        return Message(task, title, detail, "transfer", progress(task), counts)
    if failed:
        task = failed[-1]
        title = tr("Download failed") if transfer(task) else operation(task)
        return Message(task, title, status(task).removeprefix(tr("Failed") + " · "), "error", counts=counts)
    if notice and notice[2] != "transfer":
        text, task, tone = notice
        detail = name(task) if transfer(task) else f"{operation(task)} · {name(task)}"
        return Message(task, text, detail, tone)
    return None


class FooterTip(dialogs.Tooltip):
    def place(self):
        # A maximized main window has no space below its footer.
        self.window.update_idletasks()
        x, y = self.widget.winfo_rootx(), self.widget.winfo_rooty()
        left, top, right, _ = dialogs.screen_at(self.widget, x, y)
        return max(left, min(x, right - self.window.winfo_reqwidth())), max(top, y - self.window.winfo_reqheight() - 4)


class TaskStrip(tk.Canvas):
    """A single click target. It occupies the status label's space, so the book grid stays still."""
    def __init__(self, parent, open_task, status, operation):
        super().__init__(parent, bd=0, highlightthickness=0, cursor="hand2", takefocus=True)
        self.open_task, self.status, self.operation = open_task, status, operation
        self.font = tkfont.nametofont("TkDefaultFont")
        self.bold = self.font.copy()
        self.bold.configure(weight="bold")
        self.activity = Activity()
        self.message = self.notice = self.timer = None
        self.summary = ""
        self.active, self.failed, self.paused = [], [], ""
        self.tip = FooterTip(self, self.hint)
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.bind(event, self.open)
        for event in ("<Configure>", "<FocusIn>", "<FocusOut>", "<Enter>", "<Leave>"):
            self.bind(event, self.draw, add="+")
        theme.listeners.append(self.draw)

    def open(self, _=None):
        if self.message:
            self.open_task(self.message.task)
        return "break"

    def hint(self):
        if not self.message:
            return ""
        task = self.message.task
        name = " · ".join(s for s in (task.get("key"), task.get("title")) if s)
        return "\n".join(filter(None, (name, with_percent(task, self.status(task)), self.summary,
                                      self.paused, tr("Open the task list."))))

    def set(self, summary, rows, paused):
        self.summary = summary
        self.active = [t for t in rows.values() if t["state"] in ("running", "waiting", "cancelling")]
        self.failed = [t for t in rows.values() if t["state"] == "failed"]
        self.paused = paused
        notice = self.activity.changed(self.active)
        if self.notice and self.notice[1]["id"] not in rows:
            self.notice = None
        if notice:
            self.notice = notice
            if self.timer is not None:
                self.after_cancel(self.timer)
            self.timer = self.after(2000 if notice[2] == "transfer" else 3000, self.expire)
        self.refresh()

    def expire(self):
        self.notice = self.timer = None
        self.refresh()

    def refresh(self):
        self.message = describe(self.active, self.failed, self.paused, self.notice, self.status, self.operation)
        if self.message is None:
            self.tip.hide()
            self.place_forget()
        else:
            if not self.winfo_manager():
                self.place(x=0, y=0, relwidth=1, relheight=1)
            self.draw()

    def draw(self, _=None):
        m = self.message
        if m is None:
            return
        w, h = self.winfo_width(), self.winfo_height()
        pad, line = theme.px(10), theme.px(4)
        if w < 2 * pad:
            return
        self.delete("all")
        self.configure(background=theme.color("card_selected" if m.tone == "transfer" else "window"))
        color = theme.color(m.tone)
        y1, y2 = (h - line) * .27, (h - line) * .73
        right = w - pad
        action = tr("View tasks") + " ›"
        if w < theme.px(320):
            action = "›"
        self.create_text(right, y1, anchor="e", text=action, font=self.bold, fill=color)
        right -= self.bold.measure(action) + pad
        if m.value is not None:
            percent = f"{m.value}%"
            self.create_text(right, y1, anchor="e", text=percent, font=self.bold, fill=color)
            right -= self.bold.measure(percent) + pad
        self.create_text(pad, y1, anchor="w", font=self.bold, fill=color,
                         text=clip(m.title.replace("\n", " "), self.bold, right - pad))
        right = w - pad
        if m.counts:
            counts = clip(m.counts, self.bold, w - 2 * pad)
            self.create_text(right, y2, anchor="e", text=counts, font=self.bold,
                             fill=theme.color("error" if self.failed else "strong"))
            right -= self.bold.measure(counts) + pad
        if right > pad * 2:
            self.create_text(pad, y2, anchor="w", fill=theme.color("strong"), font=self.font,
                             text=clip(m.detail.replace("\n", " "), self.font, right - pad))
        self.create_rectangle(0, 0, line, h, fill=color, width=0)
        if m.tone == "transfer":
            self.create_rectangle(0, h - line, w, h, fill=theme.color("track"), width=0)
            if m.value is not None:
                a, b = 0, w * m.value / 100
            else:
                # A moving segment identifies work whose total is unknown, including packing.
                a = (1 - abs(time.monotonic() % 3 - 1.5) / 1.5) * .72 * w
                b = a + .28 * w
            self.create_rectangle(a, h - line, b, h, fill=color, width=0)
        if str(self.tk.call("focus")) == str(self):
            self.create_rectangle(1, 1, w - 1, h - 1, outline=color)
