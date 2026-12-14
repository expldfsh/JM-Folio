"""The files of each comic in a library, and Recently Deleted. This module has no user interface.

A comic keeps its files in Books/<JM number>/: edition ZIPs, named after their SHA-256 until they are
renamed, cover.jpg and listing-* screenshots. The catalog refers to editions and covers by path, so
renaming or moving a file also updates the catalog, and an edition keeps its reading position.

Moving something to Recently Deleted gives it a folder of its own there, holding the files and a note
that says where they came from: entry.json for a whole comic, file.json for one file. Restoring reads
the note and puts everything back, also into a comic that was added to the library again meanwhile.
Deleting an item for good renames its folder first, so an item is either complete or gone.
"""
from datetime import datetime
import filecmp
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
import zipfile

from jmfolio.i18n import tr
from jmfolio.library.library_store import LibraryError, library_file, stored_path, timestamp

BOOKS = "Books"
TRASH = "Recently Deleted"
COMIC_NOTE = "entry.json"
FILE_NOTE = "file.json"
COVER = "cover.jpg"
SCREENSHOT = "listing-"
FILE_KINDS = ("edition", "cover", "screenshot")
# The folder name of an item that is being deleted for good.
DELETING = "deleting-"
KEY = re.compile(r"JM\d+")
# Windows refuses these characters in file names; macOS and Linux refuse some of them.
FORBIDDEN = '<>:"/\\|?*'
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}


def comic_folder(folder, key):
    return Path(folder) / BOOKS / key


def pack_pages(pages, target):
    """Write downloaded pages, in reading order, into a ZIP named chapter/page with fixed dates and
    system fields: the same pages always give the same bytes, so a repeated download is the same edition."""
    counts = {}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for page in map(Path, pages):
            chapter = page.parent.name
            counts[chapter] = counts.get(chapter, 0) + 1
            index = int(chapter) if chapter.isdigit() else len(counts)
            info = zipfile.ZipInfo(f"{index:05d}/{counts[chapter]:06d}{page.suffix.lower()}", date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, page.read_bytes())
    return target


# A date as catalogs, listings and JMComic write it: a year, a month and a day with something between them.
DAY = re.compile(r"(?<!\d)(\d{4})\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})(?!\d)")


def day(text):
    """The date in text as YYYY-MM-DD, or "" when it has none: 2024-3-5, 2024/03/05 and 2024年3月5日 are one day."""
    found = DAY.search(str(text or ""))
    if not found:
        return ""
    year, month, date = (int(part) for part in found.groups())
    return f"{year:04d}-{month:02d}-{date:02d}" if 1 <= month <= 12 and 1 <= date <= 31 else ""


def comic_day(meta):
    """The comic's own date, which "Date updated" sorts by: the day its listing says it was updated, else
    the day it was listed, as YYYY-MM-DD; "" when the details give neither."""
    return day(meta.get("Updated")) or day(meta.get("Listed"))


def chapters_of(names):
    """The chapters of an edition, from the folders its pages are in: [(folder, index of its first page,
    number of pages)] in reading order. Pages that follow one another in one folder are a chapter; folder
    is its name without what all the folders share, "" for pages in no folder. An edition whose pages are
    all in one folder, or in none, is not divided and gives []."""
    found = []
    for index, name in enumerate(names):
        folder = PurePosixPath(str(name).replace("\\", "/")).parent.parts
        if found and found[-1][0] == folder:
            found[-1][2] += 1
        else:
            found.append([folder, index, 1])
    if len(found) < 2:
        return []
    shared = 0
    while all(len(folder) > shared + 1 and folder[shared] == found[0][0][shared] for folder, _, _ in found):
        shared += 1
    return [("/".join(folder[shared:]), first, count) for folder, first, count in found]


def file_name(stored):
    """The file name in a path saved in the catalog; earlier Windows versions saved backslashes."""
    return PurePosixPath(stored.replace("\\", "/")).name


def edition_label(stored, fingerprint):
    """How the reader names an edition: its file name, or the start of its fingerprint until renamed."""
    name = file_name(stored)
    return fingerprint[:12] if name == f"{fingerprint}.zip" else PurePosixPath(name).stem


def edition_file_name(text):
    """The ZIP name for what the user typed. .zip is added, and names a system would refuse are refused."""
    name = text.strip()
    if name.lower().endswith(".zip"):
        name = name[:-4].rstrip()
    if not name:
        raise ValueError(tr("Enter a name for the ZIP."))
    if any(character in FORBIDDEN or ord(character) < 32 for character in name):
        raise ValueError(tr("A file name can't contain {characters}", characters=" ".join(FORBIDDEN)))
    if name.split(".")[0].rstrip().upper() in RESERVED:
        raise ValueError(tr("{name} can't be used as a file name. Choose another name.", name=name))
    return name + ".zip"


def free_path(directory, name):
    """directory/name, or a numbered name such as "name (2).zip" when that one is taken."""
    path = Path(directory) / name
    stem, suffix = path.stem, path.suffix
    number = 2
    while os.path.lexists(path):
        path = path.with_name(f"{stem} ({number}){suffix}")
        number += 1
    return path


def touch(db, key):
    db.execute("UPDATE books SET updated=? WHERE id=?", (timestamp(), key))


def add_comic(db, key, meta=None):
    """Add key to the catalog unless it is there already. Call inside a transaction."""
    now = timestamp()
    db.execute("INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING",
               (key, json.dumps(meta or {}, ensure_ascii=False), now, now))


def edition_path(db, folder, key, fingerprint):
    row = db.execute("SELECT path FROM editions WHERE id=? AND hash=?", (key, fingerprint)).fetchone()
    return library_file(folder, row[0]) if row else None


def track_edition(db, key, fingerprint, manifest):
    """Remember which edition follows JM, in the same transaction that registers its ZIP."""
    db.execute("UPDATE editions SET jm_manifest=NULL WHERE id=? AND jm_manifest IS NOT NULL AND hash<>?", (key, fingerprint))
    db.execute("UPDATE editions SET jm_manifest=?, jm_observed=NULL WHERE id=? AND hash=?", (json.dumps(manifest), key, fingerprint))


def edition_file(db, folder, key, fingerprint, present=True):
    path = edition_path(db, folder, key, fingerprint)
    if path is None:
        raise ValueError(tr("This edition is no longer in the library."))
    if present and not path.is_file():
        raise ValueError(tr("This edition's ZIP is missing. Import the same ZIP again first."))
    return path


def current_cover(db, folder, key):
    """The comic's cover file, or None when it has none or the file is gone."""
    row = db.execute("SELECT cover FROM books WHERE id=?", (key,)).fetchone()
    path = library_file(folder, row[0]) if row and row[0] else None
    return path if path is not None and path.is_file() else None


def rename_edition(db, folder, key, fingerprint, text):
    """Give an edition's ZIP a new name in its folder. Returns the new path."""
    name = edition_file_name(text)
    source = edition_file(db, folder, key, fingerprint)
    target = source.with_name(name)
    if target.name == source.name:
        return source
    if os.path.lexists(target) and not same_file(source, target):
        raise ValueError(tr("This comic already has a file named {name}.", name=name))
    os.rename(source, target)
    try:
        with db:
            db.execute("UPDATE editions SET path=? WHERE id=? AND hash=?",
                       (stored_path(folder, target), key, fingerprint))
            touch(db, key)
    except sqlite3.Error:
        os.rename(target, source)
        raise
    return target


def same_file(first, second):
    """True when two names are one file, as when only the case of a name changes on Windows or macOS."""
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def move_to_comic(db, folder, key, target, *, fingerprint=None, screenshot=None):
    """Move an edition or a screenshot to the comic target, which is added when it is not in the library.
    An edition takes its reading position along. Returns the new path."""
    if fingerprint is not None:
        source = edition_file(db, folder, key, fingerprint)
    else:
        source = comic_folder(folder, key) / screenshot
        if not source.is_file():
            raise ValueError(tr("{name} is no longer in this comic's folder.", name=screenshot))
    if target == key:
        return source
    if fingerprint is not None and db.execute("SELECT 1 FROM editions WHERE id=? AND hash=?",
                                              (target, fingerprint)).fetchone():
        raise ValueError(tr("{key} already has this edition.", key=target))
    # Screenshots are named after their contents, so the same name is the same picture.
    if screenshot is not None and os.path.lexists(comic_folder(folder, target) / screenshot):
        raise ValueError(tr("{key} already has this screenshot.", key=target))
    home = comic_folder(folder, target)
    created = not home.exists()
    home.mkdir(parents=True, exist_ok=True)
    destination = free_path(home, source.name)
    os.rename(source, destination)
    try:
        with db:
            add_comic(db, target)
            if fingerprint is not None:
                db.execute("UPDATE editions SET id=?, path=?, jm_manifest=NULL, jm_observed=NULL WHERE id=? AND hash=?",
                           (target, stored_path(folder, destination), key, fingerprint))
            touch(db, key)
            touch(db, target)
    except sqlite3.Error:
        os.rename(destination, source)
        if created:
            remove_empty(home)
        raise
    return destination


def remove_empty(*folders):
    for folder in folders:
        try:
            folder.rmdir()
        except OSError:
            pass


def new_item(folder, key):
    trash = Path(folder) / TRASH
    trash.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{key}-", dir=trash))


def write_note(path, note):
    path.write_text(json.dumps(note, ensure_ascii=False, indent=2), encoding="utf-8")


def discard_item(item, note, *folders):
    """Remove a Recently Deleted item that has been put back. Anything unexpected left in it stays on disk."""
    (item / note).unlink(missing_ok=True)
    remove_empty(*folders, item)


def trash_comic(db, folder, key):
    """Move a whole comic to Recently Deleted: its folder, details and reading positions. Returns the item."""
    row = db.execute("SELECT meta,cover,added,updated FROM books WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError(tr("{key} is no longer in the library.", key=key))
    editions = db.execute("SELECT hash,path,pages,position,read_at,jm_manifest,jm_observed FROM editions WHERE id=? ORDER BY rowid",
                          (key,)).fetchall()
    note = {"id": key, "metadata": json.loads(row[0]), "cover": row[1], "added": row[2], "updated": row[3],
            "deleted": timestamp(),
            "editions": [dict(hash=fingerprint, path=path, pages=json.loads(pages), position=position, read_at=read_at,
                              jm_manifest=manifest, jm_observed=observed)
                         for fingerprint, path, pages, position, read_at, manifest, observed in editions]}
    source = comic_folder(folder, key)
    item = new_item(folder, key)
    moved = False
    try:
        write_note(item / COMIC_NOTE, note)
        if source.exists():
            os.rename(source, item / key)
            moved = True
        with db:
            db.execute("DELETE FROM editions WHERE id=?", (key,))
            db.execute("DELETE FROM books WHERE id=?", (key,))
    except (OSError, sqlite3.Error):
        # A failed catalog write rolls back the rows. Put the files back as well.
        if moved:
            try:
                os.rename(item / key, source)
            except OSError as error:
                raise OSError(tr("JMFolio kept the comic. Its files are in {path}.", path=item)) from error
        discard_item(item, COMIC_NOTE)
        raise
    return item


def edition_note(db, key, fingerprint):
    pages, position, read_at, manifest, observed = db.execute(
        "SELECT pages,position,read_at,jm_manifest,jm_observed FROM editions WHERE id=? AND hash=?", (key, fingerprint)).fetchone()
    return dict(hash=fingerprint, pages=json.loads(pages), position=position, read_at=read_at, jm_manifest=manifest,
                jm_observed=observed)


def trash_file(db, folder, key, *, fingerprint=None, screenshot=None, cover=False, successor=None):
    """Move one edition, the cover or a screenshot to Recently Deleted. Returns the item.

    An edition whose ZIP is missing leaves just its note, so its reading position can still come back.
    """
    row = db.execute("SELECT meta FROM books WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError(tr("{key} is no longer in the library.", key=key))
    note = {"id": key, "title": json.loads(row[0]).get("Clean title", ""), "deleted": timestamp()}
    if fingerprint is not None:
        source = edition_file(db, folder, key, fingerprint, present=False)
        note.update(kind="edition", name=source.name, edition=edition_note(db, key, fingerprint))
    elif cover:
        source = current_cover(db, folder, key)
        if source is None:
            raise ValueError(tr("{key} has no cover.", key=key))
        note.update(kind="cover", name=source.name)
    else:
        source = comic_folder(folder, key) / screenshot
        if not source.is_file():
            raise ValueError(tr("{name} is no longer in this comic's folder.", name=screenshot))
        note.update(kind="screenshot", name=screenshot)
    item = new_item(folder, key)
    moved = False
    try:
        write_note(item / FILE_NOTE, note)
        if source.is_file():
            os.rename(source, item / source.name)
            moved = True
        with db:
            if fingerprint is not None:
                db.execute("DELETE FROM editions WHERE id=? AND hash=?", (key, fingerprint))
                if successor is not None:
                    # The new JM release is already another edition. Promote it together with the removal.
                    new_hash, manifest, position = successor
                    track_edition(db, key, new_hash, manifest)
                    read_at = note["edition"]["read_at"]
                    if read_at:
                        db.execute("UPDATE editions SET position=?,read_at=? WHERE id=? AND hash=? AND COALESCE(read_at,'')<?",
                                   (position, read_at, key, new_hash, read_at))
            elif cover:
                db.execute("UPDATE books SET cover=NULL WHERE id=?", (key,))
            touch(db, key)
    except (OSError, sqlite3.Error):
        if moved:
            try:
                os.rename(item / source.name, source)
            except OSError as error:
                raise OSError(tr("JMFolio kept the file. It is in {path}.", path=item)) from error
        discard_item(item, FILE_NOTE)
        raise
    return item


SWAP_NOTE = "replacing.json"


def file_digest(path, check=None):
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            if check:
                check()
            hasher.update(chunk)
    return hasher.hexdigest()


def recover_replacements(db, folder):
    """Finish or undo an interrupted ZIP swap before the library discards its staging files."""
    for marker in (Path(folder) / TRASH).glob("*/" + SWAP_NOTE):
        item = marker.parent
        if not (item / FILE_NOTE).is_file():
            continue
        try:
            swap = json.loads(marker.read_text(encoding="utf-8"))
            key = swap["key"]
            valid = (KEY.fullmatch(key) and item.name.startswith(key + "-") and
                     all(plain_name(swap[k]) and swap[k].lower().endswith(".zip") for k in ("old", "new")) and
                     re.fullmatch(r"[0-9a-f]{64}", swap["hash"]) and isinstance(swap["had_file"], bool))
        except (ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            raise LibraryError(tr("Could not recover the ZIP replacement in {path}.", path=item))
        # A marker can only refer to this comic's local ZIP files.
        home = comic_folder(folder, key)
        old, new, backup = home / swap["old"], home / swap["new"], item / swap["old"]
        registered = edition_path(db, folder, key, swap["hash"])
        installed = new.is_file() and file_digest(new) == swap["hash"]
        if registered == new and installed:
            marker.unlink()
            if not swap["had_file"]:
                discard_item(item, FILE_NOTE)
            continue
        if installed and (backup.is_file() or not swap["had_file"]):
            new.unlink()
        if backup.is_file():
            if old.exists():
                raise OSError(tr("Could not recover the ZIP replacement in {path}.", path=item))
            backup.replace(old)
        marker.unlink()
        discard_item(item, FILE_NOTE)


def replace_edition(db, folder, key, fingerprint, staged, new_fingerprint, pages, *, manifest=None, position=None, repair=False):
    """Install a complete ZIP, keeping the edition's name, reading time and recoverable original."""
    source = edition_file(db, folder, key, fingerprint, present=False)
    edition = edition_note(db, key, fingerprint)
    if new_fingerprint == fingerprint and manifest is None and not repair:
        raise ValueError(tr("This is the ZIP the edition already has."))
    if new_fingerprint != fingerprint and edition_path(db, folder, key, new_fingerprint):
        raise ValueError(tr("{key} already has this ZIP as another edition.", key=key))
    home = comic_folder(folder, key)
    home.mkdir(parents=True, exist_ok=True)
    if source.parent != home:
        raise ValueError(tr("Could not recover the ZIP replacement in {path}.", path=source))
    destination = source
    if source.name == fingerprint + ".zip" and new_fingerprint != fingerprint:
        destination = free_path(home, new_fingerprint + ".zip")
    item = new_item(folder, key)
    backup = item / source.name
    marker = item / SWAP_NOTE
    installed = False
    try:
        title = json.loads(db.execute("SELECT meta FROM books WHERE id=?", (key,)).fetchone()[0]).get("Clean title", "")
        write_note(item / FILE_NOTE, dict(id=key, title=title, deleted=timestamp(), kind="edition", name=source.name,
                                          edition=edition))
        pending = item / (SWAP_NOTE + ".tmp")
        write_note(pending, dict(key=key, old=source.name, new=destination.name, hash=new_fingerprint,
                                 had_file=source.is_file()))
        pending.replace(marker)
        if source.is_file():
            source.replace(backup)
        os.replace(staged, destination)
        installed = True
        page = edition["position"] if position is None else position
        saved_manifest = json.dumps(manifest) if manifest else None
        observed = None
        if repair:
            saved_manifest, observed = edition["jm_manifest"], edition["jm_observed"]
        with db:
            db.execute("UPDATE editions SET hash=?,path=?,pages=?,position=?,jm_manifest=?,jm_observed=? WHERE id=? AND hash=?",
                       (new_fingerprint, stored_path(folder, destination), json.dumps(pages), max(0, min(page or 0, len(pages)-1)),
                        saved_manifest, observed, key, fingerprint))
            touch(db, key)
    except BaseException:
        if installed:
            destination.unlink()
        if backup.is_file():
            backup.replace(source)
        marker.unlink(missing_ok=True)
        (item / (SWAP_NOTE + ".tmp")).unlink(missing_ok=True)
        discard_item(item, FILE_NOTE)
        raise
    marker.unlink()
    if not backup.exists():
        discard_item(item, FILE_NOTE)
    return destination


def plain_name(name):
    return isinstance(name, str) and name not in ("", ".", "..") and not set(name) & set("/\\:")


def read_note(item):
    """A Recently Deleted item's kind and note, or None for a folder JMFolio did not make."""
    for note_name in (COMIC_NOTE, FILE_NOTE):
        path = item / note_name
        if not path.is_file():
            continue
        note = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(note, dict) or not KEY.fullmatch(str(note.get("id", ""))):
            return None
        if note_name == COMIC_NOTE:
            return "comic", note
        if note.get("kind") in FILE_KINDS and plain_name(note.get("name")):
            return note["kind"], note
        return None
    return None


def trash_items(folder):
    """What Recently Deleted holds, newest first, as dicts with path, kind, id, name, title and deleted."""
    try:
        folders = [path for path in (Path(folder) / TRASH).iterdir() if path.is_dir() and not path.name.startswith(DELETING)]
    except OSError:
        return []
    items = []
    for item in folders:
        try:
            found = read_note(item)
            if found is None:
                continue
            kind, note = found
            deleted = note.get("deleted")
            try:
                datetime.fromisoformat(deleted)
            except (TypeError, ValueError):
                # Earlier versions did not note when something was deleted; the note was written then.
                deleted = timestamp((item / (COMIC_NOTE if kind == "comic" else FILE_NOTE)).stat().st_mtime)
        except (OSError, ValueError):
            continue
        comic = kind == "comic"
        details = note.get("metadata") if comic and isinstance(note.get("metadata"), dict) else {}
        items.append({"path": item, "kind": kind, "id": note["id"], "name": note["id"] if comic else note["name"],
                      "title": str(details.get("Clean title", "") if comic else note.get("title", "")),
                      "deleted": deleted})
    items.sort(key=lambda entry: entry["deleted"], reverse=True)
    return items


def remove_doomed(doomed):
    """Remove an item that was renamed for deleting. Its note goes last, so whatever cannot be removed now
    is still known to be JMFolio's the next time. Returns whether everything is gone."""
    notes = (doomed / COMIC_NOTE, doomed / FILE_NOTE)
    try:
        # Deepest first, so folders are empty when their turn comes.
        for path in sorted(doomed.rglob("*"), key=lambda path: len(path.parts), reverse=True):
            if path in notes:
                continue
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
            else:
                path.unlink()
        for note in notes:
            note.unlink(missing_ok=True)
        doomed.rmdir()
    except OSError:
        return False
    return True


def delete_item(folder, item):
    """Delete a Recently Deleted item from the disk for good. Only items JMFolio made are deleted.

    The item's folder is renamed first. While one of its files is in use the rename fails as a whole,
    and the item stays complete and can still be restored. After the rename it is no longer an item:
    what cannot be removed at once is removed by clear_deleted() later.
    """
    item = Path(item)
    if item.parent != Path(folder) / TRASH or item.name.startswith(DELETING) or read_note(item) is None:
        raise ValueError(tr("JMFolio can't delete this item."))
    doomed = free_path(item.parent, DELETING + item.name)
    try:
        os.rename(item, doomed)
    except PermissionError as error:
        # Say which file another program has open, when that can be told.
        busy = next((path.name for path in sorted(item.rglob("*")) if path.is_file() and in_use(path)), None)
        raise OSError(tr("{name} is in use by another program. Close it there, then try again.", name=busy) if busy else
                      tr("A file of this item is in use by another program. Close it there, then try again.")) from error
    remove_doomed(doomed)


def in_use(path):
    """Whether another program keeps the file from being renamed or deleted, as Windows does for open files."""
    try:
        os.rename(path, path)
    except OSError:
        return True
    return False


def clear_deleted(folder):
    """Finish deleting what an earlier delete_item() could not remove."""
    try:
        doomed = [path for path in (Path(folder) / TRASH).iterdir() if path.is_dir() and path.name.startswith(DELETING)]
    except OSError:
        return
    for path in doomed:
        try:
            # Without a note it is JMFolio's only when nothing is left in it.
            if read_note(path) is not None or not any(path.iterdir()):
                remove_doomed(path)
        except (OSError, ValueError):
            continue


def later(first, second):
    """True when reading time first is after second; a time is ISO text or None."""
    return bool(first) and (not second or first > second)


def move(source, destination, moves):
    os.rename(source, destination)
    moves.append((source, destination))
    return destination


def undo(moves):
    for source, destination in reversed(moves):
        try:
            os.rename(destination, source)
        except OSError:
            pass


def remove_copies(paths):
    """Delete the leftover copies of files the library has again. They are the same bytes, so nothing is lost."""
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def put_back_edition(db, folder, key, edition, source, moves, spare, stored=None):
    """Restore one edition of key from source, which may be missing. stored keeps a path outside the item."""
    fingerprint = edition["hash"]
    manifest = edition.get("jm_manifest")
    if db.execute("SELECT 1 FROM editions WHERE id=? AND jm_manifest IS NOT NULL", (key,)).fetchone():
        manifest = None
    current = db.execute("SELECT path, read_at FROM editions WHERE id=? AND hash=?", (key, fingerprint)).fetchone()
    if current:
        destination = library_file(folder, current[0])
        if source.is_file():
            if not os.path.lexists(destination):
                destination.parent.mkdir(parents=True, exist_ok=True)
                move(source, destination, moves)
            elif destination.is_file() and filecmp.cmp(source, destination, shallow=False):
                spare.append(source)
            else:
                raise ValueError(tr("The ZIP at {path} has different contents. Move it aside before restoring.", path=destination))
        if later(edition.get("read_at"), current[1]):
            db.execute("UPDATE editions SET position=?, read_at=? WHERE id=? AND hash=?",
                       (edition.get("position") or 0, edition["read_at"], key, fingerprint))
        if manifest:
            db.execute("UPDATE editions SET jm_manifest=? WHERE id=? AND hash=?", (manifest, key, fingerprint))
        return
    if stored is None:
        home = comic_folder(folder, key)
        destination = move(source, free_path(home, source.name), moves) if source.is_file() else home / source.name
        stored = stored_path(folder, destination)
    db.execute("INSERT INTO editions(id,hash,path,pages,position,read_at,jm_manifest,jm_observed) VALUES(?,?,?,?,?,?,?,?)",
               (key, fingerprint, stored, json.dumps(edition.get("pages") or []), edition.get("position") or 0,
                edition.get("read_at"), manifest, edition.get("jm_observed")))


def restore(db, folder, item):
    """Put a Recently Deleted item back into the library. Returns the JM number it went to."""
    item = Path(item)
    found = read_note(item)
    if found is None:
        raise ValueError(tr("JMFolio can't restore this item."))
    kind, note = found
    if kind == "edition" and not (isinstance(note.get("edition"), dict) and note["edition"].get("hash")):
        raise ValueError(tr("JMFolio can't restore this item."))
    return (restore_comic if kind == "comic" else restore_file)(db, Path(folder), item, note)


def restore_comic(db, folder, item, note):
    key = note["id"]
    saved = item / key
    home = comic_folder(folder, key)
    home.mkdir(parents=True, exist_ok=True)
    moves, spare = [], []
    extra_cover = None
    try:
        with db:
            meta = note.get("metadata") if isinstance(note.get("metadata"), dict) else {}
            row = db.execute("SELECT meta,added FROM books WHERE id=?", (key,)).fetchone()
            if row is None:
                now = timestamp()
                db.execute("INSERT INTO books(id,meta,added,updated) VALUES(?,?,?,?)",
                           (key, json.dumps(meta, ensure_ascii=False), note.get("added") or now, now))
            else:
                # The comic was added again meanwhile. Its details stay; the deleted ones fill the gaps.
                current = json.loads(row[0])
                merged = {**current, **{field: value for field, value in meta.items() if value and not current.get(field)}}
                added = min([time for time in (row[1], note.get("added")) if time], default=None)
                db.execute("UPDATE books SET meta=?, added=? WHERE id=?", (json.dumps(merged, ensure_ascii=False), added, key))
            for edition in note.get("editions") or []:
                source = saved / file_name(edition["path"])
                elsewhere = not source.is_file() and library_file(folder, edition["path"]).is_file()
                put_back_edition(db, folder, key, edition, source, moves, spare, edition["path"] if elsewhere else None)
            cover = saved / file_name(note["cover"]) if note.get("cover") else None
            if cover is not None and cover.is_file():
                if current_cover(db, folder, key) is None:
                    destination = move(cover, free_path(home, COVER), moves)
                    db.execute("UPDATE books SET cover=? WHERE id=?", (stored_path(folder, destination), key))
                else:
                    extra_cover = cover
            if saved.is_dir():
                for source in sorted(saved.iterdir()):
                    if not source.is_file() or source in spare or source == extra_cover:
                        continue
                    # Screenshots are named after their contents, so the same name is the same picture.
                    if source.name.startswith(SCREENSHOT) and os.path.lexists(home / source.name):
                        spare.append(source)
                        continue
                    move(source, free_path(home, source.name), moves)
            touch(db, key)
    except BaseException:
        undo(moves)
        raise
    if extra_cover is not None:
        # The comic has a cover again. Keep the deleted one in Recently Deleted on its own.
        try:
            keep = new_item(folder, key)
            write_note(keep / FILE_NOTE, {"id": key, "title": meta.get("Clean title", ""), "kind": "cover",
                                          "name": extra_cover.name, "deleted": note.get("deleted") or timestamp()})
            os.rename(extra_cover, keep / extra_cover.name)
        except OSError:
            return key
    remove_copies(spare)
    discard_item(item, COMIC_NOTE, saved)
    return key


def restore_file(db, folder, item, note):
    key, kind, name = note["id"], note["kind"], note["name"]
    source = item / name
    if kind != "edition" and not source.is_file():
        raise ValueError(tr("JMFolio can't restore this item."))
    home = comic_folder(folder, key)
    home.mkdir(parents=True, exist_ok=True)
    moves, spare = [], []
    swapped = None
    try:
        with db:
            add_comic(db, key, {"Clean title": note["title"]} if note.get("title") else None)
            if kind == "edition":
                put_back_edition(db, folder, key, note["edition"], source, moves, spare)
            elif kind == "cover":
                current = current_cover(db, folder, key)
                if current is not None:
                    # The comic has a cover again; it goes to Recently Deleted in exchange.
                    swapped = new_item(folder, key)
                    write_note(swapped / FILE_NOTE, {"id": key, "title": note.get("title", ""), "kind": "cover",
                                                     "name": current.name, "deleted": timestamp()})
                    move(current, swapped / current.name, moves)
                destination = move(source, free_path(home, COVER), moves)
                db.execute("UPDATE books SET cover=? WHERE id=?", (stored_path(folder, destination), key))
            elif os.path.lexists(home / name):
                spare.append(source)
            else:
                move(source, home / name, moves)
            touch(db, key)
    except BaseException:
        undo(moves)
        if swapped is not None:
            discard_item(swapped, FILE_NOTE)
        raise
    remove_copies(spare)
    discard_item(item, FILE_NOTE)
    return key
