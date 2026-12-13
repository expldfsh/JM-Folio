"""The tags of a comic, read from its Tags field. This module has no user interface.

The field is one line of text that people and programs write in their own ways. It is read, never changed.
"""
import re
import unicodedata

# What separates one tag from the next: the enumeration comma, commas, semicolons, vertical bars and
# slashes, in half and full width, and line breaks.
BREAKS = "、，,;；|｜/／\n\r"
TAG = re.compile(f"[^{re.escape(BREAKS)}]+")
# Stands for "no tags" where a tag's key is expected.
NONE = ""


def tag_key(name):
    """What makes two spellings one tag: case and full or half width do not count, nor does spacing."""
    return " ".join(unicodedata.normalize("NFKC", str(name)).casefold().split())


def tag_spans(text):
    """Each tag in text as (start, end, key), in order; a tag written twice is given once."""
    text = str(text or "")
    spans, seen = [], set()
    for match in TAG.finditer(text):
        word = match.group()
        stripped = word.strip()
        key = tag_key(stripped)
        if not key or key in seen:
            continue
        seen.add(key)
        start = match.start() + word.index(stripped)
        spans.append((start, start + len(stripped), key))
    return spans


def split_tags(text):
    """The tags in text as {key: spelling}, in order."""
    text = str(text or "")
    return {key: " ".join(text[start:end].split()) for start, end, key in tag_spans(text)}


class TagOptions:
    """The tags offered while one filter window is open, in display order.

    Counts follow the library's current result. Names stay even when a combination
    leaves no matches, and newly available names go at the end until an explicit sort.
    """

    def __init__(self, included, hidden, counts, hidden_counts):
        self.included, self.hidden = included, hidden
        self.counts, self.hidden_counts = counts, hidden_counts
        self.names = {}

    def update(self):
        self.names.update((key, label) for key, (label, _) in self.counts.items())
        self.names.update(self.included)
        self.names.update(self.hidden)

    def count(self, key):
        if key in self.hidden:
            return self.hidden_counts.get(key, 0)
        return self.counts.get(key, ("", 0))[1]

    def sort(self, by_name, natural):
        def order(key):
            return key == NONE, 0 if by_name else -self.count(key), natural(key)

        self.names = {key: self.names[key] for key in sorted(self.names, key=order)}

    def matching(self, text, hidden_only, no_tags):
        wanted = tag_key(text)
        return [key for key in self.names if (not hidden_only or key in self.hidden)
                and (not wanted or wanted in (key if key != NONE else tag_key(no_tags)))]
