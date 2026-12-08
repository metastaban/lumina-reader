import os
import re
import threading
import fitz  # PyMuPDF


class PdfOpenError(Exception):
    """A PDF could not be opened; the message identifies the failure for the UI."""


class PdfService:
    _INVALID_META_VALUES = {
        "untitled", "unknown", "author", "admin", "user", "none", "null",
        "document", "microsoft word", "writer", "calibre", "adobe", "pdf"
    }

    def __init__(self):
        self.doc = None
        self.current_path = ""
        self.lock = threading.Lock()

    def open_document(self, file_path):
        with self.lock:
            try:
                document = fitz.open(file_path)
            except (OSError, fitz.FileNotFoundError) as exc:
                raise PdfOpenError("unavailable") from exc
            except fitz.FileDataError as exc:
                raise PdfOpenError("invalid") from exc

            try:
                if document.needs_pass:
                    raise PdfOpenError("password")
                total = len(document)
                if not document.is_pdf or total == 0:
                    raise PdfOpenError("invalid")
                document.load_page(0)
            except PdfOpenError:
                document.close()
                raise
            except RuntimeError as exc:
                document.close()
                raise PdfOpenError("invalid") from exc

            if self.doc is not None:
                self.doc.close()
            self.doc = document
            self.current_path = file_path
            return total

    def close_document(self):
        with self.lock:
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
        """Sayfadaki kelimeleri ve PDF koordinatlarını [(x0, y0, x1, y1, word, block, line, word_no)] döndürür."""
        with self.lock:
            if (not self.doc or (target_path and self.current_path != target_path)
                    or not (0 <= page_num < len(self.doc))):
                return []
            page = self.doc.load_page(page_num)
            return page.get_text("words", sort=True)

    def get_toc(self):
        with self.lock:
            if not self.doc:
                return []
            return self.doc.get_toc(simple=True)

    def search_text(self, query: str, max_results: int = 500, cancel_check=None, target_path: str = "") -> list:
        """Tüm kitap sayfalarında metin arar ve [{'page': int, 'rects': [[x0, y0, x1, y1]]}, ...] döndürür."""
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

        # Yazar meta verisi yoksa "Yazar Adı - Kitap Adı" kalıbını otomatik ayrıştır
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
        doc = fitz.open(file_path)
        meta = doc.metadata or {}
        total_pages = len(doc)
        doc.close()

        title, author = cls._parse_title_and_author(meta, file_path)

        return {
            "file_path": file_path,
            "file_name": os.path.basename(file_path),
            "title": title,
            "author": author,
            "total_pages": total_pages,
        }
