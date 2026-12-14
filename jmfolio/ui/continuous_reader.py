"""A vertical strip that renders the visible pages and their immediate neighbors."""

from bisect import bisect_right

from PIL import ImageTk

from jmfolio.i18n import tr


GAP = 12
MIN_PAGE_HEIGHT = 120
MAX_IMAGE_HEIGHT = 8192
MAX_IMAGE_WIDTH = 3200


class ContinuousReader:
    def __init__(self, canvas, window, page_count, load_page, on_position):
        self.canvas = canvas
        self.window = window
        self.page_count = page_count
        self.load_page = load_page
        self.on_position = on_position
        self.zoom = 1.0
        self.enabled = False
        self.width = self.height = 1
        self.ends = [0]
        self.content_height = 1
        self.sizes = {}
        self.pending = {}
        self.drawn = {}
        self.failed = set()
        # Why each failed page did not open. With retry, a function that takes a page number, a failed page
        # says why and a click on it asks for it again.
        self.reasons = {}
        self.retry = None
        self.draw_job = self.poll_job = None
        canvas.tag_bind("failed", "<ButtonRelease-1>", self.again)

    @property
    def image_width(self):
        return min(MAX_IMAGE_WIDTH, max(1, round((self.width - 24) * self.zoom)))

    @property
    def strip_width(self):
        return max(self.width, self.image_width + 24)

    def set_zoom(self, value):
        anchor = self.anchor() if self.enabled else None
        self.zoom = value
        if anchor is not None:
            self.clear_pages()
            self.layout(anchor)
            self.canvas.xview_moveto(max(0, (self.strip_width-self.width)/(2*self.strip_width)))
            self.schedule()

    def set_page_count(self, count):
        """More pages are known, as when another chapter of a comic read online was counted: the strip grows
        at its end and stays where it is."""
        if count == self.page_count:
            return
        anchor = self.anchor() if self.enabled else None
        self.page_count = count
        if anchor is not None:
            self.layout(anchor)
            self.schedule()

    def failure(self, index):
        words = tr("Page {page} could not open", page=index + 1)
        if self.retry is not None:
            words += "\n" + self.reasons.get(index, "") + "\n\n" + tr("Click here to try again")
        return words

    def again(self, _=None):
        """A click on a page that did not open: ask for it once more."""
        if self.retry is None:
            return
        tags = self.canvas.gettags("current")
        index = next((int(tag[5:]) for tag in tags if tag.startswith("page-")), None)
        if index is None or index not in self.failed:
            return
        self.failed.discard(index)
        self.reasons.pop(index, None)
        self.retry(index)
        if index in self.drawn:
            self.canvas.delete(self.drawn.pop(index)[0])
        self.schedule()

    def page_height(self, index):
        if index not in self.sizes:
            return max(MIN_PAGE_HEIGHT, round(self.image_width * 1.4))
        width, height = self.sizes[index]
        scale = min(self.image_width / width, MAX_IMAGE_HEIGHT / height)
        return max(MIN_PAGE_HEIGHT, round(height * scale))

    def start(self, page):
        self.enabled = True
        self.width = max(1, self.canvas.winfo_width())
        self.height = max(1, self.canvas.winfo_height())
        self.layout((page, 0))
        self.schedule()

    def stop(self):
        self.enabled = False
        for job in (self.draw_job, self.poll_job):
            if job is not None:
                self.window.after_cancel(job)
        self.draw_job = self.poll_job = None
        self.clear_pages()

    def clear_pages(self):
        for future in self.pending.values():
            future.cancel()
        self.pending.clear()
        self.canvas.delete("continuous")
        self.drawn.clear()

    def page_at(self, y):
        return min(self.page_count - 1, max(0, bisect_right(self.ends, y) - 1))

    def anchor(self):
        top = max(0, int(self.canvas.canvasy(0)))
        page = self.page_at(top)
        offset = max(0, top - self.ends[page])
        extent = self.ends[page + 1] - self.ends[page]
        return page, min(1, offset / extent)

    def position(self):
        return self.anchor()[0]

    def layout(self, anchor):
        self.ends = [0]
        for index in range(self.page_count):
            self.ends.append(self.ends[-1] + GAP + self.page_height(index))
        # Let the final page align to the top even when it is shorter than the window.
        self.content_height = max(self.ends[-1], self.ends[-2] + self.height)
        self.canvas.configure(scrollregion=(0, 0, self.strip_width, self.content_height))
        page, fraction = anchor
        top = self.ends[page]
        pixel_offset = min(self.ends[page + 1] - top - 1,
                           round(fraction * (self.ends[page + 1] - top)))
        self.canvas.yview_moveto((top + pixel_offset) / self.content_height)
        for index, (item, _) in self.drawn.items():
            self.canvas.coords(item, self.strip_width // 2, self.ends[index] + GAP // 2)

    def resize(self, width, height):
        if not self.enabled or min(width, height) < 2:
            return
        anchor = self.anchor()
        if width != self.width:
            self.clear_pages()
        self.width, self.height = width, height
        self.layout(anchor)
        self.schedule()

    def goto(self, page):
        page = max(0, min(page, self.page_count - 1))
        self.canvas.yview_moveto(self.ends[page] / self.content_height)
        self.schedule()

    def scroll(self, pixels):
        self.canvas.yview_scroll(pixels, "units")
        self.schedule()

    def scroll_to(self, *args):
        self.canvas.yview(*args)
        self.schedule()

    def schedule(self):
        if self.enabled and self.draw_job is None:
            self.draw_job = self.window.after_idle(self.draw)

    def draw(self):
        self.draw_job = None
        if not self.enabled or self.width < 25:
            return
        top = max(0, int(self.canvas.canvasy(0)))
        first, last = self.page_at(top), self.page_at(top + self.height - 1)
        order = list(range(first, last + 1))
        if last + 1 < self.page_count:
            order.append(last + 1)
        if first:
            order.append(first - 1)
        visible_or_nearby = set(order)
        self.on_position(first)
        for index in self.pending.keys() - visible_or_nearby:
            self.pending.pop(index).cancel()
        for index in self.drawn.keys() - visible_or_nearby:
            self.canvas.delete(self.drawn.pop(index)[0])
        for index in order:
            if index in self.drawn:
                continue
            failed = index in self.failed
            item = self.canvas.create_text(
                self.strip_width // 2, self.ends[index] + GAP // 2, anchor="n", justify="center",
                text=self.failure(index) if failed else tr("Loading page {page}…", page=index + 1),
                fill="#e4e6e6", tags=("continuous", "failed", f"page-{index}") if failed else ("continuous",),
            )
            self.drawn[index] = (item, None)
            if not failed:
                self.pending[index] = self.load_page(index, (self.image_width, MAX_IMAGE_HEIGHT))
        if self.pending and self.poll_job is None:
            self.poll_job = self.window.after(25, self.poll)

    def poll(self):
        self.poll_job = None
        anchor = self.anchor()
        layout_changed = False
        for index, future in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[index]
            item, _ = self.drawn[index]
            try:
                image, source_size = future.result()
                photo = ImageTk.PhotoImage(image, master=self.window)
            except Exception as error:
                self.failed.add(index)
                self.reasons[index] = str(error)
                self.canvas.itemconfigure(item, text=self.failure(index), tags=("continuous", "failed", f"page-{index}"))
                continue
            old_height = self.page_height(index)
            self.sizes[index] = source_size
            layout_changed |= self.page_height(index) != old_height
            self.canvas.delete(item)
            item = self.canvas.create_image(self.strip_width // 2, self.ends[index] + GAP // 2,
                                            image=photo, anchor="n", tags=("continuous",))
            self.drawn[index] = (item, photo)
        if layout_changed:
            self.layout(anchor)
            self.schedule()
        if self.pending:
            self.poll_job = self.window.after(25, self.poll)
