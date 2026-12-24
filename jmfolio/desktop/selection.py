"""Cover loading, metadata and actions for library and search results."""

import sqlite3
from io import BytesIO

from PIL import Image, ImageTk

from jmfolio.desktop.comments import CommentsWindow
from jmfolio.desktop.constants import (
    COVER_FILES_KEPT,
    COVER_REQUESTS,
    COVERS_KEPT,
    DWELL,
    SIDE_COVER,
)
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.metadata import catalog_fields, fill_details
from jmfolio.i18n import (
    field_name,
    tr,
)
from jmfolio.library.library_files import current_cover
from jmfolio.ui import r2_ui, theme


def offer(frame, buttons, choices, across=False):
    """Show buttons for choices, (text, command) pairs, in order; reconfigured in place while they stay the same.
    They are stacked, or side by side with across."""
    signature = tuple(text for text, _ in choices)
    for button, (text, command) in zip(buttons, choices):
        button.configure(text=text, command=command)
    if getattr(frame, "signature", None) != signature:
        for button in buttons:
            button.pack_forget()
        for button, _ in zip(buttons, choices):
            if across:
                button.pack(side="left", padx=(0, 6))
            else:
                button.pack(fill="x", pady=2)
        frame.signature = signature


class SelectionActions(Controller):
    def forget_covers(self):
        """On leaving the JM results or changing the account: drop every cover, and those still on their way."""
        app = self.app
        app.jm_covers.clear()
        app.jm_cover_data.clear()
        app.thumbnails.forget(keep=lambda key: key[0] != "jm")
        app.cover_state["generation"] += 1
        app.cover_state["loading"].clear()
        app.cover_state["failed"].clear()
        app.cover_state["wanted"].clear()
        self.result_selected(None)

    def result_selected(self, number):
        """Note which JM result is selected, None for none, and look it up after it stayed selected for a moment."""
        app = self.app
        if app.cover_state["selected"] == number:
            return
        app.cover_state["selected"] = number
        if app.cover_state["job"] is not None:
            app.root.after_cancel(app.cover_state["job"])
            app.cover_state["job"] = None
        if number is None:
            return
        # A cover that failed gets another try when its result is selected again.
        app.cover_state["failed"].discard(number)

        def load():
            app.cover_state["job"] = None
            if app.tree.selection() == ("jm:" + number,):
                self.fetch_details(number)
                self.fetch_cover(number)
                app.catalog.detail()

        if number not in app.jm_results["details"] or number not in app.jm_cover_data:
            app.cover_state["job"] = app.root.after(DWELL, load)

    def want_cover(self, number):
        """A card in view has no cover yet. It is asked for once the cards in view have stayed the same for a
        moment, so that scrolling past results asks the site about none of them."""
        app = self.app
        if (
            number in app.jm_cover_data
            or number in app.cover_state["loading"]
            or number in app.cover_state["wanted"]
        ):
            return
        app.cover_state["wanted"].append(number)
        if app.cover_state["wanted_job"] is not None:
            app.root.after_cancel(app.cover_state["wanted_job"])
        app.cover_state["wanted_job"] = app.root.after(DWELL, self.fetch_wanted)

    def fetch_wanted(self):
        """Ask for the covers of the cards still in view, a few at a time; the others wait until they show again."""
        app = self.app
        app.cover_state["wanted_job"] = None
        in_view = {row[3:] for row in app.cards.visible() if row.startswith("jm:")}
        app.cover_state["wanted"][:] = [number for number in app.cover_state["wanted"] if number in in_view]
        while app.cover_state["wanted"] and len(app.cover_state["loading"]) < COVER_REQUESTS:
            self.fetch_cover(app.cover_state["wanted"].pop(0))

    def detail_cover(self, number):
        """The cover of a result at the size of the details, from what was fetched; None while there is none."""
        app = self.app
        photo = app.jm_covers.get(number)
        if photo is None and number in app.jm_cover_data:
            try:
                with Image.open(BytesIO(app.jm_cover_data[number])) as picture:
                    picture.thumbnail(tuple(theme.px(n) for n in SIDE_COVER), Image.Resampling.LANCZOS)
                    photo = app.jm_covers[number] = ImageTk.PhotoImage(picture)
            except Exception:
                # The text and the download do not depend on the picture.
                del app.jm_cover_data[number]
                app.cover_state["failed"].add(number)
                return None
            while len(app.jm_covers) > COVERS_KEPT:
                del app.jm_covers[next(iter(app.jm_covers))]
        return photo

    def fetch_cover(self, number):
        """Read the small cover of a search result into memory, in the background."""
        app = self.app
        if not app.session.connected or number in app.jm_cover_data or number in app.cover_state["loading"]:
            return
        app.cover_state["loading"].add(number)
        generation = app.cover_state["generation"]
        # Covers have threads of their own, so a page of cards does not hold up a search or a lookup.
        future = app.cover_pool.submit(app.JM.cover, number)
        app.jm_futures.add(future)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if generation != app.cover_state["generation"]:
                return
            app.cover_state["loading"].discard(number)
            try:
                app.jm_cover_data[number] = bytes(future.result())
            except Exception:
                # The text and the download do not depend on the picture.
                app.cover_state["failed"].add(number)
            while len(app.jm_cover_data) > COVER_FILES_KEPT:
                app.jm_cover_data.popitem(last=False)
            # A cover that arrives late belongs to its own result: it shows only if that one is still selected.
            if app.tree.selection() == ("jm:" + number,):
                app.catalog.detail()
            app.cards.changed()
            self.fetch_wanted()

        app.root.after(150, finish)

    def fetch_details(self, number):
        """Look a search result up in the background, once, for its tags and the rest."""
        app = self.app
        details = app.jm_results["details"]
        if not app.session.connected or number in details:
            return
        details[number] = None
        future = app.session.jm_call(app.JM.lookup, number)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if details is not app.jm_results["details"]:
                return
            try:
                details[number] = future.result()
            except Exception as error:
                details[number] = {"error": app.session.jm_message(error)}
            if app.tree.selection() == ("jm:" + number,):
                app.catalog.detail()

        app.root.after(150, finish)

    def show_panel(self, panel):
        """The buttons of one library comic, of several, or of a JM result, above the details."""
        app = self.app
        # An empty grid keeps its previous requested height. Collapse the embedded window as well.
        app.panels.grid_propagate(panel is not None)
        if panel is None:
            app.panels.configure(width=1, height=1)
        for each in (app.single_panel, app.multi_panel, app.result_panel):
            if each is not panel:
                each.grid_remove()
            elif not each.winfo_manager():
                each.grid(row=0, column=0, sticky="ew")

    def show_info(self, key, text, cover=None, load_cover=None, note="", links=()):
        """Fill the area below the buttons with a cover, or note in its place, and text.

        cover names the picture and load_cover() gives its PhotoImage. links are the tags in text, as
        (start, end, key): each can be clicked. The same content again changes nothing, so a refresh does
        not scroll the side back; the side of another key starts at the top, at its buttons.
        """
        app = self.app
        signature = (key, text, cover, note, tuple(links), tuple(app.tag_filter))
        if signature == app.info["shown"]:
            return
        photo = None
        if load_cover is not None:
            try:
                photo = load_cover()
            except (OSError, ValueError):
                note = tr("Cover unavailable")
        top = app.info_text.yview()[0] if key is not None and key == app.info["key"] else 0.0
        app.info_text.configure(state="normal")
        # Up to the last newline: a deletion that takes it takes the newline before the mark instead.
        app.info_text.delete("details", "end-1c")
        if photo is not None:
            app.info_text.image_create("end", image=photo)
            app.info_text.insert("end", "\n")
            app.info_text.tag_add("cover", "details", "end-1c")
        elif note:
            app.info_text.insert("end", note + "\n", "cover")
        position = 0
        for start, end, name in links:
            app.info_text.insert("end", text[position:start])
            app.info_text.insert(
                "end",
                text[start:end],
                ("tag", "tag-on" if name in app.tag_filter else "tag-off", "tag:" + name),
            )
            position = end
        app.info_text.insert("end", text[position:])
        app.info_text.configure(state="disabled")
        # The widget shows the picture only while something refers to it.
        app.info.update(shown=signature, key=key, photo=photo)
        app.info_text.yview_moveto(top)

    def download_choices_for(self, key, first):
        """The buttons for a comic without a ZIP, by its download: (text, command) pairs. first is the text of
        the button that starts a download."""
        task = self.app.tasks.of(key)
        if task is None or task["state"] not in ("running", "waiting", "cancelling", "failed"):
            return [(first, lambda: self.app.tasks.download([key]))]
        return self.app.progress.task_choices(task)

    def update_download_panel(self):
        """Re-evaluate the single selection on task ticks, including saves from R2."""
        app = self.app
        key = app.catalog.current()
        if key:
            selection = app.catalog.selection_for(key)
            if set(app.availability.get("hashes", {}).get(key, ())) != selection.local:
                app.catalog.forget_readable()
                # The selection itself may disappear under a filter. Finish drawing it before relisting.
                app.root.after_idle(lambda: app.catalog.refresh(announce=False))
            task, progress, choices = None, "", ()
            if not selection.local and selection.transfer in ("running", "waiting", "cancelling", "failed"):
                task = app.progress.library_transfer(key)
                progress, choices = app.progress.transfer_text(task), app.progress.task_choices(task)
            app.single_panel.show(
                selection,
                busy=app.import_running or app.switch_pending or app.tasks.stopping,
                pending=app.tasks.pending(key),
                progress=progress,
                choices=choices,
                task=task,
            )
        selected = app.tree.selection()
        if len(selected) == 1 and selected[0].startswith("jm:"):
            self.update_result_actions(selected[0][3:])
        elif len(selected) > 1 and not app.browser.online_tab():
            self.show_multi_progress(selected)

    def download_one(self):
        app = self.app
        key = app.catalog.current()
        if key and not app.tasks.pending(key):
            app.tasks.download([key], None if app.catalog.selection_for(key).can_write else "local")

    def save_one(self):
        app = self.app
        key = app.catalog.current()
        if (
            key
            and not app.tasks.pending(key)
            and app.catalog.selection_for(key).verified
            and app.cloud.books.get(key, {}).get("editions")
        ):
            app.remote.receive_cloud(key, app.cloud.books[key])

    def show_result_transfer(self, key, task):
        app = self.app
        active = task and task["state"] in ("running", "waiting", "cancelling", "failed")
        app.transfer_bar.show(task if active else None)
        if active:
            role = {"failed": "error", "waiting": "warning", "cancelling": "warning"}.get(
                task["state"], "transfer"
            )
            app.transfer_label.configure(foreground=theme.color(role))
            app.result_state.set(app.progress.transfer_text(task))
            if task["state"] == "running":
                app.transfer_bar.pack(fill="x", pady=(theme.px(4), theme.px(8)))
            else:
                app.transfer_bar.pack_forget()
        else:
            app.transfer_bar.pack_forget()
            app.transfer_label.configure(
                foreground=theme.color("success" if task and task["state"] == "done" else "muted")
            )
            app.result_state.set(app.progress.task_text(key))
        if app.result_state.get():
            if not app.result_feedback.winfo_manager():
                app.result_feedback.pack(fill="x", before=app.result_actions)
        else:
            app.result_feedback.pack_forget()

    def update_result_actions(self, number):
        app = self.app
        key = "JM" + number
        task = app.progress.library_transfer(key)
        active = task and task["state"] in ("running", "waiting", "cancelling")
        if active:
            choices = []
        elif app.catalog.in_library(key):
            choices = [(tr("Show in library"), lambda: app.catalog.go_to_library(key))]
            if not app.catalog.readable().get(key):
                choices += self.download_choices_for(key, tr("Download locally"))
        else:
            choices = self.download_choices_for(key, tr("Download and add"))
            choices.append((tr("Add to library"), lambda: self.add_to_library(number)))
        # What has its ZIP is read from the library; anything else can be read online without downloading it.
        if app.catalog.readable().get(key):
            choices.append((tr("Read"), lambda: app.reading.read(key)))
            choices.append((tr("Upload to cloud"), lambda: app.remote.upload_selected([key])))
        elif not active and app.cloud.books.get(key, {}).get("editions"):
            choices = [(tr("Show in library"), lambda: app.catalog.go_to_library(key))]
            if task and task["kind"] == "cloud" and task["state"] == "failed":
                choices += app.progress.task_choices(task)
            else:
                choices.append(
                    (
                        tr("Save to this device"),
                        lambda: app.remote.receive_cloud(key, app.cloud.books[key]),
                    )
                )
        choices.append((tr("Read online"), lambda: app.reading.read_online(number)))
        choices.append((tr("Comments"), lambda: self.show_comments(number, app.catalog.comic_title(key))))
        if active:
            choices.extend(app.progress.task_choices(task))
        choices.append((tr("JM account actions…") if app.JM.user else tr("Log in to save to JM favorites…"),
                        lambda: app.jm_tools.comic_menu(number)))
        offer(app.result_actions, app.result_choices, choices)
        for button, (text, _) in zip(app.result_choices, choices):
            if text == tr("Upload to cloud") and not app.cloud.writable:
                button.configure(state="disabled")
                continue
            if text == tr("Add to library"):
                button.configure(state="disabled" if number in app.adding or app.switch_pending else "normal")
                continue
            button.configure(
                state="disabled"
                if text
                not in (
                    tr("Show in library"),
                    tr("Cancel this download"),
                    tr("Test connection…"),
                    tr("Read"),
                    tr("Read online"),
                    tr("Comments"),
                )
                and (app.switch_pending or app.tasks.stopping)
                else "normal"
            )
        self.show_result_transfer(key, task)

    def keep_in_library(self, key, details, picture=None):
        """Write a comic of JMComic into the catalog without its file: its details, and picture, the bytes of JMComic's
        cover, as its cover when it has none yet. What the library already holds of it stays."""
        app = self.app
        image = None
        if picture:
            try:
                with Image.open(BytesIO(picture)) as opened:
                    opened.load()
                    image = opened.copy()
            except (OSError, ValueError, Image.DecompressionBombError):
                # The details are worth having without the picture.
                image = None
        with app.db:
            app.catalog.save(
                key, fill_details(app.catalog.book(key), catalog_fields(details, details.get("pages")))
            )
            if image is not None and not current_cover(app.db, app.library, key):
                app.imports.thumb(key, image)

    def add_to_library(self, number):
        """Keep a comic of JMComic in the library without downloading it: its details as JMComic gives them, and its
        cover. In the library it is listed without a file: it can be read online from there, and downloaded later."""
        app = self.app
        key = "JM" + number
        if not app.session.connected or number in app.adding or app.catalog.in_library(key):
            return
        found = app.jm_results["details"].get(number)
        known = found if found and "error" not in found else None
        # JMComic's details of one comic do not say when it was updated; the list it was chosen from did.
        updated = app.catalog.result_of(key).get("updated", "")
        session = app.JM

        def fetch():
            # In a JM thread. The cover is the large one, as a check of the library's details takes it.
            details = known or session.lookup(number)
            if session is not app.JM:
                raise app.jm_source.Cancelled()
            try:
                picture = session.cover(number, small=False)
            except app.jm_source.JmError:
                picture = None
            return details, picture

        app.adding.add(number)
        app.footer.say(tr("Adding {key} to the library…", key=key))
        self.update_download_panel()
        future = app.session.jm_call(fetch)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            app.adding.discard(number)
            if session is not app.JM:
                return
            try:
                details, picture = future.result()
                self.keep_in_library(key, {**details, "updated": details.get("updated") or updated}, picture)
            except app.jm_source.JmError as error:
                app.footer.say(
                    tr(
                        "Could not add {key} to the library: {reason}",
                        key=key,
                        reason=app.session.jm_message(error),
                    ),
                    "failed",
                )
            except (OSError, ValueError, sqlite3.Error) as error:
                app.footer.say(tr("Could not add {key} to the library: {reason}", key=key, reason=error), "failed")
            else:
                app.footer.say(tr("Added {key} to the library without downloading it", key=key), "ok")
            if app.search_mode.get() == "library":
                app.catalog.refresh(announce=False)
            else:
                if app.tree.exists("jm:" + number):
                    app.tree.set("jm:" + number, "Status", app.browser.result_status(key))
                app.cards.changed()
                self.update_download_panel()

        app.root.after(150, finish)

    def show_result_detail(self, number):
        app = self.app
        key = "JM" + number
        item = next((item for item in app.jm_results["items"] if item["number"] == number), {})
        found = app.jm_results["details"].get(number)
        lines = [f"{key}\n{item.get('title', '')}"]
        if found is None:
            # What the search itself gave shows at once; the rest follows once the result stayed selected.
            for field, value in (("Author", item.get("author")), ("Updated", item.get("updated"))):
                if value:
                    lines.append(f"{field_name(field)}\n{value}")
            lines.append(tr("Loading details…"))
        elif "error" in found:
            lines.append(found["error"])
        else:
            for label, value in (
                (field_name("Author"), "、".join(found["authors"])),
                (field_name("Tags"), "、".join(found["tags"])),
                (field_name("Work / series"), "、".join(found["works"])),
                (field_name("Pages"), str(found["pages"] or "")),
                (tr("Chapters"), str(found["chapters"])),
                (field_name("Listed"), found["published"]),
                (field_name("Updated"), found.get("updated") or item.get("updated", "")),
            ):
                if value:
                    lines.append(f"{label}\n{value}")
            # Rounded figures, as the site gives them, and the number of comments.
            popularity = [
                tr(text, count=found[field])
                for text, field in (
                    ("Likes {count}", "likes"),
                    ("Views {count}", "views"),
                    ("Comments {count}", "comments"),
                )
                if found.get(field)
            ]
            if popularity:
                lines.append(" · ".join(popularity))
        app.result_details.set("\n\n".join(lines))
        photo = self.detail_cover(number)
        if photo is not None:
            # Shown last, dropped last.
            app.jm_covers[number] = app.jm_covers.pop(number)
            self.show_info("jm:" + number, app.result_details.get(), ("jm", number), lambda: photo)
        else:
            self.show_info(
                "jm:" + number,
                app.result_details.get(),
                note=tr("Cover unavailable for now")
                if number in app.cover_state["failed"]
                else tr("Loading the cover…"),
            )
        self.result_selected(number)
        self.update_result_actions(number)

    def show_multi_progress(self, keys):
        app = self.app
        can_read = sum(1 for key in keys if app.catalog.readable().get(key))
        queued = sum(
            1 for key in keys if not app.catalog.readable().get(key) and app.progress.transfer_pending(key)
        )
        missing = len(keys) - can_read - queued
        app.multi_text.set(
            tr("{count} comics selected", count=len(keys))
            + "\n\n"
            + tr(
                "{readable} can be read · {missing} without a ZIP · {queued} downloading or waiting",
                readable=can_read,
                missing=missing,
                queued=queued,
            )
        )
        app.multi_download.configure(
            text=tr("{count} downloads in progress or queued", count=queued)
            if queued and not missing
            else tr("Download the missing ones ({count})", count=missing),
            state="normal" if missing and not (app.switch_pending or app.tasks.stopping) else "disabled",
        )

    def show_multi_detail(self, keys):
        app = self.app
        self.show_info(None, "")
        self.show_multi_progress(keys)
        app.multi_upload.configure(
            state="normal"
            if app.cloud.writable and any(app.catalog.readable().get(k) for k in keys)
            else "disabled"
        )
        app.multi_verify.configure(
            text=tr("Verify and update selected details ({count})", count=len(keys)),
            state="disabled" if app.switch_pending or app.tasks.stopping else "normal",
        )
        for button in (app.multi_export, app.multi_trash):
            button.configure(state="disabled" if app.import_running or app.switch_pending else "normal")
        differing = sum(1 for key in keys if app.remote.editions_differ(key))
        if differing:
            busy = app.import_running or app.switch_pending
            app.multi_use_cloud.configure(
                text=tr("Replace local with cloud editions ({count})", count=differing),
                state="normal" if app.cloud.store and not busy else "disabled",
            )
            app.multi_use_local.configure(
                text=tr("Replace cloud with local editions ({count})", count=differing),
                state="normal" if app.cloud.writable and not busy else "disabled",
            )
            if not app.multi_use_cloud.winfo_manager():
                app.multi_use_cloud.pack(fill="x", pady=2, after=app.multi_upload)
                app.multi_use_local.pack(fill="x", pady=2, after=app.multi_use_cloud)
        else:
            app.multi_use_cloud.pack_forget()
            app.multi_use_local.pack_forget()

    def download_selected(self):
        """Queue the selected comics that have no readable ZIP; one queue, each JM number once."""
        app = self.app
        keys = app.catalog.selected_keys()
        can_read = sum(1 for key in keys if app.catalog.readable().get(key))
        already = sum(
            1 for key in keys if not app.catalog.readable().get(key) and app.progress.transfer_pending(key)
        )
        destination = r2_ui.destination(app.root, app.cloud.writable)
        if destination is None:
            return
        jm_keys = []
        queued = 0
        for key in keys:
            if app.catalog.readable().get(key) or app.progress.transfer_pending(key):
                continue
            versions = app.cloud.books.get(key, {}).get("editions", {})
            if not versions:
                jm_keys.append(key)
            elif destination != "cloud":
                for edition in versions.items():
                    app.remote.receive_cloud(key, app.cloud.books[key], edition=edition, batch=True)
                    queued += 1
        # Render the whole batch once, even if every download is from R2.
        if jm_keys:
            if not app.session.connected:
                app.progress.show_tasks()
                app.tasks.download(jm_keys, destination)
                return
            queued += app.tasks.download(jm_keys, destination)
        else:
            app.progress.show_tasks()
        if not queued:
            app.footer.say(
                tr(
                    "Queued {count} downloads · skipped {readable} that can be read and {queued} already queued",
                    count=queued,
                    readable=can_read,
                    queued=already,
                ),
                notice=False,
            )

    def show_comments(self, number, title=""):
        """Open the window of the comments on JM comic number, or bring it to the front."""
        number = str(number)
        if not self.app.session.connected:
            self.app.session.request(
                tr("Connect and view comments"), tr("Comments on {key} are loaded from JMComic.", key="JM" + number),
                lambda: self.show_comments(number, title),
            )
            return
        window = self.app.comment_windows.get(number)
        if window is None:
            window = self.app.comment_windows[number] = CommentsWindow(self.app, number, title)
        elif title:
            window.title = title
        window.show()

    def recolor_comments(self):
        for each in self.app.comment_windows.values():
            if each.open():
                each.colors()
