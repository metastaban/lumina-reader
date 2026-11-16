from PySide6.QtCore import QObject, QRunnable, Signal


class TtsWorkerSignals(QObject):
    finished = Signal(int, int, bool, str, list, list)  # req_id, page_num, is_sel, mp3_path, timings, word_entries
    error = Signal(int, str)


class TtsSynthesizeWorker(QRunnable):
    def __init__(self, request_id: int, page_num: int, is_selection: bool,
                 text: str, word_entries: list, voice: str, speed: float, tts_service):
        super().__init__()
        self.request_id = request_id
        self.page_num = page_num
        self.is_selection = is_selection
        self.text = text
        self.word_entries = word_entries
        self.voice = voice
        self.speed = speed
        self.tts_service = tts_service
        self.signals = TtsWorkerSignals()

    def run(self):
        try:
            mp3_path, timings = self.tts_service.synthesize(self.text, self.voice, self.speed)
            if not mp3_path:
                self.signals.error.emit(self.request_id, "EMPTY_TEXT")
                return
            self.signals.finished.emit(
                self.request_id, self.page_num, self.is_selection,
                mp3_path, timings, self.word_entries
            )
        except Exception as exc:
            self.signals.error.emit(self.request_id, str(exc))