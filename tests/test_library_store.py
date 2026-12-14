import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from desktop_support import patch_for_test

from jmfolio.desktop.app import Application
from jmfolio.library import library_store
from jmfolio.library.library_store import (
    CATALOG,
    CHECK_PREFIX,
    TEMP,
    LibraryError,
    LibraryLock,
    check_catalog,
    library_file,
    open_catalog,
    read_pointer,
    read_settings,
    remove_abandoned_check_copies,
    stored_path,
    write_pointer,
    write_settings,
)

# Dirty more pages than SQLite's cache, then end the writer without a commit.
WRITE_AND_EXIT = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("PRAGMA cache_size=5")
db.execute("UPDATE books SET meta=?", ("b" * 800,))
os._exit(7)
"""


def interrupt_a_write(folder):
    """Leave a hot rollback journal, as a crash in the middle of a large write does."""
    path = Path(folder) / CATALOG
    with closing(open_catalog(folder, create=True)) as db, db:
        db.executemany("INSERT INTO books(id,meta) VALUES(?,?)", ((str(i), "a" * 800) for i in range(500)))
    assert subprocess.run([sys.executable, "-B", "-c", WRITE_AND_EXIT, str(path)]).returncode == 7
    return path, path.with_name(CATALOG + "-journal")


class LibraryStoreTests(unittest.TestCase):
    def test_download_limit_accepts_custom_integers_and_both_endpoints(self):
        for value in [1, 13, 32, " 13 ", "1", "32"]:
            self.assertEqual(library_store.image_threads(value), int(value))
        for value in (0, 33, True, 1.5, "8.5", "-1", "1e1", "", None):
            self.assertIsNone(library_store.image_threads(value))

    def test_login_stays_private_to_one_library_and_logout_clears_it(self):
        record = dict(username="reader", cookies={"AVS": "test-session"}, user_id="1")
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other:
            library_store.write_session(root, dict(record, password="never-save-this"))
            path = Path(root) / library_store.SESSION
            self.assertNotIn("never-save-this", path.read_text(encoding="utf-8"))
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertEqual(library_store.read_session(root), record)
            self.assertIsNone(library_store.read_session(other))
            library_store.write_session(root, None)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_catalog_paths_work_across_systems(self):
        library = Path(tempfile.gettempdir()) / "library"
        self.assertEqual(stored_path(library, library / "Books" / "JM1" / "cover.jpg"), "Books/JM1/cover.jpg")
        for saved in ("Books/JM1/a.zip", "Books\\JM1\\a.zip"):
            self.assertEqual(library_file(library, saved), library / "Books" / "JM1" / "a.zip")

    def test_an_interrupted_install_is_cleaned_up_when_the_library_opens(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(open_catalog(root, create=True, initialize_temp=True)) as db, db:
                db.execute("INSERT INTO books(id) VALUES ('JM1')")
                db.execute(
                    "INSERT INTO editions(id,hash,path,pages) VALUES ('JM1',?,?,'[]')",
                    (hashlib.sha256(b"kept").hexdigest(), r"Books\JM1\kept.zip"),
                )
                # A repair moved a second copy, but the catalog still points at the old path.
                db.execute(
                    "INSERT INTO editions(id,hash,path,pages) VALUES ('JM1',?,?,'[]')",
                    (hashlib.sha256(b"orphan").hexdigest(), "Books/JM1/original.zip"),
                )
            (root / "Books" / "JM1").mkdir()
            files = {}
            for name, data in (("kept", b"kept"), ("orphan", b"orphan"), ("other", b"other")):
                files[name] = root / "Books" / "JM1" / f"{name}.zip"
                files[name].write_bytes(data)
            library_store.install_note(root, "JM1", hashlib.sha256(b"kept").hexdigest(), "Books/JM1/kept.zip")
            library_store.install_note(root, "JM1", hashlib.sha256(b"orphan").hexdigest(), "Books/JM1/orphan.zip")
            # A note whose file was replaced by something else leaves that file alone.
            library_store.install_note(root, "JM1", hashlib.sha256(b"was here").hexdigest(), "Books/JM1/other.zip")
            with closing(open_catalog(root, initialize_temp=True)):
                pass
            self.assertTrue(files["kept"].is_file())
            self.assertFalse(files["orphan"].exists())
            self.assertTrue(files["other"].is_file())
            self.assertEqual(list((root / TEMP).iterdir()), [])

    def test_the_folder_of_an_interrupted_new_comic_goes_with_its_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            open_catalog(root, create=True, initialize_temp=True).close()
            (root / "Books" / "JM2").mkdir()
            (root / "Books" / "JM2" / "new.zip").write_bytes(b"new")
            library_store.install_note(root, "JM2", hashlib.sha256(b"new").hexdigest(), "Books/JM2/new.zip")
            with closing(open_catalog(root, initialize_temp=True)):
                pass
            self.assertEqual(list((root / "Books").iterdir()), [])

    def test_new_catalogs_record_the_format_and_times(self):
        with tempfile.TemporaryDirectory() as folder, closing(open_catalog(folder, create=True)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], library_store.FORMAT)
            self.assertTrue({"added", "updated"} <= {row[1] for row in db.execute("PRAGMA table_info(books)")})
            self.assertIn("read_at", {row[1] for row in db.execute("PRAGMA table_info(editions)")})

    def test_earlier_catalogs_are_upgraded_in_entry_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(sqlite3.connect(root / CATALOG)) as db, db:
                db.executescript("""
                    CREATE TABLE books(id TEXT PRIMARY KEY, meta TEXT NOT NULL DEFAULT '{}', cover TEXT);
                    CREATE TABLE editions(id TEXT, hash TEXT, path TEXT, pages TEXT, position INTEGER DEFAULT 0,
                                          PRIMARY KEY(id,hash));
                    INSERT INTO books(id) VALUES ('JM3'), ('JM1'), ('JM2');
                    INSERT INTO editions(id, hash, path, pages, position) VALUES ('JM1', 'h', 'Books/JM1/h.zip', '[]', 4);
                """)
            # JM3 was entered first but has no files; JM1's files are older than JM2's.
            for key, seconds in (("JM1", 1_000_000_000), ("JM2", 1_100_000_000)):
                cover = root / "Books" / key / "cover.jpg"
                cover.parent.mkdir(parents=True)
                cover.write_bytes(b"x")
                os.utime(cover, (seconds, seconds))
            for _ in range(2):  # opening again changes nothing
                with closing(open_catalog(folder)) as db:
                    rows = db.execute("SELECT id, added, updated FROM books ORDER BY added, rowid").fetchall()
                    self.assertEqual([row[0] for row in rows], ["JM3", "JM1", "JM2"])
                    self.assertEqual(rows[1][1:], (library_store.timestamp(1_000_000_000),) * 2)
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], library_store.FORMAT)
                    self.assertEqual(db.execute("SELECT position, read_at FROM editions").fetchone(), (4, None))
            # An earlier version adds a comic to the upgraded library; it gets a time next to the last one.
            with closing(sqlite3.connect(root / CATALOG)) as db, db:
                db.execute("INSERT INTO books(id) VALUES ('JM4')")
            with closing(open_catalog(folder)) as db:
                rows = db.execute("SELECT id, added FROM books ORDER BY added, rowid").fetchall()
                self.assertEqual([row[0] for row in rows], ["JM3", "JM1", "JM2", "JM4"])
                self.assertEqual(rows[3][1], library_store.timestamp(1_100_000_000))

    def test_settings_round_trip_and_unreadable_files(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(read_settings(folder), {})
            write_settings(folder, {"language": "zh"})
            self.assertEqual(read_settings(folder), {"language": "zh"})
            self.assertEqual([path.name for path in Path(folder).iterdir()], ["settings.json"])
            for text in ("[1, 2]", "{broken"):
                (Path(folder) / "settings.json").write_text(text, encoding="utf-8")
                self.assertEqual(read_settings(folder), {})

    def test_a_failed_pointer_update_keeps_the_previous_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pointer = root / ".folio-library"
            a, b = root / "A", root / "B"
            self.assertTrue(write_pointer(pointer, b))
            with patch.object(Path, "replace", side_effect=PermissionError):
                self.assertFalse(write_pointer(pointer, a))
            self.assertEqual(read_pointer(pointer), b)
            self.assertEqual(list(root.iterdir()), [pointer])

    def test_fresh_install_ignores_the_old_home_pointer(self):
        with tempfile.TemporaryDirectory() as home:
            program = Path(home) / "program"
            program.mkdir()
            old = Path(home) / ".folio-library"
            old.write_text(str(Path(home) / "deleted"), encoding="utf-8")
            pointer = program / ".folio-library"
            default = program / "Data"
            reader, root, dialogs = Mock(wraps=read_pointer), Mock(), Mock()
            dialogs.choose_first_library.return_value = None
            ui = Application()
            ui.POINTER = pointer
            self.mock_read_pointer = patch_for_test(self, "jmfolio.desktop.startup.read_pointer", reader)
            ui.startup.requested_library = lambda: (None, False)
            self.mock_default_library = patch_for_test(
                self, "jmfolio.desktop.startup.default_library", lambda: default
            )
            self.mock_offered_library = patch_for_test(
                self, "jmfolio.desktop.startup.offered_library", lambda: default
            )
            ui.root = root
            self.mock_dialogs = patch_for_test(self, "jmfolio.desktop.startup.dialogs", dialogs)
            with patch.object(Path, "home", return_value=Path(home)), self.assertRaises(SystemExit):
                ui.startup.open_library()
            reader.assert_called_once_with(pointer)
            dialogs.choose_first_library.assert_called_once_with(root, default)
            self.assertTrue(old.exists())

    def test_a_library_inside_the_pointers_folder_is_remembered_by_a_relative_path(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "JMFolio"
            (program / "Data").mkdir(parents=True)
            pointer = program / ".folio-library"
            self.assertTrue(write_pointer(pointer, program / "Data"))
            self.assertEqual(pointer.read_text(encoding="utf-8"), "Data")
            self.assertEqual(read_pointer(pointer), program / "Data")
            # The program folder is renamed, moved or copied: the library in it is still found.
            moved = program.rename(program.with_name("Elsewhere"))
            pointer = moved / ".folio-library"
            self.assertEqual(read_pointer(pointer), moved / "Data")
            # Deeper inside, the path uses forward slashes on every system.
            write_pointer(pointer, moved / "My" / "Library")
            self.assertEqual(pointer.read_text(encoding="utf-8"), "My/Library")
            self.assertEqual(read_pointer(pointer), moved / "My" / "Library")
            # A library somewhere else keeps its whole path.
            other = Path(folder) / "Other"
            write_pointer(pointer, other)
            self.assertEqual(pointer.read_text(encoding="utf-8"), str(other))
            self.assertEqual(read_pointer(pointer), other)

    def test_a_relative_pointer_cannot_lead_out_of_its_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            pointer = Path(folder) / ".folio-library"
            for text in ("../Other", "..", ".", "a/../../b", ""):
                pointer.write_text(text, encoding="utf-8")
                with self.subTest(text=text):
                    self.assertIsNone(read_pointer(pointer))

    def test_temp_name_conflict_preserves_the_file_and_rolls_back_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            conflict = Path(folder) / TEMP
            conflict.write_bytes(b"keep me")
            with self.assertRaises(LibraryError):
                open_catalog(folder, create=True, initialize_temp=True)
            self.assertEqual(list(conflict.parent.iterdir()), [conflict])
            self.assertEqual(conflict.read_bytes(), b"keep me")

    def test_foreign_catalogs_are_untouched(self):
        for schema in ("", "CREATE TABLE books(title TEXT)", "CREATE TABLE books(id TEXT, meta TEXT, cover TEXT)"):
            with self.subTest(schema=schema), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / CATALOG
                with closing(sqlite3.connect(path)) as db:
                    db.executescript(schema)
                original = path.read_bytes()
                with self.assertRaises(LibraryError):
                    check_catalog(folder)
                self.assertEqual(list(path.parent.iterdir()), [path])
                self.assertEqual(path.read_bytes(), original)

    def test_interrupted_transaction_is_recovered_only_on_open(self):
        with tempfile.TemporaryDirectory() as folder:
            path, journal = interrupt_a_write(folder)
            before = path.read_bytes(), journal.read_bytes()
            check_catalog(folder)
            self.assertEqual((path.read_bytes(), journal.read_bytes()), before)
            with closing(open_catalog(folder)) as db:
                self.assertEqual(db.execute("SELECT meta FROM books LIMIT 1").fetchone(), ("a" * 800,))
            self.assertFalse(journal.exists())

    def test_recovery_snapshot_stays_beside_the_selected_catalog(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as system_temp:
            interrupt_a_write(folder)
            inspected = []
            real_inspect = library_store.inspect_catalog_file

            def spy(path, mode):
                inspected.append(Path(path))
                return real_inspect(path, mode)

            with (
                patch.object(tempfile, "tempdir", system_temp),
                patch.object(library_store, "inspect_catalog_file", spy),
            ):
                check_catalog(folder)
            snapshots = [path for path in inspected if path.parent != Path(folder)]
            self.assertTrue(snapshots)
            self.assertTrue(all(path.parent.parent == Path(folder) for path in snapshots))
            self.assertFalse(list(Path(folder).glob(CHECK_PREFIX + "*")))
            self.assertEqual(list(Path(system_temp).iterdir()), [])

    def test_only_abandoned_check_snapshots_are_removed(self):
        with tempfile.TemporaryDirectory() as system_temp:
            temp = Path(system_temp)
            abandoned, in_use, fresh = (temp / (CHECK_PREFIX + name) for name in ("a", "b", "c"))
            unrelated = temp / (CHECK_PREFIX + "user-backup")
            for folder in (abandoned, in_use, fresh, unrelated):
                folder.mkdir()
                (folder / CATALOG).write_bytes(b"x")
                (folder / library_store.LOCK).touch()
                if folder != unrelated:
                    (folder / library_store.CHECK_MARKER).touch()
            holder = LibraryLock(in_use)
            holder.acquire()
            try:
                old = time.time() - 3600
                for folder in (abandoned, in_use, unrelated):
                    os.utime(folder, (old, old))
                remove_abandoned_check_copies(temp)
                self.assertFalse(abandoned.exists())
                self.assertTrue(in_use.exists() and fresh.exists() and unrelated.exists())
            finally:
                holder.release()
