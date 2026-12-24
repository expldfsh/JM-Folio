"""Portable copies must neither mutate the book nor include private account data."""

from pathlib import Path
import tempfile
from unittest import TestCase
import zipfile

from jmfolio.jm import jm_source
from jmfolio.library.exchange import METADATA, MAX_METADATA, embedded_details, export_comic, portable


class ExchangeTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fields = {"Clean title": "测试 / sample", "Author": "A、B", "Tags": "test、blue",
                       "Notes": "private note", "Listed": "2025-03-17", "token": "secret",
                       "Description": "<example> & other"}
        self.source = self.root / "original.zip"
        self.pages = ["folder/1.png", "folder/10.png"]
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr(self.pages[0], b"first")
            z.writestr(self.pages[1], b"last")
            z.writestr("../outside", b"not a page")
            z.writestr("ComicInfo.xml", "<ComicInfo/>")
        self.original = self.source.read_bytes()

    def export(self, kind="cbz", **kwargs):
        args = dict(library=self.root, key="JM456", fields=self.fields, edition=(self.source, self.pages),
                    cover=None, kind=kind, metadata=list(METADATA), serialize=jm_source.serialize_metadata)
        return export_comic(**{**args, **kwargs})

    def test_four_formats_preserve_fields_without_private_data(self):
        folder = self.export()
        for fmt, filename in METADATA.items():
            with self.subTest(fmt=fmt):
                text = (folder / filename).read_text(encoding="utf-8")
                self.assertNotIn("secret", text)
                self.assertNotIn("private note", text)
                data = jm_source.parse_metadata(fmt, text)
                self.assertEqual(data["album_id"], "456")
                self.assertEqual(data["authors"], ["A", "B"])
                self.assertEqual(data["name"], self.fields["Clean title"])
                self.assertEqual(data["tags"], ["test", "blue"])

    def test_cbz_has_one_metadata_entry_and_pages_in_reading_order(self):
        path = self.export() / "JM456.cbz"
        self.assertEqual(self.source.read_bytes(), self.original)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), ["ComicInfo.xml", "000001.png", "000002.png"])
            self.assertEqual(z.read("000002.png"), b"last")
        book = embedded_details(path, jm_source.parse_metadata)
        self.assertEqual(book["number"], "456")
        self.assertEqual(book["title"], self.fields["Clean title"])
        self.assertEqual(book["authors"], ["A", "B"])
        self.assertEqual(book["published"], "2025-03-17")

    def test_cbz_preserves_chapter_boundaries_without_reusing_paths(self):
        with zipfile.ZipFile(self.source, "a") as archive:
            archive.writestr("../next/1.png", b"second chapter")
        self.pages.append("../next/1.png")
        path = self.export() / "JM456.cbz"
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(archive.namelist(), ["ComicInfo.xml", "00001/000001.png",
                                                  "00001/000002.png", "00002/000003.png"])

    def test_export_does_not_overwrite_or_escape(self):
        first = self.export("zip")
        second = self.export("zip")
        self.assertNotEqual(first, second)
        # Windows runners may use an 8.3 alias for the temporary library's parent.
        self.assertEqual(first.parent, self.root.resolve() / "Exports")
        self.assertEqual((first / "JM456.zip").read_bytes(), self.original)
        with self.assertRaises(ValueError):
            self.export(key="../other")
        with self.assertRaises(ValueError):
            self.export(cover=self.root.parent / "absent")

    def test_unreadable_metadata_is_optional(self):
        for bad in ("<not-xml", "<!DOCTYPE x><ComicInfo/>", "X" * (MAX_METADATA + 1)):
            with zipfile.ZipFile(self.source, "w") as z:
                z.writestr("ComicInfo.xml", bad)
                z.writestr("meta_jm.yml", "name: &a [*a]")
            self.assertEqual(embedded_details(self.source, jm_source.parse_metadata), {})

    def test_metadata_only_for_missing_edition_and_optional_cover(self):
        cover = self.root / "sample.jpg"
        cover.write_bytes(b"cover")
        folder = self.export("metadata", edition=None, cover=cover)
        self.assertEqual((folder / "cover.jpg").read_bytes(), b"cover")
        self.assertFalse(list(folder.glob("*.zip")))
        with self.assertRaises(ValueError):
            self.export("cbz", edition=None)

    def test_failed_export_has_no_partial_files(self):
        with self.assertRaises(KeyError):
            self.export("cbz", edition=(self.source, ["missing.jpg"]))
        self.assertEqual(list((self.root / "Exports").iterdir()), [])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_no_aliases_or_xml_declarations_in_untrusted_metadata(self):
        self.assertRaises(ValueError, jm_source.parse_metadata, "yaml", "v: &a [*a]")
        self.assertRaises(ValueError, jm_source.parse_metadata, "opf", "<!DOCTYPE x><package/>")

    def test_only_string_fields_are_exposed(self):
        fields = {"Notes": "private", "Tags": {"not": "a list"}}
        data = portable("JM10", fields, self.pages)
        self.assertEqual(data["tags"], [])
        self.assertEqual(data["name"], "JM10")
        self.assertEqual(data["page_count"], 2)
