import os
import hashlib
from collections import OrderedDict
from PySide6.QtGui import QPixmap, QImage
from config.settings import CACHE_DIR


class CacheService:
    COVER_CACHE_VERSION = "v2"

    def __init__(self, max_memory_pages=24, max_word_pages=60):
        os.makedirs(CACHE_DIR, exist_ok=True)
        self.max_memory_pages = max_memory_pages
        self.max_word_pages = max_word_pages
        self._page_cache = OrderedDict()
        self._word_cache = OrderedDict()

    def _cover_cache_path(self, file_path):
        try:
            mtime = os.path.getmtime(file_path)
        except OSError:
            mtime = 0
        raw_key = f"{self.COVER_CACHE_VERSION}_{file_path}_{mtime}"
        digest = hashlib.md5(raw_key.encode("utf-8")).hexdigest()
        return os.path.join(CACHE_DIR, f"{digest}.png")

    def has_cover(self, file_path):
        return os.path.exists(self._cover_cache_path(file_path))

    def load_cover_pixmap(self, file_path):
        path = self._cover_cache_path(file_path)
        if os.path.exists(path):
            return QPixmap(path)
        return QPixmap()

    def save_cover_image(self, file_path, qimage: QImage):
        if qimage and not qimage.isNull():
            path = self._cover_cache_path(file_path)
            qimage.save(path, "PNG")

    def get_page_pixmap(self, key):
        if key in self._page_cache:
            self._page_cache.move_to_end(key)
            return self._page_cache[key]
        return None

    def put_page_pixmap(self, key, pixmap: QPixmap):
        self._page_cache[key] = pixmap
        self._page_cache.move_to_end(key)
        while len(self._page_cache) > self.max_memory_pages:
            self._page_cache.popitem(last=False)

    def get_page_words(self, file_path, page_num):
        key = (file_path, page_num)
        if key in self._word_cache:
            self._word_cache.move_to_end(key)
            return self._word_cache[key]
        return None

    def put_page_words(self, file_path, page_num, words):
        key = (file_path, page_num)
        self._word_cache[key] = words
        self._word_cache.move_to_end(key)
        while len(self._word_cache) > self.max_word_pages:
            self._word_cache.popitem(last=False)

    def clear_pages(self):
        self._page_cache.clear()
        self._word_cache.clear()