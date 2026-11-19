import os
from PySide6.QtCore import QObject, QRunnable, Signal


class LibraryScanSignals(QObject):
    library_started = Signal(int, int, str)  # lib_idx, lib_total, lib_name
    progress = Signal(int, int, str)         # current, total, file_name
    library_finished = Signal(str, list)     # library_id, list of meta dicts
    finished = Signal(str, list)             # legacy single-lib signal


class MultiLibraryScanWorker(QRunnable):
    """Tek veya birden fazla kütüphane klasörünü sırayla tarar."""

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

    def _collect_pdf_paths(self, folder_path: str, include_subfolders: bool) -> list:
        pdf_paths = []
        if include_subfolders:
            for root, _, files in os.walk(folder_path):
                if self._cancelled:
                    return []
                for fname in files:
                    if fname.lower().endswith(".pdf"):
                        pdf_paths.append(os.path.join(root, fname))
        else:
            for fname in os.listdir(folder_path):
                if fname.lower().endswith(".pdf"):
                    full = os.path.join(folder_path, fname)
                    if os.path.isfile(full):
                        pdf_paths.append(full)

        pdf_paths.sort(key=lambda p: os.path.basename(p).lower())
        return pdf_paths

    def run(self):
        lib_total = len(self.libraries)
        for lib_idx, lib in enumerate(self.libraries, start=1):
            if self._cancelled:
                return

            lib_id = lib["id"]
            lib_name = lib["name"]
            folder_path = lib["folder_path"]
            include_subfolders = lib.get("include_subfolders", False)

            self.signals.library_started.emit(lib_idx, lib_total, lib_name)

            if not os.path.isdir(folder_path):
                self.signals.library_finished.emit(lib_id, [])
                continue

            pdf_paths = self._collect_pdf_paths(folder_path, include_subfolders)
            total = len(pdf_paths)
            results = []

            for idx, full_path in enumerate(pdf_paths, start=1):
                if self._cancelled:
                    return
                fname = os.path.basename(full_path)
                self.signals.progress.emit(idx, total, fname)
                try:
                    meta = self.pdf_service.extract_metadata(full_path)
                    if not self.cache_service.has_cover(full_path):
                        cover_img = self.render_service.render_cover_image(full_path)
                        self.cache_service.save_cover_image(full_path, cover_img)
                    results.append(meta)
                except Exception:
                    continue

            if not self._cancelled:
                self.signals.library_finished.emit(lib_id, results)
                self.signals.finished.emit(lib_id, results)


class PageRenderSignals(QObject):
    rendered = Signal(int, int, object, object)


class PageRenderWorker(QRunnable):
    def __init__(
        self,
        request_id,
        pdf_service,
        render_service,
        page_num,
        dual_page,
        zoom,
        text_color,
        bg_color,
        dpr,
        preserve_images: bool = True,
    ):
        super().__init__()
        self.request_id = request_id
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.page_num = page_num
        self.dual_page = dual_page
        self.zoom = zoom
        self.text_color = text_color
        self.bg_color = bg_color
        self.dpr = dpr
        self.preserve_images = preserve_images
        self.signals = PageRenderSignals()

    def run(self):
        left_img = self.render_service.render_page_image(
            self.pdf_service,
            self.page_num,
            self.zoom,
            self.text_color,
            self.bg_color,
            self.dpr,
            preserve_images=self.preserve_images,
        )
        right_img = None
        if self.dual_page and (self.page_num + 1) < self.pdf_service.page_count:
            right_img = self.render_service.render_page_image(
                self.pdf_service,
                self.page_num + 1,
                self.zoom,
                self.text_color,
                self.bg_color,
                self.dpr,
                preserve_images=self.preserve_images,
            )
        self.signals.rendered.emit(self.request_id, self.page_num, left_img, right_img)


class PagePrefetchSignals(QObject):
    # book_path, page_num, zoom, text_color, bg_color, dpr, preserve_images, qimg, words
    prefetched = Signal(str, int, float, int, int, float, bool, object, object)


class PagePrefetchWorker(QRunnable):
    """Komşu sayfaları arka planda önceden işleyerek anında sayfa geçişi sağlar."""

    def __init__(
        self,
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
        )
        if self._is_aborted() or not qimg or qimg.isNull():
            return

        words = None
        if self.need_words:
            words = self.pdf_service.get_page_words(self.page_num)
            if self._is_aborted():
                return

        self.signals.prefetched.emit(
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
    """Kitap içi metin aramasını arayüzü kilitlemeden arka planda yürütür."""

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