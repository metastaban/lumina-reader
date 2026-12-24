class ReadingSession:
    IDLE_TIMEOUT = 120.0
    PAGE_DWELL = 5.0

    def __init__(self):
        self._sample_at = None
        self._last_input_at = None
        self._visible_pages = frozenset()
        self._page_seconds = 0.0
        self._counted_pages = set()
        self._seconds = 0.0
        self._listening = False
        self._audio_seconds = 0.0
        self._pages = 0

    def _sample(self, now):
        if self._sample_at is None:
            return
        if self._listening:
            self._audio_seconds += max(0, now - self._sample_at)
            self._sample_at = now
            return
        active_until = self._last_input_at + self.IDLE_TIMEOUT
        elapsed = max(0.0, min(now, active_until) - self._sample_at)
        self._sample_at = now
        if not self._visible_pages:
            return
        self._seconds += elapsed
        self._page_seconds += elapsed
        if self._page_seconds >= self.PAGE_DWELL:
            unread = self._visible_pages - self._counted_pages
            self._counted_pages.update(unread)
            self._pages += len(unread)

    def set_listening(self, active, now):
        self._sample(now)
        self._listening = active
        self._last_input_at = now

    def take_listening(self, now):
        self._sample(now)
        seconds = int(self._audio_seconds)
        self._audio_seconds -= seconds
        return seconds

    def resume(self, now):
        if self._sample_at is None:
            self._sample_at = now
            self._last_input_at = now

    def pause(self, now):
        self._sample(now)
        self._sample_at = None

    def record_input(self, now):
        self._sample(now)
        if self._sample_at is not None:
            self._last_input_at = now

    def show_pages(self, pages, now):
        self._sample(now)
        pages = frozenset(pages)
        if pages != self._visible_pages:
            self._visible_pages = pages
            self._page_seconds = 0.0

    def clear_pages_if_changed(self, first_page, now):
        if self._visible_pages and min(self._visible_pages) != first_page:
            self.show_pages((), now)

    def take_activity(self, now):
        self._sample(now)
        seconds, pages = int(self._seconds), self._pages
        self._seconds -= seconds
        self._pages = 0
        return pages, seconds
