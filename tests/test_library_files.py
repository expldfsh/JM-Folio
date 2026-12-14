from datetime import datetime
import json
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jmfolio.library import library_files as files
from jmfolio.library.library_store import open_catalog

A, B = "a" * 64, "b" * 64


class ComicDateTests(unittest.TestCase):
    def test_a_date_is_read_however_it_is_written(self):
        for text, expected in (("2024-03-05", "2024-03-05"), ("2024/3/5", "2024-03-05"), ("2024年3月5日", "2024-03-05"),
                               (" 更新日期 : 2024-12-31 ", "2024-12-31"), ("2024.1.9 12:30", "2024-01-09"), ("", ""), (None, ""),
                               ("0", ""), ("last week", ""), ("2024-13-05", ""), ("123456789", "")):
            with self.subTest(text=text):
                self.assertEqual(files.day(text), expected)

    def test_a_comic_sorts_by_its_update_and_else_by_its_listing(self):
        self.assertEqual(files.comic_day({"Listed": "2023-05-06", "Updated": "2024/1/2"}), "2024-01-02")
        self.assertEqual(files.comic_day({"Listed": "2023-05-06"}), "2023-05-06")
        self.assertEqual(files.comic_day({"Listed": "2023-05-06", "Updated": "soon"}), "2023-05-06")
        self.assertEqual(files.comic_day({"Clean title": "No dates"}), "")


class ChapterTests(unittest.TestCase):
    def test_folders_of_pages_are_chapters(self):
        packed = ["00001/000001.png", "00001/000002.png", "00002/000001.png", "00003/000001.png", "00003/000002.png"]
        self.assertEqual(files.chapters_of(packed), [("00001", 0, 2), ("00002", 2, 1), ("00003", 3, 2)])

    def test_what_all_folders_share_is_left_out(self):
        self.assertEqual(files.chapters_of(["Comic/Vol 1/a.jpg", "Comic\\Vol 1\\b.jpg", "Comic/Vol 2/a.jpg", "Comic/Extra/x/a.jpg"]),
                         [("Vol 1", 0, 2), ("Vol 2", 2, 1), ("Extra/x", 3, 1)])
        self.assertEqual(files.chapters_of(["cover.jpg", "one/a.jpg", "one/b.jpg"]), [("", 0, 1), ("one", 1, 2)])

    def test_pages_in_one_folder_or_none_are_not_divided(self):
        for names in ([], ["a.jpg", "b.jpg"], ["Comic/a.jpg", "Comic/b.jpg"]):
            with self.subTest(names=names):
                self.assertEqual(files.chapters_of(names), [])


class Library:
    """A temporary library with a catalog."""

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.db = open_catalog(self.folder, create=True)

    def close(self):
        self.db.close()
        self.temp.cleanup()

    def comic(self, key, meta=None, added="2026-01-01T00:00:00+00:00"):
        with self.db:
            self.db.execute("INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?)",
                            (key, json.dumps(meta or {}, ensure_ascii=False), added, added))
        home = files.comic_folder(self.folder, key)
        home.mkdir(parents=True, exist_ok=True)
        return home

    def edition(self, key, fingerprint, name=None, position=0, read_at=None, pages=("1.png", "2.png", "3.png")):
        path = files.comic_folder(self.folder, key) / (name or f"{fingerprint}.zip")
        path.write_bytes(fingerprint.encode())
        with self.db:
            self.db.execute("INSERT INTO editions(id,hash,path,pages,position,read_at) VALUES(?,?,?,?,?,?)",
                            (key, fingerprint, f"Books/{key}/{path.name}", json.dumps(list(pages)), position, read_at))
        return path

    def cover(self, key, content=b"cover"):
        path = files.comic_folder(self.folder, key) / "cover.jpg"
        path.write_bytes(content)
        with self.db:
            self.db.execute("UPDATE books SET cover=? WHERE id=?", (f"Books/{key}/cover.jpg", key))
        return path

    def editions(self, key):
        return self.db.execute("SELECT hash,path,position,read_at FROM editions WHERE id=? ORDER BY hash",
                               (key,)).fetchall()


class NameTests(unittest.TestCase):
    def test_typed_names_become_zip_names(self):
        self.assertEqual(files.edition_file_name("  第一卷 "), "第一卷.zip")
        self.assertEqual(files.edition_file_name("Vol 1.ZIP"), "Vol 1.zip")
        for name in ("", " .zip", "a/b", "a\\b", "a:b", "what?", "CON", "nul.zip", "lpt1.part"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                files.edition_file_name(name)

    def test_editions_are_labeled_by_name_once_renamed(self):
        self.assertEqual(files.edition_label(f"Books/JM1/{A}.zip", A), A[:12])
        self.assertEqual(files.edition_label("Books\\JM1\\汉化版.zip", A), "汉化版")

    def test_a_taken_name_gets_a_number(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.zip").touch()
            (Path(folder) / "a (2).zip").touch()
            self.assertEqual(files.free_path(folder, "a.zip").name, "a (3).zip")
            self.assertEqual(files.free_path(folder, "b.zip").name, "b.zip")


class LibraryFileTests(unittest.TestCase):
    def setUp(self):
        self.library = Library()
        self.addCleanup(self.library.close)
        self.folder, self.db = self.library.folder, self.library.db

    def names(self, key):
        return sorted(path.name for path in files.comic_folder(self.folder, key).iterdir())

    def test_renaming_an_edition_keeps_its_reading_position(self):
        self.library.comic("JM1")
        old = self.library.edition("JM1", A, position=2)
        new = files.rename_edition(self.db, self.folder, "JM1", A, "第一卷")
        self.assertEqual((new.name, new.read_bytes()), ("第一卷.zip", A.encode()))
        self.assertFalse(old.exists())
        self.assertEqual(self.library.editions("JM1"), [(A, "Books/JM1/第一卷.zip", 2, None)])

    def test_tracking_survives_restore_but_does_not_displace_a_newer_edition(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A)
        manifest = [["123", ["a.jpg"]]]
        files.track_edition(self.db, "JM1", A, manifest)
        item = files.trash_comic(self.db, self.folder, "JM1")
        files.restore(self.db, self.folder, item)
        self.assertEqual(json.loads(self.db.execute("SELECT jm_manifest FROM editions").fetchone()[0]), manifest)
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        self.library.edition("JM1", B)
        files.track_edition(self.db, "JM1", B, manifest)
        files.restore(self.db, self.folder, item)
        self.assertEqual(self.db.execute("SELECT hash FROM editions WHERE jm_manifest IS NOT NULL").fetchall(), [(B,)])

    def test_renaming_refuses_a_name_another_file_has(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A)
        self.library.edition("JM1", B, name="taken.zip")
        with self.assertRaises(ValueError):
            files.rename_edition(self.db, self.folder, "JM1", A, "taken")
        self.assertEqual(self.library.editions("JM1")[0][1], f"Books/JM1/{A}.zip")

    def test_moving_an_edition_adds_the_comic_and_keeps_the_position(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A, name="vol.zip", position=4, read_at="2026-11-01T00:00:00+00:00")
        destination = files.move_to_comic(self.db, self.folder, "JM1", "JM2", fingerprint=A)
        self.assertEqual(destination, files.comic_folder(self.folder, "JM2") / "vol.zip")
        self.assertEqual(self.library.editions("JM1"), [])
        self.assertEqual(self.library.editions("JM2"), [(A, "Books/JM2/vol.zip", 4, "2026-11-01T00:00:00+00:00")])
        self.assertTrue(all(self.db.execute("SELECT added,updated FROM books WHERE id='JM2'").fetchone()))

    def test_moving_refuses_an_edition_the_other_comic_has(self):
        self.library.comic("JM1")
        self.library.comic("JM2")
        self.library.edition("JM1", A)
        self.library.edition("JM2", A)
        with self.assertRaises(ValueError):
            files.move_to_comic(self.db, self.folder, "JM1", "JM2", fingerprint=A)
        self.assertEqual(len(self.library.editions("JM1")), 1)

    def test_moving_a_screenshot(self):
        home = self.library.comic("JM1")
        (home / "listing-0123.png").write_bytes(b"png")
        destination = files.move_to_comic(self.db, self.folder, "JM1", "JM3", screenshot="listing-0123.png")
        self.assertEqual(destination.read_bytes(), b"png")
        self.assertEqual(self.names("JM1"), [])
        self.assertTrue(self.db.execute("SELECT 1 FROM books WHERE id='JM3'").fetchone())
        self.assertEqual(files.move_to_comic(self.db, self.folder, "JM3", "JM3", screenshot="listing-0123.png"),
                         destination)

    def test_a_deleted_edition_comes_back_with_its_position(self):
        self.library.comic("JM1", {"Clean title": "One"})
        path = self.library.edition("JM1", A, name="vol.zip", position=5, read_at="2026-11-02T00:00:00+00:00")
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        self.assertFalse(path.exists())
        self.assertEqual(self.library.editions("JM1"), [])
        [listed] = files.trash_items(self.folder)
        self.assertEqual((listed["kind"], listed["id"], listed["name"], listed["title"]), ("edition", "JM1", "vol.zip", "One"))
        self.assertEqual(files.restore(self.db, self.folder, item), "JM1")
        self.assertEqual(path.read_bytes(), A.encode())
        self.assertEqual(self.library.editions("JM1"), [(A, "Books/JM1/vol.zip", 5, "2026-11-02T00:00:00+00:00")])
        self.assertFalse(item.exists())
        self.assertEqual(files.trash_items(self.folder), [])

    def test_an_edition_imported_again_keeps_its_file_and_the_later_position(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A, position=5, read_at="2026-11-02T00:00:00+00:00")
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        self.library.edition("JM1", A, position=1, read_at="2026-11-01T00:00:00+00:00")
        files.restore(self.db, self.folder, item)
        self.assertEqual(self.library.editions("JM1"), [(A, f"Books/JM1/{A}.zip", 5, "2026-11-02T00:00:00+00:00")])
        self.assertEqual(self.names("JM1"), [f"{A}.zip"])
        self.assertFalse(item.exists())

    def test_an_edition_without_its_zip_can_be_deleted_and_restored(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A, position=2).unlink()
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        self.assertEqual([path.name for path in item.iterdir()], ["file.json"])
        files.restore(self.db, self.folder, item)
        self.assertEqual(self.library.editions("JM1"), [(A, f"Books/JM1/{A}.zip", 2, None)])

    def test_restore_repairs_a_missing_reimported_zip(self):
        for key, whole_comic in (("JM1", False), ("JM2", True)):
            with self.subTest(whole_comic=whole_comic):
                self.library.comic(key)
                self.library.edition(key, A, position=1)
                if whole_comic:
                    item = files.trash_comic(self.db, self.folder, key)
                    self.library.comic(key)
                else:
                    item = files.trash_file(self.db, self.folder, key, fingerprint=A)
                saved_time = "2026-11-02T00:00:00+00:00"
                path = self.library.edition(key, A, name="renamed.zip", position=2, read_at=saved_time)
                path.unlink()
                files.restore(self.db, self.folder, item)
                self.assertEqual(path.read_bytes(), A.encode())
                self.assertEqual(self.library.editions(key), [(A, f"Books/{key}/renamed.zip", 2, saved_time)])
                self.assertFalse(item.exists())

    def test_restore_keeps_both_files_when_contents_differ(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A)
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        path = self.library.edition("JM1", A)
        path.write_bytes(B.encode())
        with self.assertRaises(ValueError):
            files.restore(self.db, self.folder, item)
        self.assertEqual(path.read_bytes(), B.encode())
        self.assertEqual((item / path.name).read_bytes(), A.encode())

    def test_restoring_a_cover_swaps_it_with_the_current_one(self):
        self.library.comic("JM1")
        self.library.cover("JM1", b"old")
        item = files.trash_file(self.db, self.folder, "JM1", cover=True)
        self.assertIsNone(files.current_cover(self.db, self.folder, "JM1"))
        self.library.cover("JM1", b"new")
        files.restore(self.db, self.folder, item)
        self.assertEqual(files.current_cover(self.db, self.folder, "JM1").read_bytes(), b"old")
        [swapped] = files.trash_items(self.folder)
        self.assertEqual((swapped["kind"], (swapped["path"] / swapped["name"]).read_bytes()), ("cover", b"new"))

    def test_a_file_whose_comic_is_gone_brings_the_comic_back(self):
        home = self.library.comic("JM1", {"Clean title": "One"})
        (home / "listing-0123.png").write_bytes(b"png")
        item = files.trash_file(self.db, self.folder, "JM1", screenshot="listing-0123.png")
        files.trash_comic(self.db, self.folder, "JM1")
        files.restore(self.db, self.folder, item)
        self.assertEqual(json.loads(self.db.execute("SELECT meta FROM books WHERE id='JM1'").fetchone()[0]),
                         {"Clean title": "One"})
        self.assertEqual(self.names("JM1"), ["listing-0123.png"])

    def test_a_deleted_comic_comes_back_whole(self):
        home = self.library.comic("JM1", {"Clean title": "One", "Author": "A"}, added="2026-01-02T00:00:00+00:00")
        self.library.edition("JM1", A, name="vol.zip", position=3, read_at="2026-11-03T00:00:00+00:00")
        self.library.cover("JM1")
        (home / "listing-0123.png").write_bytes(b"png")
        item = files.trash_comic(self.db, self.folder, "JM1")
        self.assertFalse(home.exists())
        self.assertIsNone(self.db.execute("SELECT 1 FROM books WHERE id='JM1'").fetchone())
        [listed] = files.trash_items(self.folder)
        self.assertEqual((listed["kind"], listed["id"], listed["title"]), ("comic", "JM1", "One"))
        files.restore(self.db, self.folder, item)
        meta, cover, added = self.db.execute("SELECT meta,cover,added FROM books WHERE id='JM1'").fetchone()
        self.assertEqual((json.loads(meta), cover, added),
                         ({"Clean title": "One", "Author": "A"}, "Books/JM1/cover.jpg", "2026-01-02T00:00:00+00:00"))
        self.assertEqual(self.library.editions("JM1"), [(A, "Books/JM1/vol.zip", 3, "2026-11-03T00:00:00+00:00")])
        self.assertEqual(self.names("JM1"), ["cover.jpg", "listing-0123.png", "vol.zip"])
        self.assertFalse(item.exists())

    def test_a_comic_added_again_takes_back_what_it_lacks(self):
        self.library.comic("JM1", {"Clean title": "One", "Author": "A"}, added="2026-01-02T00:00:00+00:00")
        self.library.edition("JM1", A, position=3, read_at="2026-11-03T00:00:00+00:00")
        self.library.cover("JM1", b"old")
        item = files.trash_comic(self.db, self.folder, "JM1")
        # Imported again: the same edition from the first page, another title and a cover of its own.
        self.library.comic("JM1", {"Clean title": "Again"}, added="2026-11-20T00:00:00+00:00")
        self.library.edition("JM1", A)
        self.library.cover("JM1", b"new")
        files.restore(self.db, self.folder, item)
        meta, added = self.db.execute("SELECT meta,added FROM books WHERE id='JM1'").fetchone()
        self.assertEqual((json.loads(meta), added), ({"Clean title": "Again", "Author": "A"}, "2026-01-02T00:00:00+00:00"))
        self.assertEqual(self.library.editions("JM1"), [(A, f"Books/JM1/{A}.zip", 3, "2026-11-03T00:00:00+00:00")])
        self.assertEqual(files.current_cover(self.db, self.folder, "JM1").read_bytes(), b"new")
        [kept] = files.trash_items(self.folder)
        self.assertEqual((kept["kind"], (kept["path"] / kept["name"]).read_bytes()), ("cover", b"old"))
        self.assertFalse(item.exists())

    def test_replacing_an_edition_keeps_its_name_and_position(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A, name="vol.zip", position=7, read_at="2026-11-03T00:00:00+00:00")
        staged = self.folder / "staged"
        staged.write_bytes(b"new zip")
        destination = files.replace_edition(self.db, self.folder, "JM1", A, staged, B, ["1.png", "2.png"])
        self.assertEqual((destination.name, destination.read_bytes()), ("vol.zip", b"new zip"))
        self.assertEqual(self.library.editions("JM1"), [(B, "Books/JM1/vol.zip", 1, "2026-11-03T00:00:00+00:00")])
        [old] = files.trash_items(self.folder)
        self.assertEqual((old["kind"], (old["path"] / "vol.zip").read_bytes()), ("edition", A.encode()))
        with self.assertRaises(ValueError):
            files.replace_edition(self.db, self.folder, "JM1", B, staged, B, [])

    def test_a_failed_catalog_write_puts_the_file_back(self):
        self.library.comic("JM1")
        path = self.library.edition("JM1", A)
        with patch.object(files, "touch", side_effect=sqlite3.OperationalError("disk I/O error")), \
                self.assertRaises(sqlite3.OperationalError):
            files.trash_file(self.db, self.folder, "JM1", fingerprint=A)
        self.assertTrue(path.is_file())
        self.assertEqual(len(self.library.editions("JM1")), 1)

    def test_adopting_a_release_already_in_the_library_rolls_back_together(self):
        self.library.comic("JM1")
        path = self.library.edition("JM1", A, position=1, read_at="2026-11-03")
        current = self.library.edition("JM1", B, name="current.zip")
        first, updated = [["1", ["a", "b"]]], [["1", ["z", "a", "b"]]]
        with self.db:
            files.track_edition(self.db, "JM1", A, first)
        successor = (B, updated, 2)
        with patch.object(files, "touch", side_effect=sqlite3.OperationalError("disk full")), self.assertRaises(sqlite3.Error):
            files.trash_file(self.db, self.folder, "JM1", fingerprint=A, successor=successor)
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(files.edition_note(self.db, "JM1", A)["jm_manifest"]), first)
        self.assertIsNone(files.edition_note(self.db, "JM1", B)["jm_manifest"])
        item = files.trash_file(self.db, self.folder, "JM1", fingerprint=A, successor=successor)
        promoted = files.edition_note(self.db, "JM1", B)
        self.assertEqual((promoted["position"], promoted["read_at"], json.loads(promoted["jm_manifest"])),
                         (2, "2026-11-03", updated))
        self.assertTrue((item / path.name).exists() and current.exists())

    def test_a_zip_swap_interrupted_before_the_commit_recovers_on_open(self):
        home = self.library.comic("JM1")
        old = self.library.edition("JM1", A, "renamed.zip", position=1)
        new_hash = hashlib.sha256(b"new archive").hexdigest()
        item = files.new_item(self.folder, "JM1")
        files.write_note(item / files.FILE_NOTE, dict(id="JM1", kind="edition", name=old.name,
                                                      edition=files.edition_note(self.db, "JM1", A)))
        files.write_note(item / files.SWAP_NOTE, dict(key="JM1", old=old.name, new=old.name,
                                                      hash=new_hash, had_file=True))
        old.replace(item / old.name)
        old.write_bytes(b"new archive")
        open_catalog(self.folder, initialize_temp=True).close()
        self.assertEqual((home / old.name).read_bytes(), A.encode())
        self.assertEqual(self.library.editions("JM1")[0][2], 1)
        self.assertFalse(item.exists())
        self.assertEqual(list((self.folder / files.TRASH).iterdir()), [])

    def test_a_failed_restore_leaves_the_item_in_recently_deleted(self):
        self.library.comic("JM1", {"Clean title": "One"})
        self.library.edition("JM1", A)
        item = files.trash_comic(self.db, self.folder, "JM1")
        with patch.object(files, "touch", side_effect=sqlite3.OperationalError("disk I/O error")), \
                self.assertRaises(sqlite3.OperationalError):
            files.restore(self.db, self.folder, item)
        self.assertIsNone(self.db.execute("SELECT 1 FROM books WHERE id='JM1'").fetchone())
        self.assertTrue((item / "JM1" / f"{A}.zip").is_file())
        self.assertEqual(len(files.trash_items(self.folder)), 1)

    def test_recently_deleted_lists_only_what_jmfolio_put_there(self):
        trash = self.folder / files.TRASH
        for name, note_name, note in (("JM5-old", "entry.json", {"id": "JM5", "metadata": {"Clean title": "Old"},
                                                                  "deleted": "not a time"}),
                                      ("JM6-x", "entry.json", {"id": "../JM6", "metadata": {}}),
                                      ("JM7-x", "file.json", {"id": "JM7", "kind": "edition", "name": "../escape.zip"})):
            (trash / name).mkdir(parents=True)
            (trash / name / note_name).write_text(json.dumps(note), encoding="utf-8")
        (trash / "notes").mkdir()
        (trash / "stray.txt").write_text("x", encoding="utf-8")
        [old] = files.trash_items(self.folder)
        self.assertEqual((old["kind"], old["id"], old["title"]), ("comic", "JM5", "Old"))
        # A note without a usable time is dated by its file.
        self.assertEqual(datetime.fromisoformat(old["deleted"]).year, datetime.now().year)

    def test_deleting_for_good_removes_the_item_and_nothing_else(self):
        self.library.comic("JM1", {"Clean title": "One"})
        self.library.edition("JM1", A)
        self.library.comic("JM2")
        kept = self.library.edition("JM2", B)
        (self.library.comic("JM3") / "listing-0123.png").write_bytes(b"png")
        comic = files.trash_comic(self.db, self.folder, "JM1")
        shot = files.trash_file(self.db, self.folder, "JM3", screenshot="listing-0123.png")
        files.delete_item(self.folder, comic)
        self.assertFalse(comic.exists())
        [left] = files.trash_items(self.folder)
        self.assertEqual((left["kind"], left["path"]), ("screenshot", shot))
        self.assertEqual(sorted(path.name for path in (self.folder / files.TRASH).iterdir()), [shot.name])
        # The library itself is untouched, and what was not chosen can still be restored.
        self.assertTrue(kept.is_file())
        self.assertEqual(files.restore(self.db, self.folder, shot), "JM3")
        self.assertEqual((files.comic_folder(self.folder, "JM3") / "listing-0123.png").read_bytes(), b"png")

    def test_only_items_of_recently_deleted_are_deleted_for_good(self):
        trash = self.folder / files.TRASH
        (trash / "notes").mkdir(parents=True)
        (trash / "notes" / "mine.txt").write_text("x", encoding="utf-8")
        home = self.library.comic("JM1")
        for path in (trash / "notes", home, trash / "missing"):
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                files.delete_item(self.folder, path)
        self.assertTrue((trash / "notes" / "mine.txt").is_file() and home.is_dir())

    def test_an_item_in_use_stays_whole_and_can_be_restored(self):
        self.library.comic("JM1", {"Clean title": "One"})
        self.library.edition("JM1", A)
        self.library.cover("JM1")
        item = files.trash_comic(self.db, self.folder, "JM1")
        before = sorted(str(path.relative_to(item)) for path in item.rglob("*"))
        # The rename is what fails while a file is in use; any reason for it to fail must leave the item alone.
        with patch.object(files.os, "rename", side_effect=PermissionError(13, "in use")), self.assertRaises(OSError):
            files.delete_item(self.folder, item)
        self.assertEqual(sorted(str(path.relative_to(item)) for path in item.rglob("*")), before)
        self.assertEqual(len(files.trash_items(self.folder)), 1)
        self.assertEqual(files.restore(self.db, self.folder, item), "JM1")
        self.assertEqual(len(self.library.editions("JM1")), 1)

    def test_what_a_delete_could_not_remove_is_removed_later(self):
        self.library.comic("JM1")
        self.library.edition("JM1", A)
        item = files.trash_comic(self.db, self.folder, "JM1")
        real_unlink = Path.unlink

        def stubborn(path, *args, **kwargs):
            if path.suffix == ".zip":
                raise PermissionError(13, "in use")
            return real_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", stubborn):
            files.delete_item(self.folder, item)
        trash = self.folder / files.TRASH
        [doomed] = list(trash.iterdir())
        # It is not offered for restoring any more, and it still says whose it is.
        self.assertTrue(doomed.name.startswith(files.DELETING) and (doomed / "entry.json").is_file())
        self.assertEqual(files.trash_items(self.folder), [])
        # Someone else's folder with such a name is left alone.
        (trash / "deleting-mine").mkdir()
        (trash / "deleting-mine" / "keep.txt").write_text("x", encoding="utf-8")
        files.clear_deleted(self.folder)
        self.assertEqual([path.name for path in trash.iterdir()], ["deleting-mine"])


if __name__ == "__main__":
    unittest.main()
