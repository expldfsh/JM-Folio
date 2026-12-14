"""Find, lock and open a JMFolio library folder. This module has no user interface."""
from contextlib import closing, ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import time

from jmfolio.i18n import tr

CATALOG = "catalog.sqlite"
CHECK_PREFIX = ".jmfolio-check-"
CHECK_MARKER = ".jmfolio-catalog-snapshot"
# Library preferences, such as the interface language.
SETTINGS = "settings.json"
SESSION = ".jm-session.json"
DEFAULT_IMAGE_THREADS = 16


def image_threads(value):
    """An integer suitable for a single download. Also accepts text from the editable combo box."""
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit() and len(value.strip()) <= 2:
        value = int(value.strip())
    return value if type(value) is int and 1 <= value <= 32 else None


LOCK = ".jmfolio-lock"
# Only JMFolio writes here, so the whole folder can be emptied when the library opens.
TEMP = ".jmfolio-temp"
# The library format this version writes, kept in SQLite's user_version. Earlier versions left it at 0.
# Format 1 adds when a comic was added and last changed, and when each edition was last read.
# Formats 2 and 3 add the JM edition's page list and the last list observed for personal editions.
FORMAT = 3
SCHEMA = """
CREATE TABLE books(id TEXT PRIMARY KEY, meta TEXT NOT NULL DEFAULT '{}', cover TEXT, added TEXT, updated TEXT);
CREATE TABLE editions(id TEXT, hash TEXT, path TEXT, pages TEXT, position INTEGER DEFAULT 0, read_at TEXT, jm_manifest TEXT, jm_observed TEXT,
                      PRIMARY KEY(id,hash));
PRAGMA user_version=3;
"""


def timestamp(seconds=None):
    """A UTC time as the catalog stores it: ISO 8601 text, which sorts in time order."""
    moment = datetime.now(timezone.utc) if seconds is None else datetime.fromtimestamp(seconds, timezone.utc)
    return moment.isoformat()


class LibraryError(Exception):
    """The folder cannot be used as a JMFolio library."""


class LibraryInUse(LibraryError):
    """Another JMFolio window has the library open."""


def read_pointer(file):
    """Return the library path saved in a pointer file, or None.

    A library inside the pointer's own folder is saved as a relative path, so the folder can be
    renamed, moved or copied with the library in it. Other relative paths are not accepted.
    """
    file = Path(file)
    try:
        text = file.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return None
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    if path.anchor or ".." in path.parts or path == Path("."):
        return None
    return file.parent.absolute() / path


def write_pointer(file, folder):
    """Remember the library next to the program after it opens successfully."""
    file, folder = Path(file), Path(folder)
    try:
        if read_pointer(file) != folder:
            with ExitStack() as cleanup:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=file.parent,
                                                 prefix=".folio-library-", delete=False) as out:
                    pending = Path(out.name)
                    cleanup.callback(pending.unlink, missing_ok=True)
                    try:
                        # Inside the pointer's folder: relative, with forward slashes on every system.
                        inside = folder.absolute().relative_to(file.parent.absolute())
                        saved = inside.as_posix() if inside != Path(".") else str(folder)
                    except ValueError:
                        saved = str(folder)
                    out.write(saved)
                pending.replace(file)
    except OSError:
        return False
    return True


def is_library(folder):
    try:
        return (Path(folder) / CATALOG).is_file()
    except OSError:
        return False


def read_settings(folder):
    """The library's preferences, or an empty dict when there are none or they are unreadable."""
    try:
        settings = json.loads((Path(folder) / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


def write_settings(folder, settings):
    """Replace the library's preferences in one step."""
    write_private_json(folder, SETTINGS, settings)


def atomic(path, data):
    """Publish a complete private file, staging it in the destination directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(out.name)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def write_private_json(folder, filename, data):
    folder = Path(folder)
    staging = folder / TEMP
    with ExitStack() as cleanup:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=staging if staging.is_dir() else folder, prefix=".jmfolio-",
                                         suffix=".json", delete=False) as out:
            pending = Path(out.name)
            cleanup.callback(pending.unlink, missing_ok=True)
            json.dump(data, out, ensure_ascii=False, indent=2)
        pending.replace(folder / filename)


def session_record(data):
    if not isinstance(data, dict) or not isinstance(data.get("username"), str) or not data["username"]:
        return None
    cookies = data.get("cookies")
    if not isinstance(cookies, dict) or not cookies.get("AVS") or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in cookies.items()):
        return None
    return {"username": data["username"], "cookies": cookies, "user_id": str(data.get("user_id") or "")}


def read_session(folder):
    try:
        return session_record(json.loads((Path(folder) / SESSION).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def write_session(folder, data):
    if data is None:
        (Path(folder) / SESSION).unlink(missing_ok=True)
    else:
        record = session_record(data)
        if record is None:
            raise ValueError(tr("JMComic did not return a reusable login."))
        write_private_json(folder, SESSION, record)


def stored_path(folder, path):
    """A file inside the library as the catalog saves it: relative, with forward slashes,
    so a library copied between Windows, macOS and Linux still finds its files."""
    return Path(path).relative_to(folder).as_posix()


def library_file(folder, stored):
    """Resolve a path saved in the catalog. Earlier Windows versions saved backslashes."""
    return Path(folder) / stored.replace("\\", "/")


def validate_schema(db):
    for table, required, key in (
        ("books", {"id", "meta", "cover"}, {"id": 1}),
        ("editions", {"id", "hash", "path", "pages", "position"}, {"id": 1, "hash": 2}),
    ):
        columns = {row[1]: row[5] for row in db.execute(f"PRAGMA main.table_info({table})")}
        primary_key = {name: order for name, order in columns.items() if order}
        if not required.issubset(columns) or primary_key != key:
            raise LibraryError(tr("This catalog.sqlite does not have the JMFolio library structure."))


def inspect_catalog_file(path, mode):
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        validate_schema(db)


def check_catalog(folder):
    """Identify a library before creating a lock file or allowing SQLite to recover it."""
    path = (Path(folder) / CATALOG).absolute()
    with path.open("rb") as source:
        source.seek(18)  # SQLite's file-format read/write versions are 2 for WAL.
        uses_wal = source.read(2) == b"\x02\x02"
    if not os.access(path, os.W_OK):
        raise LibraryError(tr("The library catalog is read-only."))
    journal = path.with_name(CATALOG + "-journal")
    if not uses_wal:
        try:
            inspect_catalog_file(path, "ro")
            return
        except sqlite3.OperationalError as error:
            # Python 3.10 does not expose the extended SQLite error code.
            reason = getattr(error, "sqlite_errorname", None)
            if not journal.is_file() or reason not in (None, "SQLITE_READONLY_ROLLBACK"):
                raise
    # Recovery and WAL sidecars can write during a schema query. Inspect a snapshot;
    # open_catalog validates the original again under lock. Stage beside the selected catalog;
    # the normal library temp folder may still contain work from a different process.
    # Its lock tells remove_abandoned_check_copies that a process is still using it.
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=CHECK_PREFIX) as scratch:
        in_use = LibraryLock(scratch)
        in_use.acquire()
        try:
            (Path(scratch) / CHECK_MARKER).touch(exist_ok=False)
            copy = Path(scratch) / CATALOG
            shutil.copyfile(path, copy)
            for sidecar in (journal, path.with_name(CATALOG + "-wal")):
                if sidecar.is_file():
                    shutil.copyfile(sidecar, copy.with_name(sidecar.name))
            inspect_catalog_file(copy, "rw")
        finally:
            in_use.release()


def remove_abandoned_check_copies(folder, minimum_age=60):
    """Delete check snapshots left by a JMFolio process that was killed.

    A snapshot still locked by a running process, or created moments ago, is kept.
    """
    try:
        candidates = list(Path(folder).glob(CHECK_PREFIX + "*"))
    except OSError:
        return
    now = time.time()
    for candidate in candidates:
        try:
            info = candidate.lstat()
            reparse_point = os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            if not stat.S_ISDIR(info.st_mode) or reparse_point or now - info.st_mtime < minimum_age:
                continue
            owned = {LOCK, CHECK_MARKER, CATALOG, CATALOG+"-wal", CATALOG+"-journal", CATALOG+"-shm"}
            contents = {entry.name for entry in candidate.iterdir()}
            if not {CHECK_MARKER, LOCK} <= contents <= owned:
                continue
            marker = (candidate / LOCK).lstat()
            if not stat.S_ISREG(marker.st_mode) or (os.name == "nt" and marker.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
        except OSError:
            continue
        lock = LibraryLock(candidate)
        try:
            lock.acquire()
        except LibraryError:
            continue
        try:
            for name in contents - {LOCK, CHECK_MARKER}:
                (candidate / name).unlink(missing_ok=True)
        except OSError:
            continue
        finally:
            lock.release()
        try:
            (candidate / CHECK_MARKER).unlink()
            (candidate / LOCK).unlink()
            candidate.rmdir()
        except OSError:
            pass


def file_times(folder):
    """Modification times of the files a comic keeps in the library."""
    try:
        with os.scandir(folder) as entries:
            return [entry.stat().st_mtime for entry in entries if entry.is_file()]
    except OSError:
        return []


def upgrade(db, folder):
    """Bring a catalog written by an earlier version up to FORMAT, in one transaction.

    The new columns are nullable, so earlier versions can still open and write the library;
    comics they add get their times the next time this version opens it. Missing times come
    from the comic's files, and added times never go backwards in the order the comics were
    entered, so sorting by date added keeps that order.
    """
    current = db.execute("PRAGMA user_version").fetchone()[0] >= FORMAT
    if current and not db.execute("SELECT 1 FROM books WHERE added IS NULL OR updated IS NULL LIMIT 1").fetchone():
        return
    folder = Path(folder)
    db.execute("BEGIN IMMEDIATE")
    try:
        if not current:
            for table, column in (("books", "added"), ("books", "updated"), ("editions", "read_at"),
                                  ("editions", "jm_manifest"), ("editions", "jm_observed")):
                if column not in {row[1] for row in db.execute(f"PRAGMA main.table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        rows = db.execute("SELECT id, added, updated FROM books ORDER BY rowid").fetchall()
        files = {key: file_times(folder / "Books" / key) for key, added, updated in rows
                 if added is None or updated is None}
        fallback = next((min(times) for times in files.values() if times), (folder / CATALOG).stat().st_mtime)
        running = None
        for key, added, updated in rows:
            times = files.get(key, [])
            if added is not None:
                first = datetime.fromisoformat(added).timestamp()
            else:
                first = min(times) if times else (running if running is not None else fallback)
            running = first if running is None else max(running, first)
            if key in files:
                db.execute("UPDATE books SET added=COALESCE(added,?), updated=COALESCE(updated,?) WHERE id=?",
                           (timestamp(running), timestamp(max([running, *times])), key))
        if not current:
            db.execute(f"PRAGMA user_version={FORMAT}")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def open_catalog(folder, create=False, *, initialize_temp=False):
    """Open the original. Only the session holding the library lock may initialize temp."""
    folder = Path(folder)
    path = (folder / CATALOG).absolute()
    with ExitStack() as rollback:
        if create:
            path.touch(exist_ok=False)
            rollback.callback(path.unlink, missing_ok=True)
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=15)
        rollback.callback(db.close)
        db.execute("PRAGMA temp_store=MEMORY")
        if create:
            db.executescript("BEGIN;\n" + SCHEMA + "COMMIT;")
        else:
            validate_schema(db)
            upgrade(db, folder)
        # Libraries from earlier versions may also have an Inbox folder; it is left alone.
        for name in ("Books",):
            directory = folder / name
            if not directory.is_dir():
                directory.mkdir()
                rollback.callback(directory.rmdir)
        if initialize_temp:
            if not create:
                from jmfolio.library.library_files import recover_replacements
                recover_replacements(db, folder)
                finish_interrupted_installs(db, folder)
            prepare_temp(folder)
        rollback.pop_all()
    return db


# Written before an import or download moves a new ZIP into Books/, removed once the catalog has it.
INSTALL_NOTE = "install-{hash}.json"


def install_note(folder, key, fingerprint, stored):
    """Note that a new ZIP is about to go into the library. Returns the note's path, to remove when saved."""
    note = Path(folder) / TEMP / INSTALL_NOTE.format(hash=fingerprint[:16])
    note.write_text(json.dumps({"key": key, "hash": fingerprint, "path": stored}), encoding="utf-8")
    return note


def finish_interrupted_installs(db, folder):
    """Remove ZIPs that an import or download put into Books/ but never registered because JMFolio stopped
    in between. Only a file whose contents match its note goes; returns the removed paths."""
    notes = sorted((Path(folder) / TEMP).glob(INSTALL_NOTE.format(hash="*")))
    if not notes:
        return []
    registered = {library_file(folder, stored) for (stored,) in db.execute("SELECT path FROM editions") if stored}
    removed = []
    for note in notes:
        try:
            data = json.loads(note.read_text(encoding="utf-8"))
            if not data["key"]:
                continue
            fingerprint, stored = str(data["hash"]), str(data["path"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not stored.replace("\\", "/").startswith("Books/") or ".." in Path(stored.replace("\\", "/")).parts:
            continue
        path = library_file(folder, stored)
        if path in registered:
            continue
        try:
            hasher = hashlib.sha256()
            with open(path, "rb") as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    hasher.update(chunk)
            if hasher.hexdigest() == fingerprint:
                path.unlink()
                removed.append(stored)
        except OSError:
            continue
        # The comic's folder goes too when that ZIP was all it held; it is made again when needed.
        try:
            path.parent.rmdir()
        except OSError:
            pass
    return removed


def prepare_temp(folder):
    """Empty the library's temp folder and return it. Call only while holding the library lock."""
    temp = Path(folder) / TEMP
    if os.path.lexists(temp):
        info = temp.lstat()
        reparse_point = os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if not stat.S_ISDIR(info.st_mode) or reparse_point:
            raise LibraryError(tr("{path} must be a regular folder. Choose another library or move the conflicting item.",
                                  path=temp))
        shutil.rmtree(temp)
    temp.mkdir()
    with tempfile.TemporaryFile(dir=temp):
        pass  # Verify that files can actually be created here.
    return temp


class LibraryLock:
    """Exclusive use of a library while one JMFolio window has it open.

    The operating system holds the lock and releases it when the process
    exits or crashes, so a lock file left behind never blocks the library.
    """

    def __init__(self, folder):
        self.path = Path(folder) / LOCK
        self.handle = None

    def acquire(self):
        try:
            handle = open(self.path, "a+b")
        except OSError as error:
            raise LibraryError(tr("JMFolio cannot write to this folder ({reason}).",
                                  reason=error.strerror or error)) from error
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (PermissionError, BlockingIOError) as error:
            handle.close()
            raise LibraryInUse(tr("This library is already open in another JMFolio window.")) from error
        except BaseException:
            handle.close()
            raise
        self.handle = handle

    def release(self):
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()
