import os
import re
import time
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QTreeWidget, QTreeWidgetItem, QLineEdit,
    QGraphicsDropShadowEffect, QSizePolicy, QTabWidget, QListWidget,
    QListWidgetItem, QMenu, QToolTip, QDialog, QMessageBox
)
from PySide6.QtGui import (
    QPixmap, QColor, QCursor, QFontMetrics, QIntValidator,
    QPainter, QBrush, QPen, QPolygonF
)
from PySide6.QtCore import Qt, Signal, QPoint, QPointF, QRectF, QThreadPool, QTimer, QUrl, QEvent
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from config.settings import READING_PRESETS, HIGHLIGHT_COLORS
from ui.theme import palette_color, set_style
from config.i18n import t
from config.reading_appearance import ReadingAppearance
from services.document_service import DocumentOpenError
from services.reading_session import ReadingSession
from ui.appearance import AppearancePopover
from ui.fullscreen import FullscreenBar
from ui.footnote import FootnotePopup
from ui.components import (
    load_svg_icon, SelectionToolbar, NoteDialog,
    TtsPlayerBar, SearchOverlayBar, AnnotationCard
)
from workers.document_worker import PageRenderWorker, BookSearchWorker, PagePrefetchWorker
from workers.tts_worker import TtsSynthesizeWorker


class JumpToPageDialog(QDialog):
    def __init__(self, current: int, total: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.jump.title"))
        self.setFixedWidth(280)
        self.setObjectName("StyledDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        lbl = QLabel(t("dialog.jump.label", total=total))
        set_style(lbl, "color: #F8FAFC; font-size: 13px; font-weight: 500;")
        layout.addWidget(lbl)

        self.input_field = QLineEdit(str(current))
        self.input_field.setValidator(QIntValidator(1, total, self))
        self.input_field.setObjectName("SearchInput")
        self.input_field.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.input_field)
        self.input_field.setFocus()
        self.input_field.selectAll()

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_ok = QPushButton(t("dialog.jump.submit"))
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setDefault(True)
        btn_ok.setCursor(QCursor(Qt.PointingHandCursor))
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)

        layout.addLayout(btn_row)

    def get_page(self) -> int:
        try:
            return int(self.input_field.text())
        except ValueError:
            return 1


class PageSheetLabel(QLabel):
    link_clicked = Signal(object, QPoint)
    text_selected = Signal(object, int, list, str, QPoint)
    selection_cleared = Signal()
    pan_started = Signal(QPoint)
    pan_moved = Signal(QPoint)
    pan_ended = Signal()
    context_menu_requested = Signal(object, QPoint, object)

    DRAG_THRESHOLD_PX = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMouseTracking(True)

        self.page_num = 0
        self.zoom = 1.0
        self.words = []
        self.links = []
        self._pressed_link = None
        self.destination_mark = QFrame(self)
        self.destination_mark.setStyleSheet("background: rgba(247, 181, 43, 70); border-left: 3px solid #E99A18;")
        self.destination_mark.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.destination_mark.hide()
        self.highlights = []
        self.is_bookmarked = False
        self.tts_active_rects = []
        self.search_rects = []
        self.active_search_rects = []

        self._potential_select = False
        self._selecting = False
        self._panning = False
        self._press_pos = QPoint()
        self._anchor_word_idx = None
        self.selected_rects = []
        self.selected_text = ""

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.setGraphicsEffect(shadow)

    def set_page_data(self, pixmap: QPixmap, page_num: int, zoom: float,
                      words: list, highlights: list, is_bookmarked: bool):
        self.page_num = page_num
        self.zoom = zoom
        self._pressed_link = None
        self.destination_mark.hide()
        self.words = words or []
        self.highlights = highlights or []
        self.is_bookmarked = is_bookmarked
        self.tts_active_rects = []
        self.clear_selection(emit=False)

        if not pixmap.isNull():
            logical_size = pixmap.deviceIndependentSize().toSize()
            self.setFixedSize(logical_size)
        self.setPixmap(pixmap)
        self.update()

    def set_tts_highlight(self, rects: list):
        self.tts_active_rects = rects or []
        self.update()

    def set_search_highlights(self, all_rects: list, active_rects: list):
        self.search_rects = all_rects or []
        self.active_search_rects = active_rects or []
        self.update()

    def clear_selection(self, emit=True):
        self._potential_select = False
        self._selecting = False
        self._anchor_word_idx = None
        self.selected_rects = []
        self.selected_text = ""
        self.update()
        if emit:
            self.selection_cleared.emit()

    def _find_nearest_word(self, pdf_x: float, pdf_y: float, max_dist: float = 28.0):
        if not self.words:
            return None
        best_idx = None
        best_d2 = max_dist * max_dist
        for idx, w in enumerate(self.words):
            x0, y0, x1, y1 = w[0], w[1], w[2], w[3]
            dx = 0.0 if x0 <= pdf_x <= x1 else min(abs(pdf_x - x0), abs(pdf_x - x1))
            dy = 0.0 if y0 <= pdf_y <= y1 else min(abs(pdf_y - y0), abs(pdf_y - y1))
            d2 = dx * dx + dy * dy
            if d2 <= best_d2:
                best_d2 = d2
                best_idx = idx
        return best_idx

    def _build_selection_from_range(self, idx_a: int, idx_b: int):
        start_i = min(idx_a, idx_b)
        end_i = max(idx_a, idx_b)
        chosen = self.words[start_i:end_i + 1]
        if not chosen:
            self.selected_rects = []
            self.selected_text = ""
            return

        rects = []
        lines_text = []
        cur_line_words = []
        cur_rect = None
        prev_key = None

        for w in chosen:
            x0, y0, x1, y1, word_str, block_no, line_no = w[0], w[1], w[2], w[3], w[4], w[5], w[6]
            line_key = (block_no, line_no)
            if prev_key is None or line_key != prev_key:
                if cur_rect is not None:
                    rects.append(cur_rect)
                    lines_text.append(" ".join(cur_line_words))
                cur_rect = [x0, y0, x1, y1]
                cur_line_words = [word_str]
                prev_key = line_key
            else:
                cur_rect[0] = min(cur_rect[0], x0)
                cur_rect[1] = min(cur_rect[1], y0)
                cur_rect[2] = max(cur_rect[2], x1)
                cur_rect[3] = max(cur_rect[3], y1)
                cur_line_words.append(word_str)

        if cur_rect is not None:
            rects.append(cur_rect)
            lines_text.append(" ".join(cur_line_words))

        self.selected_rects = rects
        self.selected_text = "\n".join(lines_text)

    def _link_at(self, x, y):
        for link in self.links:
            l, top, r, bottom = link["rect"]
            if l - 1 <= x <= r + 1 and top - 1 <= y <= bottom + 1:
                return link
        return None

    def _hit_test_highlight(self, pdf_x: float, pdf_y: float):
        for hl in reversed(self.highlights):
            for r in hl.get("rects", []):
                if r[0] <= pdf_x <= r[2] and r[1] <= pdf_y <= r[3]:
                    return hl
        return None

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and self.words:
            pdf_x = event.position().x() / max(0.01, self.zoom)
            pdf_y = event.position().y() / max(0.01, self.zoom)
            idx = self._find_nearest_word(pdf_x, pdf_y, max_dist=8.0)
            if idx is not None:
                self._potential_select = False
                self._selecting = False
                self._anchor_word_idx = None
                self._build_selection_from_range(idx, idx)
                self.update()
                self.text_selected.emit(
                    self, self.page_num, self.selected_rects,
                    self.selected_text, event.globalPosition().toPoint()
                )
                return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
            pdf_x = event.position().x() / max(0.01, self.zoom)
            pdf_y = event.position().y() / max(0.01, self.zoom)
            self._pressed_link = self._link_at(pdf_x, pdf_y)
            word_idx = self._find_nearest_word(pdf_x, pdf_y, max_dist=8.0)

            self.clear_selection(emit=True)

            if word_idx is not None:
                self._potential_select = True
                self._selecting = False
                self._anchor_word_idx = word_idx
            else:
                self._potential_select = False
                self._selecting = False
                self._panning = True
                self.setCursor(Qt.ClosedHandCursor)
                self.pan_started.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pdf_x = event.position().x() / max(0.01, self.zoom)
        pdf_y = event.position().y() / max(0.01, self.zoom)

        if (event.buttons() & Qt.LeftButton) and self._potential_select and not self._selecting:
            if (event.position().toPoint() - self._press_pos).manhattanLength() >= self.DRAG_THRESHOLD_PX:
                self._selecting = True

        if self._selecting and self._anchor_word_idx is not None:
            cur_idx = self._find_nearest_word(pdf_x, pdf_y, max_dist=90.0)
            if cur_idx is not None:
                self._build_selection_from_range(self._anchor_word_idx, cur_idx)
                self.update()
            event.accept()
            return

        if self._panning:
            self.pan_moved.emit(event.globalPosition().toPoint())
            event.accept()
            return

        if self._link_at(pdf_x, pdf_y):
            self.setCursor(Qt.PointingHandCursor)
        elif self._find_nearest_word(pdf_x, pdf_y, max_dist=6.0) is not None:
            self.setCursor(Qt.IBeamCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            was_selecting = self._selecting
            self._potential_select = False
            self._selecting = False
            self._anchor_word_idx = None

            link, self._pressed_link = self._pressed_link, None
            if (link and not was_selecting
                    and (event.position().toPoint() - self._press_pos).manhattanLength() < self.DRAG_THRESHOLD_PX):
                if self._panning:
                    self._panning = False
                    self.pan_ended.emit()
                self.link_clicked.emit(link, event.globalPosition().toPoint())
                event.accept()
                return
            if was_selecting:
                if self.selected_text:
                    self.text_selected.emit(
                        self, self.page_num, self.selected_rects,
                        self.selected_text, event.globalPosition().toPoint()
                    )
                event.accept()
                return

            if self._panning:
                self._panning = False
                self.setCursor(Qt.ArrowCursor)
                self.pan_ended.emit()
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        pdf_x = event.pos().x() / max(0.01, self.zoom)
        pdf_y = event.pos().y() / max(0.01, self.zoom)
        hit_hl = self._hit_test_highlight(pdf_x, pdf_y)
        self.context_menu_requested.emit(self, event.globalPos(), hit_hl)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        for hl in self.highlights:
            base_color = QColor(hl.get("color", "#FACC15"))
            fill = QColor(base_color)
            fill.setAlpha(72)
            border = QColor(base_color)
            border.setAlpha(190)

            rects = hl.get("rects", [])
            for r in rects:
                qr = QRectF(
                    r[0] * self.zoom,
                    r[1] * self.zoom,
                    (r[2] - r[0]) * self.zoom,
                    (r[3] - r[1]) * self.zoom
                )
                painter.fillRect(qr, fill)
                painter.setPen(QPen(border, 1.4))
                painter.drawLine(qr.bottomLeft(), qr.bottomRight())

            if hl.get("note") and rects:
                last_r = rects[-1]
                bx = last_r[2] * self.zoom + 2
                by = last_r[1] * self.zoom - 4
                painter.setBrush(QBrush(base_color))
                painter.setPen(QPen(QColor("#090A0F"), 1.2))
                painter.drawEllipse(QRectF(bx, by, 9, 9))

        if self.search_rects:
            s_fill = QColor(250, 204, 21, 70)
            s_border = QColor(250, 204, 21, 170)
            for r in self.search_rects:
                qr = QRectF(
                    r[0] * self.zoom - 1.0,
                    r[1] * self.zoom - 1.0,
                    (r[2] - r[0]) * self.zoom + 2.0,
                    (r[3] - r[1]) * self.zoom + 2.0
                )
                painter.setBrush(QBrush(s_fill))
                painter.setPen(QPen(s_border, 1.0))
                painter.drawRoundedRect(qr, 2.5, 2.5)

        if self.active_search_rects:
            act_fill = QColor(249, 115, 22, 125)
            act_border = QColor(251, 146, 60, 245)
            for r in self.active_search_rects:
                qr = QRectF(
                    r[0] * self.zoom - 2.0,
                    r[1] * self.zoom - 1.5,
                    (r[2] - r[0]) * self.zoom + 4.0,
                    (r[3] - r[1]) * self.zoom + 3.0
                )
                painter.setBrush(QBrush(act_fill))
                painter.setPen(QPen(act_border, 1.6))
                painter.drawRoundedRect(qr, 3.0, 3.0)

        if self.tts_active_rects:
            tts_fill = QColor(56, 189, 248, 95)
            tts_border = QColor(56, 189, 248, 220)
            for r in self.tts_active_rects:
                qr = QRectF(
                    r[0] * self.zoom - 1.5,
                    r[1] * self.zoom - 1.0,
                    (r[2] - r[0]) * self.zoom + 3.0,
                    (r[3] - r[1]) * self.zoom + 2.0
                )
                painter.setBrush(QBrush(tts_fill))
                painter.setPen(QPen(tts_border, 1.3))
                painter.drawRoundedRect(qr, 3.0, 3.0)

        if self.selected_rects:
            sel_fill = QColor(59, 130, 246, 85)
            sel_border = QColor(96, 165, 250, 180)
            for r in self.selected_rects:
                qr = QRectF(
                    r[0] * self.zoom,
                    r[1] * self.zoom,
                    (r[2] - r[0]) * self.zoom,
                    (r[3] - r[1]) * self.zoom
                )
                painter.fillRect(qr, sel_fill)
                painter.setPen(QPen(sel_border, 1.0))
                painter.drawRect(qr)

        if self.is_bookmarked:
            rx = self.width() - 34
            ribbon = QPolygonF([
                QPointF(rx, 0),
                QPointF(rx + 20, 0),
                QPointF(rx + 20, 32),
                QPointF(rx + 10, 24),
                QPointF(rx, 32),
            ])
            painter.setBrush(QBrush(QColor("#EF4444")))
            painter.setPen(Qt.NoPen)
            painter.drawPolygon(ribbon)

        painter.end()


class ReaderCanvas(QScrollArea):
    ctrl_wheel = Signal(int)
    edge_wheel = Signal(int)
    canvas_clicked = Signal()
    canvas_context_menu = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMouseTracking(True)
        self._dragging = False
        self._last_global_pos = QPoint()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.ControlModifier:
            if delta != 0:
                self.ctrl_wheel.emit(1 if delta > 0 else -1)
            event.accept()
            return

        if delta != 0:
            vbar = self.verticalScrollBar()
            fits_vertically = (vbar.maximum() <= 2)
            at_bottom = (delta < 0 and vbar.value() >= vbar.maximum() - 2)
            at_top = (delta > 0 and vbar.value() <= vbar.minimum() + 2)
            if fits_vertically or at_bottom or at_top:
                self.edge_wheel.emit(1 if delta < 0 else -1)
                event.accept()
                return

        super().wheelEvent(event)

    def start_pan(self, global_pos: QPoint):
        self._dragging = True
        self._last_global_pos = global_pos
        self.setCursor(Qt.ClosedHandCursor)

    def move_pan(self, global_pos: QPoint):
        if self._dragging:
            diff = global_pos - self._last_global_pos
            self._last_global_pos = global_pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - diff.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - diff.y())

    def end_pan(self):
        self._dragging = False
        self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.canvas_clicked.emit()
            self.start_pan(event.globalPosition().toPoint())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.move_pan(event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.end_pan()
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        self.canvas_context_menu.emit(event.globalPos())


class ChapterSegmentedScrubber(QFrame):
    jump_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(12)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))

        self.total_pages = 1
        self.current_page = 0
        self.flat_toc = []
        self.bookmarks = set()
        self.highlight_pages = {}

        self._hover_x = -1
        self._segments = []

    def update_data(self, total: int, current: int, toc: list, bms: set, hls: dict):
        self.total_pages = max(1, total)
        self.current_page = current
        self.flat_toc = toc
        self.bookmarks = bms
        self.highlight_pages = hls

        self._segments = []
        if not self.flat_toc:
            self._segments.append((0.0, 1.0, 0, self.total_pages, t("reader.reading_now")))
        else:
            for i, (p0, title) in enumerate(self.flat_toc):
                start_p = p0
                end_p = self.flat_toc[i + 1][0] if i + 1 < len(self.flat_toc) else self.total_pages
                if end_p <= start_p:
                    end_p = self.total_pages

                start_r = start_p / self.total_pages
                end_r = end_p / self.total_pages
                self._segments.append((start_r, end_r, start_p, end_p, title))

        self.update()

    def _page_from_x(self, x: float) -> int:
        ratio = max(0.0, min(1.0, x / max(1, self.width())))
        return min(self.total_pages - 1, int(ratio * self.total_pages))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            target_page = self._page_from_x(event.position().x())
            self.jump_requested.emit(target_page)

    def mouseMoveEvent(self, event):
        self._hover_x = event.position().x()
        target_page = self._page_from_x(self._hover_x)

        if event.buttons() & Qt.LeftButton:
            self.jump_requested.emit(target_page)

        chap_title = ""
        for (sr, er, sp, ep, t_str) in self._segments:
            if sp <= target_page < ep:
                chap_title = t_str
                break

        tip = t("reader.slider_tooltip", page=target_page + 1, total=self.total_pages, chapter=chap_title).strip()
        QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        self.update()

    def leaveEvent(self, event):
        self._hover_x = -1
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        base_fill = QColor(255, 255, 255, 14)
        hover_fill = QColor(255, 255, 255, 26)
        gap = 3.0

        for (sr, er, sp, ep, _) in self._segments:
            sx = int(sr * w)
            ex = int(er * w)
            sw = max(2, ex - sx - int(gap))
            seg_rect = QRectF(sx, 0, sw, h)
            is_hover = (self._hover_x >= 0 and sx <= self._hover_x <= ex)
            painter.fillRect(seg_rect, hover_fill if is_hover else base_fill)

        prog_r = (self.current_page + 1) / self.total_pages
        px = int(prog_r * w)

        painter.setClipRect(0, 0, px, h)
        for (sr, er, sp, ep, _) in self._segments:
            sx = int(sr * w)
            ex = int(er * w)
            sw = max(2, ex - sx - int(gap))
            painter.fillRect(QRectF(sx, 0, sw, h), QColor(palette_color("action")))
        painter.setClipping(False)

        for bp in self.bookmarks:
            bx = int((bp / self.total_pages) * w)
            painter.fillRect(QRectF(bx, 0, 3, h), QColor("#EF4444"))

        for hp, colors in self.highlight_pages.items():
            hx = int((hp / self.total_pages) * w)
            dom_col = colors[0] if colors else "#FACC15"
            painter.fillRect(QRectF(hx, h - 3, 4, 3), QColor(dom_col))

        pw = 4
        poly = QPolygonF([
            QPointF(px - pw, h),
            QPointF(px + pw, h),
            QPointF(px, h - pw * 1.5)
        ])
        painter.setBrush(QBrush(QColor("#F8FAFC")))
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(poly)
        painter.end()


class ReaderView(QWidget):
    back_to_library = Signal()
    toggle_fullscreen = Signal()

    def __init__(self, settings, pdf_service, render_service, cache_service, tts_service):
        super().__init__()
        self.settings = settings
        self.appearance = ReadingAppearance(settings)
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service
        self.tts_service = tts_service

        self.thread_pool = QThreadPool.globalInstance()
        self.current_path = ""
        self._epub_anchor = None
        self._anchor_page = None
        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.timeout.connect(self._reflow_epub)
        self.full_book_title = ""
        self.current_page = 0
        self._last_saved_position = None
        self._previous_location = None
        self._restore_scroll = None
        self.render_request_id = 0
        self.is_fullscreen = False
        self._fullscreen_scroll = None
        self._active_selection = None

        self._reading_session = None
        self._reading_timer = QTimer(self)
        self._reading_timer.setInterval(30_000)
        self._reading_timer.timeout.connect(self._flush_reading_session)
        QApplication.instance().applicationStateChanged.connect(self._sync_reading_activity)

        self._flat_toc_nodes = []
        self._flat_toc_data = []
        self._last_wheel_turn_ts = 0.0

        self._search_query = ""
        self._search_matches = []
        self._search_idx = -1
        self._saved_search_origin = False
        self._search_request_id = 0
        self._active_search_worker = None
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(180)
        self._search_debounce.timeout.connect(self._execute_book_search)

        self._fs_hud_timer = QTimer(self)
        self._fs_hud_timer.setSingleShot(True)
        self._fs_hud_timer.setInterval(2500)
        self._fs_hud_timer.timeout.connect(self._hide_fullscreen_hud)

        self._active_prefetch_workers = []

        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(1.0)
        self.media_player = QMediaPlayer(self)
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.positionChanged.connect(self._on_tts_position_changed)
        self.media_player.mediaStatusChanged.connect(self._on_tts_media_status)
        self.media_player.playbackStateChanged.connect(self._on_tts_playback_state)

        self.tts_active = False
        self.tts_request_id = 0
        self.tts_reading_page = 0
        self.tts_is_selection = False
        self.tts_mapped_cues = []
        self.tts_last_cue_idx = -1
        self.tts_prefetch_cache = {}

        self._build_ui()
        self._apply_reading_surface()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Reader toolbar ---
        self.top_bar = QFrame()
        self.top_bar.setObjectName("ReaderTopBar")
        self.top_bar.setFixedHeight(50)
        set_style(self.top_bar, """
            QFrame#ReaderTopBar {
                background: transparent;
                border: none;
            }
        """)

        tb = QHBoxLayout(self.top_bar)
        tb.setContentsMargins(18, 0, 18, 0)
        tb.setSpacing(6)

        btn_qss = """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 6px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.06);
            }
            QPushButton:checked {
                background: rgba(59, 130, 246, 0.15);
            }
        """

        self.btn_back = QPushButton()
        self.btn_back.setIcon(load_svg_icon("chevron-left", "#A1A1AA", 18))
        self.btn_back.setFixedSize(36, 36)
        self.btn_back.setToolTip(t("reader.back"))
        self.btn_back.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_back, btn_qss)
        self.btn_back.clicked.connect(self.close_book)

        self.btn_toc = QPushButton()
        self.btn_toc.setIcon(load_svg_icon("list", "#A1A1AA", 18))
        self.btn_toc.setFixedSize(36, 36)
        self.btn_toc.setToolTip(t("reader.toc_tooltip"))
        self.btn_toc.setCheckable(True)
        self.btn_toc.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_toc, btn_qss)
        self.btn_toc.clicked.connect(self._toggle_toc)

        title_wrap = QWidget()
        title_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tw_layout = QVBoxLayout(title_wrap)
        tw_layout.setContentsMargins(0, 0, 0, 0)
        tw_layout.setSpacing(0)
        tw_layout.setAlignment(Qt.AlignCenter)

        self.lbl_book_title = QLabel("")
        self.lbl_book_title.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_book_title, "font-family: @editorial; font-size: 17px; font-weight: 600; color: #F1F5F9;")

        self.lbl_chapter_pill = QLabel("")
        self.lbl_chapter_pill.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_chapter_pill, "font-size: 11.5px; color: #94A3B8; font-weight: 500;")

        tw_layout.addWidget(self.lbl_book_title)
        tw_layout.addWidget(self.lbl_chapter_pill)

        self.btn_search = QPushButton()
        self.btn_search.setIcon(load_svg_icon("search", "#A1A1AA", 17))
        self.btn_search.setFixedSize(36, 36)
        self.btn_search.setToolTip(t("reader.search_tooltip"))
        self.btn_search.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_search, btn_qss)
        self.btn_search.clicked.connect(self.open_book_search)

        self.btn_bookmark = QPushButton()
        self.btn_bookmark.setIcon(load_svg_icon("bookmark", "#A1A1AA", 17))
        self.btn_bookmark.setFixedSize(36, 36)
        self.btn_bookmark.setToolTip(t("reader.bookmark_add"))
        self.btn_bookmark.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_bookmark, btn_qss)
        self.btn_bookmark.clicked.connect(self.toggle_current_bookmark)

        self.btn_fav = QPushButton()
        self.btn_fav.setIcon(load_svg_icon("star", "#A1A1AA", 17))
        self.btn_fav.setFixedSize(36, 36)
        self.btn_fav.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_fav, btn_qss)
        self.btn_fav.clicked.connect(self._toggle_current_favorite)

        self.btn_tts = QPushButton()
        self.btn_tts.setIcon(load_svg_icon("headphones", "#A1A1AA", 17))
        self.btn_tts.setFixedSize(36, 36)
        self.btn_tts.setToolTip(t("reader.listen_tooltip"))
        self.btn_tts.setCheckable(True)
        self.btn_tts.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_tts, btn_qss)
        self.btn_tts.clicked.connect(self.toggle_tts)

        self.btn_dual = QPushButton()
        self.btn_dual.setIcon(load_svg_icon("columns", "#A1A1AA", 17))
        self.btn_dual.setFixedSize(36, 36)
        self.btn_dual.setToolTip(t("reader.dual_tooltip"))
        self.btn_dual.setCheckable(True)
        self.btn_dual.setChecked(self.appearance.get("dual_page", False))
        self.btn_dual.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_dual, btn_qss)
        self.btn_dual.clicked.connect(self._toggle_dual_page)

        self.btn_appearance = QPushButton()
        self.btn_appearance.setIcon(load_svg_icon("sliders", "#A1A1AA", 17))
        self.btn_appearance.setFixedSize(36, 36)
        self.btn_appearance.setToolTip(t("reader.appearance_tooltip"))
        self.btn_appearance.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_appearance, btn_qss)
        self.btn_appearance.clicked.connect(self._open_appearance_popover)

        self.btn_fs = QPushButton()
        self.btn_fs.setIcon(load_svg_icon("maximize", "#A1A1AA", 17))
        self.btn_fs.setFixedSize(36, 36)
        self.btn_fs.setToolTip(t("reader.fullscreen_tooltip"))
        self.btn_fs.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_fs, btn_qss)
        self.btn_fs.clicked.connect(self.toggle_fullscreen.emit)

        self.btn_more = QPushButton()
        self.btn_more.setIcon(load_svg_icon("more"))
        self.btn_more.setObjectName("ReaderMore")
        self.btn_more.setFixedSize(36, 36)
        self.btn_more.setAccessibleName(t("reader.more"))
        self.btn_more.setToolTip(t("reader.more"))
        self._overflow_tools = (
            (self.btn_fav, "card.fav_add"),
            (self.btn_tts, "reader.listen_tooltip"),
            (self.btn_dual, "reader.dual_tooltip"),
            (self.btn_fs, "reader.fullscreen_tooltip"),
        )
        self._overflow_menu = QMenu(self.btn_more)
        self._overflow_menu.aboutToShow.connect(self._refresh_overflow_menu)
        self.btn_more.setMenu(self._overflow_menu)
        tb.addWidget(self.btn_back)
        tb.addWidget(self.btn_toc)
        tb.addStretch()
        tb.addWidget(title_wrap)
        tb.addStretch()
        tb.addWidget(self.btn_search)
        tb.addWidget(self.btn_bookmark)
        tb.addWidget(self.btn_fav)
        tb.addWidget(self.btn_tts)
        tb.addWidget(self.btn_dual)
        tb.addWidget(self.btn_appearance)
        tb.addWidget(self.btn_fs)
        tb.addWidget(self.btn_more)
        self.btn_more.hide()

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Side drawer
        self.toc_drawer = QFrame()
        self.toc_drawer.setObjectName("TocDrawer")
        self.toc_drawer.setFixedWidth(308)
        self.toc_drawer.hide()
        toc_layout = QVBoxLayout(self.toc_drawer)
        toc_layout.setContentsMargins(10, 12, 10, 12)
        toc_layout.setSpacing(8)

        self.side_tabs = QTabWidget()
        self.side_tabs.setObjectName("DrawerTabs")

        self.toc_tree = QTreeWidget()
        self.toc_tree.setHeaderHidden(True)
        self.toc_tree.setObjectName("TocTree")
        self.toc_tree.itemClicked.connect(self._on_toc_clicked)

        self.bookmarks_list = QListWidget()
        self.bookmarks_list.setObjectName("DrawerList")
        self.bookmarks_list.itemClicked.connect(self._on_bookmark_item_clicked)

        self.notes_list = QListWidget()
        self.notes_list.setObjectName("DrawerList")
        self.notes_list.setSpacing(6)
        self.notes_list.setSelectionMode(QListWidget.NoSelection)
        set_style(self.notes_list, "QListWidget#DrawerList::item { padding: 0px; background: transparent; }")

        self.side_tabs.addTab(self.toc_tree, t("drawer.tab.toc"))
        self.side_tabs.addTab(self.bookmarks_list, t("drawer.tab.bookmarks", count=0))
        self.side_tabs.addTab(self.notes_list, t("drawer.tab.notes", count=0))
        toc_layout.addWidget(self.side_tabs)

        # Reading canvas
        self.canvas_wrapper = QWidget()
        self.canvas_wrapper.setMouseTracking(True)
        cw_layout = QVBoxLayout(self.canvas_wrapper)
        cw_layout.setContentsMargins(0, 0, 0, 0)
        cw_layout.setSpacing(0)

        self.canvas = ReaderCanvas()
        self.canvas.ctrl_wheel.connect(lambda d: self.step_zoom(d * 0.05))
        self.canvas.edge_wheel.connect(self._on_canvas_edge_wheel)
        self.canvas.canvas_clicked.connect(self._clear_all_selections)
        self.canvas.canvas_context_menu.connect(
            lambda pos: self._show_reader_context_menu(self.lbl_left_page, pos, None)
        )

        self.page_stage = QWidget()
        self.page_stage.setMouseTracking(True)
        stage_layout = QHBoxLayout(self.page_stage)
        stage_layout.setContentsMargins(20, 20, 20, 20)
        stage_layout.setSpacing(20)
        stage_layout.setAlignment(Qt.AlignCenter)

        self.lbl_left_page = self._create_sheet_label()
        self.lbl_right_page = self._create_sheet_label()
        self.lbl_right_page.hide()

        stage_layout.addWidget(self.lbl_left_page)
        stage_layout.addWidget(self.lbl_right_page)
        self.canvas.setWidget(self.page_stage)
        cw_layout.addWidget(self.canvas)

        self._mouse_tracking_widgets = (
            self.canvas_wrapper, self.canvas.viewport(), self.page_stage,
            self.lbl_left_page, self.lbl_right_page,
        )

        self.search_overlay = SearchOverlayBar(self.canvas_wrapper)
        self.search_overlay.query_changed.connect(self._on_book_search_query_changed)
        self.search_overlay.next_clicked.connect(self._next_search_match)
        self.search_overlay.prev_clicked.connect(self._prev_search_match)
        self.search_overlay.closed.connect(self._on_book_search_closed)

        self.selection_toolbar = SelectionToolbar(self.canvas_wrapper)
        self.selection_toolbar.listen_clicked.connect(self._read_active_selection)
        self.selection_toolbar.copy_clicked.connect(self.copy_selected_text)
        self.selection_toolbar.highlight_clicked.connect(self._highlight_active_selection)
        self.selection_toolbar.note_clicked.connect(self._add_note_to_active_selection)

        self.btn_float_prev = QPushButton(self.canvas_wrapper)
        self.btn_float_prev.setIcon(load_svg_icon("chevron-left", "#F8FAFC", 18))
        self.btn_float_prev.setFixedSize(42, 42)
        self.btn_float_prev.setFocusPolicy(Qt.NoFocus)
        self.btn_float_prev.setObjectName("ReaderPageArrow")
        self.btn_float_prev.setToolTip(t("reader.nav_prev"))
        self.btn_float_prev.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_float_prev.clicked.connect(self.prev_page)
        self.btn_float_prev.hide()

        self.btn_float_next = QPushButton(self.canvas_wrapper)
        self.btn_float_next.setIcon(load_svg_icon("chevron-right", "#F8FAFC", 18))
        self.btn_float_next.setFixedSize(42, 42)
        self.btn_float_next.setFocusPolicy(Qt.NoFocus)
        self.btn_float_next.setObjectName("ReaderPageArrow")
        self.btn_float_next.setToolTip(t("reader.nav_next"))
        self.btn_float_next.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_float_next.clicked.connect(self.next_page)
        self.btn_float_next.hide()

        self.fs_bar = FullscreenBar(self.canvas_wrapper)
        self.fs_bar.contents.clicked.connect(self.btn_toc.click)
        self.fs_bar.search.clicked.connect(self.open_book_search)
        self.fs_bar.bookmark.clicked.connect(self.toggle_current_bookmark)
        self.fs_bar.listen.clicked.connect(self.toggle_tts)
        self.fs_bar.appearance.clicked.connect(self._open_appearance_popover)
        self.fs_bar.previous.clicked.connect(self.prev_page)
        self.fs_bar.next.clicked.connect(self.next_page)
        self.fs_bar.page.clicked.connect(self._open_jump_dialog)
        self.fs_bar.seek.connect(self._seek_fullscreen)
        self.btn_exit_fs = self.fs_bar.exit
        self.btn_exit_fs.clicked.connect(self.toggle_fullscreen.emit)
        for source, target in ((self.btn_toc, self.fs_bar.contents), (self.btn_tts, self.fs_bar.listen)):
            target.setCheckable(True)
            source.toggled.connect(target.setChecked)

        body.addWidget(self.toc_drawer)
        body.addWidget(self.canvas_wrapper, 1)

        self.tts_bar = TtsPlayerBar(self.settings, self)
        self.tts_bar.play_pause_clicked.connect(self._on_tts_play_pause)
        self.tts_bar.stop_clicked.connect(self.stop_tts)
        self.tts_bar.voice_changed.connect(self._on_tts_voice_changed)
        self.tts_bar.speed_changed.connect(self._on_tts_speed_changed)
        self.tts_bar.auto_next_toggled.connect(lambda v: self.settings.set("tts_auto_next", v))
        self.tts_bar.word_track_toggled.connect(self._on_tts_word_track_toggled)

        # --- Chapter scrubber ---
        self.bottom_bar_wrap = QFrame()
        self.bottom_bar_wrap.setObjectName("ReaderBottomBar")
        self.bottom_bar_wrap.setFixedHeight(50)
        set_style(self.bottom_bar_wrap, """
            QFrame#ReaderBottomBar {
                background: transparent;
                border: none;
            }
        """)

        bb = QHBoxLayout(self.bottom_bar_wrap)
        bb.setContentsMargins(22, 0, 22, 0)
        bb.setSpacing(14)

        self.chapter_scrubber = ChapterSegmentedScrubber(self)
        self.chapter_scrubber.jump_requested.connect(self.jump_to_page)

        self.btn_jump_page = QPushButton()
        self.btn_jump_page.setCursor(QCursor(Qt.PointingHandCursor))
        set_style(self.btn_jump_page, """
            QPushButton {
                background-color: transparent;
                color: #94A3B8;
                font-size: 12.5px;
                font-weight: 600;
                padding: 4px 8px;
                border: 1px solid transparent;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: rgba(255,255,255,0.06);
                color: #F8FAFC;
                border: 1px solid rgba(255,255,255,0.1);
            }
        """)
        self.btn_jump_page.clicked.connect(self._open_jump_dialog)
        self.btn_previous_location = QPushButton()
        self.btn_previous_location.setIcon(load_svg_icon("rotate-ccw", "#E4E6EB", 16))
        self.btn_previous_location.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_previous_location.clicked.connect(self.return_to_previous_location)
        self.btn_previous_location.setEnabled(False)
        self._translate_previous_location()

        bb.addWidget(self.chapter_scrubber, 1, Qt.AlignVCenter)
        bb.addWidget(self.btn_previous_location)
        bb.addWidget(self.btn_jump_page)

        root.addWidget(self.top_bar)
        root.addLayout(body, 1)
        root.addWidget(self.tts_bar)
        root.addWidget(self.bottom_bar_wrap)

        self._link_destination = None
        self.footnote = FootnotePopup(self)
        self.footnote.follow.connect(self._follow_link)
        self.popover = AppearancePopover(self.appearance, self)
        self.popover.theme_changed.connect(self._on_theme_changed)
        self.popover.layout_changed.connect(self._on_layout_changed)
        self.popover.cover_page_changed.connect(self._on_cover_page_changed)
        self.popover.preserve_images_changed.connect(self._on_preserve_images_changed)
        self.popover.fit_mode_changed.connect(self._on_fit_mode_changed)
        self.popover.zoom_step.connect(self.step_zoom)
        self.popover.margins_changed.connect(self._on_epub_margins_changed)
        self.popover.typography_changed.connect(self._on_typography_changed)
        self.popover.width_changed.connect(self._on_width_changed)
        self.popover.scale_changed.connect(self._set_scale)
        self.popover.scope_changed.connect(self._change_appearance_scope)
        self._name_reader_tools()

    def _name_reader_tools(self):
        for button in (
            self.btn_back, self.btn_toc, self.btn_search, self.btn_tts,
            self.btn_dual, self.btn_appearance, self.btn_fs, self.btn_exit_fs,
            self.btn_float_prev, self.btn_float_next,
        ):
            button.setAccessibleName(button.toolTip())

    def retranslate_ui(self):
        self.btn_more.setAccessibleName(t("reader.more"))
        self.btn_more.setToolTip(t("reader.more"))
        self._translate_previous_location()
        self.btn_back.setToolTip(t("reader.back"))
        self.btn_toc.setToolTip(t("reader.toc_tooltip"))
        self.btn_search.setToolTip(t("reader.search_tooltip"))
        self.btn_tts.setToolTip(t("reader.listen_tooltip"))
        self.btn_dual.setToolTip(t("reader.dual_tooltip"))
        self.btn_appearance.setToolTip(t("reader.appearance_tooltip"))
        self.btn_fs.setToolTip(t("reader.fullscreen_tooltip"))
        self.fs_bar.retranslate_ui()
        self.btn_float_prev.setToolTip(t("reader.nav_prev"))
        self.btn_float_next.setToolTip(t("reader.nav_next"))
        self._name_reader_tools()
        self.side_tabs.setTabText(0, t("drawer.tab.toc"))
        self.search_overlay.retranslate_ui()
        self.selection_toolbar.retranslate_ui()
        self.popover.retranslate_ui()
        self.tts_bar.retranslate_ui()
        self._sync_bookmark_button()
        self._sync_favorite_button()
        self._refresh_page_overlays()
        self._refresh_annotations_drawer()

    def _open_jump_dialog(self):
        total = self.pdf_service.page_count
        if total <= 1:
            return
        dlg = JumpToPageDialog(self.current_page + 1, total, self)
        if dlg.exec():
            p = dlg.get_page()
            self.jump_to_page(p - 1)

    # =========================================================================
    # Mouse handling, floating arrows, and fullscreen overlay
    # =========================================================================
    def eventFilter(self, watched, event):
        etype = event.type()
        tracks_mouse = watched in self._mouse_tracking_widgets
        is_input = etype in (QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.Wheel)
        if self._reading_session and (
            etype == QEvent.Shortcut
            or (tracks_mouse and etype == QEvent.MouseMove)
            or (is_input and isinstance(watched, QWidget)
                and (watched is self or self.isAncestorOf(watched)))
        ):
            self._reading_session.record_input(time.monotonic())
        if tracks_mouse and etype == QEvent.MouseMove and not event.buttons():
            local_pos = self.canvas_wrapper.mapFromGlobal(event.globalPosition().toPoint())
            self._handle_canvas_mouse_move(local_pos)
        elif self.is_fullscreen and tracks_mouse and etype == QEvent.MouseButtonPress:
            self.fs_bar.hide()
        elif etype == QEvent.Resize and watched == self.canvas_wrapper:
            self._position_floating_overlays()
        elif etype == QEvent.Leave and watched == self.canvas_wrapper:
            self.btn_float_prev.hide()
            self.btn_float_next.hide()
        return super().eventFilter(watched, event)

    def _handle_canvas_mouse_move(self, local_pos: QPoint):
        if self.is_fullscreen:
            if local_pos.y() >= self.canvas_wrapper.height() - self.fs_bar.height() - 36:
                self._reveal_fullscreen_hud()
            if abs(local_pos.y() - self.canvas_wrapper.height() // 2) > 88:
                self.btn_float_prev.hide()
                self.btn_float_next.hide()
                return

        total = self.pdf_service.page_count
        if total <= 1:
            self.btn_float_prev.hide()
            self.btn_float_next.hide()
            return

        w = self.canvas_wrapper.width()
        sb_w = self.canvas.verticalScrollBar().width() if self.canvas.verticalScrollBar().isVisible() else 0
        edge_zone = 96

        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)
        step = 2 if (is_dual and not (is_cover_single and self.current_page == 0)) else 1

        can_prev = self.current_page > 0
        can_next = (self.current_page + step) < total

        show_prev = can_prev and (0 <= local_pos.x() <= edge_zone)
        show_next = can_next and ((w - sb_w - edge_zone) <= local_pos.x() <= (w - sb_w))

        self.btn_float_prev.setVisible(show_prev)
        if show_prev:
            self.btn_float_prev.raise_()

        self.btn_float_next.setVisible(show_next)
        if show_next:
            self.btn_float_next.raise_()
        if self.is_fullscreen and (show_next or show_prev):
            self._fs_hud_timer.start()

    def _position_floating_overlays(self):
        w = self.canvas_wrapper.width()
        h = self.canvas_wrapper.height()
        sb_w = self.canvas.verticalScrollBar().width() if self.canvas.verticalScrollBar().isVisible() else 0
        right_margin = 16 + sb_w

        mid_y = max(24, (h - self.btn_float_prev.height()) // 2)
        self.btn_float_prev.move(16, mid_y)
        self.btn_float_next.move(max(16, w - right_margin - self.btn_float_next.width()), mid_y)

        if self.is_fullscreen:
            sb_h = self.canvas.horizontalScrollBar().height() if self.canvas.horizontalScrollBar().isVisible() else 0
            self.fs_bar.place(w - sb_w, h - sb_h)
            self.fs_bar.raise_()

        if self.search_overlay.isVisible():
            self.search_overlay.adjustSize()
            sx = max(12, w - right_margin - self.search_overlay.width())
            self.search_overlay.move(sx, 16)
            self.search_overlay.raise_()

    def _reveal_fullscreen_hud(self):
        if not self.is_fullscreen:
            return
        if self.fs_bar.isHidden():
            self._position_floating_overlays()
            self.fs_bar.show()
        self._fs_hud_timer.start()

    def toggle_fullscreen_controls(self):
        if not self.is_fullscreen:
            return
        if self.fs_bar.isVisible() and self.fs_bar.isAncestorOf(QApplication.focusWidget()):
            self.fs_bar.hide()
            self.canvas.setFocus()
        else:
            self._reveal_fullscreen_hud()
            target = self.fs_bar.page if self.fs_bar.page.isEnabled() else self.fs_bar.contents
            target.setFocus(Qt.ShortcutFocusReason)

    def _hide_fullscreen_hud(self):
        if not self.is_fullscreen:
            return
        for arrow in (self.btn_float_prev, self.btn_float_next):
            if not arrow.underMouse():
                arrow.hide()
        if (self.fs_bar.underMouse() or self.fs_bar.slider.isSliderDown()
                or self.fs_bar.isAncestorOf(QApplication.focusWidget())
                or self.popover.isVisible() or self.btn_float_prev.underMouse()
                or self.btn_float_next.underMouse()):
            self._fs_hud_timer.start()
            return
        self.fs_bar.hide()

    def _seek_fullscreen(self, page):
        if self._spread_start(page) == self.current_page:
            # Keep the slider aligned with the left page of a spread.
            self._sync_fullscreen_position()
        else:
            self.jump_to_page(page)

    def _sync_fullscreen_position(self):
        total = self.pdf_service.page_count
        if not total:
            return
        dual = self.appearance.get("dual_page")
        cover = self.appearance.get("dual_cover_page") and self.current_page == 0
        step = 2 if dual and not cover else 1
        epub = self.pdf_service.epub
        progress = ((self._reference_page + 1) / epub.total if epub
                    else min(self.current_page + step, total) / total)
        percent = int(progress * 100)
        self.fs_bar.set_position(self.current_page, total, percent, step)

    def _on_canvas_edge_wheel(self, direction: int):
        if self._active_selection is not None:
            return
        now = time.monotonic()
        if (now - self._last_wheel_turn_ts) < 0.24:
            return
        self._last_wheel_turn_ts = now
        if direction > 0:
            self.next_page()
        else:
            self.prev_page()

    # =========================================================================
    # Asynchronous in-book search (Ctrl+F)
    # =========================================================================
    def _cancel_active_search_worker(self):
        self._search_request_id += 1
        if self._active_search_worker is not None:
            self._active_search_worker.cancel()
            self._active_search_worker = None

    def open_book_search(self):
        if self.pdf_service.page_count == 0:
            return
        if self.is_fullscreen:
            self.fs_bar.hide()
        self.search_overlay.open_and_focus()
        self._position_floating_overlays()

    def close_book_search_if_open(self) -> bool:
        if self.search_overlay.isVisible():
            self.search_overlay._handle_close()
            return True
        return False

    def _on_book_search_query_changed(self, text: str):
        self._search_query = text.strip()
        self._search_debounce.start()

    def _execute_book_search(self):
        self._cancel_active_search_worker()
        q = self._search_query
        if not q or not self.current_path:
            self._search_matches = []
            self._search_idx = -1
            self.search_overlay.set_match_status(0, 0, has_query=False)
            self._apply_search_highlights_to_sheets()
            return

        req_id = self._search_request_id
        worker = BookSearchWorker(req_id, self.pdf_service, self.current_path, q)
        worker.signals.finished.connect(self._on_book_search_finished)
        self._active_search_worker = worker
        self.thread_pool.start(worker)

    def _on_book_search_finished(self, req_id: int, query: str, matches: list):
        if req_id != self._search_request_id or query != self._search_query or not self.search_overlay.isVisible():
            return

        self._active_search_worker = None
        self._search_matches = matches or []
        total = len(self._search_matches)
        if total == 0:
            self._search_idx = -1
            self.search_overlay.set_match_status(0, 0, has_query=True)
            self._apply_search_highlights_to_sheets()
            return

        chosen_idx = 0
        for idx, m in enumerate(self._search_matches):
            if m["page"] >= self.current_page:
                chosen_idx = idx
                break

        self._go_to_search_match(chosen_idx)

    def _next_search_match(self):
        if not self._search_matches:
            return
        nxt = (self._search_idx + 1) % len(self._search_matches)
        self._go_to_search_match(nxt)

    def _prev_search_match(self):
        if not self._search_matches:
            return
        prv = (self._search_idx - 1) % len(self._search_matches)
        self._go_to_search_match(prv)

    def _go_to_search_match(self, idx: int):
        if not (0 <= idx < len(self._search_matches)):
            return
        self._search_idx = idx
        match = self._search_matches[idx]
        self.search_overlay.set_match_status(idx + 1, len(self._search_matches), has_query=True)

        if not self._saved_search_origin:
            self._remember_location()
            self._saved_search_origin = True
        target_page = match["page"]
        if self._sheet_for_page(target_page) is None:
            self.jump_to_page(target_page, remember=False)
        else:
            self._apply_search_highlights_to_sheets()

    def _on_book_search_closed(self):
        self._search_debounce.stop()
        self._cancel_active_search_worker()
        self._search_query = ""
        self._search_matches = []
        self._search_idx = -1
        self._saved_search_origin = False
        self._apply_search_highlights_to_sheets()
        self.canvas.setFocus()

    def _apply_search_highlights_to_sheets(self):
        active_match = (
            self._search_matches[self._search_idx]
            if 0 <= self._search_idx < len(self._search_matches)
            else None
        )

        for sheet in (self.lbl_left_page, self.lbl_right_page):
            if sheet == self.lbl_right_page and not sheet.isVisible():
                sheet.set_search_highlights([], [])
                continue
            p = sheet.page_num
            all_r = [r for m in self._search_matches if m["page"] == p for r in m["rects"]]
            act_r = active_match["rects"] if (active_match and active_match["page"] == p) else []
            sheet.set_search_highlights(all_r, act_r)

            if act_r:
                r0 = act_r[0]
                pt = sheet.mapTo(self.page_stage, QPoint(int(r0[0] * sheet.zoom), int(r0[1] * sheet.zoom)))
                self.canvas.ensureVisible(pt.x(), pt.y(), 80, 140)

    # =========================================================================
    # Text-to-speech
    # =========================================================================
    def toggle_tts(self):
        if self.tts_active:
            self.stop_tts()
        else:
            self.start_tts_for_page(self.current_page)

    def stop_tts(self):
        self.tts_active = False
        self.tts_request_id += 1
        self.media_player.stop()
        self.media_player.setSource(QUrl())
        self.btn_tts.setChecked(False)
        self.tts_bar.hide()
        self._clear_tts_word_highlights()

    def _clear_tts_word_highlights(self):
        self.lbl_left_page.set_tts_highlight([])
        self.lbl_right_page.set_tts_highlight([])

    def _read_active_selection(self):
        if not self._active_selection:
            return
        _, page_num, rects, _ = self._active_selection
        self._clear_all_selections()
        self.start_tts_for_page(page_num, filter_rects=rects)

    def start_tts_for_page(self, page_num: int, filter_rects: list = None):
        if self.pdf_service.page_count == 0 or not (0 <= page_num < self.pdf_service.page_count):
            return

        self.tts_active = True
        self.tts_reading_page = page_num
        self.tts_is_selection = bool(filter_rects)
        self.btn_tts.setChecked(True)
        self.tts_bar.show()
        self.tts_bar.set_playing_state(False)
        self.tts_bar.set_status(t("tts.synthesizing"), loading=True)
        self._clear_tts_word_highlights()

        self.media_player.stop()
        self.media_player.setSource(QUrl())

        voice = self.settings.get("tts_voice", "tr-TR-EmelNeural")
        speed = float(self.settings.get("tts_speed", 1.0))

        cache_key = (self.current_path, page_num, voice, speed, self._tts_layout())
        if not filter_rects and cache_key in self.tts_prefetch_cache:
            mp3_path, timings, word_entries = self.tts_prefetch_cache.pop(cache_key)
            self._begin_tts_playback(page_num, False, mp3_path, timings, word_entries)
            return

        raw_words = self._get_words_cached(page_num)
        clean_text, word_entries = self.tts_service.prepare_words_for_tts(raw_words, filter_rects)
        if not clean_text:
            self.tts_bar.set_status(t("tts.no_text"), loading=False)
            return

        self.tts_request_id += 1
        worker = TtsSynthesizeWorker(
            self.tts_request_id, page_num, bool(filter_rects),
            clean_text, word_entries, voice, speed, self.tts_service
        )
        worker.signals.finished.connect(self._on_tts_synthesized)
        worker.signals.error.connect(self._on_tts_error)
        self.thread_pool.start(worker)

    def _on_tts_synthesized(self, req_id, page_num, is_sel, mp3_path, timings, word_entries):
        if not self.tts_active or req_id != self.tts_request_id:
            return
        self._begin_tts_playback(page_num, is_sel, mp3_path, timings, word_entries)

    def _begin_tts_playback(self, page_num: int, is_sel: bool, mp3_path: str, timings: list, word_entries: list):
        self.tts_reading_page = page_num
        self.tts_is_selection = is_sel
        self.tts_mapped_cues = self._map_timings_to_words(timings, word_entries)
        self.tts_last_cue_idx = -1

        status_txt = t("tts.reading_selection") if is_sel else t("tts.reading_page", page=page_num + 1)
        self.tts_bar.set_status(status_txt, loading=False)
        self.tts_bar.set_playing_state(True)

        self.media_player.setSource(QUrl.fromLocalFile(mp3_path))
        self.media_player.play()

        if not is_sel and self.settings.get("tts_auto_next", True):
            self._prefetch_next_page(page_num + 1)

    def _tts_layout(self):
        epub = self.pdf_service.epub
        return (epub.size, tuple(sorted(epub.margins.items())),
                tuple(sorted(epub.typography.items()))) if epub else None

    def _prefetch_next_page(self, next_page_num: int):
        if not (0 <= next_page_num < self.pdf_service.page_count):
            return
        voice = self.settings.get("tts_voice", "tr-TR-EmelNeural")
        speed = float(self.settings.get("tts_speed", 1.0))
        cache_key = (self.current_path, next_page_num, voice, speed, self._tts_layout())
        if cache_key in self.tts_prefetch_cache:
            return

        raw_words = self._get_words_cached(next_page_num)
        clean_text, word_entries = self.tts_service.prepare_words_for_tts(raw_words)
        if not clean_text:
            return

        worker = TtsSynthesizeWorker(
            -1, next_page_num, False, clean_text, word_entries, voice, speed, self.tts_service
        )
        worker.signals.finished.connect(
            lambda _, p, __, mp3, tms, we, ck=cache_key: self.tts_prefetch_cache.__setitem__(ck, (mp3, tms, we))
        )
        self.thread_pool.start(worker)

    @staticmethod
    def _map_timings_to_words(timings: list, word_entries: list) -> list:
        cues = []
        w_idx = 0
        n_words = len(word_entries)
        for tm in timings:
            spoken_norm = re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", tm.get("text", "")).lower()
            if not spoken_norm:
                continue
            matched_rects = []
            for offset in range(6):
                if w_idx + offset >= n_words:
                    break
                cand = word_entries[w_idx + offset]["norm"]
                if cand == spoken_norm or spoken_norm in cand or cand in spoken_norm:
                    matched_rects = word_entries[w_idx + offset]["rects"]
                    w_idx = w_idx + offset + 1
                    break
            cues.append({
                "start_ms": tm["start_ms"],
                "end_ms": tm["end_ms"],
                "rects": matched_rects,
            })
        return cues

    def _on_tts_position_changed(self, pos_ms: int):
        if not self.tts_active:
            return
        self.tts_bar.set_progress(pos_ms, self.media_player.duration())

        if not self.settings.get("tts_word_highlight", True) or not self.tts_mapped_cues:
            return

        found_idx = -1
        for idx, cue in enumerate(self.tts_mapped_cues):
            if cue["start_ms"] <= pos_ms <= cue["end_ms"] + 140:
                found_idx = idx
                break

        if found_idx != -1 and found_idx != self.tts_last_cue_idx:
            self.tts_last_cue_idx = found_idx
            rects = self.tts_mapped_cues[found_idx]["rects"]
            target_sheet = self._sheet_for_page(self.tts_reading_page)
            if target_sheet and rects:
                target_sheet.set_tts_highlight(rects)
                zoom = target_sheet.zoom
                r0 = rects[0]
                pt = target_sheet.mapTo(self.page_stage, QPoint(int(r0[0] * zoom), int(r0[1] * zoom)))
                self.canvas.ensureVisible(pt.x(), pt.y(), 60, 120)

    def _sheet_for_page(self, page_num: int):
        if self.lbl_left_page.page_num == page_num:
            return self.lbl_left_page
        if self.lbl_right_page.isVisible() and self.lbl_right_page.page_num == page_num:
            return self.lbl_right_page
        return None

    def _on_tts_media_status(self, status):
        if status != QMediaPlayer.MediaStatus.EndOfMedia or not self.tts_active:
            return

        self._clear_tts_word_highlights()
        if self.tts_is_selection:
            self.tts_bar.set_playing_state(False)
            return

        if self.settings.get("tts_auto_next", True):
            next_p = self.tts_reading_page + 1
            if next_p < self.pdf_service.page_count:
                if self._sheet_for_page(next_p) is None:
                    self.jump_to_page(next_p, remember=False)
                self.start_tts_for_page(next_p)
                return

        self.tts_bar.set_playing_state(False)

    def _on_tts_playback_state(self, state):
        is_playing = (state == QMediaPlayer.PlaybackState.PlayingState)
        if self._reading_session:
            self._reading_session.set_listening(is_playing, time.monotonic())
        self.tts_bar.set_playing_state(is_playing)
        if state == QMediaPlayer.PlaybackState.PausedState and self.tts_active:
            self.tts_bar.set_status(t("tts.paused", page=self.tts_reading_page + 1), loading=False)

    def _on_tts_error(self, req_id, err_msg):
        if req_id == self.tts_request_id and self.tts_active:
            self.tts_bar.set_playing_state(False)
            self.tts_bar.set_status(t("tts.error"), loading=False)

    def _on_tts_play_pause(self):
        state = self.media_player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.media_player.play()
            status_txt = (
                t("tts.reading_selection")
                if self.tts_is_selection
                else t("tts.reading_page", page=self.tts_reading_page + 1)
            )
            self.tts_bar.set_status(status_txt, loading=False)
        else:
            self.start_tts_for_page(self.current_page)

    def _on_tts_voice_changed(self, voice_id: str):
        self.settings.set("tts_voice", voice_id)
        self.tts_prefetch_cache.clear()
        if self.tts_active:
            self.start_tts_for_page(self.tts_reading_page)

    def _on_tts_speed_changed(self, speed: float):
        self.settings.set("tts_speed", speed)
        self.tts_prefetch_cache.clear()
        if self.tts_active:
            self.start_tts_for_page(self.tts_reading_page)

    def _on_tts_word_track_toggled(self, enabled: bool):
        self.settings.set("tts_word_highlight", enabled)
        if not enabled:
            self._clear_tts_word_highlights()

    # =========================================================================
    # Page rendering, caching, selection, and context menus
    # =========================================================================
    def _create_sheet_label(self):
        sheet = PageSheetLabel()
        sheet.link_clicked.connect(self._open_link)
        sheet.text_selected.connect(self._on_sheet_text_selected)
        sheet.selection_cleared.connect(self._on_sheet_selection_cleared)
        sheet.pan_started.connect(self.canvas.start_pan)
        sheet.pan_moved.connect(self.canvas.move_pan)
        sheet.pan_ended.connect(self.canvas.end_pan)
        sheet.context_menu_requested.connect(self._show_reader_context_menu)
        return sheet

    def _open_link(self, link, position):
        text = self.pdf_service.link_preview(link)
        if text:
            self.footnote.show_note(link, text, position, self.appearance.get("text_color"),
                                    self.appearance.get("bg_color"))
        else:
            self._follow_link(link)

    def _follow_link(self, link):
        self._remember_location()
        self._link_destination = link
        self.canvas.setFocus()
        if self._spread_start(link["page"]) == self.current_page:
            self._show_link_destination()
        else:
            self.jump_to_page(link["page"], remember=False)

    def _show_link_destination(self):
        link, self._link_destination = self._link_destination, None
        if not link:
            return
        sheet = self._sheet_for_page(link["page"])
        if not sheet:
            return
        x, y = (max(0, round(v * sheet.zoom)) for v in link["point"])
        self.page_stage.layout().activate()
        point = sheet.mapTo(self.page_stage, QPoint(x, y))
        self.canvas.ensureVisible(point.x(), point.y(), 60, self.canvas.viewport().height() // 3)
        marker = sheet.destination_mark
        marker.setGeometry(0, min(sheet.height() - 24, max(0, y - 3)), sheet.width(), 24)
        marker.show()
        QTimer.singleShot(1500, marker, marker.hide)

    def _apply_reading_surface(self):
        bg_hex = f"#{self.appearance.get('bg_color'):06x}"
        self.canvas.setStyleSheet(f"QScrollArea {{ background-color: {bg_hex}; border: none; }}")
        self.page_stage.setStyleSheet(f"background-color: {bg_hex};")

    def _refresh_elided_title(self):
        if not self.full_book_title:
            return
        fm = QFontMetrics(self.lbl_book_title.font())
        avail = max(110, self.lbl_book_title.parentWidget().width() - 32)
        self.lbl_book_title.setText(fm.elidedText(self.full_book_title, Qt.ElideRight, avail))
        self.lbl_book_title.setToolTip(self.full_book_title)

    def _on_sheet_text_selected(self, sheet, page_num, rects, text, global_pos):
        other = self.lbl_right_page if sheet == self.lbl_left_page else self.lbl_left_page
        other.clear_selection(emit=False)

        self._active_selection = (sheet, page_num, rects, text)
        local_pos = self.canvas_wrapper.mapFromGlobal(global_pos)
        self.selection_toolbar.adjustSize()
        tx = max(12, min(self.canvas_wrapper.width() - self.selection_toolbar.width() - 12,
                         local_pos.x() - self.selection_toolbar.width() // 2))
        ty = local_pos.y() - self.selection_toolbar.height() - 14
        if ty < 12:
            ty = local_pos.y() + 18
        self.selection_toolbar.move(tx, ty)
        self.selection_toolbar.show()
        self.selection_toolbar.raise_()

    def _on_sheet_selection_cleared(self):
        if not self.lbl_left_page.selected_text and not self.lbl_right_page.selected_text:
            self._active_selection = None
            self.selection_toolbar.hide()

    def _clear_all_selections(self):
        self.lbl_left_page.clear_selection(emit=False)
        self.lbl_right_page.clear_selection(emit=False)
        self._active_selection = None
        self.selection_toolbar.hide()

    def copy_selected_text(self):
        if self._active_selection:
            _, _, _, text = self._active_selection
            if text:
                QApplication.clipboard().setText(text)
            self._clear_all_selections()

    def _annotation_anchor(self, page, rects=None):
        epub = self.pdf_service.epub
        if not epub:
            return None
        with self.pdf_service.lock:
            return epub.selection(page, rects) if rects else epub.live.anchor(page)

    def _page_highlights(self, highlights, page):
        fragments = self.pdf_service.epub.fragments if self.pdf_service.epub else {}
        result = []
        for item in highlights:
            if item.get("id") in fragments:
                rects = fragments[item["id"]].get(page)
                if rects:
                    result.append(dict(item, page=page, rects=rects))
            elif item["page"] == page:
                result.append(item)
        return result

    def _highlight_active_selection(self, color_hex: str):
        if not self._active_selection or not self.current_path:
            return
        _, page_num, rects, text = self._active_selection
        self.settings.add_highlight(self.current_path, page_num, rects, text, color_hex,
                                    anchor=self._annotation_anchor(page_num, rects))
        self._clear_all_selections()
        self._refresh_page_overlays()
        self._refresh_annotations_drawer()

    def _add_note_to_active_selection(self):
        if not self._active_selection or not self.current_path:
            return
        _, page_num, rects, text = self._active_selection
        dlg = NoteDialog(t("dialog.note.selection_title"), quote_text=text, parent=self)
        if dlg.exec():
            self.settings.add_highlight(
                self.current_path, page_num, rects, text, "#FACC15", note=dlg.note_text,
                anchor=self._annotation_anchor(page_num, rects)
            )
            self._clear_all_selections()
            self._refresh_page_overlays()
            self._refresh_annotations_drawer()

    def _add_note_to_page(self, page_num: int):
        if not self.current_path:
            return
        dlg = NoteDialog(t("dialog.note.page_title", page=page_num + 1), parent=self)
        if dlg.exec() and dlg.note_text:
            self.settings.add_page_note(self.current_path, page_num, dlg.note_text,
                                        anchor=self._annotation_anchor(page_num))
            self._refresh_annotations_drawer()

    def toggle_current_bookmark(self):
        self.toggle_page_bookmark(self.current_page)

    def toggle_page_bookmark(self, page_num: int):
        if not self.current_path:
            return
        if self.pdf_service.epub:
            with self.pdf_service.lock:
                self.pdf_service.epub.toggle_bookmark(
                    self.settings.get_book_annotations(self.current_path), page_num
                )
            self.settings.save()
        else:
            self.settings.toggle_bookmark(self.current_path, page_num)
        self._sync_bookmark_button()
        self._refresh_page_overlays()
        self._refresh_annotations_drawer()

    def _sync_bookmark_button(self):
        if not self.current_path:
            return
        marked = self.settings.is_bookmarked(self.current_path, self.current_page)
        if marked:
            self.btn_bookmark.setIcon(load_svg_icon("bookmark-filled", "#EF4444", 17))
            self.btn_bookmark.setToolTip(t("reader.bookmark_remove"))
        else:
            self.btn_bookmark.setIcon(load_svg_icon("bookmark", "#A1A1AA", 17))
            self.btn_bookmark.setToolTip(t("reader.bookmark_add"))
        self.fs_bar.bookmark.setIcon(self.btn_bookmark.icon())
        self.fs_bar.bookmark.setToolTip(self.btn_bookmark.toolTip())
        self.fs_bar.bookmark.setAccessibleName(self.btn_bookmark.toolTip())

    def _refresh_page_overlays(self):
        if not self.current_path:
            return
        ann = self.settings.get_book_annotations(self.current_path)
        all_hls = ann.get("highlights", [])
        bms = set(ann.get("bookmarks", []))

        self.chapter_scrubber.update_data(
            self.pdf_service.page_count,
            self.current_page,
            self._flat_toc_data,
            bms,
            self._get_highlight_colors_by_page(all_hls)
        )

        lp = self.lbl_left_page.page_num
        self.lbl_left_page.highlights = self._page_highlights(all_hls, lp)
        self.lbl_left_page.is_bookmarked = lp in bms
        self.lbl_left_page.update()

        if self.lbl_right_page.isVisible():
            rp = self.lbl_right_page.page_num
            self.lbl_right_page.highlights = self._page_highlights(all_hls, rp)
            self.lbl_right_page.is_bookmarked = rp in bms
            self.lbl_right_page.update()

    def _get_highlight_colors_by_page(self, highlights: list) -> dict:
        hls_by_page = {}
        for h in highlights:
            p = h.get("page", 0)
            c = h.get("color", "#FACC15")
            if p not in hls_by_page:
                hls_by_page[p] = []
            hls_by_page[p].append(c)
        return hls_by_page

    def _show_reader_context_menu(self, sheet: PageSheetLabel, global_pos: QPoint, hit_hl):
        target_page = sheet.page_num
        menu = QMenu(self)

        if self._active_selection and self._active_selection[3]:
            act_read_sel = menu.addAction(load_svg_icon("headphones", "#60A5FA", 14), t("ctx.read_selection"))
            act_copy = menu.addAction(load_svg_icon("copy", "#E4E6EB", 14), t("ctx.copy_selection"))
            hl_menu = menu.addMenu(t("ctx.highlight_selection"))
            hl_actions = {}
            for item in HIGHLIGHT_COLORS:
                a = hl_menu.addAction(f"●  {t('color.' + item['key'])}")
                hl_actions[a] = item["hex"]
            act_sel_note = menu.addAction(load_svg_icon("edit", "#E4E6EB", 14), t("ctx.note_selection"))
            act_clear_sel = menu.addAction(t("ctx.clear_selection"))
            act_read_page = None
            menu.addSeparator()
        else:
            act_read_sel = act_copy = act_sel_note = act_clear_sel = None
            hl_actions = {}
            act_read_page = menu.addAction(
                load_svg_icon("headphones", "#60A5FA", 14), t("ctx.read_page", page=target_page + 1)
            )
            menu.addSeparator()

        if hit_hl is not None:
            act_edit_hl_note = menu.addAction(
                load_svg_icon("edit", "#60A5FA", 14),
                t("ctx.edit_hl_note") if hit_hl.get("note") else t("ctx.add_hl_note")
            )
            act_del_hl = menu.addAction(load_svg_icon("trash", "#F87171", 14), t("ctx.delete_hl"))
            menu.addSeparator()
        else:
            act_edit_hl_note = act_del_hl = None

        is_bm = self.settings.is_bookmarked(self.current_path, target_page)
        act_bm = menu.addAction(
            load_svg_icon("bookmark-filled" if is_bm else "bookmark", "#EF4444" if is_bm else "#E4E6EB", 14),
            t("ctx.bm_remove", page=target_page + 1) if is_bm else t("ctx.bm_add", page=target_page + 1)
        )
        act_page_note = menu.addAction(
            load_svg_icon("edit", "#E4E6EB", 14), t("ctx.page_note", page=target_page + 1)
        )
        menu.addSeparator()

        dual = self.appearance.get("dual_page", False)
        act_dual = menu.addAction(
            load_svg_icon("columns", "#60A5FA" if dual else "#E4E6EB", 14),
            t("ctx.to_single") if dual else t("ctx.to_dual")
        )
        if dual:
            cover_single = self.appearance.get("dual_cover_page", True)
            act_cov_single = menu.addAction(
                load_svg_icon("book-open", "#60A5FA" if cover_single else "#E4E6EB", 14),
                t("ctx.cover_single")
            )
        else:
            act_cov_single = None

        preserve_imgs = self.appearance.get("preserve_images", True)
        act_preserve = menu.addAction(
            load_svg_icon("image", "#60A5FA" if preserve_imgs else "#E4E6EB", 14),
            t("ctx.preserve_images")
        )

        epub = self.pdf_service.epub
        fit_menu = menu.addMenu(t("epub.font" if epub else "ctx.scaling"))
        act_fit_w = fit_menu.addAction(t("popover.fit_width"))
        act_fit_p = fit_menu.addAction(t("popover.fit_page"))
        act_fit_w.setVisible(not epub)
        act_fit_p.setVisible(not epub)
        if not epub:
            fit_menu.addSeparator()
        act_zoom_in = fit_menu.addAction(t("epub.larger" if epub else "ctx.zoom_in"))
        act_zoom_out = fit_menu.addAction(t("epub.smaller" if epub else "ctx.zoom_out"))

        theme_menu = menu.addMenu(t("ctx.theme"))
        theme_actions = {}
        for preset in READING_PRESETS:
            ta = theme_menu.addAction(t("preset." + preset["key"]))
            theme_actions[ta] = (preset["fg"], preset["bg"])

        menu.addSeparator()
        act_fs = menu.addAction(
            load_svg_icon("minimize" if self.is_fullscreen else "maximize", "#E4E6EB", 14),
            t("ctx.exit_fs") if self.is_fullscreen else t("ctx.enter_fs")
        )

        chosen = menu.exec(global_pos)
        if not chosen:
            return

        if chosen == act_read_sel:
            self._read_active_selection()
        elif chosen == act_read_page:
            self.start_tts_for_page(target_page)
        elif chosen == act_copy:
            self.copy_selected_text()
        elif chosen in hl_actions:
            self._highlight_active_selection(hl_actions[chosen])
        elif chosen == act_sel_note:
            self._add_note_to_active_selection()
        elif chosen == act_clear_sel:
            self._clear_all_selections()
        elif chosen == act_edit_hl_note and hit_hl:
            self._edit_highlight_note_obj(hit_hl)
        elif chosen == act_del_hl and hit_hl:
            self._delete_annotation_obj("highlight", hit_hl)
        elif chosen == act_bm:
            self.toggle_page_bookmark(target_page)
        elif chosen == act_page_note:
            self._add_note_to_page(target_page)
        elif chosen == act_dual:
            self._on_layout_changed(not dual)
        elif chosen == act_cov_single:
            self._on_cover_page_changed(not cover_single)
        elif chosen == act_preserve:
            self._on_preserve_images_changed(not preserve_imgs)
        elif chosen == act_fit_w:
            self._on_fit_mode_changed("fit_width")
        elif chosen == act_fit_p:
            self._on_fit_mode_changed("fit_page")
        elif chosen == act_zoom_in:
            self.step_zoom(0.05)
        elif chosen == act_zoom_out:
            self.step_zoom(-0.05)
        elif chosen in theme_actions:
            fg, bg = theme_actions[chosen]
            self._on_theme_changed(fg, bg)
        elif chosen == act_fs:
            self.toggle_fullscreen.emit()

    def _edit_highlight_note_obj(self, hl_obj: dict):
        dlg = NoteDialog(
            t("dialog.note.highlight_title"),
            initial_text=hl_obj.get("note", ""),
            quote_text=hl_obj.get("text", ""),
            parent=self
        )
        if dlg.exec():
            self.settings.update_highlight_note(self.current_path, hl_obj["id"], dlg.note_text)
            self._refresh_page_overlays()
            self._refresh_annotations_drawer()

    def _delete_annotation_obj(self, kind: str, obj: dict):
        if kind == "highlight":
            self.settings.remove_highlight(self.current_path, obj["id"])
        else:
            self.settings.remove_page_note(self.current_path, obj["id"])
        self._refresh_page_overlays()
        self._refresh_annotations_drawer()

    def _refresh_annotations_drawer(self):
        if not self.current_path:
            return
        ann = self.settings.get_book_annotations(self.current_path)

        self.bookmarks_list.clear()
        bms = ann.get("bookmarks", [])
        self.side_tabs.setTabText(1, t("drawer.tab.bookmarks", count=len(bms)))
        if not bms:
            empty_bm = QListWidgetItem(t("drawer.empty.bookmarks"))
            empty_bm.setFlags(Qt.NoItemFlags)
            self.bookmarks_list.addItem(empty_bm)
        else:
            for p in bms:
                item = QListWidgetItem(t("drawer.bookmark_item", page=p + 1))
                item.setData(Qt.UserRole, p)
                self.bookmarks_list.addItem(item)

        self.notes_list.clear()
        hls = ann.get("highlights", [])
        pnotes = ann.get("page_notes", [])
        total_notes = len(hls) + len(pnotes)
        self.side_tabs.setTabText(2, t("drawer.tab.notes", count=total_notes))

        if total_notes == 0:
            empty_n = QListWidgetItem(t("drawer.empty.notes"))
            empty_n.setFlags(Qt.NoItemFlags)
            self.notes_list.addItem(empty_n)
        else:
            combined = []
            for h in hls:
                combined.append((h.get("page", 0), "highlight", h))
            for n in pnotes:
                combined.append((n.get("page", 0), "page_note", n))
            combined.sort(key=lambda x: x[0])

            card_width = 274
            for page, kind, obj in combined:
                card = AnnotationCard(page, kind, obj)
                card.setFixedWidth(card_width)
                card.jump_requested.connect(self.jump_to_page)
                card.edit_requested.connect(lambda _, o: self._edit_highlight_note_obj(o))
                card.delete_requested.connect(self._delete_annotation_obj)
                card.adjustSize()

                item = QListWidgetItem()
                item.setSizeHint(card.sizeHint())
                self.notes_list.addItem(item)
                self.notes_list.setItemWidget(item, card)

    def _on_bookmark_item_clicked(self, item):
        page = item.data(Qt.UserRole)
        if isinstance(page, int):
            self.jump_to_page(page)

    def _sync_favorite_button(self):
        if not self.current_path:
            return
        is_fav = self.settings.is_favorite(self.current_path)
        if is_fav:
            self.btn_fav.setIcon(load_svg_icon("star-filled", "#FBBF24", 17))
            self.btn_fav.setToolTip(t("card.fav_remove"))
        else:
            self.btn_fav.setIcon(load_svg_icon("star", "#A1A1AA", 17))
            self.btn_fav.setToolTip(t("card.fav_add"))

    def _toggle_current_favorite(self):
        if self.current_path:
            self.settings.toggle_favorite(self.current_path)
            self._sync_favorite_button()

    def _flush_reading_session(self):
        if self._reading_session is None:
            return
        now = time.monotonic()
        pages, seconds = self._reading_session.take_activity(now)
        audio = self._reading_session.take_listening(now)
        if pages or seconds:
            self.settings.log_reading_activity(
                self.current_path, "digital", pages_read=pages, seconds=seconds, autosave=not audio,
            )
        if audio:
            self.settings.log_reading_activity(
                self.current_path, "digital", seconds=audio, source="listening",
            )

    def _sync_reading_activity(self, _state=None, *, hiding=False):
        session = self._reading_session
        if session is None:
            return
        now = time.monotonic()
        if not hiding and self.isVisible() and QApplication.applicationState() == Qt.ApplicationActive:
            session.resume(now)
            self._reading_timer.start()
        else:
            session.pause(now)
            self._reading_timer.stop()
            self._flush_reading_session()

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)
        self._sync_reading_activity()
        if self.is_fullscreen:
            self._reveal_fullscreen_hud()
        if self.pdf_service.epub:
            self._reflow_timer.start(1)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        self._sync_reading_activity(hiding=True)
        super().hideEvent(event)

    def open_book(self, file_path):
        appearance = ReadingAppearance(self.settings, file_path)
        try:
            total = self.pdf_service.open_document(
                file_path, epub_margins=appearance.get("epub_margins"),
                epub_typography=appearance.get("epub_typography"),
            )
        except DocumentOpenError as exc:
            QMessageBox.warning(
                self.window(), t("reader.open_error.title"),
                t(f"reader.open_error.{exc}", filename=os.path.basename(file_path)),
            )
            return False

        self._flush_reading_session()
        self.stop_tts()
        self.close_book_search_if_open()
        self._cancel_active_search_worker()
        self._cancel_active_prefetch_workers()
        self.tts_prefetch_cache.clear()
        self.footnote.hide()
        self._link_destination = None
        self.current_path = file_path
        self.appearance = appearance
        self.popover.set_book(appearance, self.pdf_service.epub is not None)
        self._last_saved_position = None
        self._previous_location = None
        self._restore_scroll = None
        self._fullscreen_scroll = None
        self.btn_previous_location.setEnabled(False)
        self._clear_all_selections()
        self.cache_service.clear_pages()

        state = self.settings.get_book_state(file_path)
        self.current_page = min(state.get("page", 0), max(0, total - 1))

        if self.appearance.get("dual_page"):
            if self.appearance.get("dual_cover_page", True):
                if self.current_page > 0 and self.current_page % 2 == 0:
                    self.current_page -= 1
            else:
                self.current_page -= self.current_page % 2

        self._reflow_timer.stop()
        epub = self.pdf_service.epub
        if epub:
            with self.pdf_service.lock:
                self._epub_anchor = state.get("epub_anchor") or epub.reference.anchor(
                    max(0, min(epub.total - 1, state["page"]))
                )
                if self.isVisible():
                    self.pdf_service.reflow_epub(self._epub_size(), epub.margins, epub.typography)
                self.current_page = self._spread_start(epub.live.page(self._epub_anchor))
                self._anchor_page = self.current_page
                self._reference_page = max(0, min(epub.total - 1, state["page"]))
                epub.project(self.settings.get_book_annotations(file_path))

        self._reading_session = ReadingSession()
        self._sync_reading_activity()

        catalog_title = next(
            (book.get("title") for book in self.settings.get_books_for_library("all")
             if book.get("file_path") == file_path),
            "",
        )
        self.full_book_title = state.get("title") or catalog_title or os.path.splitext(os.path.basename(file_path))[0]
        self._refresh_elided_title()
        self._sync_favorite_button()
        self._sync_bookmark_button()
        self._apply_reading_surface()

        self.btn_dual.setChecked(self.appearance.get("dual_page", False))

        self._populate_toc()
        self._refresh_annotations_drawer()
        self.request_render()
        self.canvas.setFocus()
        return True

    def _populate_toc(self):
        self.toc_tree.clear()
        self._flat_toc_nodes = []
        self._flat_toc_data = []
        toc = self.pdf_service.get_toc()
        if not toc:
            item = QTreeWidgetItem([t("drawer.empty.toc")])
            item.setDisabled(True)
            self.toc_tree.addTopLevelItem(item)
            return

        stack = [(0, self.toc_tree.invisibleRootItem())]
        for level, title, page_1based in toc:
            clean_title = title.strip()
            p0 = max(0, page_1based - 1)
            node = QTreeWidgetItem([clean_title])
            node.setData(0, Qt.UserRole, p0)
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else self.toc_tree.invisibleRootItem()
            parent.addChild(node)
            stack.append((level, node))
            self._flat_toc_nodes.append((p0, clean_title, node))
            self._flat_toc_data.append((p0, clean_title))
        self.toc_tree.expandToDepth(0)

    def _on_toc_clicked(self, item):
        page = item.data(0, Qt.UserRole)
        if isinstance(page, int):
            self.jump_to_page(page)

    def _epub_size(self):
        # Use the canvas, not the viewport: scrollbar changes must not cause a reflow loop.
        columns = 2 if self.appearance.get("dual_page") else 1
        available = max(300, (self.canvas.width() - 50 - 20 * (columns - 1)) // columns)
        width = min(self.appearance.get("epub_page_width") or available, available)
        height = max(360, self.canvas.height() - 50)
        font = self.appearance.get("epub_font_size", 12)
        return max(12 * font, round(width / 1.35)), max(14 * font, round(height / 1.35)), font

    def _change_appearance_scope(self, local):
        self.appearance.set_local(local)
        self.popover.sync_state()
        if local:
            return  # The new profile starts as a copy of the visible settings.
        self._apply_reading_surface()
        self.btn_dual.setChecked(self.appearance.get("dual_page"))
        epub = self.pdf_service.epub
        if epub:
            with self.pdf_service.lock:
                self.current_page = self._anchor_page = self._spread_start(epub.live.page(self._epub_anchor))
            self._reflow_epub()
        else:
            self.current_page = self._spread_start(self.current_page)
            self.request_render()

    def _on_typography_changed(self, options):
        if self.pdf_service.epub:
            self.appearance.set("epub_typography", options)
            self._reflow_timer.start(180)

    def _on_width_changed(self, width):
        if self.pdf_service.epub:
            self.appearance.set("epub_page_width", width)
            self._reflow_timer.start(180)

    def _on_epub_margins_changed(self, margins):
        if self.pdf_service.epub:
            self.appearance.set("epub_margins", margins)
            self._reflow_timer.start(180)

    def _reflow_epub(self):
        epub = self.pdf_service.epub
        if not epub or not self.current_path:
            return
        size = self._epub_size()
        margins = self.appearance.get("epub_margins", {})
        typography = self.appearance.get("epub_typography")
        if size == epub.size and margins == epub.margins and typography == epub.typography:
            self.request_render()
            return
        self.footnote.hide()
        self._link_destination = None
        self._cancel_active_prefetch_workers()
        self._cancel_active_search_worker()
        self._search_matches = []
        self._search_idx = -1
        self.stop_tts()
        self.tts_prefetch_cache.clear()
        self.cache_service.clear_pages()
        self._restore_scroll = None
        try:
            with self.pdf_service.lock:
                previous = epub.live.anchor(self._previous_location[0]) if self._previous_location else None
                self.pdf_service.reflow_epub(size, margins, typography)
                if previous:
                    self._previous_location = (epub.live.page(previous), 0, 0)
                self.current_page = self._spread_start(epub.live.page(self._epub_anchor))
                self._anchor_page = self.current_page
                epub.project(self.settings.get_book_annotations(self.current_path))
        except DocumentOpenError:
            self.appearance.set("epub_typography", epub.typography, autosave=False)
            self.appearance.set("epub_margins", epub.margins)
            self.popover.sync_state()
            QMessageBox.warning(self, t("appearance.reader"), t("epub.layout_error"))
            return
        self._populate_toc()
        self._refresh_annotations_drawer()
        self.request_render()
        if self._search_query:
            self._search_debounce.start()

    def _progress_position(self, total):
        epub = self.pdf_service.epub
        if not epub:
            return self.current_page, total, None
        # Keep the precise offset through repeated layout changes, even in a spread.
        if self.current_page != self._anchor_page:
            with self.pdf_service.lock:
                self._epub_anchor = epub.live.anchor(self.current_page)
                page = epub.reference.page(self._epub_anchor)
            last = self._spread_start(total - 1)
            self._reference_page = (epub.total - 1 if self.current_page == last
                                    else min(page, max(0, epub.total - 2)))
            self._anchor_page = self.current_page
        return self._reference_page, epub.total, self._epub_anchor

    def _compute_zoom(self):
        pw, ph = self.pdf_service.get_page_size(self.current_page)
        vp = self.canvas.viewport().size()
        avail_w = max(240, vp.width() - 50)
        avail_h = max(200, vp.height() - 50)

        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)

        show_dual_canvas = is_dual and not (is_cover_single and self.current_page == 0)
        target_w = (avail_w - 20) / 2.0 if show_dual_canvas else avail_w

        if self.pdf_service.epub:
            return round(min(1.35, target_w / pw, avail_h / ph), 3)
        mode = self.appearance.get("fit_mode", "fit_width")
        if mode == "fit_width":
            z = max(0.3, min(4.0, target_w / max(1.0, pw)))
            return int(z * 1000) / 1000.0
        elif mode == "fit_page":
            z = max(0.3, min(4.0, min(target_w / max(1.0, pw), avail_h / max(1.0, ph))))
            return int(z * 1000) / 1000.0
        return round(self.appearance.get("zoom", 1.35), 3)

    def _get_words_cached(self, page_num: int) -> list:
        cached = self.cache_service.get_page_words(self.current_path, page_num)
        if cached is not None:
            return cached
        words = self.pdf_service.get_page_words(page_num)
        self.cache_service.put_page_words(self.current_path, page_num, words)
        return words

    def _cancel_active_prefetch_workers(self):
        for w in self._active_prefetch_workers:
            w.cancel()
        self._active_prefetch_workers.clear()

    def request_render(self):
        if self.pdf_service.page_count == 0:
            return

        self.render_request_id += 1
        if self._restore_scroll and self._restore_scroll[0] != self.current_page:
            self._restore_scroll = None
        total = self.pdf_service.page_count
        page, reference_total, anchor = self._progress_position(total)
        if self._reading_session:
            self._reading_session.clear_pages_if_changed(page, time.monotonic())

        self._clear_all_selections()
        self._cancel_active_prefetch_workers()
        zoom = self._compute_zoom()
        self._render_zoom = zoom
        if not self.pdf_service.epub:
            self.appearance.set("zoom", zoom, autosave=False)
        self.popover.sync_state()

        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)
        preserve = self.appearance.get("preserve_images", True)
        fg = self.appearance.get("text_color")
        bg = self.appearance.get("bg_color")
        dpr = self.devicePixelRatioF()

        if self.is_fullscreen:
            self._sync_fullscreen_position()
        self.btn_jump_page.setText(f"{self.current_page + 1} / {max(1, total)}")

        self._sync_bookmark_button()
        self._sync_active_chapter_ui()
        self._refresh_page_overlays()
        self._position_floating_overlays()

        position = (page, reference_total, anchor)
        if (position != self._last_saved_position
                and self.settings.update_book_progress(self.current_path, page, reference_total, anchor=anchor)):
            self._last_saved_position = position

        left_p = self.current_page
        show_dual_canvas = is_dual and not (is_cover_single and left_p == 0)

        key_l = (self.current_path, left_p, zoom, fg, bg, dpr, preserve)
        cached_l = self.cache_service.get_page_pixmap(key_l)
        cached_r = None

        if show_dual_canvas and (left_p + 1) < total:
            key_r = (self.current_path, left_p + 1, zoom, fg, bg, dpr, preserve)
            cached_r = self.cache_service.get_page_pixmap(key_r)

        if cached_l and (not show_dual_canvas or (left_p + 1) >= total or cached_r):
            self._apply_pixmaps(cached_l, cached_r)
            return

        worker = PageRenderWorker(
            self.render_request_id, self.pdf_service, self.render_service,
            key_l, show_dual_canvas and left_p + 1 < total,
        )
        worker.signals.rendered.connect(self._on_page_rendered)
        self.thread_pool.start(worker)

    def _on_page_rendered(self, req_id, cache_key, left_img, right_img):
        path, page_num, zoom, fg, bg, dpr, preserve = cache_key
        if (req_id != self.render_request_id or path != self.current_path
                or page_num != self.current_page):
            return

        left_px = QPixmap()
        if left_img and not left_img.isNull():
            left_img.setDevicePixelRatio(dpr)
            left_px = QPixmap.fromImage(left_img)
            self.cache_service.put_page_pixmap(cache_key, left_px)

        right_px = None
        if right_img and not right_img.isNull():
            right_img.setDevicePixelRatio(dpr)
            right_px = QPixmap.fromImage(right_img)
            self.cache_service.put_page_pixmap(
                (path, page_num + 1, zoom, fg, bg, dpr, preserve), right_px
            )

        self._apply_pixmaps(left_px, right_px)

    def _apply_pixmaps(self, left_px: QPixmap, right_px):
        zoom = self._render_zoom
        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)

        ann = self.settings.get_book_annotations(self.current_path)
        all_hls = ann.get("highlights", [])
        bms = set(ann.get("bookmarks", []))

        lp = self.current_page
        left_words = self._get_words_cached(lp)
        left_hls = self._page_highlights(all_hls, lp)
        self.lbl_left_page.links = self.pdf_service.get_page_links(lp, left_words)
        self.lbl_left_page.set_page_data(left_px, lp, zoom, left_words, left_hls, lp in bms)

        show_dual_canvas = is_dual and not (is_cover_single and lp == 0)
        visible_pages = [lp] if not left_px.isNull() else []

        if show_dual_canvas and right_px and not right_px.isNull():
            rp = lp + 1
            right_words = self._get_words_cached(rp)
            right_hls = self._page_highlights(all_hls, rp)
            self.lbl_right_page.links = self.pdf_service.get_page_links(rp, right_words)
            self.lbl_right_page.set_page_data(right_px, rp, zoom, right_words, right_hls, rp in bms)
            self.lbl_right_page.show()
            visible_pages.append(rp)
        else:
            self.lbl_right_page.hide()

        if self._reading_session:
            if self.pdf_service.epub and visible_pages:
                with self.pdf_service.lock:
                    visible_pages = self.pdf_service.epub.visible_reference_pages(visible_pages)
            self._reading_session.show_pages(visible_pages, time.monotonic())
        self._apply_search_highlights_to_sheets()
        if not self._fullscreen_scroll or self._fullscreen_scroll[0] != lp:
            self.canvas.verticalScrollBar().setValue(0)
        if self._restore_scroll and self._restore_scroll[0] == lp:
            _, horizontal, vertical = self._restore_scroll
            self._restore_scroll = None
            self.page_stage.layout().activate()
            self.canvas.horizontalScrollBar().setValue(horizontal)
            self.canvas.verticalScrollBar().setValue(vertical)
        QTimer.singleShot(0, self._position_floating_overlays)

        if self._fullscreen_scroll:
            self._schedule_fullscreen_scroll()
        if self._link_destination:
            QTimer.singleShot(0, self, self._show_link_destination)
        self._queue_neighbor_prefetch(lp, show_dual_canvas)

    # -------------------------------------------------------------------------
    # Page prefetch
    # -------------------------------------------------------------------------
    def _queue_neighbor_prefetch(self, left_p: int, show_dual_canvas: bool):
        total = self.pdf_service.page_count
        step = 2 if show_dual_canvas else 1
        visible_pages = {left_p}
        if show_dual_canvas and left_p + 1 < total:
            visible_pages.add(left_p + 1)

        targets = []
        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)

        prev_p = left_p - 1
        if is_dual and is_cover_single and prev_p == 0:
            targets.append(prev_p)
        elif is_dual and prev_p > 0:
            targets.append(prev_p - 1)
            targets.append(prev_p)
        elif not is_dual and prev_p >= 0:
            targets.append(prev_p)

        next_p = left_p + step
        if is_dual and is_cover_single and left_p == 0:
            targets.append(next_p)
            targets.append(next_p + 1)
        elif is_dual and next_p < total:
            targets.append(next_p)
            if next_p + 1 < total:
                targets.append(next_p + 1)
        elif not is_dual and next_p < total:
            targets.append(next_p)

        zoom = self._render_zoom
        fg = self.appearance.get("text_color")
        bg = self.appearance.get("bg_color")
        dpr = self.devicePixelRatioF()
        preserve = self.appearance.get("preserve_images", True)

        for p in targets:
            if p in visible_pages or not (0 <= p < total):
                continue
            key = (self.current_path, p, zoom, fg, bg, dpr, preserve)
            if self.cache_service.get_page_pixmap(key) is None:
                worker = PagePrefetchWorker(
                    self.render_request_id, self.current_path, self.pdf_service, self.render_service,
                    p, zoom, fg, bg, dpr, preserve_images=preserve, need_words=True
                )
                worker.signals.prefetched.connect(self._on_page_prefetched)
                self._active_prefetch_workers.append(worker)
                self.thread_pool.start(worker)

    def _on_page_prefetched(self, req_id, path, page_num, zoom, fg, bg, dpr, preserve, qimg, words):
        if req_id != self.render_request_id or path != self.current_path:
            return
        if words is not None:
            self.cache_service.put_page_words(path, page_num, words)
        if qimg and not qimg.isNull():
            qimg.setDevicePixelRatio(dpr)
            pix = QPixmap.fromImage(qimg)
            self.cache_service.put_page_pixmap((path, page_num, zoom, fg, bg, dpr, preserve), pix)

    # -------------------------------------------------------------------------
    # Appearance and layout
    # -------------------------------------------------------------------------
    def _sync_active_chapter_ui(self):
        active_title = ""
        for p0, title, _ in self._flat_toc_nodes:
            if p0 <= self.current_page:
                active_title = title
            else:
                break

        if active_title:
            self.lbl_chapter_pill.setText(active_title)
            self.lbl_chapter_pill.setToolTip(active_title)
            self.lbl_chapter_pill.show()
        else:
            self.lbl_chapter_pill.hide()

        best_item = None
        for p0, _, item in self._flat_toc_nodes:
            if p0 <= self.current_page:
                best_item = item
            else:
                break
        if best_item is not None:
            self.toc_tree.blockSignals(True)
            self.toc_tree.setCurrentItem(best_item)
            self.toc_tree.blockSignals(False)

    def _open_appearance_popover(self):
        if self.is_fullscreen:
            self.popover.open_at(self.fs_bar.appearance, above=True)
        else:
            self.popover.open_at(self.btn_appearance)

    def _on_theme_changed(self, fg, bg):
        self.appearance.set("text_color", fg, autosave=False)
        self.appearance.set("bg_color", bg, autosave=True)
        self.popover.sync_state()
        self._apply_reading_surface()
        self.request_render()

    def _on_layout_changed(self, dual: bool):
        self.appearance.set("dual_page", dual)
        self.btn_dual.setChecked(dual)
        if self.pdf_service.epub:
            with self.pdf_service.lock:
                page = self.pdf_service.epub.live.page(self._epub_anchor)
            self.current_page = self._anchor_page = self._spread_start(page)
            self._reflow_epub()
            return
        if dual:
            if self.appearance.get("dual_cover_page", True):
                if self.current_page > 0 and self.current_page % 2 == 0:
                    self.current_page -= 1
            else:
                self.current_page -= self.current_page % 2
        self.popover.sync_state()
        self.request_render()

    def _toggle_dual_page(self):
        self._on_layout_changed(self.btn_dual.isChecked())

    def _on_cover_page_changed(self, enabled: bool):
        self.appearance.set("dual_cover_page", enabled)
        if self.pdf_service.epub:
            with self.pdf_service.lock:
                page = self.pdf_service.epub.live.page(self._epub_anchor)
            self.current_page = self._anchor_page = self._spread_start(page)
            self.request_render()
            return
        if self.appearance.get("dual_page", False):
            if enabled:
                if self.current_page > 0 and self.current_page % 2 == 0:
                    self.current_page -= 1
            else:
                self.current_page -= self.current_page % 2
            self.request_render()

    def _on_preserve_images_changed(self, enabled: bool):
        self.appearance.set("preserve_images", enabled)
        self.cache_service.clear_pages()
        self.request_render()

    def _on_fit_mode_changed(self, mode):
        self.appearance.set("fit_mode", mode)
        self.popover.sync_state()
        self.request_render()

    def step_zoom(self, delta):
        if self.pdf_service.epub:
            self._set_scale(self.appearance.get("epub_font_size") + (1 if delta > 0 else -1))
        else:
            self._set_scale(round(self.appearance.get("zoom") * 20) * 5 + round(delta * 100))

    def _set_scale(self, value):
        if self.pdf_service.epub:
            self.appearance.set("epub_font_size", max(8, min(28, value)))
            self._reflow_epub()
        else:
            self.appearance.set("fit_mode", "manual", autosave=False)
            self.appearance.set("zoom", max(30, min(400, value)) / 100)
            self.request_render()

    def _toggle_toc(self):
        self.toc_drawer.setVisible(self.btn_toc.isChecked())
        if self.pdf_service.epub:
            self._reflow_timer.start(180)
        elif self.appearance.get("fit_mode") != "manual":
            self.request_render()

    def _translate_previous_location(self):
        label = t("reader.previous_location")
        self.btn_previous_location.setToolTip(f"{label} (Alt+Left)")
        self.btn_previous_location.setAccessibleName(label)

    def return_to_previous_location(self):
        if not self._previous_location or not self.current_path:
            return
        self.lbl_left_page.destination_mark.hide()
        self.lbl_right_page.destination_mark.hide()
        page, horizontal, vertical = self._previous_location
        self._previous_location = None
        self.btn_previous_location.setEnabled(False)
        self.close_book_search_if_open()
        spread = self._spread_start(page)
        if spread == self.current_page:
            self.canvas.horizontalScrollBar().setValue(horizontal)
            self.canvas.verticalScrollBar().setValue(vertical)
        else:
            self._restore_scroll = (spread, horizontal, vertical)
            self.jump_to_page(page, remember=False)

    def _spread_start(self, page):
        if not self.appearance.get("dual_page"):
            return page
        if self.appearance.get("dual_cover_page", True):
            return page - 1 if page > 0 and page % 2 == 0 else page
        return page - page % 2

    def _remember_location(self):
        self._restore_scroll = None
        self._previous_location = (
            self.current_page, self.canvas.horizontalScrollBar().value(),
            self.canvas.verticalScrollBar().value(),
        )
        self.btn_previous_location.setEnabled(True)

    def jump_to_page(self, target_0based, *, remember=True):
        total = self.pdf_service.page_count
        if total == 0:
            return
        target = self._spread_start(max(0, min(total - 1, target_0based)))
        if target == self.current_page:
            return
        if remember:
            self._remember_location()
        self.current_page = target
        self.request_render()

    def prev_page(self):
        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)

        if is_dual:
            if is_cover_single and self.current_page == 1:
                step = 1
            else:
                step = 2
        else:
            step = 1

        if self.current_page > 0:
            self.current_page = max(0, self.current_page - step)
            self.request_render()

    def next_page(self):
        is_dual = self.appearance.get("dual_page", False)
        is_cover_single = self.appearance.get("dual_cover_page", True)

        if is_dual:
            if is_cover_single and self.current_page == 0:
                step = 1
            else:
                step = 2
        else:
            step = 1

        if self.current_page + step < self.pdf_service.page_count:
            self.current_page += step
            self.request_render()

    def remember_fullscreen_scroll(self):
        """Save the visible PDF position before Qt starts resizing the window."""
        if not self.current_path or self.pdf_service.epub or self.lbl_left_page.page_num != self.current_page:
            return
        zoom = self.lbl_left_page.zoom
        self._fullscreen_scroll = (
            self.current_page,
            self.canvas.horizontalScrollBar().value() / zoom,
            self.canvas.verticalScrollBar().value() / zoom,
        )

    def _schedule_fullscreen_scroll(self):
        # Several resize events can render cached and uncached pages in sequence.
        # Only restore once the newest layout has updated its scroll ranges.
        request = self.render_request_id

        def restore():
            if request != self.render_request_id or not self._fullscreen_scroll:
                return
            page, x, y = self._fullscreen_scroll
            self._fullscreen_scroll = None
            if page == self.current_page:
                zoom = self.lbl_left_page.zoom
                self.canvas.horizontalScrollBar().setValue(round(x * zoom))
                self.canvas.verticalScrollBar().setValue(round(y * zoom))

        QTimer.singleShot(0, self, restore)

    def set_fullscreen_mode(self, active):
        self.is_fullscreen = active
        self.top_bar.setVisible(not active)
        self.bottom_bar_wrap.setVisible(not active)
        self.tts_bar.setVisible(not active and self.tts_active)
        self.btn_float_prev.hide()
        self.btn_float_next.hide()
        if active:
            self._sync_fullscreen_position()
            self._reveal_fullscreen_hud()
        else:
            self._fs_hud_timer.stop()
            self.fs_bar.hide()
        if self.isVisible() and not self.search_overlay.isVisible():
            self.canvas.setFocus()
        QTimer.singleShot(0, self._position_floating_overlays)
        if self.pdf_service.epub:
            self._reflow_timer.start(180)
        elif self.appearance.get("fit_mode") != "manual":
            self.request_render()
        elif self._fullscreen_scroll:
            self._schedule_fullscreen_scroll()

    def _refresh_overflow_menu(self):
        self._overflow_menu.clear()
        for button, key in self._overflow_tools:
            action = self._overflow_menu.addAction(button.icon(), t(key))
            action.setCheckable(button.isCheckable())
            action.setChecked(button.isChecked())
            action.triggered.connect(button.click)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 860
        self.btn_more.setVisible(narrow)
        for button, _ in self._overflow_tools:
            button.setVisible(not narrow)
        self._refresh_elided_title()
        QTimer.singleShot(0, self._position_floating_overlays)
        if self.pdf_service.epub:
            self._reflow_timer.start(180)
        elif self.pdf_service.page_count > 0 and self.appearance.get("fit_mode") != "manual":
            # Windows may report the final window size after a cached render has
            # already restored the position for the intermediate size.
            if self._fullscreen_scroll is None and self._restore_scroll is None:
                self.remember_fullscreen_scroll()
            self.request_render()

    def close_book(self):
        self.release_book()
        self.back_to_library.emit()

    def release_book(self):
        self.footnote.hide()
        self._link_destination = None
        self._fullscreen_scroll = None
        self._fs_hud_timer.stop()
        self.fs_bar.hide()
        self.popover.hide()
        self._reflow_timer.stop()
        self._flush_reading_session()
        self._reading_timer.stop()
        self._reading_session = None
        self.render_request_id += 1
        self.stop_tts()
        self.close_book_search_if_open()
        self._cancel_active_search_worker()
        self._cancel_active_prefetch_workers()
        self._clear_all_selections()
        self.pdf_service.close_document()
        self.current_path = ""
