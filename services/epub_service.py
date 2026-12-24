"""EPUB package data and layout-independent reading locations."""
from bisect import bisect_right
from pathlib import Path
import posixpath
from threading import Lock
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import fitz
from PySide6.QtGui import QImage

from config.settings import ASSETS_DIR

# Library progress and statistics always use the same reference pagination.
REFERENCE = (440, 620, 12)
MARGIN_LIMIT = 72
EPUB_EDGES = ("left", "right", "top", "bottom")
_css_lock = Lock()


# Restrict CSS values to the options exposed by the reader; never interpolate
# arbitrary stylesheet fragments from a saved profile.
FONT_CHOICES = ("Literata", "Inter", "serif", "sans-serif", "monospace")
LINE_HEIGHTS = (1.0, 1.15, 1.3, 1.5, 1.75, 2.0)
PARAGRAPH_GAPS = (0, 0.25, 0.5, 0.75, 1, 1.5, 2)
INDENTS = (0, 0.5, 1, 1.5, 2, 2.5, 3)
ALIGNMENTS = ("left", "justify", "center", "right")


def typography_css(options):
    options = options or {}
    css = []
    family = options.get("family")
    if family in FONT_CHOICES:
        if family in ("Literata", "Inter"):
            path = (Path(ASSETS_DIR) / "fonts" / (family + ".ttf")).as_posix()
            css.append(f'@font-face {{font-family: {family}; src: url("{path}");}}')
        css.append(f"body, p, li, blockquote, div, span {{font-family: {family} !important;}}")
    line = options.get("line")
    if line in LINE_HEIGHTS:
        css.append(f"body, p, li, blockquote, div {{line-height: {line} !important;}}")
    gap = options.get("gap")
    indent = options.get("indent")
    align = options.get("align")
    if gap in PARAGRAPH_GAPS:
        css.append(f"p {{margin-top: 0 !important; margin-bottom: {gap}em !important;}}")
    if indent in INDENTS:
        css.append(f"p {{text-indent: {indent}em !important;}}")
    if align in ALIGNMENTS:
        css.append(f"body, p, li, blockquote {{text-align: {align} !important;}}")
    return "\n".join(css)


def open_epub(path, size=REFERENCE, margins=None, typography=None):
    """MuPDF reads @page rules while parsing the book, not on later layout() calls."""
    rules = []
    body = []
    for edge in EPUB_EDGES:
        if margins and edge in margins:
            value = max(0, min(MARGIN_LIMIT, int(margins[edge])))
            rules.append(f"margin-{edge}: {value}pt !important;")
            # The default body has its own horizontal inset in addition to @page.
            body.append(f"margin-{edge}: 0 !important;")
    # CSS "background: none" on a spacer hr leaves MuPDF’s default black fill.
    # Override only these invisible separators, preserving their height and other rules.
    css = "hr.transition, hr.gecis { visibility: hidden !important; background-color: transparent !important; }\n"
    css += typography_css(typography)
    if rules:
        css += "@page {" + "".join(rules) + "} body {" + "".join(body) + "}"
    width, height, font = size
    # Serialize opens with cover and catalog reads. Never let the user stylesheet
    # affect the reference pagination or the next book.
    with _css_lock:
        previous = fitz.mupdf.fz_user_css()
        doc = None
        try:
            if css:
                fitz.mupdf.fz_set_user_css(css)
            doc = fitz.open(path, width=width, height=height, fontsize=font)
            if not doc.is_reflowable or not len(doc):
                raise ValueError("Invalid EPUB")
            doc.load_page(0)
            return doc
        except Exception:
            if doc is not None:
                doc.close()
            raise
        finally:
            if css:
                fitz.mupdf.fz_set_user_css(previous)


def _read_member(archive, path, limit):
    if archive.getinfo(path).file_size > limit:
        raise ValueError("EPUB resource too large")
    return archive.read(path)


def read_cover(path):
    """Read the EPUB 2/3 cover without unpacking the book onto disk."""
    try:
        with ZipFile(path) as archive:
            container = ET.fromstring(_read_member(archive, "META-INF/container.xml", 256 * 1024))
            package = container.find(".//{*}rootfile").attrib["full-path"]
            opf = ET.fromstring(_read_member(archive, package, 4 * 1024 * 1024))
            meta = opf.find(".//{*}meta[@name='cover']")
            cover_id = meta.get("content") if meta is not None else None
            for item in opf.findall(".//{*}manifest/{*}item"):
                if ("cover-image" in item.get("properties", "").split()
                        or (cover_id and item.get("id") == cover_id)):
                    name = posixpath.normpath(posixpath.join(
                        posixpath.dirname(package), unquote(item.attrib["href"])
                    ))
                    return QImage.fromData(_read_member(archive, name, 24 * 1024 * 1024))
    except (AttributeError, KeyError, BadZipFile, ET.ParseError, OSError, RuntimeError, ValueError):
        pass
    return QImage()


def has_protected_content(path):
    with ZipFile(path) as archive:
        if "META-INF/encryption.xml" not in archive.namelist():
            return False
        root = ET.fromstring(_read_member(archive, "META-INF/encryption.xml", 1024 * 1024))
        # Embedded font obfuscation is not book DRM.
        return any(method.get("Algorithm") not in (
            "http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"
        ) for method in root.iterfind(".//{*}EncryptionMethod"))


def _length(word):
    return len(word[4].replace("\u00ad", ""))


class ChapterIndex:
    """Cache only page boundaries, lazily, for the chapters actually visited."""

    def __init__(self, doc):
        self.doc = doc
        self.starts = {}

    def _boundaries(self, chapter, *, through_page=0, through_offset=0):
        # Some books store the entire text in one spine item. Do not extract
        # hundreds of pages just to open the first one.
        starts = self.starts.setdefault(chapter, [0])
        count = self.doc.chapter_page_count(chapter)
        while len(starts) < count and (len(starts) <= through_page or starts[-1] < through_offset):
            words = self.doc.load_page((chapter, len(starts) - 1)).get_text("words")
            starts.append(starts[-1] + max(1, sum(map(_length, words))))
        return starts

    def anchor(self, page):
        chapter, local = self.doc.location_from_page_number(page)
        return [chapter, self._boundaries(chapter, through_page=local)[local]]

    def page(self, anchor):
        chapter, offset = anchor
        chapter = min(max(0, chapter), self.doc.chapter_count - 1)
        boundaries = self._boundaries(chapter, through_offset=offset)
        local = max(0, bisect_right(boundaries, offset) - 1)
        return self.doc.page_number_from_location((chapter, local))

    def word_spans(self, page):
        _, offset = self.anchor(page)
        for word in self.doc.load_page(page).get_text("words", sort=True):
            end = offset + _length(word)
            yield offset, end, list(word[:4])
            offset = end


class EpubLayout:
    """All calls run under the document service lock, including layout changes."""

    def __init__(self, doc, margins=None, typography=None):
        self.size = REFERENCE
        self.margins = dict(margins or {})
        self.typography = dict(typography or {})
        self.reference = ChapterIndex(open_epub(doc.name))
        self.fragments = {}
        self.total = len(self.reference.doc)
        self.live = ChapterIndex(doc)

    def close(self):
        self.reference.doc.close()

    def reflow(self, size, margins, typography=None):
        typography = typography or {}
        doc = self.live.doc
        if margins != self.margins or typography != self.typography:
            # Open the replacement first so a failed read retains the active book.
            replacement = open_epub(doc.name, size, margins, typography)
            doc.close()
            doc = replacement
            self.margins = dict(margins)
            self.typography = dict(typography)
        else:
            width, height, font = size
            doc.layout(width=width, height=height, fontsize=font)
        self.size = size
        self.live = ChapterIndex(doc)
        return doc

    def visible_reference_pages(self, pages):
        """Map all reference pages intersecting the displayed text, not the screen number."""
        visible = set()
        for page in pages:
            chapter, start = self.live.anchor(page)
            _, local = self.live.doc.location_from_page_number(page)
            if local + 1 < self.live.doc.chapter_page_count(chapter):
                _, end = self.live.anchor(page + 1)
                last = self.reference.page([chapter, max(start, end - 1)])
            else:
                last = self.reference.doc.page_number_from_location(
                    (chapter, self.reference.doc.chapter_page_count(chapter) - 1)
                )
            first = self.reference.page([chapter, start])
            visible.update(range(first, last + 1))
        return sorted(visible)

    def selection(self, page, rects):
        chapter, _ = self.live.anchor(page)
        hits = [(a, b) for a, b, (x, y, xx, yy) in self.live.word_spans(page)
                if any(l <= (x + xx) / 2 <= r and top <= (y + yy) / 2 <= bottom
                       for l, top, r, bottom in rects)]
        if not hits:
            return None
        return [chapter, hits[0][0], hits[-1][1]]

    def toggle_bookmark(self, annotations, page):
        anchors = annotations.setdefault("anchors", [])
        if page in annotations["bookmarks"]:
            anchors[:] = [a for a in anchors if self.live.page(a) != page]
        else:
            anchors.append(self.live.anchor(page))
        annotations["bookmarks"] = sorted({self.live.page(a) for a in anchors})

    def project(self, annotations):
        """Rebuild transient page coordinates from persistent chapter offsets."""
        annotations["bookmarks"] = sorted({self.live.page(a) for a in annotations.get("anchors", [])})
        for item in annotations["page_notes"]:
            if "anchor" in item:
                item["page"] = self.live.page(item["anchor"])
        self.fragments.clear()
        for item in annotations["highlights"]:
            if not item.get("anchor"):
                continue
            chapter, start, end = item["anchor"]
            first = self.live.page([chapter, start])
            last = self.live.page([chapter, end - 1])
            item["page"] = first
            self.fragments[item["id"]] = {
                page: [rect for a, b, rect in self.live.word_spans(page) if b > start and a < end]
                for page in range(first, last + 1)
            }
