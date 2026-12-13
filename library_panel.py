"""Single-comic actions for My Library. No catalog writes or network calls here."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

import dialogs
import menus
import theme

from i18n import tr


@dataclass(frozen=True)
class Selection:
    """A local catalog row can exist without a ZIP. An R2 row can exist without either."""
    key: str
    listed: bool
    local: frozenset[str]
    remote: frozenset[str]
    connection: str = ""
    verified: bool = False
    writable: bool = False
    missing: bool = False
    position: int = 0
    transfer: str = ""
    reviews: int = 0

    @property
    def read_label(self):
        if not self.local:
            return tr("Read online")
        if len(self.local) == 1 and self.position:
            return tr("Continue · page {page}", page=self.position + 1)
        return tr("Read")

    def online_prompt(self):
        if self.transfer == "running":
            return tr("Downloading…"), tr("This comic is downloading. Read online in the meantime?")
        if self.transfer == "waiting":
            return tr("Waiting to download"), tr("This comic is queued for download. Read online in the meantime?")
        if self.missing:
            return tr("Local file missing"), tr("The local file could not be found. Read online?")
        if self.remote and self.verified:
            return tr("Cloud only"), tr("This comic is only in the cloud. Read online?")
        if self.connection and not self.verified:
            return tr("Cloud unverified"), tr("No local file is available. Try reading online?")
        return tr("Not downloaded"), tr("This comic has not been downloaded to this device. Read online?")

    @property
    def can_write(self):
        return bool(self.connection and self.verified and self.writable)

    @property
    def mismatch(self):
        return bool(self.verified and self.local and self.remote and self.local != self.remote)

    def rows(self):
        """Full rows and pairs of actions in reading order. No placeholders for absent features."""
        rows = [("read",)]
        if not self.local:
            if self.transfer in ("waiting", "running", "cancelling", "failed"):
                rows.append(("transfer",))
                if self.transfer == "failed":
                    rows.append(("import",))
            elif self.remote:
                rows.append(("save", "import") if self.verified else ("import",))
            else:
                rows.append(("download", "import"))
        elif self.mismatch:
            rows.append(("compare",))
        elif self.can_write and not self.remote:
            rows.append(("upload",))
        if self.reviews:
            rows.append(("review",))
        rows.append(("comments", "update"))
        if self.listed:
            rows.append(("manage", "delete"))
        elif self.remote and self.can_write:
            rows.append(("delete",))
        return rows

    @property
    def cloud_block(self):
        if not self.remote:
            return ""
        if not self.verified:
            return tr("Refresh the cloud catalog before deleting cloud copies.")
        if not self.can_write:
            return tr("This cloud library is read-only. Cloud copies cannot be deleted.")
        return ""


class LibraryPanel(ttk.Frame):
    """The single selection panel shares the side column with the batch and JM result panels."""
    def __init__(self, parent, commands, wrap):
        super().__init__(parent)
        self.columnconfigure((0, 1), weight=1, uniform="actions")
        self.gap = theme.px(3)
        self.buttons = {}
        labels = {
            "read": tr("Read"), "download": tr("Download to library"), "save": tr("Save to this device"),
            "import": tr("Import ZIP…"), "upload": tr("Upload to cloud"), "compare": tr("Resolve editions…"),
            "comments": tr("Comments"), "update": tr("Update details…"), "manage": tr("Manage files…"),
            "delete": tr("Delete…"), "review": "",
        }
        for name, label in labels.items():
            style = {"read": "Read.TButton", "delete": "Delete.TButton"}.get(name, "TButton")
            command = self.show_updates if name == "update" else commands[name]
            self.buttons[name] = ttk.Button(self, text=label, command=command, style=style, width=1)
        self.menu = tk.Menu(self, tearoff=False)
        self.menu.add_command(label=tr("Edit manually"), command=commands["edit"])
        self.menu.add_command(label=tr("Check for updates on JM"), command=commands["verify"])
        self.notice = dialogs.WrapLabel(self, wrap, justify="left", foreground=theme.color("muted"))
        self.status = dialogs.WrapLabel(self, wrap, justify="left")
        self.transfer = ttk.Frame(self)
        self.choices = ()
        self.controls = [ttk.Button(self.transfer, width=1, command=lambda i=i: self.choices[i][1]())
                         for i in range(2)]
        self.layout = None

    def show_updates(self):
        anchor = self.buttons["update"]
        menu = menus.Popup(self.menu, anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height(),
                           descriptions=(tr("Change the title, author, tags or notes."),
                                         tr("Check details and comic files. Matching ZIPs are updated automatically.")))
        menu.mark(0)

    def show(self, selection, *, busy=False, pending=False, progress="", choices=()):
        buttons = self.buttons
        buttons["read"].configure(text=selection.read_label)
        if selection.reviews:
            buttons["review"].configure(text=tr("Review recognition ({count})", count=selection.reviews))
        rows = selection.rows()
        self.choices = choices
        if ("transfer",) in rows:
            self.status.configure(text=progress, foreground=theme.color("error" if selection.transfer == "failed" else "muted"))
            for button, (label, _) in zip(self.controls, choices):
                button.configure(text=label, state="disabled" if busy else "normal")
        notice = selection.cloud_block if not selection.listed else ""
        self.notice.configure(text=notice)
        for name, button in buttons.items():
            blocked = busy or (pending and name in ("save", "upload", "compare", "import", "manage", "delete"))
            button.configure(state="disabled" if blocked else "normal")
        # Progress ticks only replace text. Keep keyboard focus and geometry between ticks.
        layout = rows, len(choices), bool(notice)
        if layout == self.layout:
            return
        self.layout = layout
        for widget in self.grid_slaves():
            widget.grid_remove()
        for button in self.controls:
            button.pack_forget()
        for i, button in enumerate(self.controls[:len(choices)]):
            button.pack(side="left", fill="x", expand=True, padx=(2 * self.gap if i else 0, 0))
        row = 0
        for names in rows:
            if names == ("transfer",):
                self.status.grid(row=row, columnspan=2, sticky="w", pady=self.gap)
                row += 1
                if choices:
                    self.transfer.grid(row=row, columnspan=2, sticky="ew", pady=self.gap)
                    row += 1
                continue
            for column, name in enumerate(names):
                pair = len(names) == 2
                padx = ((0, self.gap) if column == 0 else (self.gap, 0)) if pair else 0
                pady = (0, 3 * self.gap) if name == "read" else self.gap
                buttons[name].grid(row=row, column=column, columnspan=1 if pair else 2, sticky="nsew",
                                   padx=padx, pady=pady)
            row += 1
        if notice:
            self.notice.grid(row=row, columnspan=2, sticky="w", pady=self.gap)


def choose_editions(parent, selection):
    """Explain the direction and size of a replacement before the existing final confirmation."""
    dialog = dialogs.Window(parent)
    dialog.title(tr("Resolve editions…"))
    dialog.transient(parent)
    dialog.resizable(False, False)
    body = ttk.Frame(dialog, padding=theme.px(16))
    body.pack(fill="both", expand=True)
    dialogs.WrapLabel(body, 410, text=tr("Which editions of {key} should be kept?", key=selection.key),
                      font="TkHeadingFont").pack(anchor="w")
    result = []

    def choose(direction):
        result.append(direction)
        dialog.destroy()

    local = len(selection.local - selection.remote)
    cloud = len(selection.remote - selection.local)
    options = [("cloud", tr("Use cloud editions"),
                tr("Download {download}. Move {remove} local versions to Recently Deleted.", download=cloud, remove=local))]
    if selection.can_write:
        options.append(("local", tr("Use local editions"),
                        tr("Upload {upload}. Permanently delete {remove} cloud versions for everyone.",
                           upload=local, remove=cloud)))
    for direction, label, text in options:
        ttk.Button(body, text=label, command=lambda value=direction: choose(value)).pack(
            fill="x", pady=(theme.px(12), theme.px(4)))
        dialogs.WrapLabel(body, 410, text=text, justify="left").pack(anchor="w")
    if selection.cloud_block:
        dialogs.WrapLabel(body, 410, text=selection.cloud_block, foreground=theme.color("muted")).pack(
            anchor="w", pady=(theme.px(8), 0))
    cancel = ttk.Button(body, text=tr("Cancel"), command=dialog.destroy)
    cancel.pack(anchor="e", pady=(theme.px(14), 0))
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    dialog.grab_set()
    cancel.focus_set()
    dialog.wait_window()
    return result[0] if result else None
