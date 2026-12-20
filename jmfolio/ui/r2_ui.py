"""The saved R2 connections belonging to the open local library."""
from pathlib import Path
from concurrent.futures import CancelledError
from threading import Event, Thread
import hashlib
import sqlite3
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from jmfolio.ui import dialogs
from jmfolio.i18n import tr
from jmfolio.library.library_secret import legacy_keyring
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.cloud.r2_library import Connections, Store, EXT, atomic, envelope, has_book, pack, unpack


class Cloud:
    def __init__(self, root, library, changed, busy_reason, import_archives, track_task, view_task):
        self.root, self.library = root, library
        self.changed, self.busy_reason, self.import_archives = changed, busy_reason, import_archives
        self.track_task, self.view_task = track_task, view_task
        self.profiles = Connections(library)
        self.identifier = read_settings(library).get("r2_connection", "")
        if self.identifier not in self.profiles.saved():
            self.identifier = ""
        self.books = self.profiles.cached(self.identifier) if self.identifier else {}
        self.store = None
        self.verified = self.writable = False
        self.generation = self.revision = 0
        self.window = None
        self.task = None
        self.passwords = {}

    @property
    def pending(self):
        return self.task is not None and self.task["state"] in ("waiting", "running", "cancelling")

    def show_progress(self):
        if self.pending and self.window and self.window.winfo_exists():
            task = self.task
            message = tr("Canceling…") if task["state"] == "cancelling" else task["report"]
            if self.listing.exists(task["identifier"]):
                self.listing.set(task["identifier"], "state", message)
            if self.note.get() != message:
                self.note.set(message)

    def blocked(self):
        if self.pending:
            self.view_task(self.task)
            return True
        reason = self.busy_reason()
        if reason:
            self.report(reason)
        return bool(reason)

    def background(self, work, done):
        result = {}
        def run():
            try:
                result["value"] = work()
            except Exception as error:
                result["error"] = error
        worker = Thread(target=run, daemon=True)
        try:
            worker.start()
        except RuntimeError as error:
            done(None, error)
            return
        def poll():
            if worker.is_alive():
                self.root.after(100, poll)
            else:
                done(result.get("value"), result.get("error"))
        self.root.after(50, poll)

    def old_passphrase(self, identifier, *, remove=False):
        vault = legacy_keyring()
        service = "JMFolio R2 " + hashlib.sha256(str(self.library.resolve()).encode()).hexdigest()
        if not remove:
            return vault.get_password(service, identifier)
        if vault.get_password(service, identifier) is not None:
            vault.delete_password(service, identifier)

    def password(self, raw, identifier="", prompt=True):
        if "sealed" not in envelope(raw):
            return ""
        if identifier:
            if identifier in self.passwords:
                return self.passwords[identifier]
            try:
                saved = self.profiles.passphrase(identifier).read()
                if saved:
                    return saved.decode("utf-8")
            except (OSError, ValueError):
                pass
        if prompt:
            return dialogs.ask_text(self.window or self.root, tr("Connection passphrase"), tr("Unlock the R2 connection file."),
                                    secret=True)
        return None

    def labels(self):
        if self.window and self.window.winfo_exists():
            self.fill()

    def report(self, message, error=False):
        if self.window and self.window.winfo_exists():
            self.note.set(message)
        elif error:
            messagebox.showwarning(tr("R2 cloud library"), message, parent=self.root)

    def active(self, identifier, store, writable, books):
        write_settings(self.library, {**read_settings(self.library), "r2_connection": identifier})
        self.identifier, self.store, self.writable, self.books = identifier, store, writable, books
        self.verified = store is not None
        self.generation += 1
        self.revision += 1
        self.labels()
        self.changed()

    def cache(self):
        if self.identifier:
            self.profiles.cache(self.identifier, self.books, complete=True)

    def updated(self, key, doc):
        current = self.books.get(key)
        if current == doc or (not current and not has_book(doc)):
            return
        if has_book(doc):
            self.books[key] = doc
        else:
            self.books.pop(key, None)
        self.revision += 1
        self.profiles.cache(self.identifier, {key:doc}, complete=False)

    def connect(self, identifier, *, test=False, quiet=False, after=None, task=None):
        if not identifier:
            self.report(tr("Select a saved R2 connection first."))
            return
        if self.pending:
            if not quiet:
                self.view_task(self.task)
            return
        if task is None:
            task = {"kind": "connection", "key": None, "identifier": identifier, "test": test, "after": after,
                    "title": self.profiles.saved().get(identifier, tr("R2 cloud library")),
                    "operation": tr("Test R2 connection") if test else tr("Refresh R2 catalog")}
        cancel = Event()
        task.update(state="waiting", cancel=cancel, report="")
        self.task = task

        def start():
            if cancel.is_set() or self.task is not task or task["state"] != "waiting":
                return
            reason = "" if test else self.busy_reason()
            if reason:
                message = tr("Waiting · {reason}", reason=reason)
                if task["report"] != message:
                    task["report"] = message
                    self.track_task(task)
                self.root.after(400, start)
                return
            task.update(state="running", report=tr("Testing the R2 connection…"))
            self.track_task(task)
            self._connect(task, quiet)
        start()

    def finish_task(self, task, state, message, *, warn=False):
        task.update(state=state, report=message)
        self.track_task(task)
        self.labels()
        self.report(message, error=warn)

    def cancel_task(self, task):
        if self.task is not task or not self.pending:
            return
        task["cancel"].set()
        if task["state"] == "waiting":
            self.finish_task(task, "cancelled", tr("Canceled"))
        else:
            task["state"] = "cancelling"
            self.track_task(task)

    def _connect(self, task, quiet):
        identifier, test = task["identifier"], task["test"]
        def check():
            if task["cancel"].is_set():
                raise CancelledError()
        def progress(count):
            check()
            task["report"] = tr("Checking cloud catalog · {count} records checked", count=count)
        try:
            raw = self.profiles.path(identifier).read_bytes()
            if hashlib.sha256(raw).hexdigest() != identifier:
                raise ValueError(tr("Invalid R2 connection file."))
            password = self.password(raw, identifier, not quiet)
            if password is None:
                self.finish_task(task, "failed" if quiet else "cancelled",
                                 tr("Retry to unlock the R2 connection file.") if quiet else tr("Canceled"))
                return
            values = unpack(raw, password)
            previous = dict(self.books) if identifier == self.identifier else self.profiles.cached(identifier)
        except Exception as error:
            self.passwords.pop(identifier, None)
            self.finish_task(task, "failed", str(error), warn=not quiet)
            return
        revision = self.revision
        def work():
            check()
            store = Store(values)
            writable = store.probe()
            check()
            if test:
                return store, writable, None
            progress(0)
            return store, writable, store.catalog(previous, progress=progress)
        def done(value, error):
            if task["cancel"].is_set():
                self.finish_task(task, "cancelled", tr("Canceled"))
                return
            if error is not None:
                if identifier == self.identifier:
                    self.verified = False
                    self.changed()
                self.finish_task(task, "failed", str(error), warn=not quiet)
                return
            store, writable, catalog = value
            message = tr("Read and write access") if writable else tr("Read-only access")
            if not test:
                reason = self.busy_reason()
                if reason or revision != self.revision:
                    self.finish_task(task, "failed", reason or tr("The library changed. Refresh the cloud catalog again."))
                    return
                try:
                    self.profiles.cache(identifier, catalog, complete=True)
                    self.active(identifier, store, writable, catalog)
                except (OSError,sqlite3.Error) as problem:
                    self.finish_task(task, "failed", str(problem), warn=not quiet)
                    return
                message = tr("{count} cloud books · {access}", count=len(catalog), access=message)
            self.finish_task(task, "done", message)
            if task["after"]:
                task["after"]()
        self.background(work, done)

    def resolve_online(self, key, found, missing, failed, alive):
        """Only a confirmed absence or no R2 connection falls back to JMComic automatically."""
        if not alive():
            return
        if not self.identifier:
            missing()
            return
        if self.pending:
            identifier = self.identifier
            self.root.after(150, lambda: self.resolve_online(key,found,missing,failed,alive)
                            if identifier == self.identifier else None)
            return
        if not self.store:
            failed(tr("Cloud unverified"))
            return
        generation, store = self.generation, self.store
        def done(result, error):
            if generation != self.generation or not alive():
                return
            if error:
                self.verified = False
                self.changed()
                failed(error)
                return
            doc, _ = result
            try:
                self.updated(key, doc)
            except (OSError, sqlite3.Error) as problem:
                self.report(str(problem))
            self.changed()
            if has_book(doc) and doc["editions"]:
                found(doc)
            else:
                missing()
        self.background(lambda: store.record(key), done)

    def restore(self):
        if self.identifier:
            self.connect(self.identifier, quiet=True)

    def disconnect(self):
        if self.blocked():
            return
        self.active("", None, False, {})

    def import_file(self, path=None):
        self.show()
        if not path:
            path = filedialog.askopenfilename(parent=self.window, filetypes=[("JMFolio R2", "*" + EXT)])
        if not path:
            return
        try:
            with Path(path).open("rb") as stream:
                raw = stream.read(32769)
            password = self.password(raw)
            if password is None:
                return
            identifier, values = self.profiles.keep(raw, password)
            self.remember(identifier, password)
            self.fill(identifier)
            if self.identifier and self.identifier != identifier and not messagebox.askyesno(
                    tr("Switch cloud library"), tr("Connect to {name}?", name=values["name"]), parent=self.window):
                return
            self.connect(identifier)
        except Exception as error:
            self.report(str(error), error=True)

    def remember(self, identifier, password):
        if password:
            self.passwords[identifier] = password
            keep = messagebox.askyesno(tr("Connection passphrase"),
                    tr("Remember the passphrase in this library? Anyone with the whole folder can unlock this R2 connection."),
                    parent=self.window, default="no")
            saved = self.profiles.passphrase(identifier)
            try:
                if keep:
                    saved.save(password.encode("utf-8"))
                else:
                    saved.forget()
            except (OSError, ValueError) as error:
                messagebox.showinfo(tr("Connection passphrase"), str(error), parent=self.window)

    def move_old_passphrase(self, identifier):
        if not identifier or not messagebox.askyesno(tr("Move previous passphrase"),
                tr("Move the old keychain entry into this library? Anyone with the whole folder can unlock this R2 connection."),
                parent=self.window, default="no"):
            return
        try:
            password = self.old_passphrase(identifier)
            if not password:
                self.report(tr("No previous passphrase was found for this connection."))
                return
            unpack(self.profiles.path(identifier).read_bytes(), password)
            saved = self.profiles.passphrase(identifier)
            data = password.encode("utf-8")
            saved.save(data)
            if saved.read() != data:
                raise ValueError(tr("Could not verify the saved passphrase."))
            try:
                self.old_passphrase(identifier, remove=True)
            except Exception:
                self.report(tr("The new copy is ready. The old login could not be completely removed."), error=True)
                return
            self.report(tr("Passphrase moved to this library."))
        except Exception as error:
            self.report(str(error), error=True)

    def add(self):
        window = dialogs.Window(self.window)
        window.title(tr("New R2 connection"))
        window.transient(self.window)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        fields = {}
        for i, (key, label) in enumerate((("name", tr("Connection name")), ("endpoint", tr("R2 S3 endpoint")),
                                           ("bucket", tr("Bucket")), ("prefix", tr("Folder prefix")),
                                           ("access", tr("Access Key ID")), ("secret", tr("Secret Access Key")),
                                           ("password", tr("File passphrase (optional)")))):
            ttk.Label(frame, text=label).grid(row=i, column=0, sticky="w", padx=4, pady=3)
            field = fields[key] = ttk.Entry(frame, width=48, show="*" if key in ("secret", "password") else "")
            field.grid(row=i, column=1, sticky="ew", padx=4)
        fields["prefix"].insert(0, "JMFolio")
        def save():
            try:
                values = {key: f.get() for key, f in fields.items()}
                password = values.pop("password")
                raw = pack(values, password)
                identifier, _ = self.profiles.keep(raw, password)
            except Exception as error:
                messagebox.showerror(window.title(), str(error), parent=window)
                return
            window.destroy()
            self.remember(identifier, password)
            self.fill(identifier)
            self.connect(identifier)
        ttk.Button(frame, text=tr("Save and connect"), command=save).grid(row=len(fields), column=1, sticky="e", pady=6)
        window.grab_set()

    def export(self, identifier):
        if not identifier:
            return
        try:
            raw = self.profiles.path(identifier).read_bytes()
            password = self.password(raw, identifier)
            if password is None:
                return
            values = unpack(raw, password)
            password = dialogs.ask_text(self.window, tr("Export connection…"),
                                        tr("Anyone with this file can use its R2 permissions. Set a passphrase, or leave it empty."),
                                        secret=True)
            if password is None:
                return
            dest = filedialog.asksaveasfilename(parent=self.window, defaultextension=EXT,
                                                filetypes=[("JMFolio R2", "*" + EXT)])
            if dest:
                if Path(dest).resolve().is_relative_to(self.profiles.folder.resolve()):
                    raise ValueError(tr("Choose a location outside the saved connections folder."))
                atomic(Path(dest), pack(values, password))
        except Exception as error:
            self.report(str(error), error=True)

    def remove(self, identifier):
        if not identifier:
            return
        if self.blocked():
            return
        path = self.profiles.path(identifier)
        if not messagebox.askyesno(tr("Delete local credential file"),
                tr("Permanently delete this saved credential file?\n{path}\n\nYour local ZIPs, the R2 books and any copies elsewhere are kept.",
                   path=path), parent=self.window, default="no"):
            return
        try:
            # Older versions offered to save an unlock passphrase in the system keyring.
            check_old = path.is_file() and "sealed" in envelope(path.read_bytes()) and not self.profiles.passphrase(identifier).file.exists()
            self.profiles.forget(identifier)
            self.passwords.pop(identifier, None)
            if self.identifier == identifier:
                self.active("", None, False, {})
            self.fill()
            if check_old:
                try:
                    self.old_passphrase(identifier, remove=True)
                except ImportError:
                    pass
                except Exception as error:
                    # A system with no keyring cannot have remembered a passphrase here.
                    if type(error).__name__ != "NoKeyringError":
                        raise
            self.report(tr("Local credential file deleted."))
        except Exception as error:
            self.report(str(error), error=True)

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        window = self.window = dialogs.Window(self.root)
        window.title(tr("Connect to database…") + " · Cloudflare R2")
        window.transient(self.root)
        frame = ttk.Frame(window, padding=14)
        frame.pack(fill="both", expand=True)
        listing = self.listing = ttk.Treeview(frame, columns=("name", "state"), show="headings", selectmode="browse", height=5)
        listing.heading("name", text=tr("Connection name"))
        listing.heading("state", text=tr("Status"))
        listing.pack(fill="both", expand=True)
        recent = self.task and self.task["identifier"] == self.identifier
        self.note = tk.StringVar(master=window, value=self.task["report"] if recent else "")
        def selected():
            return next(iter(listing.selection()), "")
        def fill(chosen=None):
            wanted = chosen or selected() or self.identifier
            listing.delete(*listing.get_children())
            for identifier, name in self.profiles.saved().items():
                state = ""
                if identifier == self.identifier:
                    state = tr("Cloud unverified") if not self.verified else (
                        tr("Read and write access") if self.writable else tr("Read-only access"))
                listing.insert("", "end", iid=identifier, values=(name, state))
            if listing.exists(wanted) and wanted:
                listing.selection_set(wanted)
            self.show_progress()
        self.fill = fill
        fill()
        for row in (((tr("New R2 connection"), self.add), (tr("Import connection…"), self.import_file),
                     (tr("Export connection…"), lambda: self.export(selected()))),
                    ((tr("Connect / refresh"), lambda: self.connect(selected())), (tr("Test connection…"), lambda: self.connect(selected(), test=True)),
                     (tr("Disconnect"), self.disconnect), (tr("Task list…"), lambda: self.view_task(self.task))),
                    ((tr("Import existing bucket ZIPs…"), self.import_archives),
                     (tr("Delete local credential file"), lambda: self.remove(selected())),
                     (tr("Move previous passphrase"), lambda: self.move_old_passphrase(selected())))):
            bar = ttk.Frame(frame)
            bar.pack(fill="x", pady=3)
            for label, command in row:
                ttk.Button(bar, text=label, command=command).pack(side="left", padx=2)
        ttk.Label(frame, textvariable=self.note, wraplength=520).pack(anchor="w", pady=4)
        listing.bind("<Double-1>", lambda _: self.connect(selected()))


def choose_action(root, title, options, message=""):
    window = dialogs.Window(root)
    window.transient(root)
    window.title(title)
    result = []
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    if message:
        ttk.Label(frame, text=message, wraplength=420).pack(anchor="w", pady=(0,8))
    def choose(value):
        result.append(value)
        window.destroy()
    for value, label in options:
        ttk.Button(frame, text=label, command=lambda v=value: choose(v)).pack(fill="x", pady=3)
    ttk.Button(frame,text=tr("Cancel"),command=window.destroy).pack(fill="x",pady=3)
    window.bind("<Escape>",lambda _: window.destroy())
    window.grab_set()
    root.wait_window(window)
    return next(iter(result), None)


def destination(root, writable):
    if not writable:
        return "local"
    return choose_action(root, tr("Save selected ZIPs to"), (
        ("local", tr("Local only")), ("cloud", tr("Cloud only")), ("both", tr("Local and cloud"))))
