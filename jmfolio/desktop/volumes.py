"""Page sources and reading positions for local ZIPs, cloud copies and JM."""

import re
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from jmfolio.desktop.constants import PAGES_AHEAD
from jmfolio.desktop.images import file_image, page_image
from jmfolio.i18n import (
    tr,
)
from jmfolio.library.library_files import (
    chapters_of,
)
from jmfolio.library.library_store import (
    timestamp,
)
from jmfolio.library.listing_ocr import clean_title


def chapter_name(number, label):
    """How the reader names chapter number, counted from 1: by its own name, or by its number when it has none
    or its name is a number. A name that does not show the number gets it in front."""
    label = str(label or "").strip()
    if not label or label.isdigit():
        return tr("Chapter {number}", number=int(label) if label else number)
    return label if number in map(int, re.findall(r"\d+", label)) else f"{number}. {label}"


class LibraryVolume:
    """An edition in the library as the reader sees it: its pages come out of the ZIP."""

    online = False
    complete = True

    def __init__(self, app, key, fingerprint, path, names, position):
        self.app = app
        self.key, self.fingerprint, self.path, self.names = key, fingerprint, path, names
        self.id = (key, fingerprint)
        self.title = self.app.catalog.book(key).get("Clean title") or key
        self.total = len(names)
        self.start = self.saved = max(0, min(position or 0, self.total - 1))
        # The folders of the ZIP are its chapters: a download from JMComic has one for each.
        self.sections = [
            (chapter_name(number, label), first, count)
            for number, (label, first, count) in enumerate(chapters_of(names), 1)
        ]

    def chapters(self):
        """The chapters as (name, index of the first page, number of pages); [] for a comic that has none."""
        return self.sections

    def page(self, index, size, with_dimensions):
        """A future of page index, from 0, as a picture of at most size; with the page's own dimensions when asked."""
        return self.app.pool.submit(page_image, self.path, self.names[index], size, with_dimensions, True)

    def moved(self, position):
        """Reading reached position: saved with the edition, and with it when the comic was last read."""
        app = self.app
        if position == self.saved:
            return
        with app.db:
            app.db.execute(
                "UPDATE editions SET position=?, read_at=? WHERE id=? AND hash=?",
                (position, timestamp(), self.key, self.fingerprint),
            )
        self.saved = position
        if self.key in app.sort_data:
            app.sort_data[self.key]["read"] = app.db.execute(
                "SELECT max(read_at) FROM editions WHERE id=?", (self.key,)
            ).fetchone()[0]
            if app.sort_column == "read":
                app.catalog.sort_catalog()

    def closed(self):
        if self.app.catalog.current() == self.key:
            self.app.catalog.detail()


class CloudVolume(LibraryVolume):
    """A checked temporary ZIP. Its reading position belongs to this device and this edition."""

    def __init__(self, app, key, digest, path, pages, identity, metadata, manifest):
        self.app = app
        self.metadata, self.manifest = metadata, manifest
        app.db.execute(
            "CREATE TABLE IF NOT EXISTS r2_reading(connection TEXT,id TEXT,hash TEXT,position INTEGER,PRIMARY KEY(connection,id,hash))"
        )
        self.connection = app.cloud.identifier
        row = app.db.execute(
            "SELECT position FROM r2_reading WHERE connection=? AND id=? AND hash=?",
            (self.connection, key, digest),
        ).fetchone()
        super().__init__(app, key, digest, path, pages, row[0] if row else 0)
        self.title += " · " + tr("Read from cloud")
        self.id = identity
        self.jobs = []
        app.cloud_volumes.add(self)

    def page(self, index, size, with_dimensions):
        job = super().page(index, size, with_dimensions)
        self.jobs = [f for f in self.jobs if not f.done()]
        self.jobs.append(job)
        return job

    def moved(self, position):
        if position != self.saved:
            with self.app.db:
                self.app.db.execute(
                    "INSERT OR REPLACE INTO r2_reading VALUES(?,?,?,?)",
                    (self.connection, self.key, self.fingerprint, position),
                )
            self.saved = position

    def closed(self):
        self.app.cloud_volumes.discard(self)

        def clean(_=None):
            if all(f.done() for f in self.jobs):
                self.path.unlink(missing_ok=True)

        for job in self.jobs:
            job.add_done_callback(clean)
        clean()


class PageError(Exception):
    """A page that cannot be shown. Its text is for the reader's window."""


class OnlineVolume:
    """A JMComic comic read without downloading it. Its pages are fetched as they are needed, and a few
    ahead, into a folder of the library's temporary folder that goes when the reader closes. Nothing is
    added to the library.

    The chapters follow one another as one comic. lengths are the page counts of the chapters known when
    the reader opens, the first one at least; the others are read in the background, each adding its
    pages to total, until complete."""

    online = True
    # Chapters whose page lists are read at the same time.
    COUNTERS = 3

    def __init__(self, app, number, reading, lengths):
        self.app = app
        self.number, self.reading = number, reading
        self.key = "JM" + number
        self.id = ("online", number)
        title = reading.details.get("title", "")
        self.title = tr("{title} · reading online", title=clean_title(title) or title or self.key)
        self.lengths = list(lengths)
        self.titles = list(getattr(reading, "titles", None) or [])
        self.total = sum(self.lengths)
        self.complete = len(self.lengths) >= reading.chapters
        # Why the chapters not counted yet could not be, when that is so.
        self.problem = ""
        self.counting = False
        self.start = max(0, min(self.app.online_positions.get(number, 0), self.total - 1))
        self.folder = Path(tempfile.mkdtemp(prefix=f"reading-{number}-", dir=self.app.temp_dir))
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.lock = threading.Lock()
        self.pages = {}
        self.shut = False
        self.app.online_volumes.add(self)
        self.count()

    def count(self):
        """Read the page lists of the chapters not counted yet in the background, from the first of them on and
        a few at a time. A chapter's pages count once every chapter before it is counted, because the pages
        are numbered through the whole comic."""
        if self.counting or self.shut or len(self.lengths) >= self.reading.chapters:
            return
        self.counting, self.problem = True, ""
        waiting = iter(range(len(self.lengths), self.reading.chapters))
        found = {}
        running = [min(self.COUNTERS, self.reading.chapters - len(self.lengths))]

        def work():
            try:
                while not self.shut and not self.problem:
                    with self.lock:
                        chapter = next(waiting, None)
                    if chapter is None:
                        break
                    length = self.reading.pages(chapter)
                    with self.lock:
                        found[chapter] = length
                        while len(self.lengths) in found:
                            self.lengths.append(found.pop(len(self.lengths)))
            except Exception as error:
                self.problem = self.app.reading.page_problem(error)
            finally:
                with self.lock:
                    running[0] -= 1
                    if not running[0]:
                        self.counting = False

        for _ in range(running[0]):
            threading.Thread(target=work, daemon=True).start()

    def chapters(self):
        """The chapters as (name, index of the first page, number of pages); [] for a comic that has only one.
        The number of pages is None until the chapter is counted, and the first page is None until every
        chapter before it is."""
        with self.lock:
            lengths = list(self.lengths)
        found, first = [], 0
        for number in range(self.reading.chapters):
            count = lengths[number] if number < len(lengths) else None
            found.append(
                (chapter_name(number + 1, self.titles[number] if number < len(self.titles) else ""), first, count)
            )
            first = first + count if first is not None and count is not None else None
        return found if len(found) > 1 else []

    def poll(self):
        """For the reader, now and then: True when more pages have become known since it last asked."""
        with self.lock:
            total, complete = sum(self.lengths), len(self.lengths) >= self.reading.chapters
        changed = (total, complete) != (self.total, self.complete)
        self.total, self.complete = total, complete
        return changed

    def where(self, index):
        """Page index of the comic as (chapter, page of that chapter)."""
        with self.lock:
            lengths = list(self.lengths)
        for chapter, length in enumerate(lengths):
            if index < length:
                return chapter, index
            index -= length
        raise IndexError(index)

    def file(self, index, quiet=False):
        """The file of page index, fetched if it is not there. The first thread to ask fetches; others wait
        for it. A page that failed stays failed until retry(), except when only fetching ahead failed."""
        with self.lock:
            state = self.pages.get(index)
            if (
                state is not None
                and not quiet
                and state["quiet"]
                and state["ready"].is_set()
                and state["error"] is not None
            ):
                # It failed while it was fetched ahead; now it is wanted, it gets a try of its own.
                state = None
            mine = state is None
            if mine:
                state = self.pages[index] = {
                    "ready": threading.Event(),
                    "path": None,
                    "error": None,
                    "quiet": quiet,
                }
        if mine:
            try:
                if self.shut:
                    raise self.app.jm_source.Cancelled("the reader closed")
                chapter, page = self.where(index)
                state["path"] = self.reading.fetch(chapter, page, self.folder)
            except Exception as error:
                state["error"] = error
            finally:
                state["ready"].set()
        else:
            state["ready"].wait()
        if state["error"] is not None:
            raise state["error"]
        return state["path"]

    def ahead(self, index):
        """Fetch the pages that reading reaches after index, so that they are there when it does."""
        for later in range(index + 1, min(index + 1 + PAGES_AHEAD, self.total)):
            with self.lock:
                known = later in self.pages
            if not known and not self.shut:
                self.pool.submit(self.quietly, later)

    def quietly(self, index):
        try:
            self.file(index, quiet=True)
        except Exception:
            # It says so when reading gets there.
            pass

    def picture(self, index, size, with_dimensions):
        try:
            return file_image(self.file(index), size, with_dimensions, True)
        except Exception as error:
            raise PageError(self.app.reading.page_problem(error)) from error

    def page(self, index, size, with_dimensions):
        self.ahead(index)
        return self.pool.submit(self.picture, index, size, with_dimensions)

    def retry(self, index):
        """Forget that page index failed, so that it is fetched again when it is next asked for."""
        with self.lock:
            state = self.pages.get(index)
            if state is not None and state["ready"].is_set() and state["error"] is not None:
                del self.pages[index]

    def moved(self, position):
        self.app.online_positions[self.number] = position

    def closed(self):
        """The reader closed: stop fetching, and delete the pages once the fetches under way have ended."""
        self.shut = True
        self.app.online_volumes.discard(self)
        self.pool.shutdown(wait=False, cancel_futures=True)
        threading.Thread(target=self.discard, daemon=True).start()
        selection = self.app.tree.selection()
        if len(selection) == 1 and selection[0] in (self.key, "jm:" + self.number):
            self.app.catalog.detail()

    def discard(self):
        self.pool.shutdown(wait=True)
        shutil.rmtree(self.folder, ignore_errors=True)
