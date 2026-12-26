"""Offline metadata interchange. Read bounded members and publish a new copy only."""

from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import zipfile

from jmfolio.i18n import tr
from jmfolio.library.library_files import chapters_of, free_path

METADATA = {"comicinfo": "ComicInfo.xml", "opf": "metadata.opf", "json": "meta_jm.json", "yaml": "meta_jm.yml"}
MAX_METADATA = 512 * 1024


def _value(item):
    if isinstance(item, (str, int, float)):
        return "".join(c for c in str(item) if c >= " " or c in "\n\t").strip()[:16000]
    return ""


def _items(items):
    if not isinstance(items, list):
        items = re.split("[、,，]", _value(items))
    return [text for item in items[:256] if (text := _value(item)[:512])]


def embedded_details(path, parse):
    """Prefer a root record. Parse data, never extract paths or fetch a referenced URL."""
    names = {v.lower(): k for k, v in METADATA.items()}
    names["meta_jm.yaml"] = "yaml"
    with zipfile.ZipFile(path) as archive:
        candidates = []
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            fmt = names.get(name.name.lower())
            if fmt and item.file_size <= MAX_METADATA and "__MACOSX" not in name.parts:
                candidates.append((len(name.parts), fmt, item))
        for _, fmt, item in sorted(candidates, key=lambda candidate: candidate[0])[:8]:
            try:
                with archive.open(item) as stream:
                    content = stream.read(MAX_METADATA + 1)
                if len(content) > MAX_METADATA or b"\0" in content:
                    continue
                data = parse(fmt, content.decode("utf-8-sig"))
                if not isinstance(data, dict) or not data:
                    continue
                photo = data.get("photo")
                chapter = _value(photo.get("title")) if isinstance(photo, dict) else ""
                return dict(number=_value(data.get("album_id")), title=_value(data.get("name")) or chapter,
                            authors=_items(data.get("authors")), tags=_items(data.get("tags")),
                            works=_items(data.get("works")), actors=_items(data.get("actors")),
                            published=_value(data.get("pub_date")), description=_value(data.get("description")),
                            chapter=chapter, chapters=_value(data.get("episodes_count") or data.get("count")))
            except Exception:
                # Untrusted optional metadata must not make a readable ZIP unusable.
                continue
    return {}


def portable(key, fields, pages):
    """Allowlist public bibliographic fields. No paths, notes, history, cookies or credentials."""
    return dict(album_id=key[2:], name=_value(fields.get("Clean title") or fields.get("Listing title")) or key,
                authors=_items(fields.get("Author")), tags=_items(fields.get("Tags")),
                works=_items(fields.get("Work / series")), actors=_items(fields.get("Characters")),
                description=_value(fields.get("Description")), pub_date=_value(fields.get("Listed")),
                page_count=len(pages), episodes_count=(len(chapters_of(pages)) or int(bool(pages))))


def write_cbz(source, pages, target, xml):
    # Only indexed comic pages, in reader order. Do not propagate arbitrary archive paths.
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "x") as output:
        output.writestr("ComicInfo.xml", xml.encode("utf-8"))
        # Preserve chapter boundaries with generated folder names, never copy source paths.
        starts = {first: i for i, (_, first, _) in enumerate(chapters_of(pages), 1)}
        prefix = ""
        for index, name in enumerate(pages, 1):
            if index - 1 in starts:
                prefix = f"{starts[index - 1]:05d}/"
            info = original.getinfo(name)
            ext = PurePosixPath(name).suffix.lower()
            if info.file_size > 128 * 1024 * 1024 or not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
                raise ValueError(tr("Invalid page in the selected edition."))
            with original.open(info) as stream, output.open(f"{prefix}{index:06d}{ext}", "w") as out:
                shutil.copyfileobj(stream, out, length=256 * 1024)
    with zipfile.ZipFile(target) as written:
        if written.testzip() is not None:
            raise ValueError(tr("The exported CBZ did not pass verification."))


def export_comic(library, key, fields, edition, cover, kind, metadata, serialize):
    library = Path(library).resolve()
    base = library / "Exports"
    if base.resolve() != base or not re.fullmatch(r"JM[0-9]+", key):
        raise ValueError(tr("Exports must stay inside this library."))
    if kind != "metadata" and not edition:
        raise ValueError(tr("Download a local edition first."))
    source, pages = edition or (None, [])
    if any(p and not p.resolve().is_relative_to(library) for p in (source, cover)):
        raise ValueError(tr("Exports must stay inside this library."))
    base.mkdir(exist_ok=True)
    data = portable(key, fields, pages)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", data["name"]).strip(" .")[:64].rstrip(" .")
    name = key + (" " + title if title and title != key else "")
    with tempfile.TemporaryDirectory(dir=base, prefix=".export-") as stage:
        folder = Path(stage) / "book"
        folder.mkdir()
        if kind == "zip":
            shutil.copyfile(source, folder / (key + ".zip"))
        elif kind == "cbz":
            write_cbz(source, pages, folder / (key + ".cbz"), serialize("comicinfo", data))
        if cover:
            shutil.copyfile(cover, folder / "cover.jpg")
        for fmt in metadata:
            (folder / METADATA[fmt]).write_text(serialize(fmt, data, cover=bool(cover)), encoding="utf-8")
        target = free_path(base, name)
        folder.rename(target)
    return target
