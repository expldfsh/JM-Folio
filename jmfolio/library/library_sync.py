"""Compare the library's editions with one JM release, without modifying the catalog or the ZIPs."""
from copy import copy
from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
import zipfile
import zlib

from jmfolio.library.library_files import file_digest
from jmfolio.library.library_store import library_file


@dataclass(frozen=True)
class Edition:
    fingerprint: str
    path: Path
    pages: list
    manifest: list | None
    observed: list | None


def editions_for(db, folder, key):
    rows = db.execute("SELECT hash,path,pages,jm_manifest,jm_observed FROM editions WHERE id=? ORDER BY rowid", (key,))
    return [Edition(digest, library_file(folder, path), json.loads(pages), json.loads(manifest) if manifest else None,
                    json.loads(observed) if observed else None) for digest, path, pages, manifest, observed in rows]


def file_state(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def inspect_editions(editions, check):
    """Return the editions that are intact. Check both their catalog fingerprint and page CRCs."""
    healthy = set()
    for edition in editions:
        check()
        try:
            if file_digest(edition.path, check) != edition.fingerprint:
                continue
            with zipfile.ZipFile(edition.path) as archive:
                for name in edition.pages:
                    check()
                    with archive.open(name) as data:
                        while data.read(1 << 20):
                            check()
            healthy.add(edition.fingerprint)
        except (FileNotFoundError, zipfile.BadZipFile, zlib.error, NotImplementedError, KeyError, EOFError):
            continue
    return healthy


def same_pages(edition, remote, names, check):
    with zipfile.ZipFile(edition.path) as local:
        for a, b in zip(edition.pages, names):
            check()
            old, new = local.getinfo(a), remote.getinfo(b)
            if (old.file_size, old.CRC) != (new.file_size, new.CRC):
                return False
            with local.open(old) as first, remote.open(new) as second:
                for chunk in iter(lambda: first.read(1 << 20), b""):
                    check()
                    if chunk != second.read(len(chunk)):
                        return False
    return True


def matching_edition(editions, healthy, archive, names, fingerprint, check):
    """Match old imports by the actual pages in reading order, independent of ZIP names or compression."""
    for edition in editions:
        if edition.fingerprint == fingerprint:
            return edition
    with zipfile.ZipFile(archive) as remote:
        for edition in editions:
            if edition.fingerprint not in healthy or len(edition.pages) != len(names):
                continue
            if same_pages(edition, remote, names, check):
                return edition
    return None


def earlier_edition(editions, healthy, archive, names, check):
    """Find an appended release. A byte-identical JMFolio ZIP prefix identifies an old managed copy."""
    extended = False
    known = []
    with zipfile.ZipFile(archive) as remote:
        for edition in editions:
            size = len(edition.pages)
            if edition.fingerprint not in healthy or not 0 < size < len(names):
                continue
            if not same_pages(edition, remote, names[:size], check):
                continue
            extended = True
            if edition.pages != names[:size]:
                continue
            with tempfile.TemporaryDirectory(dir=archive.parent) as folder:
                prefix = Path(folder) / "previous.zip"
                with zipfile.ZipFile(prefix, "w") as old:
                    for name in names[:size]:
                        check()
                        old.writestr(copy(remote.getinfo(name)), remote.read(name))
                if file_digest(prefix, check) == edition.fingerprint:
                    known.append(edition)
    return (known[0] if len(known)==1 else None), extended


def reading_position(old, new, position):
    """Follow the same page when JM inserts or reorders chapters, falling back to its page number."""
    pages = [(chapter, name) for chapter, names in (old or ()) for name in names]
    if 0 <= position < len(pages):
        updated = [(chapter, name) for chapter, names in new for name in names]
        if pages[position] in updated:
            return updated.index(pages[position])
    return position
