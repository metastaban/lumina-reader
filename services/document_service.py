import os
import re
import threading

from config.formats import book_format
from services.epub_service import EpubLayout, has_protected_content, open_epub
import fitz  # PyMuPDF
from services.pdf_metadata import publisher_from_pdf
from services.book_links import page_links, preview_text


class DocumentOpenError(Exception):
    """A book could not be opened; the message identifies the failure for the UI."""


class DocumentService:
    _INVALID_META_VALUES = {
        "untitled", "unknown", "author", "admin", "user", "none", "null",
        "document", "microsoft word", "writer", "calibre", "adobe", "pdf"
    }

    def __init__(self):
        self.doc = None
        self.current_path = ""
        self.lock = threading.Lock()
        self.epub = None

    @staticmethod
    def _open_checked(file_path, epub_margins=None, epub_typography=None):
        epub = book_format(file_path) == "epub"
        document = None
        try:
            if epub and has_protected_content(file_path):
                raise DocumentOpenError("protected")
            document = (open_epub(file_path, margins=epub_margins, typography=epub_typography)
                        if epub else fitz.open(file_path))
            if document.needs_pass:
                raise DocumentOpenError("password")
            if epub:
                if (document.metadata or {}).get("format") != "EPUB":
                    raise DocumentOpenError("invalid")
            elif not document.is_pdf:
                raise DocumentOpenError("invalid")
            if not len(document):
                raise DocumentOpenError("invalid")
            document.load_page(0)
            return document
        except Exception as exc:
            if document is not None:
                document.close()
            if isinstance(exc, DocumentOpenError):
                raise
            if isinstance(exc, (OSError, fitz.FileNotFoundError)):
                raise DocumentOpenError("unavailable") from exc
            raise DocumentOpenError("invalid") from exc

    def open_document(self, file_path, *, epub_margins=None, epub_typography=None):
        with self.lock:
            document = self._open_checked(file_path, epub_margins, epub_typography)
            try:
                epub = EpubLayout(document, epub_margins, epub_typography) if not document.is_pdf else None
            except Exception as exc:
                document.close()
                raise DocumentOpenError("invalid") from exc
            if self.epub:
                self.epub.close()
            self.epub = epub

            if self.doc is not None:
                self.doc.close()
            self.doc = document
            self.current_path = file_path
            return len(document)

    def reflow_epub(self, size, margins, typography=None):
        """Called under lock together with reader position and annotation mapping."""
        try:
            self.doc = self.epub.reflow(size, margins, typography)
        except (OSError, RuntimeError, ValueError, fitz.FileNotFoundError, fitz.FileDataError) as exc:
            raise DocumentOpenError("invalid") from exc

    def close_document(self):
        with self.lock:
            if self.epub:
                self.epub.close()
                self.epub = None
            if self.doc is not None:
                self.doc.close()
                self.doc = None
            self.current_path = ""

    @property
    def page_count(self):
        with self.lock:
            return len(self.doc) if self.doc else 0

    def get_page_size(self, page_num):
        with self.lock:
            if not self.doc or not (0 <= page_num < len(self.doc)):
                return (595.0, 842.0)
            rect = self.doc.load_page(page_num).rect
            return (rect.width, rect.height)

    def get_page_words(self, page_num, *, target_path="") -> list:
        """Return page words with their bounding boxes and block, line, and word indices."""
        with self.lock:
            if (not self.doc or (target_path and self.current_path != target_path)
                    or not (0 <= page_num < len(self.doc))):
                return []
            page = self.doc.load_page(page_num)
            return page.get_text("words", sort=True)

    def get_page_links(self, page, words):
        with self.lock:
            try:
                return page_links(self.doc, page, words) if self.doc else []
            except Exception:
                # Broken optional link dictionaries must not prevent reading.
                return []

    def link_preview(self, link):
        with self.lock:
            try:
                return preview_text(self.doc, link) if self.doc else ""
            except Exception:
                return ""  # Fall back to the resolved document location.

    def get_toc(self):
        with self.lock:
            if not self.doc:
                return []
            return self.doc.get_toc(simple=True)

    def search_text(self, query: str, max_results: int = 500, cancel_check=None, target_path: str = "") -> list:
        """Search the active book and return the zero-based page index and rectangles of each match."""
        cleaned = (query or "").strip()
        if not cleaned:
            return []

        with self.lock:
            if not self.doc or (target_path and self.current_path != target_path):
                return []
            total = len(self.doc)

        results = []
        for page_idx in range(total):
            if cancel_check and cancel_check():
                return []
            with self.lock:
                if not self.doc or (target_path and self.current_path != target_path) or page_idx >= len(self.doc):
                    return []
                page = self.doc.load_page(page_idx)
                hits = page.search_for(cleaned)

            for r in hits:
                results.append({
                    "page": page_idx,
                    "rects": [[float(r.x0), float(r.y0), float(r.x1), float(r.y1)]],
                })
                if len(results) >= max_results:
                    return results
        return results

    @classmethod
    def _is_valid_meta_text(cls, value: str) -> bool:
        cleaned = (value or "").strip()
        if len(cleaned) < 2:
            return False
        low = cleaned.lower()
        if low in cls._INVALID_META_VALUES or low.startswith("microsoft word"):
            return False
        return True

    @classmethod
    def _parse_title_and_author(cls, meta: dict, file_path: str) -> tuple[str, str]:
        file_stem = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ")
        file_stem = re.sub(r"\s+", " ", file_stem).strip()

        raw_title = (meta.get("title") or "").strip()
        if raw_title.lower().endswith(".pdf"):
            raw_title = raw_title[:-4].strip()

        raw_author = (meta.get("author") or "").strip()

        title = raw_title if cls._is_valid_meta_text(raw_title) else file_stem
        author = raw_author if cls._is_valid_meta_text(raw_author) else ""

        # Parse the "Author - Title" pattern when the author metadata is empty.
        if not author:
            parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
            if len(parts) == 2:
                cand_author, cand_title = parts[0].strip(), parts[1].strip()
                if len(cand_author) >= 2 and len(cand_title) >= 2 and not cand_author.isdigit():
                    author = cand_author
                    title = cand_title

        return title, author

    @classmethod
    def extract_metadata(cls, file_path):
        with cls._open_checked(file_path) as doc:
            meta = doc.metadata or {}
            total_pages = len(doc)
            publisher = publisher_from_pdf(doc) if doc.is_pdf else ""

        title, author = cls._parse_title_and_author(meta, file_path)

        return {
            "file_path": file_path,
            "file_name": os.path.basename(file_path),
            "format": book_format(file_path),
            "title": title,
            "author": author,
            "publisher": publisher,
            "total_pages": total_pages,
        }
