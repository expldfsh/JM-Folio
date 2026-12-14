"""Page decoding, scaling and cover extraction without Tk widgets."""

import zipfile
from io import BytesIO

from PIL import Image, ImageOps

from jmfolio.i18n import (
    tr,
)
from jmfolio.library.listing_ocr import verify_listing_metadata


def cover_jpeg(image):
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((460, 460), Image.Resampling.LANCZOS)
    with BytesIO() as buffer:
        image.save(buffer, "JPEG", quality=89)
        return buffer.getvalue()


def cover_bounds(image):
    """Find the left cover panel in a wide desktop listing screenshot."""
    width, height = image.size
    if width < 220 or height < 180 or width < height * 1.2:
        return None
    scan = image.convert("L").resize((400, round(height * 400 / width)))
    w, h = scan.size
    pixels = scan.load()

    def edge_score(x):
        return sum(pixels[x + 2, y] > 244 and pixels[x - 2, y] < 230 for y in range(int(h * 0.10), int(h * 0.70)))

    right = max(range(int(w * 0.28), int(w * 0.62)), key=edge_score)
    if edge_score(right) < h * 0.24:
        return None

    def runs(values):
        for start in range(len(values)):
            if all(values[start : start + 7]) and len(values[start : start + 7]) == 7:
                return start
        return None

    lit = [sum(pixels[x, y] < 227 for x in range(12, right - 3)) / (right - 15) for y in range(h)]
    offset = round(h * 0.025)
    start = runs([v > 0.30 for v in lit[offset : int(h * 0.25)]])
    if start is not None:
        start += offset
    if start is None:
        return None
    left = min(
        (
            x
            for x in range(14)
            if sum(pixels[x, y] < 224 for y in range(start, int(h * 0.68))) > (int(h * 0.68) - start) * 0.32
        ),
        default=0,
    )
    square_end = start + right - left
    bottom = min(h, square_end)
    # Extend beyond a square when the same white gutter borders a portrait cover.
    window = min(h, square_end + 12)
    if (
        window > square_end
        and sum(pixels[right + 2, y] > 244 and pixels[right - 2, y] < 220 for y in range(square_end, window)) >= 9
    ):
        bottom = h
    if bottom == h and lit[-1] < 0.09:
        while bottom > start + right - left and lit[bottom - 1] < 0.09:
            bottom -= 1
    scale = width / 400
    return (
        max(0, round((left - 1) * scale)),
        max(0, round((start - 1) * scale)),
        min(width, round((right + 1) * scale)),
        min(height, round(bottom * scale)),
    )


def sized_page(image, size, include_dimensions, fit):
    """An opened page picture, upright, made to fit size or to fill it; with its own dimensions when asked."""
    oriented = ImageOps.exif_transpose(image)
    dimensions = oriented.size
    if fit:
        scale = min(size[0] / oriented.width, size[1] / oriented.height)
        target = tuple(max(1, round(d * scale)) for d in dimensions)
        oriented = oriented.resize(target, Image.Resampling.LANCZOS)
    else:
        oriented.thumbnail(size, Image.Resampling.LANCZOS)
    result = oriented.convert("RGB")
    return (result, dimensions) if include_dimensions else result


def page_image(path, name, size, include_dimensions=False, fit=False):
    """A page of a ZIP."""
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(name)
        if info.file_size > 128 * 1024 * 1024:
            raise ValueError(tr("Page exceeds 128 MB"))
        with archive.open(info) as stream, Image.open(stream) as image:
            return sized_page(image, size, include_dimensions, fit)


def file_image(path, size, include_dimensions=False, fit=False):
    """A page that is a file of its own, as one read online is."""
    with Image.open(path) as image:
        return sized_page(image, size, include_dimensions, fit)


def prepare_screenshot(picture):
    bounds = cover_bounds(picture)
    return picture, bounds, verify_listing_metadata(picture, bounds)


def prepare_clipboard(picture):
    with BytesIO() as stream:
        picture.save(stream, "PNG")
        contents = stream.getvalue()
    return prepare_screenshot(picture), contents
