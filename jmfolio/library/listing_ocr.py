"""Read listing screenshots locally. OCR engines never contact the listing site."""
from collections import defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
import datetime
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import unicodedata

from PIL import Image, ImageOps

from jmfolio.app_paths import FROZEN, resource_dir
from jmfolio.external import system_environment
from jmfolio.i18n import tr

JM = re.compile(r"(?<![A-Z0-9])J\s*M\s*[-:：#]?\s*([0-9]{3,12})(?![0-9])", re.I)
CJK = r"\u3040-\u30ff\u3400-\u9fff"
LABELS = {
    "Author": r"作者|Authors?",
    "Tags": r"分類標籤|分类标签|標籤|标签|Tags",
    "Pages": r"頁[數数]|页[數数]|Pages",
    "Uploader": r"上[傳传]者|Uploader",
    "Listed": r"上架日期|Listed",
    "Updated": r"更新日期|Updated",
    "Description": r"[敘叙]述|描述|Description",
    "Work / series": r"作品|Series|Work(?: / series)?",
    "Characters": r"登[場场]人物|Characters",
}
DATE = r"\d{4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2}"


def clean_title(title):
    title = re.sub(r"^(?:\s*\[[^\]]*\]\s*)+", "", title)
    return re.sub(r"(?:\s*\[[^\]]*\]\s*)+$", "", title).strip()


def compact_cjk(text):
    return re.sub(fr"(?<=[{CJK}])\s+(?=[{CJK}])", "", text)


def parse_listing(title, body):
    # Normalize labels and delimiters while keeping the spelling in the title.
    title = compact_cjk(unicodedata.normalize("NFKC", title)).strip()
    body = "\n".join(compact_cjk(line) for line in unicodedata.normalize("NFKC", body).splitlines())
    labels = "|".join(f"(?P<f{i}>{label})" for i, label in enumerate(LABELS.values()))
    marker = re.compile(rf"(?<![A-Za-z])(?:{labels})[ \t]*:", re.I)
    body = re.sub(rf"((?:{LABELS['Listed']}|{LABELS['Updated']})[ \t]+)(?={DATE})",
                  r"\1:", body, flags=re.I)
    fields = {}
    matches = list(marker.finditer(body))
    for i, match in enumerate(matches):
        end = matches[i+1].start() if i+1 < len(matches) else len(body)
        value = body[match.end():end].partition("\n")[0].strip()
        field = tuple(LABELS)[int(match.lastgroup[1:])]
        if field in ("Author", "Tags"):
            continue
        if field in ("Listed", "Updated"):
            date = re.match(DATE, value)
            if date:
                try:
                    fields[field] = datetime.date(*map(int, re.split(r"\s*[-/.]\s*", date[0]))).isoformat()
                except ValueError:
                    pass
        elif field == "Pages":
            count = re.match(r"[1-9]\d{0,4}\b", value)
            if count:
                fields[field] = count[0]
        else:
            value = re.sub(r"\s*\[?\+\]?\s*$", "", value).strip(" []|")
            if value and (field not in ("Work / series", "Characters") or re.search(r"[\w]", value)):
                fields[field] = value
    if title and not JM.search(title):
        candidate = clean_title(title)
        # An English-only OCR result of a CJK heading often consists of glyph noise.
        if candidate and (re.search(fr"[{CJK}]", candidate) or not re.search(r"\[[^\]]+\]", title)):
            fields["Listing title"] = title
            fields["Clean title"] = candidate
    return fields


Box = tuple[int, int, int, int]
OCR_ERRORS = (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired)
TAG_CONTROL = re.compile(
    r"[顯显]示(?:全部|[較较]?[多少]|[更較较][多少])|收[起合]|Show\s*(?:all|more|less)",
    re.I,
)
EXPANDED = re.compile(r"[顯显]示(?:[較较更]?少)|收[起合]|Show\s*less", re.I)
LABEL = re.compile(
    r"(?<![\w])(?:"
    + "|".join(f"(?P<f{i}>{value})" for i, value in enumerate(LABELS.values()))
    + rf")(?![A-Za-z])(?:\s*[:：]\s*|[ \t]+|(?=[{CJK}]|$))",
    re.I,
)
FIELD_NAMES = tuple(LABELS)


@dataclass(frozen=True)
class Word:
    text: str
    box: Box


@dataclass(frozen=True)
class Candidate:
    value: str
    box: Box
    verified: bool
    note: str = ""
    coverage: str = ""


@dataclass(frozen=True)
class Listing:
    numbers: frozenset[str]
    fields: dict[str, str]
    candidates: dict[str, Candidate]
    warning: str = ""

    @property
    def key(self):
        return next(iter(self.numbers)) if len(self.numbers) == 1 else None


def enclosing(boxes):
    return tuple(fn(box[i] for box in boxes) for i, fn in enumerate((min, min, max, max)))


def padded(box, image, amount=4):
    left, top, right, bottom = box
    return (max(0, left - amount), max(0, top - amount),
            min(image.width, right + amount), min(image.height, bottom + amount))


def tessdata_dir():
    """The language data folder in a form Tesseract can open.

    On Windows, Tesseract opens its data with the ANSI code page, so a path that
    contains Chinese or other non-ASCII characters fails. JMFolio runs from its
    program folder there, and the path relative to it stays ASCII.
    """
    data = resource_dir() / "tessdata"
    if os.name == "nt" and not str(data).isascii():
        try:
            relative = Path(os.path.relpath(data))
        except ValueError:  # on another drive
            return data
        if str(relative).isascii():
            return relative
    return data


class LocalOCR:
    def __enter__(self):
        self.stack = ExitStack()
        self.data = tessdata_dir()
        self.language = (os.environ.get("JMFOLIO_OCR_LANG")
                         or os.environ.get("FOLIO_OCR_LANG") or "chi_tra+jpn+eng")
        self.title_language = (os.environ.get("JMFOLIO_OCR_LANG")
                               or os.environ.get("FOLIO_OCR_LANG") or "jpn+chi_tra+eng")
        self.deadline = time.monotonic() + 18
        self.engine = shutil.which("tesseract")
        if not self.engine and os.name == "nt":
            installed = (Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                         / "Tesseract-OCR" / "tesseract.exe")
            if installed.is_file():
                self.engine = str(installed)
        self.api = None
        try:
            from tesserocr import PyTessBaseAPI
            self.api = self.stack.enter_context(
                PyTessBaseAPI(path=str(self.data), lang=self.language)
            )
        except (ImportError, OSError, RuntimeError, ValueError):
            pass
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    @property
    def available(self):
        return bool(self.api or self.engine)

    def read(self, image, box, mode, alternate=False, title=False):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0 or not self.available:
            return []
        crop = ImageOps.autocontrast(image.crop(box).convert("L"))
        # Text on dark backgrounds needs a light margin for segmentation.
        if crop.resize((1, 1)).getpixel((0, 0)) < 110:
            crop = ImageOps.invert(crop)
        if alternate:
            crop = crop.point(lambda level: 255 if level > 165 else 0)
        scale = min(3 if alternate else 2, 3600 / max(crop.size))
        width = max(1, round(crop.width * scale))
        height = max(1, round(crop.height * scale))
        scan = ImageOps.expand(crop.resize((width, height), Image.Resampling.LANCZOS),
                               border=10, fill=255)
        output = None
        if self.api:
            try:
                api = self.api
                if title and self.title_language != self.language:
                    from tesserocr import PyTessBaseAPI
                    with PyTessBaseAPI(path=str(self.data), lang=self.title_language) as title_api:
                        title_api.SetPageSegMode(mode)
                        title_api.SetImage(scan)
                        output = title_api.GetTSVText(0)
                else:
                    api.SetPageSegMode(mode)
                    api.SetImage(scan)
                    output = api.GetTSVText(0)
            except OCR_ERRORS:
                pass
        if output is None and self.engine:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                return []
            # The image goes through standard input, so no temporary file is written.
            image = BytesIO()
            scan.save(image, "PNG")
            try:
                args = [self.engine, "stdin", "stdout", "--tessdata-dir", str(self.data),
                        "-l", self.title_language if title else self.language,
                        "--psm", str(mode), "-c", "tessedit_create_tsv=1"]
                result = subprocess.run(
                    args, input=image.getvalue(), capture_output=True, timeout=remaining, env=system_environment(),
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                if result.returncode == 0:
                    output = result.stdout.decode("utf-8-sig", errors="replace")
            except OCR_ERRORS:
                pass

        words = []
        for row in (output or "").splitlines():
            columns = row.split("\t", 11)
            if len(columns) != 12 or columns[0] != "5" or not columns[11].strip():
                continue
            x, y, w, h = map(int, columns[6:10])
            left = max(box[0], box[0] + round((x - 10) * (box[2] - box[0]) / width))
            top = max(box[1], box[1] + round((y - 10) * (box[3] - box[1]) / height))
            right = min(box[2], box[0] + round((x + w - 10) * (box[2] - box[0]) / width))
            bottom = min(box[3], box[1] + round((y + h - 10) * (box[3] - box[1]) / height))
            if left < right and top < bottom:
                words.append(Word(columns[11].strip(), (left, top, right, bottom)))
        return words


def lines(words):
    """Join sparse OCR blocks on the same visual row."""
    rows = []
    for word in sorted(words, key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0])):
        center = (word.box[1] + word.box[3]) / 2
        if rows and abs(center - rows[-1][0]) <= max(3, (word.box[3] - word.box[1]) * .48):
            rows[-1][1].append(word)
        else:
            rows.append((center, [word]))
    return [sorted(words, key=lambda w: w.box[0]) for _, words in rows]


def row_text(words):
    return compact_cjk(" ".join(word.text for word in words))


def block_text(words):
    return "\n".join(row_text(row) for row in lines(words))


def tidy(text):
    return compact_cjk(re.sub(r"\s+", " ", text)).strip(" []|+\t")


def comparable(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s*([、,/|])\s*", r"\1", tidy(text))


def literal_tags(text):
    text = TAG_CONTROL.sub("、", text)
    return list(dict.fromkeys(tag for part in re.split(r"[,，、|\n]+", text)
                              if (tag := tidy(part)) and re.search(r"\w", tag)))


def row_anchors(row):
    # Keep a map back to the OCR words even when CJK labels arrive split into characters.
    text, owners = "", []
    for index, word in enumerate(row):
        token = unicodedata.normalize("NFKC", word.text)
        if text and not (re.fullmatch(fr"[{CJK}]", text[-1])
                         and re.fullmatch(fr"[{CJK}]", token[0])
                         and word.box[0] - row[index - 1].box[2]
                         < max(6, (word.box[3] - word.box[1]) * 1.1)):
            text += " "
            owners.append(index - 1)
        text += token
        owners.extend([index] * len(token))
    return text, owners, list(LABEL.finditer(text))


def metadata_regions(words, area):
    rows = lines(words)
    parsed = [row_anchors(row) for row in rows]
    regions = defaultdict(list)
    for index, (text, owners, anchors) in enumerate(parsed):
        for n, marker in enumerate(anchors):
            field = FIELD_NAMES[int(marker.lastgroup[1:])]
            if field not in ("Author", "Tags"):
                continue
            row = rows[index]
            label = enclosing([word.box for word in row[owners[marker.start()]:owners[marker.end()-1]+1]])
            height = label[3] - label[1]
            following = anchors[n+1] if n+1 < len(anchors) else None
            end = following.start() if following else len(text)
            initial = text[marker.end():end].strip()
            left = row[owners[marker.end()]].box[0] if marker.end() < end else label[0]
            # A fused label/value word needs the label included so it can be stripped again.
            if marker.end() < end and owners[marker.end()] == owners[marker.end() - 1]:
                left = label[0]
            right = (rows[index][owners[following.start()]].box[0] if following else area[2])
            values = [initial] if initial else []
            boxes = [word.box for word in row[owners[marker.end()]:owners[end-1]+1]] if initial else []
            bottom = label[3]
            if not following:
                for next_row, (next_text, _, next_anchors) in zip(rows[index+1:], parsed[index+1:]):
                    next_box = enclosing([word.box for word in next_row])
                    # A closer divider or another field ends the current value.
                    if next_anchors or JM.search(next_text):
                        if field == "Tags":
                            bottom = max(bottom, next_box[1] - 3)
                        break
                    if field == "Author" and (
                        next_box[1] - bottom > max(8, height)
                        or next_box[0] < left - max(6, height // 2)
                    ):
                        break
                    values.append(next_text)
                    boxes.extend(word.box for word in next_row)
                    bottom = next_box[3]
                else:
                    if field == "Tags":
                        bottom = area[3]
            if field == "Tags":
                # A label-only row may be followed by chips indented either way.
                left = min([label[0], left] + [item[0] for item in boxes])
            if field == "Author" and boxes:
                value_box = enclosing(boxes)
                left = min(left, value_box[0])
                right = min(right, value_box[2])
                bottom = max(bottom, value_box[3])
            # Include a small area below a label for value text the first pass missed.
            if field == "Author" and not values and not following:
                next_top = rows[index+1][0].box[1] if index+1 < len(rows) else area[3]
                bottom = min(area[3], max(bottom, min(next_top - 3, bottom + height * 2)))
            if left < right and label[1] < bottom:
                regions[field].append(((left, label[1], right, bottom), "\n".join(values),
                                       label))
    return regions


def tag_chips(image, box):
    """Find outlined tag chips on all visible rows, using matching horizontal edges."""
    gray = image.crop(box).convert("L")
    if gray.width < 24 or gray.height < 12:
        return []
    scale = min(1, 1000 / gray.width, 700 / gray.height)
    if scale < 1:
        gray = gray.resize((max(1, round(gray.width * scale)),
                            max(1, round(gray.height * scale))))
    edges = []
    pixels = gray.load()
    samples = gray.tobytes()
    for y in range(gray.height):
        row = samples[y * gray.width:(y + 1) * gray.width]
        runs = []
        for match in re.finditer(rb"[\x20-\xe9]{12,}", row):
            start, end = match.span()
            if end - start <= gray.width * .8:
                runs.append((start, end))
        if runs:
            edges.append((y, runs))
    result = []
    for index, (top, runs) in enumerate(edges):
        for lower in range(index + 1, len(edges)):
            bottom, candidates = edges[lower]
            if bottom - top > max(22, round(70 * scale)):
                break
            if bottom - top < max(9, round(14 * scale)):
                continue
            for left, right in runs:
                if not any(abs(left - x) <= 2 and abs(right - end) <= 2 for x, end in candidates):
                    continue
                if any(max(left, a) < min(right, c) and max(top, b) < min(bottom, d)
                       for a, b, c, d in result):
                    continue
                # A real chip has side borders between the two horizontal edges.
                # This also rejects edges from consecutive rows with the same width.
                checkpoints = [top + (bottom - top) * fraction // 4 for fraction in (1, 2, 3)]
                span = min(6, (right - left) // 3)
                if not all(
                    sum(any(32 <= pixels[x, y] <= 233 for x in xs) for y in checkpoints) >= 2
                    for xs in (range(max(0, left - span), left + 1),
                               range(right - 1, min(gray.width, right + span)))
                ):
                    continue
                result.append((left, top, right, bottom))
    ordered = lines([Word("", item) for item in result])
    return [(box[0] + round(left / scale), box[1] + round(top / scale),
             min(box[2], box[0] + round(right / scale)),
             min(box[3], box[1] + round(bottom / scale)))
            for row in ordered for left, top, right, bottom in (word.box for word in row)]


def read_value(text, field):
    first, separator, rest = text.partition("\n")
    marker = LABEL.match(unicodedata.normalize("NFKC", first))
    if marker and FIELD_NAMES[int(marker.lastgroup[1:])] == field:
        first = first[marker.end():]
    text = first + separator + rest
    # Adjacent labels can intrude into a padded crop.
    values = []
    for line in text.splitlines():
        marker = LABEL.search(unicodedata.normalize("NFKC", line))
        values.append(line[:marker.start()] if marker else line)
        if marker:
            break
    return tidy(" ".join(values)) if field == "Author" else "\n".join(values)


def corroborate(first, second, alternate):
    """Check two readings of the same region and retain a suggestion on disagreement."""
    if first and second and comparable(first) == comparable(second):
        return second, True
    third = alternate()
    if third:
        for value in (second, first):
            if value and comparable(value) == comparable(third):
                return value, not (first and second and comparable(first) != comparable(second))
    return second or third or first, False


def verify_authors(image, ocr, regions, title, heading):
    values = []
    verified = True
    boxes = []
    for region, first, _ in regions:
        crop = padded(region, image, 3)
        mode = 6 if "\n" in first or not first else 7
        def read(alternate=False):
            return read_value(block_text(ocr.read(image, crop, mode, alternate)), "Author")
        value, match = corroborate(tidy(first), read(), lambda: read(True))
        verified &= match
        if value and re.search(r"\w", value):
            values.append(value)
        boxes.append(crop)
    if values:
        return Candidate("、".join(dict.fromkeys(values)), enclosing(boxes), verified,
                         "" if verified else tr("The author readings differ or a name could not be verified."))
    inferred = re.match(r"\[[^\]]*\(([^)]+)\)", title)
    if inferred and re.search(r"\w", inferred[1]):
        return Candidate(inferred[1].strip(), heading, False, tr("Suggested from the title."))
    if boxes:
        return Candidate("", enclosing(boxes), False, tr("The author text could not be read."))


def in_box(word, box):
    left, top, right, bottom = word.box
    return box[0] <= (left + right) / 2 <= box[2] and box[1] <= (top + bottom) / 2 <= box[3]


def verify_tags(image, ocr, region, words):
    box, first, label = region
    crop = padded(box, image, 3)
    chip_area = (crop[0], max(0, label[1] - 14), crop[2], crop[3])
    chips = [chip for chip in tag_chips(image, chip_area)
             if not (chip[0] < label[2] and chip[1] < label[3] and chip[3] > label[1])]
    tags = []
    controls = [match[0] for match in TAG_CONTROL.finditer(tidy(first))]
    verified = bool(chips)
    uncertain = []
    for left, top, right, bottom in chips:
        interior = (left + 2, top + 2, right - 2, bottom - 2)
        initial = row_text([word for word in words if in_box(word, interior)])
        def read(alternate=False):
            return tidy(row_text(ocr.read(image, interior, 7, alternate)))
        value, match = corroborate(tidy(initial), read(), lambda: read(True))
        control = TAG_CONTROL.search(value)
        if control:
            controls.append(control[0])
            verified &= match
        elif re.search(r"\w", value):
            tags.append(value)
            if not match:
                uncertain.append(value)
            verified &= match
        else:
            verified = False
            uncertain.append(tr("unreadable chip"))
    if chips:
        # Every remaining OCR word in the tag area must belong to a detected chip
        # or a control. This catches borderless and partially clipped rows.
        outside = [word for word in words if in_box(word, box)
                   and not in_box(word, label) and not any(in_box(word, chip) for chip in chips)]
        extras = literal_tags(block_text(outside))
        if extras:
            verified = False
            uncertain.append(tr("unmatched text"))
        if not tags or extras or uncertain:
            second = read_value(block_text(ocr.read(image, crop, 6)), "Tags")
            # Prefer a complete, ordered block when a row lacks identifiable borders.
            combined = literal_tags(second or first)
            if tags and combined and all(comparable(tag) in
                                         {comparable(part) for part in combined} for tag in tags):
                tags = combined
            elif not tags:
                tags = combined
    else:
        second = read_value(block_text(ocr.read(image, crop, 6)), "Tags")
        controls += [match[0] for match in TAG_CONTROL.finditer(tidy(second))]
        tags = literal_tags(second or first)
        uncertain.append(tr("tag boundaries could not be verified"))
    expanded = any(EXPANDED.search(control) for control in controls)
    collapsed = any(not EXPANDED.search(control) for control in controls)
    at_edge = crop[3] == image.height or any(chip[2] >= image.width - 2 for chip in chips)
    coverage = "All shown" if expanded and not collapsed and verified and not at_edge else "Partial"
    verified &= not (collapsed and expanded)
    note = "; ".join(dict.fromkeys(uncertain))
    return Candidate("、".join(dict.fromkeys(tags)), crop, verified and bool(tags),
                     tr("Check the tag crop ({note}).", note=note) if note else
                     (tr("The tag readings differ.") if not verified else ""), coverage)


def verify_listing_metadata(picture, bounds):
    full = (0, 0, picture.width, picture.height)
    detail = (min(bounds[2] + 6, picture.width - 1), 0, *full[2:]) if bounds else full
    heading = (0, 0, picture.width, bounds[1]) if bounds and bounds[1] > 0 else full
    with LocalOCR() as ocr:
        if not ocr.available:
            return Listing(frozenset(), {}, {}, (
                tr("Text recognition is unavailable in this copy of JMFolio. Download it again from the releases page.")
                if FROZEN else tr("Text recognition is unavailable. Run Start JMFolio.cmd to install it.")))
        scanned = ocr.read(picture, full, 11)
        details = ocr.read(picture, detail, 11) if detail != full else scanned
        body = block_text(details) or block_text(scanned)
        title = row_text(ocr.read(picture, heading, 7, title=True)) if heading != full else ""
        fields = parse_listing(title, body)
        # Search the whole image for conflicting numbers, even outside the details area.
        numbers = frozenset(f"JM{int(match[1])}" for text in (body, block_text(scanned))
                            for match in JM.finditer(text) if int(match[1]))
        regions = metadata_regions(details, detail)
        full_regions = metadata_regions(scanned, full) if detail != full else regions
        candidates = {}
        for field in ("Author", "Tags"):
            use_full = detail != full and len(full_regions[field]) > len(regions[field])
            source = full_regions[field] if use_full else regions[field]
            if field == "Author":
                candidate = verify_authors(picture, ocr, source, title, heading)
            elif len(source) == 1:
                candidate = verify_tags(picture, ocr, source[0], scanned if use_full else details)
            elif source:
                candidate = Candidate("", enclosing([item[0] for item in source]), False,
                                      tr("Multiple tag sections were found. Check the listing."))
            else:
                candidate = None
            if candidate is not None:
                candidates[field] = candidate
        if not bounds and not ({"Pages", "Listed", "Uploader"} & fields.keys()) and "Author" not in candidates:
            warning = tr("Confirm the JM number for this screenshot.")
        else:
            warning = ""
        if not scanned and not details:
            warning = tr("JMFolio could not read this screenshot.")
        return Listing(numbers, fields, candidates, warning)
