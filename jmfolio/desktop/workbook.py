"""Workbook metadata, cover relationship parsing and tag coverage."""

import datetime
import zipfile
import zlib

from openpyxl import load_workbook
from openpyxl.packaging.relationship import get_dependents, get_rels_path
from openpyxl.xml.constants import DRAWING_NS, IMAGE_NS, REL_NS, SHEET_DRAWING_NS
from openpyxl.xml.functions import fromstring

from jmfolio.desktop.constants import COVERAGE
from jmfolio.desktop.metadata import canon
from jmfolio.i18n import field_for_header, tr, variants


def coverage_label(value):
    return tr(value) if value in COVERAGE else value


def coverage_value(text):
    """The stored coverage for text in either interface language; other text is kept as typed."""
    text = str(text).strip()
    return next((value for value in COVERAGE if text in variants(value)), text)


def catalog_cover_parts(archive, sheet_path, column):
    """Map cover cells to embedded images, including broken ones that openpyxl normally drops."""
    sheet_rels = get_rels_path(sheet_path)
    images = {}
    if sheet_rels not in archive.NameToInfo:
        return images
    ns = {"x": SHEET_DRAWING_NS, "a": DRAWING_NS}
    for drawing in get_dependents(archive, sheet_rels).find(REL_NS + "/drawing"):
        if drawing.TargetMode == "External":
            continue
        anchors = fromstring(archive.read(drawing.target))
        rels = get_rels_path(drawing.target)
        targets = (
            {r.Id: r.target for r in get_dependents(archive, rels).find(IMAGE_NS) if r.TargetMode != "External"}
            if rels in archive.NameToInfo
            else {}
        )
        for anchor in anchors:
            if anchor.findtext("x:from/x:col", namespaces=ns) != str(column):
                continue
            blip = anchor.find(".//x:pic/x:blipFill/a:blip", ns)
            row = anchor.findtext("x:from/x:row", namespaces=ns)
            if blip is not None and row is not None:
                embed = blip.get("{" + REL_NS + "}embed")
                if embed:
                    images[int(row) + 1] = targets.get(embed, "")
    return images


def read_catalog(path):
    result = []
    with path.open("rb") as source:
        workbook = load_workbook(source, data_only=True, read_only=True)
        try:
            for sheet in workbook:
                sheet.reset_dimensions()
                rows = iter(sheet.values)
                # English and Chinese headers name the same stored fields.
                headers = [field_for_header(header) for header in next(rows, ())]
                if "JM number" not in headers:
                    continue
                illustrations = (
                    catalog_cover_parts(workbook._archive, sheet._worksheet_path, headers.index("Cover"))
                    if "Cover" in headers
                    else {}
                )
                for number, row in enumerate(rows, 2):
                    data = dict(zip(headers, row))
                    key = canon(data.pop("JM number", None))
                    if key:
                        data = {
                            field: (
                                value.strftime("%Y-%m-%d") if isinstance(value, datetime.datetime) else str(value)
                            )
                            for field, value in data.items()
                            if field and value is not None and field != "Cover"
                        }
                        if "Tag coverage" in data:
                            data["Tag coverage"] = coverage_value(data["Tag coverage"])
                        art = None
                        if number in illustrations:
                            try:
                                art = workbook._archive.read(illustrations[number])
                            except (KeyError, OSError, EOFError, zipfile.BadZipFile, zlib.error):
                                art = b""  # An unreadable cover still belongs to this JM number.
                        result.append((key, data, art))
        finally:
            workbook.close()
    if not result:
        raise ValueError(tr("The workbook needs a JM number column and at least one row with a JM number"))
    return result


def catalog_cover_summary(counts):
    return tr(
        "Covers · {added} added · {replaced} replaced · {kept} kept · {failed} failed",
        added=counts["added"],
        replaced=counts["replaced"],
        kept=counts["kept"],
        failed=counts["failed"],
    )
