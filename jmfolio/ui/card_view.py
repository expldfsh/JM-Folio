"""The list as cards: one comic to a row with its cover, or covers side by side in a grid.

The table of the list view stays what holds the rows, their order and the selection, so everything that
fills, sorts and selects keeps working on it; CardView draws those rows on a canvas and turns clicks and
keys into selections of the table. Only the cards in view are drawn, and only their covers are read, so
a library of thousands scrolls as easily as a small one.

This module has no translated text and reads no files itself: the program tells it what a row says and
gives it the pictures.
"""
import tkinter as tk
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from tkinter import font as tkfont

from PIL import Image, ImageTk

from jmfolio.ui import theme

# The ways to show the list: the table, a card to a row, a grid of covers.
VIEWS = ("list", "cards", "tiles")
GAP = 6
PAD = 6
BOX_ON, BOX_OFF = "☑", "☐"
# The cover's place on a card and on a tile, in pixels; a card grows with the font and its cover with it.
CARD_COVER = (72, 96)
TILE_COVER = (150, 200)
# Room kept at the right of a card for its status.
STATUS_WIDTH = 190


class Thumbnails:
    """Small pictures for the cards, made in background threads and kept while they are among the last used.

    get() gives the picture when it is there; otherwise it starts making it and ready() is called, in the
    main thread, once it has arrived.
    """
    KEPT = 200

    def __init__(self, window, ready):
        self.window, self.ready = window, ready
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.kept, self.pending, self.failed = OrderedDict(), {}, set()
        self.job = None

    def get(self, key, load, box):
        """The picture for key in box, a (width, height), or None while there is none. load() opens the
        picture as a PIL image and runs in a background thread."""
        name = (key, box)
        if name in self.kept:
            self.kept.move_to_end(name)
            return self.kept[name]
        if name not in self.pending and name not in self.failed:
            self.pending[name] = self.pool.submit(self.make, load, box)
            if self.job is None:
                self.job = self.window.after(40, self.poll)
        return None

    @staticmethod
    def make(load, box):
        with load() as image:
            image.thumbnail(box, Image.Resampling.LANCZOS)
            return image.convert("RGB")

    def poll(self):
        self.job = None
        arrived = False
        for name, future in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[name]
            try:
                self.kept[name] = ImageTk.PhotoImage(future.result(), master=self.window)
            except Exception:
                # A cover that cannot be read is not tried again for the same file.
                self.failed.add(name)
            arrived = True
        while len(self.kept) > self.KEPT:
            self.kept.popitem(last=False)
        if self.pending:
            self.job = self.window.after(40, self.poll)
        if arrived:
            self.ready()

    def forget(self, keep=lambda key: False):
        """Drop the pictures, the failures and what is on its way, except those whose key keep() names."""
        for store in (self.kept, self.pending):
            for name in [name for name in store if not keep(name[0])]:
                item = store.pop(name)
                if store is self.pending:
                    item.cancel()
        self.failed = {name for name in self.failed if keep(name[0])}

    def close(self):
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self.pool.shutdown(wait=False, cancel_futures=True)


def clip(text, font, width):
    """text, cut short with an ellipsis where it is wider than width."""
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if font.measure(text[:middle] + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…"


def two_lines(text, font, width):
    """text on one line, or on two with the second cut short. The first line is filled; it ends before a word
    in Latin letters rather than inside it, when that word began not far back."""
    text = " ".join(text.split())
    if font.measure(text) <= width:
        return [text]
    low, high = 1, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if font.measure(text[:middle]) <= width:
            low = middle
        else:
            high = middle - 1
    cut = low
    letter = lambda character: character.isascii() and character.isalnum()
    if cut < len(text) and letter(text[cut - 1]) and letter(text[cut]):
        space = text.rfind(" ", max(0, cut - 14), cut)
        if space > 0:
            cut = space
    return [text[:cut].rstrip(), clip(text[cut:].lstrip(), font, width)]


class CardView:
    """A canvas that shows the rows of table as cards ("cards") or as a grid of covers ("tiles").

    describe(row) gives {"title", "author", "number", "tags", "status", "location", "usual"}: usual says that the status
    is the ordinary one, which a tile leaves out. picture(row, box) gives (photo or None, words to show in
    its place). open_row() is what Return and a double click do, delete() what Delete does, select_all()
    what the select-all shortcut does. The table's selectmode and its column of boxes are followed: one row
    at a time in "browse", and a box on each card while the table shows its "check" column.
    """

    def __init__(self, master, table, describe, picture, open_row, delete, select_all, modifier="Control"):
        self.table, self.describe, self.picture = table, describe, picture
        self.open_row = open_row
        self.mode = "cards"
        self.rows, self.place = (), {}
        self.anchor = None
        # The places of the covers and the room for a card's status, at the zoom in use.
        self.card_cover = (theme.px(CARD_COVER[0]), theme.px(CARD_COVER[1]))
        self.tile_cover = (theme.px(TILE_COVER[0]), theme.px(TILE_COVER[1]))
        self.status_width = theme.px(STATUS_WIDTH)
        # The key that adds one card to the selection: Control, and Command too on macOS.
        self.adding = 0x0004 | (0x0008 if master.tk.call("tk", "windowingsystem") == "aqua" else 0)
        self.job = None
        self.cells = (1, 1, 1, 0)
        self.texts = {}
        self.region = self.view = None
        self.extent = 1
        canvas = self.canvas = tk.Canvas(master, highlightthickness=0, borderwidth=0, background=theme.color("window"),
                                         yscrollincrement=1, takefocus=True)
        self.font = tkfont.nametofont("TkDefaultFont")
        self.bold = self.font.copy()
        self.bold.configure(weight="bold", size=self.font.cget("size") + 1)
        self.scrolled = lambda first, last: None
        canvas.configure(yscrollcommand=self.moved)
        canvas.bind("<Configure>", lambda _: self.changed(), add="+")
        canvas.bind("<ButtonPress-1>", self.pressed)
        canvas.bind("<Double-Button-1>", self.double)
        canvas.bind("<MouseWheel>", self.wheel)
        if tk.TkVersion >= 9:
            canvas.bind("<TouchpadScroll>", self.touchpad)
        elif canvas.tk.call("tk", "windowingsystem") == "x11":
            canvas.bind("<Button-4>", lambda _: self.scroll(-90))
            canvas.bind("<Button-5>", lambda _: self.scroll(90))
        for keys, action in (("<Up>", lambda e: self.step(-self.cells[0], e)), ("<Down>", lambda e: self.step(self.cells[0], e)),
                             ("<Left>", lambda e: self.step(-1, e)), ("<Right>", lambda e: self.step(1, e)),
                             ("<Prior>", lambda e: self.step(-self.page(), e)), ("<Next>", lambda e: self.step(self.page(), e)),
                             ("<Home>", lambda e: self.step(-len(self.rows), e)), ("<End>", lambda e: self.step(len(self.rows), e)),
                             ("<Return>", lambda e: self.open_row()), ("<Delete>", lambda e: delete()),
                             (f"<{modifier}-a>", lambda e: select_all()), (f"<{modifier}-A>", lambda e: select_all()),
                             ("<space>", lambda e: self.toggle_current())):
            canvas.bind(keys, lambda event, action=action: (action(event), "break")[1])
        table.bind("<<TreeviewSelect>>", lambda _: self.changed(), add="+")
        theme.listeners.append(self.changed)

    # What the table tells.

    def changed(self, _=None):
        """Draw again soon: rows, their words, the selection, a picture, the size or the colors changed."""
        if self.job is None:
            self.job = self.canvas.after_idle(self.draw)

    def see(self, row):
        """Scroll as little as needed to bring row's card into view."""
        self.arrange()
        if row not in self.place or not self.shown():
            return
        columns, wide, high, left = self.cells
        top = GAP + (self.place[row] // columns) * (high + GAP)
        first, view = self.canvas.canvasy(0), self.canvas.winfo_height()
        if top - GAP < first:
            self.canvas.yview_moveto(max(0, top - GAP) / self.extent)
        elif top + high + GAP > first + view:
            self.canvas.yview_moveto((top + high + GAP - view) / self.extent)
        self.changed()

    def shown(self):
        return bool(self.canvas.winfo_manager())

    def visible(self):
        """The rows whose cards are in view now."""
        if not self.shown():
            return []
        self.arrange()
        columns, wide, high, left = self.cells
        first, last = self.span()
        return list(self.rows[first * columns:(last + 1) * columns])

    # Scrolling.

    def moved(self, first, last):
        self.scrolled(first, last)
        # The canvas reports its place after every change of its scroll region too; only a new place is drawn.
        if (first, last) != self.view:
            self.view = (first, last)
            self.changed()

    def yview(self, *arguments):
        self.canvas.yview(*arguments)

    def scroll(self, pixels):
        self.canvas.yview_scroll(pixels, "units")
        return "break"

    def wheel(self, event):
        # Tk 9 reports 120 for a notch of the wheel on every system; Tk 8.6 on macOS reports single steps.
        old_mac = tk.TkVersion < 9 and self.canvas.tk.call("tk", "windowingsystem") == "aqua"
        return self.scroll(round(-event.delta * (30 if old_mac else 0.75)))

    def touchpad(self, event):
        try:
            _, dy = (int(value) for value in self.canvas.tk.splitlist(self.canvas.tk.call("tk::PreciseScrollDeltas", event.delta)))
        except (tk.TclError, ValueError):
            return "break"
        return self.scroll(round(-dy * float(self.canvas.tk.call("tk", "scaling")) * 0.75))

    # Layout.

    def sizes(self):
        """The heights the fonts need: (card height, tile width, tile height, title line, text line)."""
        title, line = self.bold.metrics("linespace"), self.font.metrics("linespace")
        card = max(self.card_cover[1], 2 * title + 2 * line + 10) + 2 * PAD
        tile_wide = self.tile_cover[0] + 2 * PAD
        tile_high = self.tile_cover[1] + 2 * PAD + 4 + 2 * line + 3 * line + 4
        return card, tile_wide, tile_high, title, line

    def arrange(self):
        """Read the rows and work out the grid: columns, the size of a cell and the left edge."""
        self.rows = self.table.get_children()
        self.place = {row: index for index, row in enumerate(self.rows)}
        width, height = max(self.canvas.winfo_width(), 1), max(self.canvas.winfo_height(), 1)
        card, tile_wide, tile_high, _, _ = self.sizes()
        if self.mode == "cards":
            self.cells = (1, max(width - 2 * GAP, 60), card, GAP)
        else:
            columns = max(1, (width - GAP) // (tile_wide + GAP))
            # The grid sits in the middle of the width that is left over.
            self.cells = (columns, tile_wide, tile_high, max(GAP, (width - columns * (tile_wide + GAP) + GAP) // 2))
        columns, wide, high, left = self.cells
        lines = -(-len(self.rows) // columns)
        self.extent = max(GAP + lines * (high + GAP), height)
        region = (0, 0, width, self.extent)
        if region != self.region:
            self.region = region
            self.canvas.configure(scrollregion=region)

    def span(self):
        """The first and last line of cards in view."""
        columns, wide, high, left = self.cells
        top, view = self.canvas.canvasy(0), self.canvas.winfo_height()
        lines = -(-len(self.rows) // columns)
        return max(0, int((top - GAP) // (high + GAP))), min(lines - 1, int((top + view) // (high + GAP)))

    def page(self):
        columns, wide, high, left = self.cells
        return max(1, self.canvas.winfo_height() // (high + GAP)) * columns

    def boxes(self):
        display = tuple(self.table["displaycolumns"])
        return display == ("#all",) or "check" in display

    def single(self):
        return str(self.table.cget("selectmode")) == "browse"

    # Drawing.

    def draw(self):
        self.job = None
        canvas = self.canvas
        if not self.shown():
            return
        canvas.delete("all")
        self.arrange()
        columns, wide, high, left = self.cells
        key = (self.mode, canvas.winfo_width())
        if self.texts.get("for") != key:
            # Lines were cut for another width.
            self.texts = {"for": key}
        selected = set(self.table.selection())
        boxes = self.boxes()
        first, last = self.span()
        for line in range(first, last + 1):
            for column in range(columns):
                index = line * columns + column
                if index >= len(self.rows):
                    break
                row = self.rows[index]
                x, y = left + column * (wide + GAP), GAP + line * (high + GAP)
                (self.card if self.mode == "cards" else self.tile)(row, x, y, wide, high, row in selected, boxes)

    def frame(self, x, y, wide, high, chosen):
        self.canvas.create_rectangle(x, y, x + wide, y + high, fill=theme.color("card_selected" if chosen else "card"),
                                     outline=theme.color("card_selected_border" if chosen else "card_border"))

    def cover(self, row, x, y, box):
        """The cover in its box, or the box in a quiet color with the words that say why there is none."""
        canvas = self.canvas
        photo, words = self.picture(row, box)
        if photo is not None:
            canvas.create_image(x + box[0] // 2, y + box[1] // 2, image=photo)
            return
        canvas.create_rectangle(x, y, x + box[0], y + box[1], fill=theme.color("placeholder"), outline="")
        if words:
            canvas.create_text(x + box[0] // 2, y + box[1] // 2, text=words, width=box[0] - 8, justify="center",
                               font=self.font, fill=theme.color("muted"))

    def box(self, x, y, chosen):
        """The box Multi-select puts on a card, over the corner of its cover."""
        canvas, side = self.canvas, self.font.metrics("linespace") + 4
        canvas.create_rectangle(x, y, x + side, y + side, fill=theme.color("card"), outline=theme.color("card_border"))
        canvas.create_text(x + side // 2, y + side // 2, text=BOX_ON if chosen else BOX_OFF, font=self.font, fill=theme.color("text"))

    def words(self, row, about, width):
        """The lines of a card, cut to width once and kept until the row says something else."""
        signature = (about["title"], about["author"], about["number"], about["tags"], width)
        kept = self.texts.get(row)
        if kept is None or kept[0] != signature:
            second = "　".join(part for part in (about["author"], about["number"]) if part)
            kept = (signature, two_lines(about["title"], self.bold, width), clip(second, self.font, width),
                    clip(about["tags"], self.font, width), clip(about["author"], self.font, width))
            self.texts[row] = kept
        return kept[1:]

    def card(self, row, x, y, wide, high, chosen, boxes):
        canvas, about = self.canvas, self.describe(row)
        _, _, _, title_line, line = self.sizes()
        self.frame(x, y, wide, high, chosen)
        cover_high = high - 2 * PAD
        box = (round(cover_high * self.card_cover[0] / self.card_cover[1]), cover_high)
        self.cover(row, x + PAD, y + PAD, box)
        if boxes:
            self.box(x + PAD + 2, y + PAD + 2, chosen)
        left = x + PAD + box[0] + 12
        room = max(40, x + wide - left - self.status_width)
        title, second, tags, _ = self.words(row, about, room)
        strong = theme.color("selectfg" if chosen and theme.dark() else "text")
        top = y + PAD + 2
        canvas.create_text(left, top, text="\n".join(title), anchor="nw", font=self.bold, fill=strong)
        top += 2 * title_line + 4
        canvas.create_text(left, top, text=second, anchor="nw", font=self.font, fill=theme.color("accent"))
        canvas.create_text(left, top + line + 4, text=tags, anchor="nw", font=self.font, fill=theme.color("muted"))
        canvas.create_text(x + wide - 10, y + PAD + 4 + line, text=clip(about["location"], self.font, self.status_width - 20),
                           anchor="ne", font=self.font, fill=theme.color("accent"))
        canvas.create_text(x + wide - 10, y + PAD + 4, text=clip(about["status"], self.font, self.status_width - 20), anchor="ne",
                           font=self.font, fill=theme.color("muted"))

    def tile(self, row, x, y, wide, high, chosen, boxes):
        canvas, about = self.canvas, self.describe(row)
        _, _, _, _, line = self.sizes()
        self.frame(x, y, wide, high, chosen)
        self.cover(row, x + PAD, y + PAD, self.tile_cover)
        if boxes:
            self.box(x + PAD + 2, y + PAD + 2, chosen)
        room = wide - 2 * PAD
        signature = (about["title"], about["author"], room, "tile")
        kept = self.texts.get(row)
        if kept is None or kept[0] != signature:
            kept = self.texts[row] = (signature, two_lines(about["title"], self.font, room), clip(about["author"], self.font, room))
        top = y + PAD + self.tile_cover[1] + 4
        canvas.create_text(x + PAD, top, text="\n".join(kept[1]), anchor="nw", font=self.font, fill=theme.color("text"))
        canvas.create_text(x + PAD, top + 2 * line, text=kept[2], anchor="nw", font=self.font, fill=theme.color("accent"))
        canvas.create_text(x + PAD, top + 3 * line, text=clip(about["location"], self.font, room),
                           anchor="nw", font=self.font, fill=theme.color("accent"))
        if not about["usual"]:
            canvas.create_text(x + PAD, top + 4 * line, text=clip(about["status"], self.font, room), anchor="nw", font=self.font,
                               fill=theme.color("muted"))

    # The pointer and the keys.

    def at(self, event):
        """(row, whether the pointer is on its box) for a place on the canvas; (None, False) between cards."""
        columns, wide, high, left = self.cells
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        line, column = int((y - GAP) // (high + GAP)), int((x - left) // (wide + GAP))
        if not (0 <= column < columns) or line < 0:
            return None, False
        inside_x, inside_y = x - left - column * (wide + GAP), y - GAP - line * (high + GAP)
        index = line * columns + column
        if index >= len(self.rows) or inside_x > wide or inside_y > high:
            return None, False
        side = self.font.metrics("linespace") + 4
        return self.rows[index], self.boxes() and PAD <= inside_x <= PAD + 4 + side and PAD <= inside_y <= PAD + 4 + side

    def pressed(self, event):
        self.canvas.focus_set()
        row, on_box = self.at(event)
        if row is None:
            return
        table = self.table
        if self.single():
            table.selection_set(row)
        elif event.state & 0x0001 and self.anchor in self.place and not on_box:
            # Shift: everything from the card clicked before to this one.
            first, last = sorted((self.place[self.anchor], self.place[row]))
            table.selection_set(self.rows[first:last + 1])
            table.focus(row)
            return
        elif on_box or self.boxes() or event.state & self.adding:
            # A box, any card while the boxes show, or Control: this card alone changes.
            table.selection_toggle(row)
        else:
            table.selection_set(row)
        table.focus(row)
        self.anchor = row

    def double(self, event):
        row, on_box = self.at(event)
        if row is not None and not on_box:
            self.open_row()

    def current(self):
        """The card the keys start from: the one last clicked or moved to, if it is still selected."""
        focus = self.table.focus()
        if focus in self.place:
            return focus
        chosen = [row for row in self.table.selection() if row in self.place]
        return chosen[0] if chosen else None

    def step(self, amount, event=None):
        """Move the selection by amount cards; with Shift, extend it from where it started."""
        if not self.rows:
            return
        current = self.current()
        if current is None:
            target = 0 if amount > 0 else len(self.rows) - 1
        else:
            target = max(0, min(len(self.rows) - 1, self.place[current] + amount))
            if abs(amount) == self.cells[0] and self.cells[0] > 1 and not 0 <= self.place[current] + amount < len(self.rows):
                # No card above or below in the grid: stay.
                target = self.place[current]
        row = self.rows[target]
        if event is not None and event.state & 0x0001 and not self.single() and self.anchor in self.place:
            first, last = sorted((self.place[self.anchor], target))
            self.table.selection_set(self.rows[first:last + 1])
        else:
            self.table.selection_set(row)
            self.anchor = row
        self.table.focus(row)
        self.see(row)

    def toggle_current(self):
        current = self.current()
        if current is not None and not self.single():
            self.table.selection_toggle(current)
