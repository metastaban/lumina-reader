"""Resolve local book links. Never open external URIs or execute document actions."""
import posixpath
import re
import unicodedata
from html.entities import name2codepoint
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import fitz

from services.epub_service import _read_member


def _marker(text):
    match = re.fullmatch(r"\s*[\[(]?(\d{1,4})[\]).]?\s*", text)
    return match[1] if match else ""


def _starts_with(text, number):
    return bool(number and re.match(r"^\s*(?:\[" + number + r"\]|\(" + number + r"\)|"
                                    + number + r"[.)]?(?=\s))", text))


def _note_roles(node):
    """Some EPUB converters preserve epub:type only as a CSS class."""
    roles = " ".join((node.get("{http://www.idpf.org/2007/ops}type", ""),
                      node.get("role", ""), node.get("class", ""))).lower().split()
    return {role.removeprefix("epub-type_").removeprefix("si-") for role in roles}


_NOTES = {"footnote", "endnote", "doc-footnote", "doc-endnote", "dipnot"}
_REFERENCES = {"noteref", "doc-noteref", "footnote-link", "endnote-link"}
_BACKLINKS = {"backlink", "backref", "doc-backlink", "footnote-backref"}
_BLOCKS = {"p", "li", "aside", "div", "dd", "blockquote", "section"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_NOTE_ID = re.compile(r"^_?(?:fn|ftn|en|edn|note|endnote|footnote|dipnot)[-_.]?\d+(?:[-_.]\d+)*$", re.I)


def _tag(node):
    return node.tag.rsplit("}", 1)[-1].lower()


def _text(node):
    return " ".join("".join(node.itertext()).split())


def _note_marker(text):
    label = unicodedata.normalize("NFKC", text).strip().strip("[]().{} ").strip()
    if re.fullmatch(r"\d{1,6}|[*†‡§¶⁎]{1,4}|[ivxlcdm]{1,6}", label, re.I):
        return label
    return ""


def _local_target(source, href):
    dest = urlsplit(href)
    if dest.scheme or dest.netloc:
        return None
    path = posixpath.join(posixpath.dirname(source), unquote(dest.path)) if dest.path else source
    return posixpath.normpath(path).lstrip("/"), unquote(dest.fragment)


def _source_member(book, chapter):
    container = ET.fromstring(_read_member(book, "META-INF/container.xml", 256 * 1024))
    package = container.find(".//{*}rootfile").attrib["full-path"]
    opf = ET.fromstring(_read_member(book, package, 4 * 1024 * 1024))
    spine = opf.findall(".//{*}spine/{*}itemref")
    if not 0 <= chapter < len(spine):
        return ""
    ref = spine[chapter].get("idref")
    for item in opf.findall(".//{*}manifest/{*}item"):
        if item.get("id") == ref:
            return _local_target(package, item.attrib["href"])[0]
    return ""


def _read_xhtml(book, member):
    raw = _read_member(book, member, 12 * 1024 * 1024)
    if b"<!ENTITY" in raw:
        raise ValueError("Custom EPUB entities are not supported")
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        # XHTML 1.1 frequently uses &nbsp; etc. without an inline DTD.
        def numeric_entity(match):
            code = name2codepoint.get(match[1].decode("ascii"))
            return f"&#{code};".encode("ascii") if code else match[0]

        return ET.fromstring(re.sub(rb"&([a-zA-Z][a-zA-Z0-9]+);", numeric_entity, raw))


def _ancestors(node, parents):
    while node is not None and _tag(node) not in ("body", "html"):
        yield node
        node = parents.get(node)


def _next_block(node, parents):
    parent = parents.get(node)
    if parent is None:
        return None
    siblings = iter(parent)
    for sibling in siblings:
        if sibling is node:
            break
    for sibling in siblings:
        if _tag(sibling) in _HEADINGS or _tag(sibling) == "hr":
            return None
        if _text(sibling):
            return sibling if _tag(sibling) in _BLOCKS else None
    return None


def _note_block(chain, parents):
    for node in chain:
        if _tag(node) in _BLOCKS | _HEADINGS:
            return node
        # A standalone anchor can be inside a wrapper containing every note.
        # Prefer its adjacent paragraph to the text of the entire wrapper.
        if not _text(node) and not (node.tail or "").strip():
            following = _next_block(node, parents)
            if following is not None:
                return following
    return None


def _reference(root, parents, source, target):
    """Use the actual link label and its position, even if MuPDF merged it into a word."""
    for anchor in root.iterfind(".//{*}a"):
        if not anchor.get("href") or _local_target(source, anchor.get("href")) != target:
            continue
        chain = list(_ancestors(anchor, parents))
        roles = set().union(*(_note_roles(n) for n in chain))
        if roles & _REFERENCES:
            return "explicit", _text(anchor)
        if roles & (_BACKLINKS | _NOTES | {"toc", "page-list"}) or any(_tag(n) == "nav" for n in chain):
            return "navigation", ""
        label = _text(anchor)
        raised = any(_tag(n) == "sup" for n in chain) or anchor.find(".//{*}sup") is not None
        block = next((n for n in chain if _tag(n) in _BLOCKS | _HEADINGS), None)
        if block is not None and label and not _text(block).startswith(label):
            if raised or (_note_marker(label) and not label.isdecimal()):
                return "inline", label
            if label.isdecimal():
                return "number", label
        if raised:
            return "raised", label
        return "plain", label
    return "", ""


def epub_note(path, uri, marker, chapter=None):
    """Resolve the clicked reference and extract just its note, never a whole notes page."""
    target = _local_target("", uri)
    if not target:
        return ""
    member, wanted = target
    with ZipFile(path) as book:
        root = _read_xhtml(book, member)
        parents = {child: node for node in root.iter() for child in node}
        if wanted:
            node = next((n for n in root.iter() if wanted in (
                n.get("id"), n.get("name"), n.get("{http://www.w3.org/XML/1998/namespace}id"))), None)
        else:
            # A link without a fragment is only useful for a standalone note.
            notes = [n for n in root.iter() if _note_roles(n) & _NOTES]
            node = notes[0] if len(notes) == 1 else None
        if node is None:
            return ""
        chain = list(_ancestors(node, parents))
        for ancestor in chain:
            roles = _note_roles(ancestor)
            if roles & (_REFERENCES | {"pagebreak", "doc-pagebreak", "toc"}) or _tag(ancestor) == "nav":
                return ""
            if wanted and roles & _NOTES and _text(ancestor):
                return _text(ancestor)

        kind = ""
        source = ""
        if chapter is not None:
            source = _source_member(book, chapter)
            if source:
                origin = root if source == member else _read_xhtml(book, source)
                origin_parents = parents if origin is root else {c: n for n in origin.iter() for c in n}
                kind, label = _reference(origin, origin_parents, source, target)
                marker = label or marker

    if kind == "navigation" or (not wanted and kind not in ("explicit", "inline", "raised")):
        return ""
    block = _note_block(chain, parents)
    if block is None or _tag(block) in _HEADINGS:
        return ""

    text = _text(block)
    number = _note_marker(marker)
    # A reciprocal link embedded in prose points back to the note. Its
    # surrounding paragraph is the original reading location, not a preview.
    has_return = False
    for anchor in block.iterfind(".//{*}a"):
        if not anchor.get("href"):
            continue
        dest = _local_target(member, anchor.get("href"))
        if not dest or dest[0] != source or not dest[1]:
            continue
        label = _text(anchor)
        if number and _note_marker(label) == number:
            if not text.startswith(label) and kind not in ("explicit", "inline", "number"):
                return ""
            has_return = True

    numbered = number and _starts_with(text, re.escape(number))
    if not text or (number and _note_marker(text) == number):
        # Some converters put the number alone in a paragraph before the note.
        following = _next_block(block, parents)
        if following is None or _tag(following) == "li":
            return ""
        text = _text(following)
    if kind in ("explicit", "inline") or _NOTE_ID.fullmatch(wanted):
        return text
    if numbered or (number and kind == "raised") or (kind == "number" and has_return):
        return text
    return ""


def _label(rect, words):
    pieces = [word[4] for word in words
              if rect.contains(fitz.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2))]
    return " ".join(pieces).strip()


def page_links(doc, page_number, words):
    page = doc.load_page(page_number)
    links = []
    if doc.is_pdf:
        for item in page.get_links():
            dest = item.get("page", -1)
            if item.get("kind") != fitz.LINK_GOTO or not 0 <= dest < len(doc):
                continue
            rect = item["from"]
            point = item.get("to")
            if not isinstance(point, fitz.Point):
                point = fitz.Point()
            links.append(dict(rect=tuple(rect), page=dest, point=tuple(point),
                              marker=_label(rect, words), uri=""))
        # Only infer an unlinked [n] when one matching note starts a separate
        # block in this page's footer. Never search for a bare number globally.
        refs = [w for w in words if w[1] < .65 * page.rect.height and re.fullmatch(r"\[\d{1,4}\]", w[4])]
        if refs and not page.rotation:
            footer = [b for b in page.get_text("blocks") if b[1] >= 0.65 * page.rect.height and b[6] == 0]
            for word in refs:
                box = fitz.Rect(word[:4])
                if any(box.intersects(fitz.Rect(link["rect"])) for link in links):
                    continue
                matches = [b for b in footer if b[1] > box.y1 and _starts_with(b[4], _marker(word[4]))]
                if len(matches) == 1:
                    b = matches[0]
                    links.append(dict(rect=tuple(box), page=page_number, point=(b[0], b[1]),
                                      marker=word[4], uri="", note=b[4].strip()))
    else:
        chapter, _ = doc.location_from_page_number(page_number)
        link = page.first_link
        while link:
            if not link.is_external and link.uri:
                dest, x, y = doc.resolve_link(link.uri)
                if 0 <= dest < len(doc):
                    links.append(dict(rect=tuple(link.rect), page=dest, point=(x, y),
                                      marker=_label(link.rect, words), uri=link.uri, chapter=chapter))
            link = link.next
    return links


def preview_text(doc, link):
    if link.get("note"):
        return link["note"]
    if link["uri"]:
        return epub_note(doc.name, link["uri"], link["marker"], link.get("chapter"))
    number = _marker(link["marker"])
    if not number:
        return ""
    page = doc.load_page(link["page"])
    y = link["point"][1]
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[1] - 18 <= y <= b[3] + 6
              and _starts_with(b[4], number)]
    return blocks[0][4].strip() if len(blocks) == 1 else ""
