"""Book records, selection, library refresh and edition availability."""

import base64
import json
import os
import random
import shutil
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from jmfolio.desktop.constants import (
    BROWSE_LABELS,
    COLUMN_LABELS,
    HEAD,
    COMIC_PAGE_FORMATS,
    SIDE_COVER,
    TIME_SORTS,
    VIEW_SETTING,
)
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.metadata import local_date, natural
from jmfolio.desktop.workbook import coverage_label, coverage_value
from jmfolio.i18n import (
    field_name,
    tr,
)
from jmfolio.library.library_files import (
    comic_day,
    edition_label,
)
from jmfolio.library.library_store import (
    library_file,
    read_settings,
    timestamp,
    write_settings,
)
from jmfolio.library.tags import NONE as NO_TAGS
from jmfolio.library.tags import split_tags, tag_spans
from jmfolio.ui import dialogs, theme
from jmfolio.ui.library_panel import (
    Selection,
)


class CatalogActions(Controller):
    def directory(self, key):
        d = self.app.books / key
        d.mkdir(exist_ok=True)
        return d

    def index_zip(self, file):
        with zipfile.ZipFile(file) as z:
            infos = [
                i
                for i in z.infolist()
                if not i.is_dir()
                and Path(i.filename).suffix.lower() in COMIC_PAGE_FORMATS
                and "__MACOSX" not in i.filename.split("/")
                and not Path(i.filename).name.startswith(".")
            ]
            if not infos:
                raise ValueError(tr("No comic pages found"))
            if any(i.flag_bits & 1 for i in infos):
                raise ValueError(tr("Password-protected ZIP"))
            if len({i.filename for i in infos}) != len(infos):
                raise ValueError(tr("Duplicate page paths"))
            return sorted([i.filename for i in infos], key=natural)

    def copy_atomic(self, src, dest):
        if src.resolve() == dest.resolve():
            return
        tmp = tempfile.NamedTemporaryFile(dir=self.app.temp_dir, delete=False)
        try:
            with tmp, src.open("rb") as inp:
                shutil.copyfileobj(inp, tmp)
            os.replace(tmp.name, dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    def book(self, key):
        row = self.app.db.execute("SELECT meta FROM books WHERE id=?", (key,)).fetchone()
        return {**self.app.cloud.books.get(key, {}).get("meta", {}), **(json.loads(row[0]) if row else {})}

    def save(self, key, meta):
        # A new comic records when it was added; an existing one counts as updated only when its details change.
        now = timestamp()
        self.app.db.execute(
            "INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "meta=excluded.meta, updated=CASE WHEN books.meta IS excluded.meta THEN books.updated ELSE excluded.updated END",
            (key, json.dumps(meta, ensure_ascii=False), now, now),
        )

    def touch(self, key):
        """Record that a comic's cover or editions changed."""
        self.app.db.execute("UPDATE books SET updated=? WHERE id=?", (timestamp(), key))

    def current(self):
        """The library comic when exactly one is selected."""
        sel = self.app.tree.selection()
        return sel[0] if len(sel) == 1 and not sel[0].startswith("jm:") else None

    def selected_keys(self):
        """The selected library comics; JM search results are not among them."""
        return [item for item in self.app.tree.selection() if not item.startswith("jm:")]

    def random_hint(self):
        app = self.app
        count = len(app.sort_data)
        if not count:
            return ""
        if count == 1:
            return tr("Show details for the only comic in the results.")
        if app.query.get().strip() or app.filters.filter_count() or app.hidden_tags:
            return tr("Pick one of the {count} matching comics at random and show its details.", count=f"{count:,}")
        return tr("Pick one of the {count} comics in your library at random and show its details.", count=f"{count:,}")

    def pick_random(self):
        """Pick from the filtered rows shared by all three views, including rows off screen."""
        app = self.app
        if app.closing or app.browser.online_tab():
            return
        rows = app.tree.get_children()
        if not rows:
            return
        current = self.current()
        choices = [row for row in rows if row != current] if current and len(rows) > 1 else rows
        key = random.choice(choices)
        # The normal selection event fills the details panel without opening a reader.
        app.tree.selection_set(key)
        app.tree.focus(key)
        app.cards.anchor = key
        app.tree.see(key)
        title = app.tree.set(key, "Title") or key
        app.footer.say(
            tr("Picked “{title}” from {count} comics.", title=title, count=f"{len(rows):,}")
            if len(rows) > 1 else tr("Selected the only matching comic, “{title}”.", title=title),
            notice=False,
        )

    def refresh(self, *_, announce=True, notice=True):
        app = self.app
        if app.browser.online_tab():
            # The list shows comics of JMComic, which change when a search or a list is loaded, not here.
            app.browser.show_jm_results()
            return
        old = self.selected_keys()
        app.tree.delete(*app.tree.get_children())
        q = app.query.get().strip().casefold()
        app.sort_data.clear()
        app.tag_counts.clear()
        app.hidden_counts.clear()
        app.filter_rows.clear()
        wanted_location, wanted_status = app.location_filter.get(), app.status_filter.get()
        total = excluded = 0
        local_rows = {
            row[0]: row[1:]
            for row in app.db.execute(
                "SELECT b.id,b.meta,b.rowid,b.added,max(e.read_at),b.cover FROM books b "
                "LEFT JOIN editions e ON b.id=e.id GROUP BY b.id ORDER BY b.id"
            )
        }
        for key in dict.fromkeys((*local_rows, *app.cloud.books)):
            m, rowid, added, read_at, cover = local_rows.get(key, ("{}", 0, None, None, None))
            data = {**app.cloud.books.get(key, {}).get("meta", {}), **json.loads(m)}
            total += 1
            if q not in (key + " " + " ".join(map(str, data.values()))).casefold():
                continue
            tags = split_tags(data.get("Tags")) or {NO_TAGS: ""}
            if any(name not in tags for name in app.tag_filter):
                continue
            hiding = [name for name in tags if name in app.hidden_tags]
            location = app.remote.cloud_location(key, listed=True)
            caption, group = app.progress.row_status(key)
            if not hiding:
                app.filter_rows[key] = (location, group)
            if (wanted_location and location != wanted_location) or (wanted_status and group != wanted_status):
                continue
            if hiding:
                # A book can match several hidden tags, but it only leaves the list once.
                excluded += 1
                for name in hiding:
                    app.hidden_counts[name] = app.hidden_counts.get(name, 0) + 1
                continue
            for name, spelling in tags.items():
                app.tag_counts.setdefault(name, [spelling, 0])[1] += 1
            app.tree.insert(
                "",
                "end",
                iid=key,
                values=(key, data.get("Clean title") or key, data.get("Author", ""), caption, location),
            )
            # The cards show the cover and the tags too. "updated" is the comic's own date, not the library's.
            app.sort_data[key] = {
                "added": added,
                "updated": comic_day(data),
                "read": read_at,
                "rowid": rowid,
                "cover": cover,
                "tags": "、".join(spelling for spelling in tags.values() if spelling),
            }
        keep = [key for key in old if app.tree.exists(key)]
        if keep:
            app.tree.selection_set(keep)
        app.list_boxes.fill()
        self.sort_catalog()
        shown = len(app.tree.get_children())
        app.random_button.configure(state="normal" if shown else "disabled")
        # A list that leaves comics out says how many of the library's it shows.
        if announce:
            app.footer.say(
                tr("Library “{name}” · {count} comics", name=app.library.name, count=shown)
                if shown == total
                else tr(
                    "Library “{name}” · {shown} of {total} comics",
                    name=app.library.name,
                    shown=shown,
                    total=total,
                ),
                notice=notice,
            )
        self.detail()
        self.show_empty_state()
        app.tag_panel.fill(excluded=excluded)

    def list_area(self):
        """The widget that shows the list now: the table, or the canvas of the cards."""
        return self.app.tree if self.app.view_mode == "list" else self.app.cards.canvas

    def show_empty_state(self):
        """Say what to do when the list is empty: the library is, the search found nothing, or JM mode waits for a search."""
        app = self.app
        app.jm_hint.place_forget()
        if app.tree.get_children():
            app.empty_label.place_forget()
            return
        text = app.query.get().strip()
        if app.search_mode.get() == "favorites":
            message = (
                tr("Loading your favorites…")
                if app.jm_results["busy"]
                else app.jm_results["error"]
                or (
                    tr("None of your favorites matches “{text}”.", text=text)
                    if text and app.jm_results["items"]
                    else tr("This folder has no comics.")
                    if app.favorite_view["folder"] != "0"
                    else tr(
                        "This account has no favorites yet. Comics you mark as favorites on JMComic show here."
                    )
                )
            )
        elif app.search_mode.get() == "jm":
            if app.jm_results["busy"]:
                message = (
                    tr("Loading {list}…", list=tr(BROWSE_LABELS[app.jm_results["browse"]]))
                    if app.jm_results["browse"]
                    else tr("Searching JMComic for “{text}”…", text=app.jm_results["text"])
                )
            elif app.jm_results["error"]:
                message = app.jm_results["error"]
                if app.jm_results["login"] and not app.JM.user:
                    app.jm_hint.configure(text=tr("Log in to JMComic…"), command=app.account.log_in)
                    app.jm_hint.place(in_=self.list_area(), relx=0.5, rely=0.55, anchor="center")
            elif (app.jm_results["text"] and app.jm_results.get("filtered_more")):
                message = tr("No matches on the pages searched. Click More results to check the next page.")
            elif app.jm_results["text"]:
                message = tr("Nothing on JMComic matches “{text}”.", text=app.jm_results["text"])
            elif app.jm_results["browse"]:
                message = tr("JMComic sent nothing for this list. Click Refresh to ask again.")
            else:
                message = tr("Enter a JM number or keywords to search, or choose a list above to browse.")
        elif app.hidden_counts:
            # These books already passed the other filters. Clearing those would not reveal them.
            if len(app.hidden_counts) == 1:
                name = app.hidden_tags[next(iter(app.hidden_counts))]
                message = tr(
                    "All matching books are hidden by “{tag}”.", tag=name if len(name) <= 30 else name[:29] + "…"
                )
            else:
                message = tr("Every comic that would be listed here has a hidden tag.")
            app.jm_hint.configure(text=tr("Hidden tags…"), command=lambda: app.tag_panel.show(hidden_only=True))
            app.jm_hint.place(in_=self.list_area(), relx=0.5, rely=0.55, anchor="center")
        elif app.location_filter.get() or app.status_filter.get():
            message = tr("No comics match the current filters.")
            app.jm_hint.configure(
                text=tr("Clear storage and status filters"), command=app.filters.clear_column_filters
            )
            app.jm_hint.place(in_=self.list_area(), relx=0.5, rely=0.55, anchor="center")
        elif app.tag_filter:
            message = (
                tr("Nothing in your library matches “{text}” and has all the chosen tags.", text=text)
                if text
                else tr("No comic in your library has all the chosen tags.")
            )
            app.jm_hint.configure(text=tr("Clear included"), command=app.filters.clear_tags)
            app.jm_hint.place(in_=self.list_area(), relx=0.5, rely=0.55, anchor="center")
        elif text:
            message = tr("Nothing in your library matches “{text}”.", text=text)
            # What the library does not have may be on JMComic: the same words, searched there.
            app.jm_hint.configure(
                text=tr("Search JMComic for “{text}”", text=text if len(text) <= 30 else text[:29] + "…"),
                command=lambda: app.browser.search_jm_for(text),
            )
            app.jm_hint.place(in_=self.list_area(), relx=0.5, rely=0.55, anchor="center")
        elif app.DROPS:
            message = tr(
                "Your library is empty. Drag ZIPs, CBZs, an Excel catalog or listing screenshots here, or click Import files…."
            )
        else:
            message = tr(
                "Your library is empty. Click Import files… to add ZIPs, CBZs, an Excel catalog or listing screenshots."
            )
        app.empty_label.configure(text=message)
        app.empty_label.place(in_=self.list_area(), relx=0.5, rely=0.4, anchor="center")

    def detail(self, *_):
        app = self.app
        result = next((item for item in app.tree.selection() if item.startswith("jm:")), None)
        keys = self.selected_keys()
        if result is None:
            app.selection.result_selected(None)
        if result is not None:
            app.selection.show_panel(app.result_panel)
            app.window.set_actions()
            app.selection.show_result_detail(result[3:])
            return
        if len(keys) > 1:
            app.selection.show_panel(app.multi_panel)
            app.window.set_actions()
            app.selection.show_multi_detail(keys)
            return
        key = self.current()
        app.selection.show_panel(app.single_panel if key else None)
        app.window.set_actions()
        if not key:
            app.details.set(tr("Select a comic to see its details"))
            app.selection.show_info(None, app.details.get())
            return
        m = self.book(key)
        row = app.db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()
        cover = load_cover = None
        if row and row[0]:
            path = library_file(app.library, row[0])
            try:
                stamp = path.stat()
            except OSError:
                pass
            else:
                # A replaced cover is another file, or the same one with another time or size.
                cover = (str(path), stamp.st_mtime_ns, stamp.st_size)

                def load_cover():
                    with Image.open(path) as im:
                        im.thumbnail(tuple(theme.px(n) for n in SIDE_COVER), Image.Resampling.LANCZOS)
                        return ImageTk.PhotoImage(im)

        if cover is None and app.cloud.books.get(key, {}).get("cover"):
            cloud_doc = app.cloud.books[key]
            cover = ("r2", app.cloud.identifier, key, cloud_doc.get("etag"))

            def load_cover():
                with Image.open(BytesIO(base64.b64decode(cloud_doc["cover"]))) as image:
                    image.thumbnail(tuple(theme.px(n) for n in SIDE_COVER), Image.Resampling.LANCZOS)
                    return ImageTk.PhotoImage(image.copy())

        listed = m.get("Pages", "")
        ep = app.db.execute("SELECT pages FROM editions WHERE id=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
        if ep and str(listed).isdigit() and int(listed) != len(json.loads(ep[0])):
            m["Pages"] = tr(
                "{listed} listed · {archived} in the ZIP", listed=listed, archived=len(json.loads(ep[0]))
            )
        text, links = "", []
        for k in ("Clean title", "Author", "Tags", "Pages", "Work / series"):
            if not m.get(k):
                continue
            label = field_name(k)
            if text:
                text += "\n\n"
            if k == "Tags":
                # Where each tag is in the text: a click on one filters the library by it.
                start = len(text) + len(label) + 1
                links = [(start + first, start + last, name) for first, last, name in tag_spans(m[k])]
            text += f"{label}\n{m[k]}"
        added, updated, read_at = app.db.execute(
            "SELECT b.added,b.updated,max(e.read_at) FROM books b LEFT JOIN editions e ON b.id=e.id "
            "WHERE b.id=? GROUP BY b.id",
            (key,),
        ).fetchone() or (None, None, None)
        # The comic's own dates first, as its listing gives them: "Date updated" sorts by these. Then the library's.
        dates = [
            tr("{field}: {new}", field=field_name(field), new=m[field])
            for field in ("Listed", "Updated")
            if m.get(field)
        ]
        if added:
            dates.append(tr("Added on {date}", date=local_date(added, seconds=True)))
        if updated:
            dates.append(tr("Details last changed on {date}", date=local_date(updated)))
        if read_at:
            dates.append(tr("Last read on {date}", date=local_date(read_at)))
        versions = app.cloud.books.get(key, {}).get("editions", {})
        local_hashes = app.availability["hashes"].get(key, set())
        edition_lines = [
            f"{item['name']} · {tr('Local and cloud') if h in local_hashes else tr('Cloud only')}"
            for h, item in versions.items()
        ]
        edition_lines.extend(
            f"{edition_label(p, h)} · {tr('Local only')}"
            for h, p, _, _ in self.readable_editions(key)
            if h not in versions
        )
        app.details.set("\n\n".join(part for part in (text, "\n".join(edition_lines), "\n".join(dates)) if part))
        app.selection.show_info(key, app.details.get(), cover, load_cover, links=links)

    def edit(self):
        key = self.current()
        if not key:
            return
        m = self.book(key)
        window = dialogs.Window(self.app.root)
        window.title(tr("Edit details · {key}", key=key))
        fields = {}
        for i, k in enumerate(x for x in HEAD if x not in ("Cover", "JM number")):
            ttk.Label(window, text=field_name(k)).grid(row=i, column=0, sticky="w", padx=10, pady=3)
            value = m.get(k, "")
            field = ttk.Entry(window, width=64)
            field.insert(0, coverage_label(value) if k == "Tag coverage" else value)
            field.grid(row=i, column=1, padx=8)
            fields[k] = field

        def commit():
            changes = {k: coverage_value(f.get()) if k == "Tag coverage" else f.get() for k, f in fields.items()}
            with self.app.db:
                self.save(key, {**m, **changes})
            window.destroy()
            self.refresh()

        ttk.Button(window, text=tr("Save changes"), command=commit).grid(column=1, pady=8)
        window.transient(self.app.root)
        window.grab_set()
        window.bind("<Escape>", lambda _: window.destroy())

    def readable(self):
        app = self.app
        if app.availability["changes"] != app.db.total_changes:
            found = {}
            hashes = {}
            for key, digest, stored in app.db.execute("SELECT id,hash,path FROM editions"):
                if library_file(app.library, stored).is_file():
                    found[key] = True
                    hashes.setdefault(key, set()).add(digest)
            app.availability.update(changes=app.db.total_changes, keys=found, hashes=hashes)
        return app.availability["keys"]

    def forget_readable(self):
        """For file changes the catalog does not see."""
        self.app.availability["changes"] = None

    def result_of(self, key):
        """What JMComic's lists said about key, the list on screen first, or {}."""
        for results in (self.app.jm_results, self.app.explore_results, self.app.favorite_results):
            for item in results["items"]:
                if "JM" + item["number"] == key:
                    return item
        return {}

    def comic_title(self, key):
        """The title to show for key: the library's, else the one JMComic's lists gave."""
        return self.book(key).get("Clean title") or self.result_of(key).get("title", "")

    def selection_for(self, key, editions=None):
        app = self.app
        editions = self.readable_editions(key) if editions is None else editions
        transfer = app.progress.library_transfer(key)
        return Selection(
            key=key,
            listed=bool(app.db.execute("SELECT 1 FROM books WHERE id=?", (key,)).fetchone()),
            local=frozenset(row[0] for row in editions),
            position=editions[0][3] if editions else 0,
            remote=frozenset(app.cloud.books.get(key, {}).get("editions", {}))
            if app.cloud.identifier
            else frozenset(),
            connection=app.cloud.identifier,
            verified=bool(
                app.cloud.identifier and app.cloud.verified and app.cloud.store and not app.cloud.pending
            ),
            writable=app.cloud.writable,
            missing=not editions and self.has_edition(key),
            transfer=transfer["state"] if transfer else "",
            reviews=len(app.ocr_reviews.get(key, (None, {}))[1]),
        )

    def readable_editions(self, key):
        """Local ZIPs for the reader, most recently read first."""
        rows = self.app.db.execute(
            "SELECT hash,path,pages,position FROM editions WHERE id=? ORDER BY read_at DESC,rowid DESC", (key,)
        )
        return [row for row in rows if library_file(self.app.library, row[1]).is_file()]

    def set_view(self, mode=None):
        """Show the list in the view chosen, or in mode, which is then kept in the library."""
        app = self.app

        if mode is not None and mode != app.view_mode:
            app.view_mode = mode
            try:
                write_settings(app.library, {**read_settings(app.library), VIEW_SETTING: mode})
            except OSError:
                pass
        chosen = app.tree.selection()
        if app.view_mode == "list":
            app.cards.canvas.pack_forget()
            app.tree.configure(yscrollcommand=app.browser.list_scrolled)
            app.scroll.configure(command=app.tree.yview)
            if not app.tree.winfo_manager():
                app.tree.pack(fill="both", expand=True)
        else:
            app.tree.pack_forget()
            # The scroll bar belongs to the list on screen.
            app.tree.configure(yscrollcommand="")
            app.scroll.configure(command=app.cards.yview)
            app.cards.mode = app.view_mode
            if not app.cards.canvas.winfo_manager():
                app.cards.canvas.pack(fill="both", expand=True)
            app.cards.changed()
        app.view_var.set(app.view_mode)
        app.root.update_idletasks()
        if chosen:
            app.tree.see(chosen[0])
        self.show_empty_state()

    def card_about(self, row):
        """What a card says about a row of the list, a library comic or a JM search result. A result has no
        tags until it is looked up, so its card shows the category the search gave."""
        app = self.app
        about = {
            "title": app.tree.set(row, "Title"),
            "author": app.tree.set(row, "Author"),
            "number": app.tree.set(row, "JM"),
            "status": app.tree.set(row, "Status"),
            "location": app.tree.set(row, "Location"),
        }
        if row.startswith("jm:"):
            about.update(tags=app.jm_results.get("index", {}).get(row[3:], {}).get("category", ""), usual=False)
        else:
            about.update(tags=app.sort_data.get(row, {}).get("tags", ""), usual=about["status"] == tr("Ready"))
        if app.tasks.state(about["number"]) in ("running", "waiting") and app.view_mode == "cards":
            about["status"] = app.progress.task_text(about["number"]) or about["status"]
        return about

    def card_picture(self, row, box):
        """The cover of a row for a card, as (picture or None, words for its place)."""
        app = self.app
        if row.startswith("jm:"):
            number = row[3:]
            data = app.jm_cover_data.get(number)
            if data is None:
                if number in app.cover_state["failed"]:
                    return None, tr("Cover unavailable for now")
                app.selection.want_cover(number)
                return None, ""
            key = ("jm", number)
            load = lambda: Image.open(BytesIO(data))
        else:
            stored = app.sort_data.get(row, {}).get("cover")
            path = library_file(app.library, stored) if stored else None
            try:
                stamp = path.stat() if path else None
            except OSError:
                stamp = None
            if stamp is None:
                doc = app.cloud.books.get(row, {})
                if doc.get("cover"):
                    identity = ("r2", app.cloud.identifier, row, doc.get("etag"))
                    return app.thumbnails.get(
                        identity, lambda: Image.open(BytesIO(base64.b64decode(doc["cover"]))), box
                    ), ""
                return None, tr("No cover picture")
            # A replaced cover is another file, or the same one with another time or size.
            key = (str(path), stamp.st_mtime_ns, stamp.st_size)
            load = lambda: Image.open(path)
        photo = app.thumbnails.get(key, load, box)
        return photo, tr("Cover unavailable") if photo is None and (key, box) in app.thumbnails.failed else ""

    def sort_catalog(self, column=None):
        """Sort the list; choosing the current order again reverses it. The choice is kept in the library."""
        app = self.app

        if app.search_mode.get() != "library":
            return
        if column is not None:
            # Times start with the newest; columns start from A or the lowest number.
            app.sort_descending = not app.sort_descending if column == app.sort_column else column in TIME_SORTS
            app.sort_column = column
            try:
                write_settings(
                    app.library,
                    {
                        **read_settings(app.library),
                        "sort": app.sort_column,
                        "descending": app.sort_descending,
                    },
                )
            except OSError:
                pass
        items = app.tree.get_children()
        if app.sort_column in TIME_SORTS:
            # Comics never read (or without a time) stay at the end in either direction.
            known = sorted(
                (item for item in items if app.sort_data[item][app.sort_column]),
                key=lambda item: (
                    app.sort_data[item][app.sort_column],
                    app.sort_data[item]["rowid"],
                ),
                reverse=app.sort_descending,
            )
            ordered = known + sorted(
                (item for item in items if not app.sort_data[item][app.sort_column]),
                key=lambda item: app.sort_data[item]["rowid"],
            )
        else:

            def key(item):
                value = app.tree.set(item, app.sort_column)
                return int(value[2:]) if app.sort_column == "JM" else value.casefold()

            ordered = sorted(items, key=key, reverse=app.sort_descending)
        app.tree.set_children("", *ordered)
        arrow = " ▼" if app.sort_descending else " ▲"
        for name in COLUMN_LABELS:
            app.tree.heading(name, text=tr(COLUMN_LABELS[name]) + (arrow if name == app.sort_column else ""))

    def in_library(self, key):
        return (
            key in self.app.cloud.books
            or self.app.db.execute("SELECT 1 FROM books WHERE id=?", (key,)).fetchone() is not None
        )

    def go_to_library(self, key=None):
        """Back to the whole library, with key selected when it is given."""
        app = self.app
        app.search_mode.set("library")
        app.query.set("")
        # "Show in library" should reveal this book without dropping unrelated filters or hidden tags.
        if key and key in app.filter_rows:
            for variable, value in zip((app.location_filter, app.status_filter), app.filter_rows[key]):
                if variable.get() and variable.get() != value:
                    variable.set("")
        app.browser.set_search_mode()
        if key and app.tree.exists(key):
            app.tree.selection_set(key)
            app.tree.focus(key)
            app.tree.see(key)
        elif key:
            # The library has it, but a hidden tag keeps it out of the list: that is said, not left to guess.
            hiding = [
                spelling
                for name, spelling in split_tags(self.book(key).get("Tags")).items()
                if name in app.hidden_tags
            ]
            if hiding:
                app.footer.say(
                    tr("{key} is not listed: it has a hidden tag ({tags}).", key=key, tags="、".join(hiding)),
                    "stopped",
                )

    def has_edition(self, key):
        return self.app.db.execute("SELECT 1 FROM editions WHERE id=?", (key,)).fetchone() is not None

    def select_all(self, _=None):
        """Select every row the list shows now, the filtered ones only. JM results are chosen one at a time."""
        if self.app.search_mode.get() == "library":
            self.app.tree.selection_set(self.app.tree.get_children())
        return "break"
