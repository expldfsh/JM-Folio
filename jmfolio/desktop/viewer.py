"""Reading window, page navigation, zoom and prefetch."""

import time
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from jmfolio.desktop.constants import SWIPE_PAGE
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.startup import fit_window
from jmfolio.desktop.volumes import CloudVolume
from jmfolio.i18n import tr
from jmfolio.library.library_files import track_edition
from jmfolio.library.listing_ocr import clean_title
from jmfolio.ui import dialogs, task_feedback, theme
from jmfolio.ui.continuous_reader import ContinuousReader


def bind_reader_keys(window, inputs, turn, first, last, screen):
    """Arrows move by comic page in both modes. Leave navigation within an input to Tk."""
    def bind(key, action):
        window.bind(key, lambda event: None if event.widget in inputs else action())

    for key in ("<Left>", "<Up>"):
        bind(key, lambda: turn(-1))
    for key in ("<Right>", "<Down>"):
        bind(key, lambda: turn(1))
    bind("<Home>", first)
    bind("<End>", last)
    bind("<Prior>", lambda: screen(-1))
    bind("<Next>", lambda: screen(1))


class ReaderWindow(Controller):
    def open_reader(self, volume):
        """Open the reading window on volume, a LibraryVolume or an OnlineVolume."""
        app = self.app
        pos = volume.start
        win = dialogs.Window(app.root)
        app.readers[volume.id] = win
        # Upright like a page; a screen that is not as tall gets its own height.
        fit_window(win, 1050, 1680)
        win.title(volume.title)
        palette = ttk.Style(win)
        palette.configure("Reader.TFrame", background=theme.color("reader"))
        palette.configure("Reader.TLabel", background=theme.color("reader"), foreground=theme.color("reader_text"))
        palette.configure("ReaderHint.TLabel", background=theme.color("reader"), foreground=theme.color("error"))
        palette.configure(
            "Reader.TRadiobutton",
            background=theme.color("reader"),
            foreground=theme.color("reader_choice"),
            padding=3,
        )
        palette.configure("Reader.TButton", padding=(9, 4))
        bar = ttk.Frame(win, style="Reader.TFrame", padding=(12, 7))
        bar.pack(fill="x")
        # A row of its own for a comic that has chapters: choose one, step through them, go to a page of one.
        sections = volume.chapters()
        divided = len(sections) > 1
        chapter_bar = ttk.Frame(win, style="Reader.TFrame", padding=(12, 0, 12, 7))
        if divided:
            chapter_bar.pack(fill="x")
        tools_bar = ttk.Frame(win, style="Reader.TFrame", padding=(12, 4, 12, 8))
        tools_bar.pack(fill="x")
        win.minsize(min(650, app.root.winfo_screenwidth() - 30), 320)
        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        viewport = tk.Canvas(frame, bg="#151b1b", highlightthickness=0, yscrollincrement=1)
        viewport.grid(row=0, column=0, sticky="nsew")
        mode = tk.StringVar(master=win, value="single")
        active = {}
        render_job = None
        poll_job = None
        photo = None
        wheel_remainder = 0
        swipe = {"total": 0, "last": 0.0, "done": False}
        levels = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5)
        zoom = 1.0
        fullscreen = False
        press_point = None
        dragged = False
        retried = False
        watch_job = None
        # A chapter chosen while reading online whose first page is not known yet (see go_to_chapter).
        awaited = None

        def typing(box):
            try:
                return win.focus_get() is box
            except (KeyError, tk.TclError):
                return False

        def typing_page():
            return typing(page_entry)

        def chapter_of(page):
            """The chapter page is in as (its number from 0, its first page, its number of pages), or None."""
            for number, (_, first, count) in enumerate(sections):
                if first is not None and count is not None and first <= page < first + count:
                    return number, first, count
            return None

        def update_controls():
            # Leave the page box alone while the user is typing a page number into it.
            if not typing_page():
                page_entry.delete(0, "end")
                page_entry.insert(0, str(pos + 1))
            for button in (first_button, previous):
                button.configure(state="normal" if pos else "disabled")
            for button in (following, last_button):
                button.configure(state="normal" if pos + 1 < volume.total else "disabled")
            if not divided:
                return
            here = chapter_of(pos)
            if here is not None and awaited is None:
                number, first, count = here
                if chapter_box.current() != number:
                    chapter_box.current(number)
                if not typing(chapter_entry):
                    chapter_entry.delete(0, "end")
                    chapter_entry.insert(0, str(pos - first + 1))
                chapter_total.configure(text=f"/ {count}")
            previous_chapter.configure(state="normal" if here is not None and here[0] else "disabled")
            next_chapter.configure(
                state="normal" if here is not None and here[0] + 1 < len(sections) else "disabled"
            )

        def fill_chapters():
            """The chapters in the box, each with its number of pages once that is known."""
            nonlocal sections
            sections = volume.chapters()
            names = [
                name if count is None else tr("{chapter} · {pages} pages", chapter=name, pages=count)
                for name, _, count in sections
            ]
            if names != getattr(chapter_box, "names", None):
                # The box goes on showing the chapter it showed, under its new name.
                chosen = chapter_box.current()
                chapter_box.configure(values=names)
                chapter_box.names = names
                if chosen >= 0:
                    chapter_box.current(chosen)

        def go_to_chapter(number):
            """Go to the first page of chapter number, counted from 0. Read online, the chapters before it have to
            be counted first, because the pages are numbered through the whole comic: the reader says so and goes
            there once they are."""
            nonlocal awaited
            number = max(0, min(number, len(sections) - 1))
            _, first, count = sections[number]
            if first is None or count is None:
                awaited = number
                chapter_box.current(number)
                counted = sum(1 for _, _, pages in sections if pages is not None)
                chapter_hint.configure(
                    text=tr(
                        "Counting the pages of the chapters before it: {done} of {needed}…",
                        done=counted,
                        needed=number + 1,
                    )
                )
                return "break"
            awaited = None
            chapter_hint.configure(text="")
            viewport.focus_set()
            show(first)
            return "break"

        def step_chapter(amount):
            here = chapter_of(pos)
            return go_to_chapter(here[0] + amount) if here is not None else "break"

        def go_to_chapter_page(_=None):
            """Enter in the box of the page within the chapter."""
            here = chapter_of(pos)
            if here is None:
                return "break"
            _, first, count = here
            text = chapter_entry.get().strip()
            if not text.isdigit() or not 1 <= int(text) <= count:
                chapter_hint.configure(text=tr("Enter a page from 1 to {total}", total=count))
                win.after(
                    3000,
                    lambda: chapter_hint.winfo_exists() and awaited is None and chapter_hint.configure(text=""),
                )
                chapter_entry.selection_range(0, "end")
                return "break"
            chapter_hint.configure(text="")
            viewport.focus_set()
            show(first + int(text) - 1)
            return "break"

        def leave_chapter_box(_=None):
            update_controls()
            viewport.focus_set()
            return "break"

        def continuous_position(page):
            nonlocal pos
            pos = page
            update_controls()
            volume.moved(pos)

        continuous = ContinuousReader(
            viewport,
            win,
            volume.total,
            lambda index, size: volume.page(index, size, True),
            continuous_position,
        )
        if volume.online:
            # A page that did not come says why, and a click on it tries again.
            continuous.retry = volume.retry
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=continuous.scroll_to)
        viewport.configure(yscrollcommand=scrollbar.set)

        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=viewport.xview)
        viewport.configure(xscrollcommand=horizontal.set)

        def set_zoom(value):
            nonlocal zoom
            zoom = value
            zoom_label.configure(text=f"{zoom:.0%}")
            smaller.configure(state="disabled" if zoom == levels[0] else "normal")
            larger.configure(state="disabled" if zoom == levels[-1] else "normal")
            if zoom > 1:
                horizontal.grid(row=1, column=0, sticky="ew")
            else:
                horizontal.grid_remove()
            continuous.set_zoom(zoom)
            if not continuous.enabled:
                show(pos)
            return "break"

        def zoom_step(step):
            return set_zoom(levels[max(0, min(len(levels) - 1, levels.index(zoom) + step))])

        def toggle_fullscreen():
            nonlocal fullscreen
            fullscreen = not fullscreen
            win.attributes("-fullscreen", fullscreen)
            screen_button.configure(text=tr("Exit full screen") if fullscreen else tr("Full screen"))
            return "break"

        def stop_single():
            nonlocal poll_job, photo
            if poll_job is not None:
                win.after_cancel(poll_job)
                poll_job = None
            for future in active.values():
                future.cancel()
            active.clear()
            photo = None
            viewport.delete("all")

        def show(number):
            nonlocal pos, poll_job, photo
            number = max(0, min(number, volume.total - 1))
            if continuous.enabled:
                continuous.goto(number)
                continuous_position(number)
                return
            if poll_job is not None:
                win.after_cancel(poll_job)
                poll_job = None
            pos = number
            volume.moved(pos)
            size = (max(viewport.winfo_width() - 12, 1), max(viewport.winfo_height() - 12, 1))
            if min(size) < 10:
                return
            size = tuple(min(3600, max(1, round(d * zoom))) for d in size)
            # The next pages are made ready too. Online only their files are fetched ahead, by the volume.
            wanted = [(i, size) for i in range(pos, min(pos + (1 if volume.online else 3), volume.total))]
            for item in list(active):
                if item not in wanted:
                    active.pop(item).cancel()
            for item in wanted:
                if item not in active:
                    index, dimensions = item
                    active[item] = volume.page(index, dimensions, False)
            future = active[wanted[0]]
            update_controls()
            viewport.delete("all")
            center = (viewport.winfo_width() // 2, viewport.winfo_height() // 2)
            viewport.create_text(*center, text=tr("Loading page {page}…", page=pos + 1), fill="#e4e6e6")

            def display():
                nonlocal poll_job, photo
                poll_job = None
                if not future.done():
                    poll_job = win.after(30, display)
                    return
                viewport.delete("all")
                try:
                    image = future.result()
                    photo = ImageTk.PhotoImage(image, master=win)
                    width = max(viewport.winfo_width(), image.width + 12)
                    height = max(viewport.winfo_height(), image.height + 12)
                    viewport.configure(scrollregion=(0, 0, width, height))
                    viewport.create_image(width // 2, height // 2, image=photo)
                    viewport.xview_moveto(max(0, (width - viewport.winfo_width()) / (2 * width)))
                    viewport.yview_moveto(0)
                except Exception as error:
                    words = tr("Page could not open\n{error}", error=error)
                    if volume.online:
                        words += "\n\n" + tr("Click here to try again")
                    viewport.create_text(
                        *center,
                        text=words,
                        fill="#f2e3e3",
                        width=max(size[0] - 40, 100),
                        justify="center",
                        tags=("retry",) if volume.online else (),
                    )

            display()

        def retry_page(_=None):
            """A click on a page that did not come: fetch it again."""
            nonlocal retried
            retried = True
            volume.retry(pos)
            for item in [item for item in active if item[0] == pos]:
                del active[item]
            show(pos)

        viewport.tag_bind("retry", "<ButtonRelease-1>", retry_page)

        def pages_changed():
            """More pages of an online comic are known."""
            total_label.configure(text=total_text())
            if divided:
                fill_chapters()
            update_controls()
            continuous.set_page_count(volume.total)

        def total_text():
            # While chapters are still being counted, more pages will come.
            return f"/ {volume.total}" + ("" if volume.complete else "…")

        def watch():
            """Now and then, for a comic read online: more pages, the state of its download, a problem."""
            nonlocal watch_job
            if volume.poll():
                pages_changed()
            if awaited is not None:
                # Goes there when the chapters before it are counted, and says how far the counting is until then.
                go_to_chapter(awaited)
            task = app.progress.library_transfer(volume.key)
            ready = app.catalog.readable().get(volume.key) or (
                task
                and task["state"] == "done"
                and task.get("destination") == "cloud"
                and task.get("target") == app.cloud.identifier
                and app.cloud.books.get(volume.key, {}).get("editions")
            )
            caption, role = task_feedback.reader_caption(task, ready)
            disabled = app.switch_pending or app.tasks.stopping or role not in ("", "error")
            download_button.configure(
                text=caption,
                state="disabled" if disabled else "normal",
                style=f"{role}.Reader.TButton" if role else "Reader.TButton",
            )
            online_note.configure(
                text=tr("Reading online")
                if role or app.catalog.in_library(volume.key)
                else tr("Reading online · not in your library")
            )
            if volume.problem and not volume.complete:
                page_hint.configure(
                    text=tr(
                        "The later chapters could not be counted: {reason} Click here to try again.",
                        reason=volume.problem,
                    )
                )
            elif page_hint.cget("text") and not typing_page() and volume.counting:
                page_hint.configure(text="")
            watch_job = win.after(300, watch)

        def resized(_):
            nonlocal render_job
            if render_job is not None:
                win.after_cancel(render_job)

            def refit():
                nonlocal render_job
                render_job = None
                if continuous.enabled:
                    continuous.resize(viewport.winfo_width(), viewport.winfo_height())
                else:
                    show(pos)

            render_job = win.after(140, refit)

        def change_mode():
            nonlocal wheel_remainder
            want_continuous = mode.get() == "continuous"
            if want_continuous == continuous.enabled:
                viewport.focus_set()
                return
            wheel_remainder = 0
            if want_continuous:
                stop_single()
                scrollbar.grid(row=0, column=1, sticky="ns")
                continuous.start(pos)
                viewport.xview_moveto(
                    max(0, (continuous.strip_width - continuous.width) / (2 * continuous.strip_width))
                )
            else:
                continuous_position(continuous.position())
                continuous.stop()
                scrollbar.grid_remove()
                viewport.configure(scrollregion=(0, 0, viewport.winfo_width(), viewport.winfo_height()))
                viewport.yview_moveto(0)
                show(pos)
            viewport.focus_set()

        def close():
            if render_job is not None:
                win.after_cancel(render_job)
            if continuous.enabled:
                continuous_position(continuous.position())
                continuous.stop()
            stop_single()
            if watch_job is not None:
                win.after_cancel(watch_job)
            app.readers.pop(volume.id, None)
            win.destroy()
            volume.closed()

        # Lets a restart close the reader the same way, saving the last position. The rest is for automated checks.
        win.close_reader = close
        win.show_page, win.page, win.continuous = show, lambda: pos, continuous
        win.go_to_chapter, win.chapters = go_to_chapter, lambda: sections

        def turn(amount):
            number = max(0, min(pos + amount, volume.total - 1))
            if number != pos:
                show(number)
            return "break"

        def start_pan(event):
            nonlocal press_point, dragged
            press_point = (event.x, event.y)
            dragged = False
            viewport.scan_mark(event.x, event.y)

        def pan(event):
            nonlocal dragged
            if not press_point or (zoom <= 1 and not continuous.enabled):
                return
            if max(abs(event.x - press_point[0]), abs(event.y - press_point[1])) >= 5:
                dragged = True
            if dragged:
                viewport.scan_dragto(event.x, event.y, gain=1)
                if continuous.enabled:
                    continuous.schedule()

        def click_page_side(event):
            nonlocal press_point, retried
            press_point = None
            if retried:
                # The click was on a page that did not come, and tried it again.
                retried = False
                return
            if continuous.enabled or dragged:
                return
            return turn(-1 if event.x < viewport.winfo_width() / 2 else 1)

        def wheel_page(event):
            nonlocal wheel_remainder
            if not event.delta:
                return "break"
            # Tk 9 reports 120 per wheel notch on every system. Tk 8.6 on macOS reports
            # single steps, so each of its events counts as one notch there.
            legacy_aqua = app.WINDOWING == "aqua" and tk.TkVersion < 9
            if continuous.enabled:
                return scroll_strip(round(-event.delta * (16 if legacy_aqua else 1.2)))
            delta = (120 if event.delta > 0 else -120) if legacy_aqua else event.delta
            if wheel_remainder * delta < 0:
                wheel_remainder = 0
            # Precise wheels send parts of a notch; a page turns once they add up to one.
            wheel_remainder += delta
            steps, remainder = divmod(abs(wheel_remainder), 120)
            direction = 1 if wheel_remainder >= 0 else -1
            wheel_remainder = direction * remainder
            return turn(-direction * steps)

        def touchpad_scroll(event):
            # Tk 9 packs the horizontal and vertical touchpad movement into %D.
            try:
                dx, dy = (
                    int(value) for value in win.tk.splitlist(win.tk.call("tk::PreciseScrollDeltas", event.delta))
                )
            except (tk.TclError, ValueError):
                return "break"
            scale = float(win.tk.call("tk", "scaling")) * 0.75  # the factor Tk's own widgets use
            if dx:
                pan_horizontally(round(-dx * scale))
            if not dy:
                return "break"
            if continuous.enabled:
                return scroll_strip(round(-dy * scale))
            # Single page: one swipe turns one page and the rest of it, including its
            # momentum, is ignored. A short pause starts a new swipe.
            now = time.monotonic()
            if now - swipe["last"] > 0.3:
                swipe.update(total=0, done=False)
            swipe["last"] = now
            if swipe["done"]:
                return "break"
            swipe["total"] += dy
            if abs(swipe["total"]) < SWIPE_PAGE:
                return "break"
            swipe["done"] = True
            return turn(-1 if swipe["total"] > 0 else 1)

        def pan_horizontally(pixels):
            first, last = viewport.xview()
            region = [float(value) for value in viewport.tk.splitlist(viewport.cget("scrollregion"))]
            if last - first >= 1 or len(region) != 4 or region[2] <= region[0]:
                return
            viewport.xview_moveto(max(0.0, first + pixels / (region[2] - region[0])))
            if continuous.enabled:
                continuous.schedule()

        def scroll_strip(pixels):
            continuous.scroll(pixels)
            return "break"

        def finish_book():
            if continuous.enabled:
                continuous.scroll_to("moveto", 1)
            else:
                show(volume.total - 1)
            return "break"

        def go_to_typed_page(_=None):
            text = page_entry.get().strip()
            if not text.isdigit() or not 1 <= int(text) <= volume.total:
                # Say what is valid and stay on the page being read.
                page_hint.configure(text=tr("Enter a page from 1 to {total}", total=volume.total))
                win.after(3000, lambda: page_hint.winfo_exists() and page_hint.configure(text=""))
                page_entry.selection_range(0, "end")
                return "break"
            page_hint.configure(text="")
            viewport.focus_set()
            show(int(text) - 1)
            return "break"

        def restore_page(_=None):
            page_entry.delete(0, "end")
            page_entry.insert(0, str(pos + 1))

        def leave_page_box(_=None):
            restore_page()
            viewport.focus_set()
            return "break"

        first_button = ttk.Button(bar, text=tr("First"), command=lambda: show(0))
        previous = ttk.Button(bar, text=tr("Previous"), command=lambda: turn(-1))
        page_entry = ttk.Entry(bar, width=5, justify="center")
        total_label = ttk.Label(bar, style="Reader.TLabel", text=total_text())
        following = ttk.Button(bar, text=tr("Next"), command=lambda: turn(1))
        # In continuous reading this goes to the top of the last page, so a long page is read from its start.
        last_button = ttk.Button(bar, text=tr("Last"), command=lambda: show(volume.total - 1))
        for button in (first_button, previous):
            hint(button, why=lambda: tr("This is the first page."))
        for button in (following, last_button):
            hint(button, why=lambda: tr("This is the last page."))
        for widget in (first_button, previous, page_entry, total_label, following, last_button):
            widget.pack(side="left", padx=3)
        page_hint = ttk.Label(bar, style="ReaderHint.TLabel")
        page_hint.pack(side="left", padx=6)
        for key_event in ("<Return>", "<KP_Enter>"):
            page_entry.bind(key_event, go_to_typed_page)
        page_entry.bind("<Escape>", leave_page_box)
        page_entry.bind("<FocusIn>", lambda _: page_entry.after_idle(lambda: page_entry.selection_range(0, "end")))
        page_entry.bind("<FocusOut>", restore_page)
        ttk.Radiobutton(
            bar,
            style="Reader.TRadiobutton",
            text=tr("Single page"),
            variable=mode,
            value="single",
            command=change_mode,
        ).pack(side="left", padx=(14, 3))
        ttk.Radiobutton(
            bar,
            style="Reader.TRadiobutton",
            text=tr("Scroll"),
            variable=mode,
            value="continuous",
            command=change_mode,
        ).pack(side="left", padx=3)
        page_boxes = [page_entry]
        if divided:
            ttk.Label(chapter_bar, style="Reader.TLabel", text=tr("Chapter:")).pack(side="left", padx=(3, 6))
            chapter_box = ttk.Combobox(chapter_bar, state="readonly", width=34)
            chapter_box.pack(side="left")
            chapter_box.bind("<<ComboboxSelected>>", lambda _: go_to_chapter(chapter_box.current()))
            # The wheel turns pages in this window; over the box it would step through the chapters as well.
            chapter_box.bind("<MouseWheel>", lambda _: "break")
            hint(chapter_box, tr("Go to the first page of a chapter."))
            previous_chapter = ttk.Button(
                chapter_bar, style="Reader.TButton", text=tr("Previous chapter"), command=lambda: step_chapter(-1)
            )
            next_chapter = ttk.Button(
                chapter_bar, style="Reader.TButton", text=tr("Next chapter"), command=lambda: step_chapter(1)
            )
            previous_chapter.pack(side="left", padx=(8, 3))
            next_chapter.pack(side="left", padx=3)
            hint(previous_chapter, why=lambda: tr("This is the first chapter."))
            hint(next_chapter, why=lambda: tr("This is the last chapter."))
            ttk.Label(chapter_bar, style="Reader.TLabel", text=tr("Page in this chapter:")).pack(
                side="left", padx=(14, 6)
            )
            chapter_entry = ttk.Entry(chapter_bar, width=5, justify="center")
            chapter_entry.pack(side="left")
            chapter_total = ttk.Label(chapter_bar, style="Reader.TLabel")
            chapter_total.pack(side="left", padx=3)
            chapter_hint = ttk.Label(chapter_bar, style="ReaderHint.TLabel")
            chapter_hint.pack(side="left", padx=6)
            for key_event in ("<Return>", "<KP_Enter>"):
                chapter_entry.bind(key_event, go_to_chapter_page)
            chapter_entry.bind("<Escape>", leave_chapter_box)
            chapter_entry.bind(
                "<FocusIn>", lambda _: chapter_entry.after_idle(lambda: chapter_entry.selection_range(0, "end"))
            )
            chapter_entry.bind("<FocusOut>", lambda _: update_controls())
            page_boxes.extend((chapter_entry, chapter_box))
            fill_chapters()
        ttk.Label(tools_bar, style="Reader.TLabel", text=tr("Zoom")).pack(side="left", padx=(0, 8))
        smaller = ttk.Button(tools_bar, style="Reader.TButton", text="−", width=3, command=lambda: zoom_step(-1))
        smaller.pack(side="left")
        zoom_label = ttk.Label(tools_bar, style="Reader.TLabel", text="100%", width=6, anchor="center")
        zoom_label.pack(side="left")
        larger = ttk.Button(tools_bar, style="Reader.TButton", text="+", width=3, command=lambda: zoom_step(1))
        hint(smaller, why=lambda: tr("The page cannot get smaller than this."))
        hint(larger, why=lambda: tr("The page cannot get larger than this."))
        larger.pack(side="left")
        ttk.Button(
            tools_bar, style="Reader.TButton", text=tr("Fit to window"), command=lambda: set_zoom(1.0)
        ).pack(side="left", padx=8)
        screen_button = ttk.Button(
            tools_bar, style="Reader.TButton", text=tr("Full screen"), command=toggle_fullscreen
        )
        screen_button.pack(side="right")

        def comments_title():
            title = app.catalog.comic_title(volume.key)
            if not title and volume.online:
                title = volume.reading.details.get("title", "")
                title = clean_title(title) or title
            return title

        comments_button = ttk.Button(
            tools_bar,
            style="Reader.TButton",
            text=tr("Comments"),
            command=lambda: app.selection.show_comments(volume.key[2:], comments_title()),
        )
        comments_button.pack(side="right", padx=(8, 0))
        hint(comments_button)
        if isinstance(volume, CloudVolume):

            def keep_cloud_volume():
                if volume.fingerprint not in app.availability["hashes"].get(volume.key, set()):
                    app.imports.apply_import(
                        volume.path,
                        (volume.names, volume.fingerprint),
                        confirmed=volume.key,
                        details=volume.metadata,
                    )
                    if volume.manifest:
                        with app.db:
                            track_edition(app.db, volume.key, volume.fingerprint, volume.manifest)
                    app.catalog.refresh(announce=False)
                keep.configure(state="disabled", text=tr("In library"), style="success.Reader.TButton")

            keep = ttk.Button(
                tools_bar, style="Reader.TButton", text=tr("Save to this device"), command=keep_cloud_volume
            )
            keep.pack(side="right", padx=(8, 8))
        if volume.online:

            def download_from_reader():
                task = app.progress.library_transfer(volume.key)
                if task and task["state"] == "failed":
                    app.tasks.retry(task)
                elif not app.progress.transfer_pending(volume.key):
                    app.tasks.download([volume.key])
                if watch_job is not None:
                    win.after_cancel(watch_job)
                watch()

            # Reserve the retry label's full width even while the button has a shorter caption.
            # A narrow reader wraps once on resize, never on page progress.
            tools = tools_bar.pack_slaves()
            online_tools = ttk.Frame(tools_bar, style="Reader.TFrame")
            download_button = ttk.Button(
                online_tools,
                style="Reader.TButton",
                text=tr("Download failed · Retry"),
                command=download_from_reader,
            )
            download_button.pack(side="right", padx=(8, 8))
            online_note = ttk.Label(online_tools, style="Reader.TLabel")
            online_note.pack(side="right")
            minimum = (
                sum(widget.winfo_reqwidth() for widget in tools) + download_button.winfo_reqwidth() + theme.px(96)
            )

            def arrange_download(event):
                narrow = event.width < minimum
                side = "bottom" if narrow else "right"
                if online_tools.winfo_manager() and online_tools.pack_info()["side"] == side:
                    return
                online_tools.pack_forget()
                if narrow:
                    online_tools.pack(side="bottom", fill="x", before=tools[0], pady=(theme.px(4), 0))
                else:
                    online_tools.pack(side="right")

            tools_bar.bind("<Configure>", arrange_download, add="+")
            page_hint.bind("<Button-1>", lambda _: volume.count() if volume.problem else None)
            watch()
        for key_event in ("plus", "equal", "KP_Add"):
            win.bind(f"<{app.MOD}-{key_event}>", lambda _: zoom_step(1))
        for key_event in ("minus", "KP_Subtract"):
            win.bind(f"<{app.MOD}-{key_event}>", lambda _: zoom_step(-1))
        win.bind(f"<{app.MOD}-0>", lambda _: set_zoom(1.0))
        win.bind(f"<{app.MOD}-MouseWheel>", lambda e: zoom_step(1 if e.delta > 0 else -1))
        win.bind("<F11>", lambda _: toggle_fullscreen())
        viewport.bind(
            "<space>",
            lambda _: scroll_strip(max(1, viewport.winfo_height() - 48)) if continuous.enabled else turn(1),
        )
        viewport.bind("<ButtonPress-1>", start_pan)
        viewport.bind("<B1-Motion>", pan)

        def screen(direction):
            if continuous.enabled:
                return scroll_strip(direction * max(1, viewport.winfo_height() - 48))
            return turn(direction)

        bind_reader_keys(win, page_boxes, turn, lambda: show(0), finish_book, screen)
        win.bind("<Escape>", lambda _: toggle_fullscreen() if fullscreen else close())
        win.protocol("WM_DELETE_WINDOW", close)
        viewport.bind("<Configure>", resized)
        viewport.bind("<ButtonRelease-1>", click_page_side)
        win.bind("<MouseWheel>", wheel_page)
        if tk.TkVersion >= 9:
            win.bind("<TouchpadScroll>", touchpad_scroll)
        elif app.WINDOWING == "x11":
            # Tk 8.6 on Linux reports the wheel as buttons 4 and 5; Tk 9 sends MouseWheel.
            viewport.bind("<Control-Button-4>", lambda _: zoom_step(1))
            viewport.bind("<Control-Button-5>", lambda _: zoom_step(-1))
            viewport.bind("<Button-4>", lambda _: scroll_strip(-144) if continuous.enabled else turn(-1))
            viewport.bind("<Button-5>", lambda _: scroll_strip(144) if continuous.enabled else turn(1))
        viewport.focus_set()
