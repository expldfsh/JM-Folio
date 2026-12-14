import tempfile
import unittest
import zipfile
from pathlib import Path

from jmfolio.library import library_sync as sync
from jmfolio.library.library_files import file_digest, pack_pages


class EditionChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        pages = self.folder / "1"
        pages.mkdir()
        self.pages = [pages / (str(index) + ".jpg") for index in range(3)]
        for index, page in enumerate(self.pages):
            page.write_bytes(bytes([index]) * 10)
        self.remote = pack_pages(self.pages, self.folder / "remote.zip")
        self.names = self.edition(self.remote).pages

    @staticmethod
    def edition(path):
        with zipfile.ZipFile(path) as archive:
            return sync.Edition(file_digest(path), path, archive.namelist(), None, None)

    def custom(self, pages):
        path = self.folder / "translated.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for i, page in enumerate(pages):
                archive.writestr(f"custom/{i}.jpg", page.read_bytes())
        return self.edition(path)

    def test_repacked_pages_match_only_in_the_same_reading_order(self):
        for pages, expected in ((self.pages, True), (self.pages[::-1], False)):
            edition = self.custom(pages)
            healthy = sync.inspect_editions([edition], lambda: None)
            match = sync.matching_edition([edition], healthy, self.remote, self.names,
                                          file_digest(self.remote), lambda: None)
            self.assertEqual(match == edition, expected)

    def test_earlier_jm_zip_is_recognized_without_claiming_an_imported_prefix(self):
        old = self.edition(pack_pages(self.pages[:2], self.folder / "renamed.zip"))
        repacked = self.custom(self.pages[:2])
        for editions, expected in (([repacked], (None, True)), ([repacked, old], (old, True))):
            result = sync.earlier_edition(editions, {e.fingerprint for e in editions}, self.remote,
                                          self.names, lambda: None)
            self.assertEqual(result, expected)
        unrelated = self.custom(self.pages[1:])
        self.assertEqual(sync.earlier_edition([unrelated], {unrelated.fingerprint}, self.remote,
                                              self.names, lambda: None), (None, False))

    def test_a_missing_or_overwritten_file_is_not_current_and_cancel_propagates(self):
        edition = self.edition(self.remote)
        before = sync.file_state(self.remote)
        self.remote.write_bytes(b"damaged")
        self.assertNotEqual(sync.file_state(self.remote), before)
        self.assertFalse(sync.inspect_editions([edition], lambda: None))
        self.remote.unlink()
        self.assertIsNone(sync.file_state(self.remote))
        self.assertFalse(sync.inspect_editions([edition], lambda: None))
        def cancel():
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            sync.inspect_editions([edition], cancel)

    def test_reading_position_follows_the_page_within_its_own_chapter(self):
        old = [["10", ["a", "b"]], ["20", ["a"]]]
        new = [["20", ["a"]], ["10", ["b", "a"]]]
        self.assertEqual(sync.reading_position(old, new, 0), 2)
        self.assertEqual(sync.reading_position(old, new, 2), 0)
        self.assertEqual(sync.reading_position(None, new, 1), 1)
