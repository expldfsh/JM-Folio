"""Single-comic actions for My Library. No catalog writes or network calls here."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

from jmfolio.ui import dialogs
from jmfolio.ui import menus
from jmfolio.ui import task_feedback
from jmfolio.ui import theme

from jmfolio.i18n import tr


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

    def rows(self, pending=False):
        """Full rows and pairs of actions in reading order. No placeholders for absent features."""
        rows = [("read",)]
        cloud_delete_only = not self.listed and self.remote and self.can_write and not pending
        if not self.local:
            if self.transfer in ("waiting", "running", "cancelling", "failed"):
                rows.append(("transfer",))
                if self.transfer == "failed" and not cloud_delete_only and not pending:
                    rows.append(("import",))
            elif not pending:
                if cloud_delete_only:
                    rows.append(("save",))
                elif self.remote:
                    rows.append(("save", "import") if self.verified else ("import",))
                else:
                    rows.append(("download", "import"))
        elif self.mismatch and not pending:
            rows.append(("compare",))
        elif self.can_write and not self.remote and not pending:
            rows.append(("upload",))
        if self.reviews:
            rows.append(("review",))
        rows.append(("comments", "update"))
        if self.listed and not pending:
            rows.append(("manage", "delete"))
        elif cloud_delete_only:
            rows.append(("import", "delete"))
        return rows

    @property
    def delete_options(self):
        options = []
        if self.local and self.listed:
            options.append("files")
        if self.listed:
            options.append("entry")
        if self.remote and self.can_write:
            options.append("cloud")
        return tuple(options)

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
            "read": tr("Read"), "download": tr("Download locally"), "save": tr("Save to this device"),
            "import": tr("Import existing ZIP or CBZ…"), "upload": tr("Upload to cloud"), "compare": tr("Resolve editions…"),
            "comments": tr("Comments"), "update": tr("Update details…"), "manage": tr("Manage files…"),
            "delete": tr("Delete…"), "review": "",
        }
        for name, label in labels.items():
            style = {"read": "Read.TButton", "delete": "Delete.TButton"}.get(name, "TButton")
            command = self.show_updates if name == "update" else commands[name]
            self.buttons[name] = ttk.Button(self, text=label, command=command, style=style, width=1,
                                            padding=(min(theme.px(4), 5), 5))
        # Clam's border and default padding stay in pixels when Tk scales the font.
        regular = self.buttons["comments"].winfo_reqheight()
        self.read_extra = max(0, round((1.2 * regular - self.buttons["read"].winfo_reqheight()) / 2))
        self.menu = tk.Menu(self, tearoff=False)
        self.menu.add_command(label=tr("Edit manually"), command=commands["edit"])
        self.menu.add_command(label=tr("Check for updates on JM"), command=commands["verify"])
        self.notice = dialogs.WrapLabel(self, wrap, justify="left", foreground=theme.color("muted"))
        self.status = dialogs.WrapLabel(self, wrap, justify="left")
        self.bar = task_feedback.ProgressBar(self)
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

    def show(self, selection, *, busy=False, pending=False, progress="", choices=(), task=None):
        buttons = self.buttons
        buttons["read"].configure(text=selection.read_label)
        if selection.reviews:
            buttons["review"].configure(text=tr("Review recognition ({count})", count=selection.reviews))
        rows = selection.rows(pending)
        self.choices = choices
        show_bar = ("transfer",) in rows and selection.transfer == "running"
        self.bar.show(task if show_bar else None)
        if ("transfer",) in rows:
            role = {"failed": "error", "waiting": "warning", "cancelling": "warning"}.get(selection.transfer, "transfer")
            self.status.configure(text=progress, foreground=theme.color(role), font="TkHeadingFont")
            for button, (label, _) in zip(self.controls, choices):
                button.configure(text=label, state="disabled" if busy else "normal")
        notice = selection.cloud_block if not selection.listed else ""
        self.notice.configure(text=notice)
        for button in buttons.values():
            button.configure(state="disabled" if busy else "normal")
        # Progress ticks only replace text. Keep keyboard focus and geometry between ticks.
        layout = rows, len(choices), bool(notice), show_bar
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
                self.status.grid(row=row, columnspan=2, sticky="w", pady=self.gap if show_bar else 3 * self.gap)
                row += 1
                if show_bar:
                    self.bar.grid(row=row, columnspan=2, sticky="ew", pady=(0, self.gap))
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
                                   padx=padx, pady=pady, ipady=self.read_extra if name == "read" else 0)
            row += 1
        if notice:
            self.notice.grid(row=row, columnspan=2, sticky="w", pady=self.gap)


def edition_choices(selection):
    """Only describe changes to editions that are absent on the other side."""
    def editions(count):
        return tr("1 edition") if count == 1 else tr("{count} editions", count=count)

    local = len(selection.local - selection.remote)
    cloud = len(selection.remote - selection.local)
    keep_cloud, keep_local = [], []
    if cloud:
        keep_cloud.append(tr("Download {editions}.", editions=editions(cloud)))
        keep_local.append(tr("Permanently delete {editions} from the cloud for everyone.", editions=editions(cloud)))
    if local:
        keep_cloud.append(tr("Move {editions} to Recently Deleted.", editions=editions(local)))
        keep_local.insert(0, tr("Upload {editions}.", editions=editions(local)))
    yield "cloud", tr("Use cloud editions"), " ".join(keep_cloud)
    if selection.can_write:
        yield "local", tr("Use local editions"), " ".join(keep_local)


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

    for direction, label, text in edition_choices(selection):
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


def confirm_cloud_deletion(parent, name, count):
    if count == 1:
        prompt = tr("Permanently delete the cloud copy of {name}? Everyone using this cloud library will "
                    "lose access to it. This cannot be undone.", name=name)
    else:
        prompt = tr("Permanently delete all {count} cloud editions of {name}? Everyone using this cloud library will "
                    "lose access to them. This cannot be undone.", name=name, count=count)
    return dialogs.confirm_action(parent, tr("Permanently delete cloud copies?"), prompt, tr("Delete permanently"))


def choose_deletion(parent, selection, name):
    """Choose one local scope and optionally R2. Return only fully confirmed actions."""
    options = selection.delete_options
    if not options:
        return frozenset()
    title = tr("Delete comic")
    labels = {"files": tr("Remove local files only"), "entry": tr("Remove from this library"),
              "cloud": tr("Permanently delete cloud copies")}
    descriptions = {
        "files": tr("Move local ZIPs to Recently Deleted. Keep the catalog entry and cover."),
        "entry": tr("Move the catalog entry, local reading progress and files to Recently Deleted."),
        "cloud": selection.cloud_block or tr("This affects everyone using this cloud library and cannot be undone."),
    }
    remains = tr("Cloud copies will be kept, so the comic will still appear in the library.")
    if len(options) == 1:
        only = options[0]
        if only != "cloud":
            lines = [name, descriptions[only]]
            if selection.remote and selection.verified:
                lines.append(remains)
            if selection.cloud_block:
                lines.append(selection.cloud_block)
            if not dialogs.confirm_action(parent, title, "\n\n".join(lines), tr("Move to Recently Deleted")):
                return frozenset()
        chosen = frozenset(options)
    else:
        dialog = dialogs.Window(parent)
        dialog.title(title)
        dialog.transient(parent)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=theme.px(16))
        body.pack(fill="both", expand=True)
        dialogs.WrapLabel(body, 420, text=name, font="TkHeadingFont", justify="left").pack(anchor="w")
        ttk.Label(body, text=tr("Choose what to delete")).pack(anchor="w", pady=(theme.px(8), 0))
        values = {scope: tk.BooleanVar(dialog) for scope in labels}
        chosen = frozenset()

        def checked(scope):
            if scope in ("files", "entry") and values[scope].get():
                values["files" if scope == "entry" else "entry"].set(False)
            confirm.configure(state="normal" if any(values[k].get() for k in options) else "disabled")
            if selection.verified and selection.remote and values["entry"].get() and not values["cloud"].get():
                warning.pack(anchor="w", before=buttons, pady=(theme.px(10), 0))
            else:
                warning.pack_forget()

        def accept():
            nonlocal chosen
            chosen = frozenset(k for k in options if values[k].get())
            dialog.destroy()

        for scope in labels:
            if scope not in options and not (scope == "cloud" and selection.cloud_block):
                continue
            check = ttk.Checkbutton(body, text=labels[scope], variable=values[scope], command=lambda k=scope: checked(k))
            check.pack(anchor="w", pady=(theme.px(12), theme.px(2)))
            if scope not in options:
                check.state(["disabled"])
                dialogs.Hint(check, "", selection.cloud_block)
            dialogs.WrapLabel(body, 396, text=descriptions[scope], justify="left",
                              foreground=theme.color("error" if scope == "cloud" and scope in options else "muted")
                              ).pack(anchor="w", padx=(theme.px(24), 0))
        warning = dialogs.WrapLabel(body, 420, text=remains, justify="left", foreground=theme.color("warning"))
        buttons = ttk.Frame(body)
        buttons.pack(anchor="e", pady=(theme.px(16), 0))
        cancel = ttk.Button(buttons, text=tr("Cancel"), command=dialog.destroy)
        cancel.pack(side="left", padx=(0, theme.px(8)))
        confirm = ttk.Button(buttons, text=tr("Confirm deletion"), command=accept, style="Delete.TButton", state="disabled")
        confirm.pack(side="left")
        dialogs.Hint(confirm, "", tr("Choose what to delete"))
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        cancel.focus_set()
        dialog.wait_window()
    if "cloud" in chosen and not confirm_cloud_deletion(parent, name, len(selection.remote)):
        return frozenset()
    return chosen
