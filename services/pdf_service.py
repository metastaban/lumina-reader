import os
import threading
import fitz  # PyMuPDF


class PdfService:
    def __init__(self):
        self.doc = None
        self.current_path = ""
        self.lock = threading.Lock()

    def open_document(self, file_path):
        with self.lock:
            if self.doc is not None:
                self.doc.close()
            self.doc = fitz.open(file_path)
            self.current_path = file_path
            return len(self.doc)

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

    def get_page_words(self, page_num) -> list:
        """Sayfadaki kelimeleri ve PDF koordinatlarını [(x0, y0, x1, y1, word, block, line, word_no)] döndürür."""
        with self.lock:
            if not self.doc or not (0 <= page_num < len(self.doc)):
                return []
            page = self.doc.load_page(page_num)
            return page.get_text("words", sort=True)

    def get_toc(self):
        with self.lock:
            if not self.doc:
                return []
            return self.doc.get_toc(simple=True)

    @staticmethod
    def extract_metadata(file_path):
        doc = fitz.open(file_path)
        meta = doc.metadata or {}
        total_pages = len(doc)
        doc.close()

        raw_title = (meta.get("title") or "").strip()
        fallback_title = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ")
        title = raw_title if len(raw_title) >= 2 else fallback_title
        author = (meta.get("author") or "").strip()

        return {
            "file_path": file_path,
            "file_name": os.path.basename(file_path),
            "title": title,
            "author": author,
            "total_pages": total_pages,
        }