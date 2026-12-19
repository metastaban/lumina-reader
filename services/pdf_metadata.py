"""Write PDF bibliographic fields without touching reading data or the original pages."""
from contextlib import contextmanager
from pathlib import Path
from xml.dom import minidom
import os
import shutil
import tempfile
import uuid
import logging

import fitz

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
DC = "http://purl.org/dc/elements/1.1/"
EMPTY_XMP = f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="{RDF}"/></x:xmpmeta>'


class PdfMetadataError(OSError):
    def __init__(self, path, reason="write_error"):
        self.path = str(path)
        self.reason = reason
        super().__init__(f"{path}: {reason}")


def _parse(xml):
    if "<!DOCTYPE" in xml:
        raise ValueError("Unsupported XMP DTD")
    return minidom.parseString(xml or EMPTY_XMP)


def publisher_from_pdf(doc):
    try:
        xml = doc.get_xml_metadata()
        if not xml:
            return ""
        with _parse(xml) as tree:
            fields = tree.getElementsByTagNameNS(DC, "publisher")
            if fields:
                items = fields[0].getElementsByTagNameNS(RDF, "li")
                field = items[0] if items else fields[0]
                return "".join(n.data for n in field.childNodes if n.nodeType in (n.TEXT_NODE, n.CDATA_SECTION_NODE)).strip()
            for desc in tree.getElementsByTagNameNS(RDF, "Description"):
                if desc.hasAttributeNS(DC, "publisher"):
                    return desc.getAttributeNS(DC, "publisher")
    except Exception:
        # A malformed optional XMP packet must not hide an otherwise readable book.
        return ""
    return ""


def _update_xmp(xml, fields):
    with _parse(xml) as tree:
        rdf = tree.getElementsByTagNameNS(RDF, "RDF")[0]
        desc = tree.createElementNS(RDF, "rdf:Description")
        desc.setAttribute("xmlns:rdf", RDF)
        desc.setAttribute("xmlns:dc", DC)
        desc.setAttributeNS(RDF, "rdf:about", "")
        for key, value in fields.items():
            name, kind = {"title": ("title", "Alt"), "author": ("creator", "Seq"),
                          "publisher": ("publisher", "Bag")}[key]
            for node in tree.getElementsByTagNameNS(RDF, "Description"):
                if node.hasAttributeNS(DC, name):
                    node.removeAttributeNS(DC, name)
            for node in tree.getElementsByTagNameNS(DC, name):
                # Preserve alternative translations of an existing XMP title.
                if name == "title" and value and node.getElementsByTagNameNS(RDF, "Alt"):
                    alt = node.getElementsByTagNameNS(RDF, "Alt")[0]
                    for item in list(alt.getElementsByTagNameNS(RDF, "li")):
                        if item.getAttribute("xml:lang") == "x-default":
                            alt.removeChild(item)
                    item = tree.createElementNS(RDF, "rdf:li")
                    item.setAttribute("xmlns:rdf", RDF)
                    item.setAttribute("xml:lang", "x-default")
                    item.appendChild(tree.createTextNode(value))
                    alt.insertBefore(item, alt.firstChild)
                    break
                node.parentNode.removeChild(node)
            else:
                if value:
                    field = desc.appendChild(tree.createElementNS(DC, "dc:" + name))
                    group = field.appendChild(tree.createElementNS(RDF, "rdf:" + kind))
                    item = group.appendChild(tree.createElementNS(RDF, "rdf:li"))
                    if name == "title":
                        item.setAttribute("xml:lang", "x-default")
                    item.appendChild(tree.createTextNode(value))
        if desc.hasChildNodes():
            rdf.appendChild(desc)
        return tree.toxml()


def _prepare(path, staged, fields):
    original = path.stat()
    if not original.st_mode & 0o222 or path.is_symlink():
        raise PdfMetadataError(path, "protected")
    shutil.copy2(path, staged)
    with fitz.open(staged, filetype="pdf") as doc:
        if (not doc.is_pdf or doc.needs_pass or doc.metadata.get("encryption")
                or doc.get_sigflags() > 0 or not doc.can_save_incrementally()):
            raise PdfMetadataError(path, "protected")
        count = len(doc)
        info = {key: value for key, value in fields.items() if key in ("title", "author")}
        if info:
            doc.set_metadata(info)
        doc.set_xml_metadata(_update_xmp(doc.get_xml_metadata(), fields))
        doc.saveIncr()
    with fitz.open(staged, filetype="pdf") as check:
        if len(check) != count or any(check.metadata[k] != v for k, v in info.items()):
            raise PdfMetadataError(path)
        if "publisher" in fields and publisher_from_pdf(check) != fields["publisher"]:
            raise PdfMetadataError(path)
        check.load_page(0)
    with staged.open("rb+") as stream:
        os.fsync(stream.fileno())
    return original


@contextmanager
def pdf_changes(edits):
    """Keep originals until the matching catalog transaction has also succeeded."""
    backups = []
    try:
        for filename, fields in edits.items():
            path = Path(filename)
            try:
                with tempfile.TemporaryDirectory(prefix=".lumina-", dir=path.parent) as directory:
                    staged = Path(directory, "edited.tmp")
                    original = _prepare(path, staged, fields)
                    current = path.stat()
                    if (not os.path.samestat(original, current) or original.st_size != current.st_size
                            or original.st_mtime_ns != current.st_mtime_ns):
                        raise PdfMetadataError(path, "changed")
                    backup = path.with_name(f".lumina-original-{uuid.uuid4().hex}.tmp")
                    try:
                        # On NTFS the old file can be retained without copying its contents again.
                        try:
                            os.link(path, backup)
                        except OSError:
                            shutil.copy2(path, backup)
                        os.replace(staged, path)
                    except Exception:
                        backup.unlink(missing_ok=True)
                        raise
                    backups.append((path, backup))
            except PdfMetadataError:
                raise
            except Exception as exc:
                raise PdfMetadataError(path) from exc
        yield
    except Exception:
        for path, backup in reversed(backups):
            os.replace(backup, path)
        raise
    else:
        for _, backup in backups:
            try:
                backup.unlink(missing_ok=True)
            except OSError:
                logging.warning("Could not clean up PDF backup %s", backup)
