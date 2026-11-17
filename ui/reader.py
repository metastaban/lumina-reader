import os
import re
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QTreeWidget, QTreeWidgetItem, QSlider, QLineEdit,
    QGraphicsDropShadowEffect, QSizePolicy, QTabWidget, QListWidget,
    QListWidgetItem, QMenu
)
from PySide6.QtGui import (
    QPixmap, QColor, QCursor, QIntValidator, QFontMetrics,
    QPainter, QBrush, QPen, QPolygonF
)
from PySide6.QtCore import Qt, Signal, QPoint, QPointF, QRectF, QThreadPool, QTimer, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from config.settings import READING_PRESETS, HIGHLIGHT_COLORS
from config.i18n import t
from ui.components import (
    load_svg_icon, AppearancePopover, SelectionToolbar, NoteDialog, TtsPlayerBar
)
from workers.pdf_worker import PageRenderWorker
from workers.tts_worker import TtsSynthesizeWorker


class PageSheetLabel(QLabel):
    """Yalnızca tıklayıp sürükleyerek veya çift tıklayarak metin seçimi ve canlı TTS kelime vurgusu yapan sayfa yüzeyi."""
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
        self.highlights = []
        self.is_bookmarked = False
        self.tts_active_rects = []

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

        if self._find_nearest_word(pdf_x, pdf_y, max_dist=6.0) is not None:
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

        # 1. Kayıtlı Vurgular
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

        # 2. Canlı Sesli Okuma (TTS) Kelime Vurgusu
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

        # 3. Aktif Metin Seçimi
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

        # 4. Yer İmi Kurdelesi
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
    canvas_clicked = Signal()
    canvas_context_menu = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignCenter)
        self._dragging = False
        self._last_global_pos = QPoint()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta != 0:
                self.ctrl_wheel.emit(1 if delta > 0 else -1)
            event.accept()
        else:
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


class ReaderView(QWidget):
    back_to_library = Signal()
    toggle_fullscreen = Signal()

    def __init__(self, settings, pdf_service, render_service, cache_service, tts_service):
        super().__init__()
        self.settings = settings
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service
        self.tts_service = tts_service

        self.thread_pool = QThreadPool.globalInstance()
        self.current_path = ""
        self.full_book_title = ""
        self.current_page = 0
        self.render_request_id = 0
        self.is_fullscreen = False
        self._active_selection = None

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

        self.top_bar = QFrame()
        self.top_bar.setObjectName("ReaderTopBar")
        self.top_bar.setFixedHeight(56)
        tb = QHBoxLayout(self.top_bar)
        tb.setContentsMargins(18, 0, 18, 0)
        tb.setSpacing(12)

        self.btn_back = QPushButton(f" {t('reader.back')}")
        self.btn_back.setIcon(load_svg_icon("chevron-left", "#E4E6EB", 16))
        self.btn_back.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_back.setObjectName("GhostBtn")
        self.btn_back.clicked.connect(self.close_book)

        sep_left = QFrame()
        sep_left.setObjectName("TopBarSeparator")
        sep_left.setFixedSize(1, 24)

        self.btn_toc = QPushButton()
        self.btn_toc.setIcon(load_svg_icon("list", "#E4E6EB", 17))
        self.btn_toc.setToolTip(t("reader.toc_tooltip"))
        self.btn_toc.setCheckable(True)
        self.btn_toc.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_toc.setObjectName("IconToolBtn")
        self.btn_toc.clicked.connect(self._toggle_toc)

        self.lbl_book_title = QLabel("")
        self.lbl_book_title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_book_title.setMinimumWidth(80)
        self.lbl_book_title.setStyleSheet("font-size: 14px; font-weight: 600; color: #F8FAFC;")

        self.btn_bookmark = QPushButton()
        self.btn_bookmark.setIcon(load_svg_icon("bookmark", "#A1A1AA", 17))
        self.btn_bookmark.setToolTip(t("reader.bookmark_add"))
        self.btn_bookmark.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_bookmark.setObjectName("IconToolBtn")
        self.btn_bookmark.clicked.connect(self.toggle_current_bookmark)

        self.btn_fav = QPushButton()
        self.btn_fav.setIcon(load_svg_icon("star", "#A1A1AA", 17))
        self.btn_fav.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fav.setObjectName("IconToolBtn")
        self.btn_fav.clicked.connect(self._toggle_current_favorite)

        self.lbl_progress_pill = QLabel("%0")
        self.lbl_progress_pill.setAlignment(Qt.AlignCenter)
        self.lbl_progress_pill.setStyleSheet(
            "background-color: rgba(59, 130, 246, 0.12); "
            "color: #60A5FA; "
            "border: 1px solid rgba(59, 130, 246, 0.25); "
            "border-radius: 12px; "
            "padding: 3px 12px; "
            "font-size: 11.5px; "
            "font-weight: 600;"
        )

        tool_cluster = QFrame()
        tool_cluster.setObjectName("TopBarToolCluster")
        tc_layout = QHBoxLayout(tool_cluster)
        tc_layout.setContentsMargins(4, 3, 4, 3)
        tc_layout.setSpacing(4)

        self.btn_tts = QPushButton(f" {t('reader.listen')}")
        self.btn_tts.setIcon(load_svg_icon("headphones", "#E4E6EB", 15))
        self.btn_tts.setToolTip(t("reader.listen_tooltip"))
        self.btn_tts.setCheckable(True)
        self.btn_tts.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_tts.setObjectName("ClusterBtn")
        self.btn_tts.clicked.connect(self.toggle_tts)

        self.btn_dual = QPushButton(f" {t('reader.dual_page')}")
        self.btn_dual.setIcon(load_svg_icon("columns", "#E4E6EB", 15))
        self.btn_dual.setToolTip(t("reader.dual_tooltip"))
        self.btn_dual.setCheckable(True)
        self.btn_dual.setChecked(self.settings.get("dual_page", False))
        self.btn_dual.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_dual.setObjectName("ClusterBtn")
        self.btn_dual.clicked.connect(self._toggle_dual_page)

        self.btn_appearance = QPushButton(f" {t('reader.appearance')}")
        self.btn_appearance.setIcon(load_svg_icon("sliders", "#E4E6EB", 15))
        self.btn_appearance.setToolTip(t("reader.appearance_tooltip"))
        self.btn_appearance.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_appearance.setObjectName("ClusterBtn")
        self.btn_appearance.clicked.connect(self._open_appearance_popover)

        sep_cluster = QFrame()
        sep_cluster.setObjectName("TopBarSeparator")
        sep_cluster.setFixedSize(1, 18)

        self.btn_fs = QPushButton()
        self.btn_fs.setIcon(load_svg_icon("maximize", "#E4E6EB", 15))
        self.btn_fs.setToolTip(t("reader.fullscreen_tooltip"))
        self.btn_fs.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fs.setObjectName("ClusterBtn")
        self.btn_fs.clicked.connect(self.toggle_fullscreen.emit)

        tc_layout.addWidget(self.btn_tts)
        tc_layout.addWidget(self.btn_dual)
        tc_layout.addWidget(self.btn_appearance)
        tc_layout.addWidget(sep_cluster)
        tc_layout.addWidget(self.btn_fs)

        tb.addWidget(self.btn_back)
        tb.addWidget(sep_left)
        tb.addWidget(self.btn_toc)
        tb.addSpacing(4)
        tb.addWidget(self.lbl_book_title, 1)
        tb.addWidget(self.btn_bookmark)
        tb.addWidget(self.btn_fav)
        tb.addWidget(self.lbl_progress_pill)
        tb.addSpacing(8)
        tb.addWidget(tool_cluster)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.toc_drawer = QFrame()
        self.toc_drawer.setObjectName("TocDrawer")
        self.toc_drawer.setFixedWidth(300)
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
        self.notes_list.setWordWrap(True)
        self.notes_list.itemClicked.connect(self._on_note_item_clicked)

        self.side_tabs.addTab(self.toc_tree, t("drawer.tab.toc"))
        self.side_tabs.addTab(self.bookmarks_list, t("drawer.tab.bookmarks", count=0))
        self.side_tabs.addTab(self.notes_list, t("drawer.tab.notes", count=0))
        toc_layout.addWidget(self.side_tabs)

        self.canvas_wrapper = QWidget()
        cw_layout = QVBoxLayout(self.canvas_wrapper)
        cw_layout.setContentsMargins(0, 0, 0, 0)
        cw_layout.setSpacing(0)

        self.canvas = ReaderCanvas()
        self.canvas.ctrl_wheel.connect(lambda d: self.step_zoom(d * 0.05))
        self.canvas.canvas_clicked.connect(self._clear_all_selections)
        self.canvas.canvas_context_menu.connect(
            lambda pos: self._show_reader_context_menu(self.lbl_left_page, pos, None)
        )

        self.page_stage = QWidget()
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

        self.selection_toolbar = SelectionToolbar(self.canvas_wrapper)
        self.selection_toolbar.listen_clicked.connect(self._read_active_selection)
        self.selection_toolbar.copy_clicked.connect(self.copy_selected_text)
        self.selection_toolbar.highlight_clicked.connect(self._highlight_active_selection)
        self.selection_toolbar.note_clicked.connect(self._add_note_to_active_selection)

        btn_fs_qss = """
            QPushButton {
                background-color: rgba(14, 16, 23, 0.85);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
            QPushButton:hover {
                background-color: rgba(37, 99, 235, 0.90);
                border: 1px solid rgba(96, 165, 250, 0.60);
            }
        """
        self.btn_exit_fs = QPushButton(self.canvas_wrapper)
        self.btn_exit_fs.setIcon(load_svg_icon("minimize", "#F4F4F5", 17))
        self.btn_exit_fs.setFixedSize(40, 40)
        self.btn_exit_fs.setStyleSheet(btn_fs_qss)
        self.btn_exit_fs.setToolTip(t("reader.exit_fullscreen_tooltip"))
        self.btn_exit_fs.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_exit_fs.clicked.connect(self.toggle_fullscreen.emit)
        self.btn_exit_fs.hide()

        self.lbl_fs_status = QLabel("%0  •  1 / 1", self.canvas_wrapper)
        self.lbl_fs_status.setAlignment(Qt.AlignCenter)
        self.lbl_fs_status.setStyleSheet("""
            background-color: rgba(14, 16, 23, 0.85);
            color: #F8FAFC;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 14px;
            padding: 7px 14px;
            font-size: 12.5px;
            font-weight: 600;
        """)
        self.lbl_fs_status.hide()

        body.addWidget(self.toc_drawer)
        body.addWidget(self.canvas_wrapper, 1)

        # --- TTS MINI OYNATICI ÇUBUĞU ---
        self.tts_bar = TtsPlayerBar(self.settings, self)
        self.tts_bar.play_pause_clicked.connect(self._on_tts_play_pause)
        self.tts_bar.stop_clicked.connect(self.stop_tts)
        self.tts_bar.voice_changed.connect(self._on_tts_voice_changed)
        self.tts_bar.speed_changed.connect(self._on_tts_speed_changed)
        self.tts_bar.auto_next_toggled.connect(lambda v: self.settings.set("tts_auto_next", v))
        self.tts_bar.word_track_toggled.connect(self._on_tts_word_track_toggled)

        # --- ALT SAYFA ÇUBUĞU ---
        self.bottom_bar_wrap = QFrame()
        self.bottom_bar_wrap.setObjectName("ReaderBottomBar")
        self.bottom_bar_wrap.setFixedHeight(50)
        bb = QHBoxLayout(self.bottom_bar_wrap)
        bb.setContentsMargins(22, 0, 22, 0)
        bb.setSpacing(14)

        btn_prev = QPushButton()
        btn_prev.setIcon(load_svg_icon("chevron-left", "#E4E6EB", 16))
        btn_prev.setCursor(QCursor(Qt.PointingHandCursor))
        btn_prev.setObjectName("IconToolBtn")
        btn_prev.clicked.connect(self.prev_page)

        self.page_slider = QSlider(Qt.Horizontal)
        self.page_slider.setMinimum(1)
        self.page_slider.setCursor(QCursor(Qt.PointingHandCursor))
        self.page_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 4px;
                background: rgba(255, 255, 255, 0.08);
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #3B82F6;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #F8FAFC;
                border: 1px solid rgba(0,0,0,0.1);
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }
            QSlider::handle:horizontal:hover {
                background: #60A5FA;
                width: 16px;
                height: 16px;
                margin: -6px 0;
                border-radius: 8px;
            }
        """)
        self.page_slider.valueChanged.connect(self._on_slider_moved)
        self.page_slider.sliderReleased.connect(self._on_slider_released)

        self.page_validator = QIntValidator(1, 1, self)
        self.page_input = QLineEdit("1")
        self.page_input.setFixedWidth(56)
        self.page_input.setAlignment(Qt.AlignCenter)
        self.page_input.setValidator(self.page_validator)
        self.page_input.setToolTip(t("reader.page_input_tooltip"))
        self.page_input.setStyleSheet("""
            QLineEdit {
                background-color: #141824;
                color: #F8FAFC;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                padding: 4px 6px;
                font-size: 13px;
                font-weight: 600;
            }
            QLineEdit:focus {
                border: 1px solid #3B82F6;
            }
        """)
        self.page_input.returnPressed.connect(self._on_page_input_submitted)

        self.lbl_total_pages = QLabel("/ 1")
        self.lbl_total_pages.setMinimumWidth(48)
        self.lbl_total_pages.setStyleSheet("color: #94A3B8; font-size: 12.5px; font-weight: 600;")

        btn_next = QPushButton()
        btn_next.setIcon(load_svg_icon("chevron-right", "#E4E6EB", 16))
        btn_next.setCursor(QCursor(Qt.PointingHandCursor))
        btn_next.setObjectName("IconToolBtn")
        btn_next.clicked.connect(self.next_page)

        bb.addWidget(btn_prev)
        bb.addWidget(self.page_slider, 1)
        bb.addWidget(self.page_input)
        bb.addWidget(self.lbl_total_pages)
        bb.addWidget(btn_next)

        root.addWidget(self.top_bar)
        root.addLayout(body, 1)
        root.addWidget(self.tts_bar)
        root.addWidget(self.bottom_bar_wrap)

        self.popover = AppearancePopover(self.settings, self)
        self.popover.theme_changed.connect(self._on_theme_changed)
        self.popover.layout_changed.connect(self._on_layout_changed)
        self.popover.fit_mode_changed.connect(self._on_fit_mode_changed)
        self.popover.zoom_step.connect(self.step_zoom)

    def retranslate_ui(self):
        self.btn_back.setText(f" {t('reader.back')}")
        self.btn_toc.setToolTip(t("reader.toc_tooltip"))
        self.btn_tts.setText(f" {t('reader.listen')}")
        self.btn_tts.setToolTip(t("reader.listen_tooltip"))
        self.btn_dual.setText(f" {t('reader.dual_page')}")
        self.btn_dual.setToolTip(t("reader.dual_tooltip"))
        self.btn_appearance.setText(f" {t('reader.appearance')}")
        self.btn_appearance.setToolTip(t("reader.appearance_tooltip"))
        self.btn_fs.setToolTip(t("reader.fullscreen_tooltip"))
        self.btn_exit_fs.setToolTip(t("reader.exit_fullscreen_tooltip"))
        self.page_input.setToolTip(t("reader.page_input_tooltip"))
        self.side_tabs.setTabText(0, t("drawer.tab.toc"))
        self.selection_toolbar.retranslate_ui()
        self.popover.retranslate_ui()
        self.tts_bar.retranslate_ui()
        self._sync_bookmark_button()
        self._sync_favorite_button()
        self._refresh_annotations_drawer()

    # =========================================================================
    # SESLİ OKUMA (TTS) MOTORU VE CANLI KELİME SENKRONİZASYONU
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

        cache_key = (self.current_path, page_num, voice, speed)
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

    def _prefetch_next_page(self, next_page_num: int):
        if not (0 <= next_page_num < self.pdf_service.page_count):
            return
        voice = self.settings.get("tts_voice", "tr-TR-EmelNeural")
        speed = float(self.settings.get("tts_speed", 1.0))
        cache_key = (self.current_path, next_page_num, voice, speed)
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
                    self.jump_to_page(next_p)
                self.start_tts_for_page(next_p)
                return

        self.tts_bar.set_playing_state(False)

    def _on_tts_playback_state(self, state):
        is_playing = (state == QMediaPlayer.PlaybackState.PlayingState)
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
    # SAYFA ÇİZİMİ, SEÇİM, VURGU VE SAĞ TIK MENÜSÜ
    # =========================================================================
    def _create_sheet_label(self):
        sheet = PageSheetLabel()
        sheet.text_selected.connect(self._on_sheet_text_selected)
        sheet.selection_cleared.connect(self._on_sheet_selection_cleared)
        sheet.pan_started.connect(self.canvas.start_pan)
        sheet.pan_moved.connect(self.canvas.move_pan)
        sheet.pan_ended.connect(self.canvas.end_pan)
        sheet.context_menu_requested.connect(self._show_reader_context_menu)
        return sheet

    def _apply_reading_surface(self):
        bg_hex = f"#{self.settings.get('bg_color'):06x}"
        self.canvas.setStyleSheet(f"QScrollArea {{ background-color: {bg_hex}; border: none; }}")
        self.page_stage.setStyleSheet(f"background-color: {bg_hex};")

    def _refresh_elided_title(self):
        if not self.full_book_title:
            return
        fm = QFontMetrics(self.lbl_book_title.font())
        avail = max(120, self.lbl_book_title.width() - 8)
        self.lbl_book_title.setText(fm.elidedText(self.full_book_title, Qt.ElideRight, avail))
        self.lbl_book_title.setToolTip(self.full_book_title)

    def _position_fullscreen_hud(self):
        if not self.is_fullscreen:
            return
        w = self.canvas_wrapper.width()
        h = self.canvas_wrapper.height()
        sb_w = self.canvas.verticalScrollBar().width() if self.canvas.verticalScrollBar().isVisible() else 0
        right_margin = 16 + sb_w

        self.btn_exit_fs.move(max(12, w - right_margin - self.btn_exit_fs.width()), 16)
        self.btn_exit_fs.raise_()

        self.lbl_fs_status.adjustSize()
        self.lbl_fs_status.move(
            max(12, w - right_margin - self.lbl_fs_status.width()),
            max(12, h - 20 - self.lbl_fs_status.height())
        )
        self.lbl_fs_status.raise_()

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

    def _highlight_active_selection(self, color_hex: str):
        if not self._active_selection or not self.current_path:
            return
        _, page_num, rects, text = self._active_selection
        self.settings.add_highlight(self.current_path, page_num, rects, text, color_hex)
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
                self.current_path, page_num, rects, text, "#FACC15", note=dlg.note_text
            )
            self._clear_all_selections()
            self._refresh_page_overlays()
            self._refresh_annotations_drawer()

    def _add_note_to_page(self, page_num: int):
        if not self.current_path:
            return
        dlg = NoteDialog(t("dialog.note.page_title", page=page_num + 1), parent=self)
        if dlg.exec() and dlg.note_text:
            self.settings.add_page_note(self.current_path, page_num, dlg.note_text)
            self._refresh_annotations_drawer()

    def toggle_current_bookmark(self):
        self.toggle_page_bookmark(self.current_page)

    def toggle_page_bookmark(self, page_num: int):
        if not self.current_path:
            return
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

    def _refresh_page_overlays(self):
        if not self.current_path:
            return
        ann = self.settings.get_book_annotations(self.current_path)
        all_hls = ann.get("highlights", [])
        bms = set(ann.get("bookmarks", []))

        lp = self.lbl_left_page.page_num
        self.lbl_left_page.highlights = [h for h in all_hls if h.get("page") == lp]
        self.lbl_left_page.is_bookmarked = lp in bms
        self.lbl_left_page.update()

        if self.lbl_right_page.isVisible():
            rp = self.lbl_right_page.page_num
            self.lbl_right_page.highlights = [h for h in all_hls if h.get("page") == rp]
            self.lbl_right_page.is_bookmarked = rp in bms
            self.lbl_right_page.update()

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

        dual = self.settings.get("dual_page", False)
        act_dual = menu.addAction(
            load_svg_icon("columns", "#60A5FA" if dual else "#E4E6EB", 14),
            t("ctx.to_single") if dual else t("ctx.to_dual")
        )

        fit_menu = menu.addMenu(t("ctx.scaling"))
        act_fit_w = fit_menu.addAction(t("popover.fit_width"))
        act_fit_p = fit_menu.addAction(t("popover.fit_page"))
        fit_menu.addSeparator()
        act_zoom_in = fit_menu.addAction(t("ctx.zoom_in"))
        act_zoom_out = fit_menu.addAction(t("ctx.zoom_out"))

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
            dlg = NoteDialog(
                t("dialog.note.highlight_title"),
                initial_text=hit_hl.get("note", ""),
                quote_text=hit_hl.get("text", ""),
                parent=self
            )
            if dlg.exec():
                self.settings.update_highlight_note(self.current_path, hit_hl["id"], dlg.note_text)
                self._refresh_page_overlays()
                self._refresh_annotations_drawer()
        elif chosen == act_del_hl and hit_hl:
            self.settings.remove_highlight(self.current_path, hit_hl["id"])
            self._refresh_page_overlays()
            self._refresh_annotations_drawer()
        elif chosen == act_bm:
            self.toggle_page_bookmark(target_page)
        elif chosen == act_page_note:
            self._add_note_to_page(target_page)
        elif chosen == act_dual:
            self._on_layout_changed(not dual)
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

            for page, kind, obj in combined:
                if kind == "highlight":
                    snippet = obj.get("text", "").replace("\n", " ")
                    if len(snippet) > 90:
                        snippet = snippet[:87] + "..."
                    note_txt = obj.get("note", "")
                    hdr = t("drawer.highlight_header", page=page + 1)
                    label = f"{hdr}  “{snippet}”"
                    if note_txt:
                        label += f"\n📝 {note_txt}"
                else:
                    hdr = t("drawer.page_note_header", page=page + 1)
                    label = f"{hdr}\n📝 {obj.get('text', '')}"

                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, (page, kind, obj))
                self.notes_list.addItem(item)

    def _on_bookmark_item_clicked(self, item):
        page = item.data(Qt.UserRole)
        if isinstance(page, int):
            self.jump_to_page(page)

    def _on_note_item_clicked(self, item):
        payload = item.data(Qt.UserRole)
        if isinstance(payload, tuple):
            page, _, _ = payload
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

    def open_book(self, file_path):
        self.stop_tts()
        self.tts_prefetch_cache.clear()
        self.current_path = file_path
        self._clear_all_selections()
        self.cache_service.clear_pages()
        total = self.pdf_service.open_document(file_path)

        state = self.settings.get_book_state(file_path)
        self.current_page = min(state.get("page", 0), max(0, total - 1))
        if self.settings.get("dual_page"):
            self.current_page -= self.current_page % 2

        self.full_book_title = state.get("title") or os.path.splitext(os.path.basename(file_path))[0]
        self._refresh_elided_title()
        self._sync_favorite_button()
        self._sync_bookmark_button()
        self._apply_reading_surface()

        self.btn_dual.setChecked(self.settings.get("dual_page", False))
        self.page_validator.setRange(1, max(1, total))
        self.lbl_total_pages.setText(f"/ {total}")

        self.page_slider.blockSignals(True)
        self.page_slider.setMaximum(max(1, total))
        self.page_slider.setValue(self.current_page + 1)
        self.page_slider.blockSignals(False)

        self._populate_toc()
        self._refresh_annotations_drawer()
        self.request_render()
        self.canvas.setFocus()

    def _populate_toc(self):
        self.toc_tree.clear()
        toc = self.pdf_service.get_toc()
        if not toc:
            item = QTreeWidgetItem([t("drawer.empty.toc")])
            item.setDisabled(True)
            self.toc_tree.addTopLevelItem(item)
            return

        stack = [(0, self.toc_tree.invisibleRootItem())]
        for level, title, page_1based in toc:
            node = QTreeWidgetItem([title.strip()])
            node.setData(0, Qt.UserRole, max(0, page_1based - 1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else self.toc_tree.invisibleRootItem()
            parent.addChild(node)
            stack.append((level, node))
        self.toc_tree.expandToDepth(0)

    def _on_toc_clicked(self, item):
        page = item.data(0, Qt.UserRole)
        if isinstance(page, int):
            self.jump_to_page(page)

    def _compute_zoom(self):
        pw, ph = self.pdf_service.get_page_size(self.current_page)
        vp = self.canvas.viewport().size()
        avail_w = max(240, vp.width() - 50)
        avail_h = max(200, vp.height() - 50)

        dual = self.settings.get("dual_page", False)
        target_w = (avail_w - 20) / 2.0 if dual else avail_w

        mode = self.settings.get("fit_mode", "fit_width")
        if mode == "fit_width":
            z = max(0.3, min(4.0, target_w / max(1.0, pw)))
            return int(z * 1000) / 1000.0
        elif mode == "fit_page":
            z = max(0.3, min(4.0, min(target_w / max(1.0, pw), avail_h / max(1.0, ph))))
            return int(z * 1000) / 1000.0
        return round(self.settings.get("zoom", 1.35), 3)

    def _get_words_cached(self, page_num: int) -> list:
        cached = self.cache_service.get_page_words(self.current_path, page_num)
        if cached is not None:
            return cached
        words = self.pdf_service.get_page_words(page_num)
        self.cache_service.put_page_words(self.current_path, page_num, words)
        return words

    def request_render(self):
        if self.pdf_service.page_count == 0:
            return

        self._clear_all_selections()
        zoom = self._compute_zoom()
        self.settings.set("zoom", zoom, autosave=False)
        self.popover.sync_state()

        dual = self.settings.get("dual_page", False)
        fg = self.settings.get("text_color")
        bg = self.settings.get("bg_color")
        dpr = self.devicePixelRatioF()
        total = self.pdf_service.page_count

        percent = int(((self.current_page + 1) / max(1, total)) * 100)
        self.lbl_progress_pill.setText(f"%{percent}")
        self.lbl_fs_status.setText(f"%{percent}  •  {self.current_page + 1} / {total}")
        self.page_input.setText(str(self.current_page + 1))
        self.lbl_total_pages.setText(f"/ {total}")
        self._sync_bookmark_button()
        self._position_fullscreen_hud()

        self.page_slider.blockSignals(True)
        self.page_slider.setValue(self.current_page + 1)
        self.page_slider.blockSignals(False)

        self.settings.update_book_progress(self.current_path, self.current_page, total)

        key_l = (self.current_path, self.current_page, zoom, fg, bg, dpr)
        cached_l = self.cache_service.get_page_pixmap(key_l)
        cached_r = None
        if dual and (self.current_page + 1) < total:
            key_r = (self.current_path, self.current_page + 1, zoom, fg, bg, dpr)
            cached_r = self.cache_service.get_page_pixmap(key_r)

        if cached_l and (not dual or (self.current_page + 1) >= total or cached_r):
            self._apply_pixmaps(cached_l, cached_r)
            return

        self.render_request_id += 1
        worker = PageRenderWorker(
            self.render_request_id, self.pdf_service, self.render_service,
            self.current_page, dual, zoom, fg, bg, dpr
        )
        worker.signals.rendered.connect(self._on_page_rendered)
        self.thread_pool.start(worker)

    def _on_page_rendered(self, req_id, page_num, left_img, right_img):
        if req_id != self.render_request_id or page_num != self.current_page:
            return

        dpr = self.devicePixelRatioF()
        zoom = round(self.settings.get("zoom", 1.35), 3)
        fg = self.settings.get("text_color")
        bg = self.settings.get("bg_color")

        left_px = QPixmap()
        if left_img and not left_img.isNull():
            left_img.setDevicePixelRatio(dpr)
            left_px = QPixmap.fromImage(left_img)
            self.cache_service.put_page_pixmap(
                (self.current_path, page_num, zoom, fg, bg, dpr), left_px
            )

        right_px = None
        if right_img and not right_img.isNull():
            right_img.setDevicePixelRatio(dpr)
            right_px = QPixmap.fromImage(right_img)
            self.cache_service.put_page_pixmap(
                (self.current_path, page_num + 1, zoom, fg, bg, dpr), right_px
            )

        self._apply_pixmaps(left_px, right_px)

    def _apply_pixmaps(self, left_px: QPixmap, right_px):
        zoom = self.settings.get("zoom", 1.35)
        ann = self.settings.get_book_annotations(self.current_path)
        all_hls = ann.get("highlights", [])
        bms = set(ann.get("bookmarks", []))

        lp = self.current_page
        left_words = self._get_words_cached(lp)
        left_hls = [h for h in all_hls if h.get("page") == lp]
        self.lbl_left_page.set_page_data(left_px, lp, zoom, left_words, left_hls, lp in bms)

        if self.settings.get("dual_page") and right_px and not right_px.isNull():
            rp = lp + 1
            right_words = self._get_words_cached(rp)
            right_hls = [h for h in all_hls if h.get("page") == rp]
            self.lbl_right_page.set_page_data(right_px, rp, zoom, right_words, right_hls, rp in bms)
            self.lbl_right_page.show()
        else:
            self.lbl_right_page.hide()

        self.canvas.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, self._position_fullscreen_hud)

    def _open_appearance_popover(self):
        self.popover.sync_state()
        pos = self.btn_appearance.mapToGlobal(
            QPoint(self.btn_appearance.width() - self.popover.width(), self.btn_appearance.height() + 8)
        )
        self.popover.move(pos)
        self.popover.show()

    def _on_theme_changed(self, fg, bg):
        self.settings.set("text_color", fg, autosave=False)
        self.settings.set("bg_color", bg, autosave=True)
        self.popover.sync_state()
        self._apply_reading_surface()
        self.request_render()

    def _on_layout_changed(self, dual):
        self.settings.set("dual_page", dual)
        self.btn_dual.setChecked(dual)
        if dual:
            self.current_page -= self.current_page % 2
        self.request_render()

    def _toggle_dual_page(self):
        self._on_layout_changed(self.btn_dual.isChecked())

    def _on_fit_mode_changed(self, mode):
        self.settings.set("fit_mode", mode)
        self.popover.sync_state()
        self.request_render()

    def step_zoom(self, delta):
        self.settings.set("fit_mode", "manual", autosave=False)
        snapped = round(self.settings.get("zoom", 1.35) * 20) / 20.0
        new_zoom = round(max(0.30, min(4.00, snapped + delta)), 2)
        self.settings.set("zoom", new_zoom)
        self.popover.sync_state()
        self.request_render()

    def _toggle_toc(self):
        self.toc_drawer.setVisible(self.btn_toc.isChecked())
        if self.settings.get("fit_mode") != "manual":
            self.request_render()

    def _on_slider_moved(self, val):
        self.page_input.setText(str(val))

    def _on_slider_released(self):
        self.jump_to_page(self.page_slider.value() - 1)

    def _on_page_input_submitted(self):
        text = self.page_input.text().strip()
        if text.isdigit():
            self.jump_to_page(int(text) - 1)
        else:
            self.page_input.setText(str(self.current_page + 1))
        self.canvas.setFocus()

    def jump_to_page(self, target_0based):
        total = self.pdf_service.page_count
        if total == 0:
            return
        target = max(0, min(total - 1, target_0based))
        if self.settings.get("dual_page"):
            target -= target % 2
        self.current_page = target
        self.request_render()

    def prev_page(self):
        step = 2 if self.settings.get("dual_page") else 1
        if self.current_page > 0:
            self.current_page = max(0, self.current_page - step)
            self.request_render()

    def next_page(self):
        step = 2 if self.settings.get("dual_page") else 1
        if self.current_page + step < self.pdf_service.page_count:
            self.current_page += step
            self.request_render()

    def set_fullscreen_mode(self, active):
        self.is_fullscreen = active
        self.top_bar.setVisible(not active)
        self.bottom_bar_wrap.setVisible(not active)
        self.tts_bar.setVisible(not active and self.tts_active)
        self.btn_exit_fs.setVisible(active)
        self.lbl_fs_status.setVisible(active)
        if active:
            QTimer.singleShot(0, self._position_fullscreen_hud)
        if self.settings.get("fit_mode") != "manual":
            self.request_render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_elided_title()
        QTimer.singleShot(0, self._position_fullscreen_hud)
        if self.pdf_service.page_count > 0 and self.settings.get("fit_mode") != "manual":
            self.request_render()

    def close_book(self):
        self.stop_tts()
        self._clear_all_selections()
        self.pdf_service.close_document()
        self.back_to_library.emit()