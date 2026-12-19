import os
from config.formats import BOOK_EXTENSIONS
from PySide6.QtCore import QObject, QRunnable, Signal


class LibraryScanSignals(QObject):
    library_started = Signal(int, int, str)  # lib_idx, lib_total, lib_name
    progress = Signal(int, int, str)         # current, total, file_name
    library_finished = Signal(str, list)     # library_id, list of meta dicts
    finished = Signal(int)                   # number of unreadable files/folders


class MultiLibraryScanWorker(QRunnable):
    """Scan one or more library folders in order."""

    def __init__(self, libraries: list, pdf_service, render_service, cache_service):
        super().__init__()
        self.libraries = libraries
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service
        self.signals = LibraryScanSignals()
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _collect_book_paths(self, folder_path: str, include_subfolders: bool) -> list:
        book_paths = []
        if include_subfolders:
            for root, _, files in os.walk(folder_path):
                if self._cancelled:
                    return []
                for fname in files:
                    if fname.lower().endswith(BOOK_EXTENSIONS):
                        book_paths.append(os.path.join(root, fname))
        else:
            for fname in os.listdir(folder_path):
                if fname.lower().endswith(BOOK_EXTENSIONS):
                    full = os.path.join(folder_path, fname)
                    if os.path.isfile(full):
                        book_paths.append(full)

        book_paths.sort(key=lambda p: os.path.basename(p).lower())
        return book_paths

    def run(self):
        skipped = 0
        lib_total = len(self.libraries)
        for lib_idx, lib in enumerate(self.libraries, start=1):
            if self._cancelled:
                return

            lib_id = lib["id"]
            lib_name = lib["name"]
            folder_path = lib.get("folder_path", "")
            include_subfolders = lib.get("include_subfolders", False)

            self.signals.library_started.emit(lib_idx, lib_total, lib_name)

            try:
                if "paths" in lib:
                    book_paths = lib["paths"]
                elif os.path.isdir(folder_path):
                    book_paths = self._collect_book_paths(folder_path, include_subfolders)
                else:
                    skipped += 1
                    continue
            except OSError:
                skipped += 1
                continue
            total = len(book_paths)
            results = []

            for idx, full_path in enumerate(book_paths, start=1):
                if self._cancelled:
                    return
                fname = os.path.basename(full_path)
                self.signals.progress.emit(idx, total, fname)
                try:
                    meta = self.pdf_service.extract_metadata(full_path)
                except Exception:
                    skipped += 1
                    continue
                results.append(meta)
                try:
                    if not self.cache_service.has_cover(full_path):
                        cover_img = self.render_service.render_cover_image(full_path)
                        self.cache_service.save_cover_image(full_path, cover_img)
                except Exception:
                    continue

            if not self._cancelled:
                self.signals.library_finished.emit(lib_id, results)
        if not self._cancelled:
            self.signals.finished.emit(skipped)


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
