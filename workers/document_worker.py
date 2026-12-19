import os
import time

from PySide6.QtCore import QObject, QRunnable, Signal

from config.formats import BOOK_EXTENSIONS


class LibraryScanSignals(QObject):
    library_started = Signal(int, int, str)
    progress = Signal(int, int, str)
    library_finished = Signal(str, object)
    finished = Signal(int)


def _key(path):
    return os.path.normcase(os.path.abspath(path))


class MultiLibraryScanWorker(QRunnable):
    """Enumerate files, but open documents only on cache misses or full scans."""

    def __init__(self, libraries, pdf_service, render_service, cache_service, *,
                 full=False, known_books=()):
        super().__init__()
        self.libraries = [dict(lib, books=[dict(b) for b in lib.get("books", [])]) for lib in libraries]
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service
        self.signals = LibraryScanSignals()
        self.full = full
        self._cancelled = False
        self.known = {_key(b["file_path"]): dict(b) for b in known_books}
        for lib in self.libraries:
            for book in lib["books"]:
                self.known.setdefault(_key(book["file_path"]), book)
        self.counts = dict(added=0, updated=0, unchanged=0, missing=0, covers=0, skipped=0)
        self.refreshed = set()
        self._seen = {}

    def cancel(self):
        self._cancelled = True

    def _collect_book_paths(self, folder_path, include_subfolders):
        paths = []

        def raise_error(error):
            raise error

        for root, _, files in os.walk(folder_path, onerror=raise_error):
            if self._cancelled:
                return []
            paths.extend(os.path.join(root, f) for f in files if f.lower().endswith(BOOK_EXTENSIONS))
            if not include_subfolders:
                break
        return sorted(paths, key=lambda p: os.path.basename(p).casefold())

    def _read_book(self, path, key):
        old = self.known.get(key)
        try:
            info = os.stat(path)
            same = (old and old.get("file_size") == info.st_size
                    and old.get("modified_at") == info.st_mtime_ns)
            if same and not self.full:
                book = dict(old)
            else:
                book = self.pdf_service.extract_metadata(path)
                book.update(file_size=info.st_size, modified_at=info.st_mtime_ns,
                            added_at=old.get("added_at", 0) if old else time.time())
            book.pop("missing", None)
        except FileNotFoundError:
            if old:
                self.counts["missing"] += 1
                return dict(old, missing=True)
            self.counts["skipped"] += 1
            return None
        except Exception:
            # A locked/corrupt replacement must not erase a prior catalog entry.
            self.counts["skipped"] += 1
            return old

        status = "added" if not old else "unchanged" if same else "updated"
        self.counts[status] += 1
        try:
            changed = old and "modified_at" in old and not same
            if self.full or changed or not self.cache_service.has_cover(path):
                cover = self.render_service.render_cover_image(path)
                if not cover.isNull():
                    self.cache_service.save_cover_image(path, cover)
                    self.refreshed.add(path)
                    if same and not self.full:
                        self.counts["covers"] += 1
        except Exception:
            self.counts["skipped"] += 1
        return book

    def run(self):
        for index, lib in enumerate(self.libraries, 1):
            if self._cancelled:
                return
            self.signals.library_started.emit(index, len(self.libraries), lib["name"])
            try:
                paths = lib.get("paths")
                if paths is None:
                    paths = self._collect_book_paths(lib["folder_path"], lib.get("include_subfolders", False))
            except OSError:
                # An offline drive / unreadable subtree is not an empty library.
                self.counts["skipped"] += 1
                continue
            previous = {_key(b["file_path"]): b for b in lib["books"]}
            results = []
            for idx, path in enumerate(paths, 1):
                if self._cancelled:
                    return
                if idx == 1 or idx % 50 == 0 or idx == len(paths):
                    self.signals.progress.emit(idx, len(paths), os.path.basename(path))
                key = _key(path)
                prior = previous.pop(key, None)
                if key not in self._seen:
                    self._seen[key] = self._read_book(path, key)
                book = self._seen[key]
                if book:
                    entry = dict(book)
                    if prior and prior.get("relinked"):
                        entry["relinked"] = True
                    else:
                        entry.pop("relinked", None)
                    results.append(entry)
            for key, old in previous.items():
                if self._cancelled:
                    return
                path = old["file_path"]
                if not os.path.isfile(path):
                    results.append(dict(old, missing=True))
                    if key not in self._seen:
                        self.counts["missing"] += 1
                        self._seen[key] = results[-1]
                elif old.get("relinked"):
                    if key not in self._seen:
                        self._seen[key] = self._read_book(path, key)
                    results.append(dict(self._seen[key] or old, relinked=True))
            if not self._cancelled and ("paths" in lib or results != lib["books"]):
                self.signals.library_finished.emit(lib["id"], results)
        if not self._cancelled:
            self.signals.finished.emit(self.counts["skipped"])


class PageRenderSignals(QObject):
    rendered = Signal(int, object, object, object)


class PageRenderWorker(QRunnable):
    def __init__(
        self,
        request_id,
        pdf_service,
        render_service,
        cache_key,
        render_right,
    ):
        super().__init__()
        self.request_id = request_id
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_key = cache_key
        self.render_right = render_right
        self.signals = PageRenderSignals()

    def run(self):
        path, page, zoom, fg, bg, dpr, preserve = self.cache_key
        left_img = self.render_service.render_page_image(
            self.pdf_service, page, zoom, fg, bg, dpr,
            preserve_images=preserve, target_path=path,
        )
        right_img = None
        if self.render_right:
            right_img = self.render_service.render_page_image(
                self.pdf_service, page + 1, zoom, fg, bg, dpr,
                preserve_images=preserve, target_path=path,
            )
        self.signals.rendered.emit(self.request_id, self.cache_key, left_img, right_img)


class PagePrefetchSignals(QObject):
    # book_path, page_num, zoom, text_color, bg_color, dpr, preserve_images, qimg, words
    prefetched = Signal(int, str, int, float, int, int, float, bool, object, object)


class PagePrefetchWorker(QRunnable):
    """Render neighboring pages in the background for faster navigation."""

    def __init__(
        self,
        request_id: int,
        book_path: str,
        pdf_service,
        render_service,
        page_num: int,
        zoom: float,
        text_color: int,
        bg_color: int,
        dpr: float,
        preserve_images: bool = True,
        need_words: bool = True,
        cancel_check=None,
    ):
        super().__init__()
        self.request_id = request_id
        self.book_path = book_path
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.page_num = page_num
        self.zoom = zoom
        self.text_color = text_color
        self.bg_color = bg_color
        self.dpr = dpr
        self.preserve_images = preserve_images
        self.need_words = need_words
        self.cancel_check = cancel_check
        self.signals = PagePrefetchSignals()
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _is_aborted(self) -> bool:
        return self._cancelled or bool(self.cancel_check and self.cancel_check())

    def run(self):
        if self._is_aborted():
            return
        if not (0 <= self.page_num < self.pdf_service.page_count):
            return

        qimg = self.render_service.render_page_image(
            self.pdf_service,
            self.page_num,
            self.zoom,
            self.text_color,
            self.bg_color,
            self.dpr,
            preserve_images=self.preserve_images,
            target_path=self.book_path,
        )
        if self._is_aborted() or not qimg or qimg.isNull():
            return

        words = None
        if self.need_words:
            words = self.pdf_service.get_page_words(self.page_num, target_path=self.book_path)
            if self._is_aborted():
                return

        self.signals.prefetched.emit(
            self.request_id,
            self.book_path,
            self.page_num,
            self.zoom,
            self.text_color,
            self.bg_color,
            self.dpr,
            self.preserve_images,
            qimg,
            words,
        )


class BookSearchSignals(QObject):
    finished = Signal(int, str, list)  # request_id, query, matches


class BookSearchWorker(QRunnable):
    """Search the active PDF in a background worker."""

    def __init__(self, request_id: int, pdf_service, target_path: str, query: str, max_results: int = 500):
        super().__init__()
        self.request_id = request_id
        self.pdf_service = pdf_service
        self.target_path = target_path
        self.query = query
        self.max_results = max_results
        self.signals = BookSearchSignals()
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        if self._cancelled:
            return
        results = self.pdf_service.search_text(
            self.query,
            max_results=self.max_results,
            cancel_check=lambda: self._cancelled,
            target_path=self.target_path,
        )
        if not self._cancelled:
            self.signals.finished.emit(self.request_id, self.query, results)
