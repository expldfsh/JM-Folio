"""Catalog field mapping, file information and display helpers."""

import datetime
import re

from jmfolio.i18n import field_name, tr
from jmfolio.library.library_files import day
from jmfolio.library.listing_ocr import clean_title


def canon(s):
    m = re.fullmatch(r"(?:JM)?(\d{1,32})", str(s).strip(), re.I)
    return "JM" + str(int(m[1])) if m else None


def natural(name):
    return [int(x) if i % 2 else x.casefold() for i, x in enumerate(re.split(r"(\d+)", name))]


def local_date(stamp, *, seconds=False):
    """Show the local calendar day, including the time only for a book's addition."""
    local = datetime.datetime.fromisoformat(stamp).astimezone()
    return local.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d")


def file_facts(path):
    """A file's size for people, such as 12.4 MB, and the day it last changed."""
    try:
        info = path.stat()
    except OSError:
        return "", ""
    size, unit = info.st_size, "B"
    for larger in ("KB", "MB", "GB"):
        if size < 1024:
            break
        size, unit = size / 1024, larger
    return (
        f"{size} B" if unit == "B" else f"{size:.1f} {unit}",
        datetime.datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d"),
    )


# JM: details, downloads and login. jm_source is the only code that talks to JMComic.
def catalog_fields(details, pages=None):
    """Catalog fields for what JMComic says about a comic."""
    title = details.get("title", "")
    fields = {
        "Listing title": title,
        "Clean title": clean_title(title) or title,
        "Author": "、".join(details.get("authors") or []),
        "Tags": "、".join(details.get("tags") or []),
        "Work / series": "、".join(details.get("works") or []),
        "Characters": "、".join(details.get("actors") or []),
        "Listed": details.get("published", ""),
        "Updated": details.get("updated", ""),
        "Description": details.get("description", ""),
    }
    if pages:
        fields["Pages"] = str(pages)
    fields = {field: value for field, value in fields.items() if value}
    if "Tags" in fields:
        # JMComic gives the whole tag list.
        fields["Tag coverage"] = "Full"
    return fields


def fill_details(saved, fields):
    """saved with its empty fields filled from fields; what the user entered stays. The day the comic was
    updated is the exception: a later day than the saved one is the newer truth."""
    merged = dict(saved)
    for field, value in fields.items():
        if field != "Tag coverage" and not merged.get(field):
            merged[field] = value
            if field == "Tags" and "Tag coverage" in fields:
                merged["Tag coverage"] = fields["Tag coverage"]
    if day(fields.get("Updated")) > day(merged.get("Updated")):
        merged["Updated"] = fields["Updated"]
    return merged


def changed_fields(task):
    """The names of the fields a check changed, for one line."""
    return tr("、").join(
        dict.fromkeys(field_name(field) for field, _, _ in task["changes"] if field != "Tag coverage")
    )
