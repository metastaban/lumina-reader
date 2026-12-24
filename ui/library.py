import os
import sys
import time
import subprocess
from PySide6.QtWidgets import (
    QCheckBox, QSizePolicy,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog,
    QScrollArea, QGridLayout, QFrame, QLineEdit, QProgressBar,
    QMessageBox, QMenu
)
from PySide6.QtGui import (
    QCursor, QPixmap, QPainter, QPainterPath, QColor, QAction,
    QDesktopServices, QLinearGradient, QRadialGradient, QPen
)
from PySide6.QtCore import Qt, Signal, QThreadPool, QEvent, QTimer, QRectF, QPointF, QUrl
from ui.book_card import BookCard
from ui.library_actions import LibraryActions
from ui.archive_view import ArchiveBookDialog
from ui.components import (
    load_svg_icon, BufferingView, load_brand_pixmap,
    AddLibraryDialog, RenameLibraryDialog, ModernComboBox,
    RemoveBookDialog, SegmentedControl
)
from workers.document_worker import MultiLibraryScanWorker
from ui.theme import palette_color, set_icon_label, set_style
from config.i18n import t, Translator
from config.formats import book_format
from config.text_search import search_key, sort_key


class CollapsibleSectionHeader(QFrame):
    """Keyboard- and mouse-operable heading for a collapsible sidebar section."""
    toggled = Signal(bool)

    def __init__(self, title: str):
        super().__init__()
        self._base_title = title
        self._expanded = True
        self.setObjectName("SidebarSectionToggle")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(24)
        self.setFocusPolicy(Qt.StrongFocus)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 4, 0)
        layout.setSpacing(4)

        self.lbl_title = QLabel()
        self.arrow = QLabel()
        self.arrow.setFixedWidth(12)
        self.lbl_title.setObjectName("SidebarSectionLabel")
        set_style(self.lbl_title, "padding: 0px;")
        layout.addWidget(self.arrow)
        layout.addWidget(self.lbl_title)
        layout.addStretch()
        self._sync_text()

    def set_title(self, title: str):
        self._base_title = title
        self._sync_text()

    def _sync_text(self):
        icon = "chevron-down" if self._expanded else "chevron-right"
        set_icon_label(self.arrow, load_svg_icon(icon, "#64748B"), 12)
        self.lbl_title.setText(self._base_title)
        self.setAccessibleName(self._base_title)

    def _toggle(self):
        self._expanded = not self._expanded
        self._sync_text()
        self.toggled.emit(self._expanded)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._toggle()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._toggle()
            return
        super().keyPressEvent(event)


class SidebarNavItem(QFrame):
    clicked = Signal(str)
    context_requested = Signal(str, object)

    def __init__(self, key, title, icon_name, allow_context=False):
        super().__init__()
        self.key = key
        self.icon_name = icon_name
        self.allow_context = allow_context
        self._active = False
        self.setObjectName("SidebarNavItem")
        self.setProperty("active", False)
        self.setFixedHeight(35)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.setCursor(QCursor(Qt.PointingHandCursor))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(9)

        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(16, 16)
        self.lbl_icon.setAlignment(Qt.AlignCenter)

        self.lbl_text = QLabel(title)
        self.lbl_text.setTextFormat(Qt.PlainText)
        self.lbl_text.setMinimumWidth(0)
        self.lbl_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_text.setObjectName("NavItemText")
        self.lbl_text.setToolTip(title)

        self.lbl_badge = QLabel("0")
        self.lbl_badge.setObjectName("NavItemBadge")
        self.lbl_badge.setAlignment(Qt.AlignCenter)

        layout.addWidget(self.lbl_icon)
        layout.addWidget(self.lbl_text, 1)
        layout.addWidget(self.lbl_badge)
        self._refresh_visuals()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        label = self.lbl_text
        label.setText(label.fontMetrics().elidedText(label.toolTip(), Qt.ElideRight, label.width()))

    def set_title(self, title: str):
        self.lbl_text.setText(title)
        self.lbl_text.setToolTip(title)
        self.setAccessibleName(title)

    def set_active(self, active: bool):
        self._active = active
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self._refresh_visuals()

    def set_count(self, count: int):
        self.lbl_badge.setText(str(count))

    def _refresh_visuals(self):
        color = "#60A5FA" if self._active else "#94A3B8"
        set_icon_label(self.lbl_icon, load_svg_icon(self.icon_name, color), 15)
        set_style(self.lbl_text,
            f"font-size: 12.5px; font-weight: {'600' if self._active else '500'}; "
            f"color: {'#F8FAFC' if self._active else '#94A3B8'};"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit(self.key)
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        if self.allow_context:
            self.context_requested.emit(self.key, event.globalPos())


class CollectionItem(SidebarNavItem):
    book_dropped = Signal(str, str)

    def __init__(self, key, title):
        super().__init__(key, title, "layers", allow_context=True)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        source = event.source()
        if (isinstance(source, BookCard) and source.window() == self.window()
                and event.mimeData().hasFormat(BookCard.DRAG_TYPE)):
            self.setProperty("dropTarget", True)
            self.style().polish(self)
            event.acceptProposedAction()
        else:
            event.ignore()

    def _clear_drop(self):
        self.setProperty("dropTarget", False)
        self.style().polish(self)
        self.update()

    def dragLeaveEvent(self, event):
        self._clear_drop()
        event.accept()

    def dropEvent(self, event):
        self._clear_drop()
        event.acceptProposedAction()
        self.book_dropped.emit(self.key, event.source().file_path)


class LibrarySectionHeader(QFrame):
    """Heading for a library group in the combined catalog."""

    def __init__(self, library_name: str, folder_path: str = "", parent=None):
        super().__init__(parent)
        set_style(self, "background: transparent;")
        self.setMinimumHeight(34)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 4, 4, 4)
        layout.setSpacing(10)

        icon_box = QLabel()
        icon_box.setFixedSize(24, 24)
        icon_box.setAlignment(Qt.AlignCenter)
        set_style(icon_box,
            "background-color: rgba(59, 130, 246, 0.12); "
            "border: 1px solid rgba(59, 130, 246, 0.24); "
            "border-radius: 6px;"
        )
        set_icon_label(icon_box, load_svg_icon("folder", "#60A5FA", 13), 13)

        self.lbl_name = QLabel(library_name)
        self.lbl_name.setTextFormat(Qt.PlainText)
        self.lbl_name.setWordWrap(True)
        self.lbl_name.setToolTip(library_name)
        set_style(self.lbl_name, "font-size: 15px; font-weight: 700; color: #F1F5F9; letter-spacing: -0.2px;")
        if folder_path:
            self.lbl_name.setToolTip(folder_path)

        self.lbl_count = QLabel("0")
        self.lbl_count.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_count,
            "background-color: rgba(255, 255, 255, 0.05); "
            "color: #94A3B8; "
            "border: 1px solid rgba(255, 255, 255, 0.06); "
            "border-radius: 9px; "
            "padding: 1px 8px; "
            "font-size: 11px; "
            "font-weight: 600;"
        )

        line = QFrame()
        line.setFixedHeight(1)
        set_style(line, "background-color: rgba(255, 255, 255, 0.06);")

        layout.addWidget(icon_box)
        layout.addWidget(self.lbl_name)
        layout.addWidget(self.lbl_count)
        layout.addWidget(line, 1)

    def set_count(self, visible_count: int):
        self.lbl_count.setText(str(visible_count))


class SpotlightContinueCard(QWidget):
    """Resume the current book with a background sampled from its cover."""
    resume_clicked = Signal(str)

    COVER_W = 88
    COVER_H = 126

    def __init__(self, parent=None):
        super().__init__(parent)
        set_style(self, "background: transparent;")
        self._book_path = ""
        self._ambient_px = QPixmap()
        self._raw_cover_px = QPixmap()
        self._hovered = False
        self._last_meta = None
        self._last_state = None
        self._last_lib_name = ""

        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(162)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(19, 12, 22, 12)
        layout.setSpacing(22)

        # Cover art
        self.cover_holder = QLabel()
        self.cover_holder.setFixedSize(self.COVER_W, self.COVER_H)
        self.cover_holder.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # Book information and progress
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 2, 0, 2)
        info_col.setSpacing(6)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(0, 0, 0, 0)
        badge_row.setSpacing(8)

        dot = QLabel()
        dot.setFixedSize(7, 7)
        set_style(dot, "background-color: #3B82F6; border-radius: 3px;")

        self.lbl_tag = QLabel(t("library.hero.tag"))
        set_style(self.lbl_tag,
            "color: #60A5FA; font-size: 11px; font-weight: 700; letter-spacing: 0.9px;"
        )

        self.lbl_lib_pill = QLabel("")
        set_style(self.lbl_lib_pill,
            "background-color: rgba(255, 255, 255, 0.06); "
            "color: #94A3B8; "
            "border: 1px solid rgba(255, 255, 255, 0.08); "
            "border-radius: 5px; "
            "padding: 1px 8px; "
            "font-size: 10.5px; "
            "font-weight: 600;"
        )
        self.lbl_lib_pill.hide()

        badge_row.addWidget(dot)
        badge_row.addWidget(self.lbl_tag)
        badge_row.addWidget(self.lbl_lib_pill)
        badge_row.addStretch()

        self.lbl_title = QLabel("")
        self.lbl_title.setWordWrap(True)
        set_style(self.lbl_title,
            "font-family: @editorial; color: #F8FAFC; font-size: 22px; font-weight: 700; letter-spacing: -0.3px;"
        )

        self.lbl_meta = QLabel("")
        self.lbl_meta.setWordWrap(True)
        set_style(self.lbl_meta, "color: #94A3B8; font-size: 13px; font-weight: 500;")

        prog_row = QHBoxLayout()
        prog_row.setContentsMargins(0, 4, 0, 0)
        prog_row.setSpacing(12)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setMaximumWidth(460)
        self.progress_bar.setTextVisible(False)
        set_style(self.progress_bar, """
            QProgressBar {
                background-color: rgba(255, 255, 255, 0.08);
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #60A5FA);
                border-radius: 3px;
            }
        """)

        self.lbl_percent = QLabel("%0")
        set_style(self.lbl_percent, "color: #93C5FD; font-size: 12px; font-weight: 700;")

        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.lbl_percent)
        prog_row.addStretch()

        info_col.addLayout(badge_row)
        info_col.addWidget(self.lbl_title)
        info_col.addWidget(self.lbl_meta)
        info_col.addStretch()
        info_col.addLayout(prog_row)

        # Resume action
        self.btn_resume = QPushButton()
        self.btn_resume.setIcon(load_svg_icon("play", "#FFFFFF", 13))
        self.btn_resume.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_resume.setMinimumHeight(32)
        set_style(self.btn_resume, """
            QPushButton {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #3B82F6);
                color: #FFFFFF;
                border: 1px solid rgba(147, 197, 253, 0.35);
                border-radius: 10px;
                padding: 0px 20px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1D4ED8, stop:1 #2563EB);
                border: 1px solid rgba(191, 219, 254, 0.65);
            }
        """)
        self.btn_resume.clicked.connect(self._emit_resume)

        layout.addWidget(self.cover_holder)
        layout.addLayout(info_col, 1)
        info_col.addWidget(self.btn_resume, 0, Qt.AlignLeft)

        self._sync_button_text()

    def _sync_button_text(self):
        clean_label = t("library.hero.resume").replace("→", "").strip()
        self.btn_resume.setText(f"  {clean_label}")

    def _build_spine_cover(self, src: QPixmap) -> QPixmap:
        dpr = 2.0
        tw, th = int(self.COVER_W * dpr), int(self.COVER_H * dpr)
        out = QPixmap(tw, th)
        out.fill(Qt.transparent)

        painter = QPainter(out)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        rect = QRectF(0, 0, tw, th)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 8.0 * dpr, 8.0 * dpr)
        painter.setClipPath(clip)

        if src and not src.isNull():
            scaled = src.scaled(tw, th, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            cx = max(0, (scaled.width() - tw) // 2)
            cy = max(0, int((scaled.height() - th) * 0.25))
            painter.drawPixmap(0, 0, scaled.copy(cx, cy, tw, th))
        else:
            grad = QLinearGradient(0, 0, tw, th)
            grad.setColorAt(0.0, QColor("#1E2538"))
            grad.setColorAt(1.0, QColor("#111522"))
            painter.fillRect(rect, grad)

        # Spine shadow
        spine = QLinearGradient(0, 0, 10 * dpr, 0)
        spine.setColorAt(0.0, QColor(0, 0, 0, 100))
        spine.setColorAt(0.35, QColor(255, 255, 255, 28))
        spine.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(0, 0, 10 * dpr, th), spine)

        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0 * dpr))
        painter.drawRoundedRect(QRectF(0.5 * dpr, 0.5 * dpr, tw - dpr, th - dpr), 8.0 * dpr, 8.0 * dpr)
        painter.end()

        out.setDevicePixelRatio(dpr)
        return out

    def set_book(self, meta: dict, state: dict, cover_px: QPixmap, library_name: str = ""):
        self._last_meta = meta
        self._last_state = state
        self._last_lib_name = library_name
        self._raw_cover_px = cover_px
        self._book_path = meta["file_path"]

        total = max(1, meta.get("total_pages", 1))
        page = state.get("page", 0)
        percent = max(1, int(((page + 1) / total) * 100))

        title, author = BookCard._resolve_title_author(meta)
        self.lbl_title.setTextFormat(Qt.PlainText)
        self.lbl_title.setText(title)
        self.lbl_title.setToolTip(title)

        if library_name:
            self.lbl_lib_pill.setText(self.lbl_lib_pill.fontMetrics().elidedText(library_name, Qt.ElideRight, 155))
            self.lbl_lib_pill.setToolTip(library_name)
            self.lbl_lib_pill.show()
        else:
            self.lbl_lib_pill.hide()

        rem_pages = max(1, total - (page + 1))
        est_mins = max(1, round(rem_pages * 1.2))
        is_tr = (Translator.get_language() == "tr")
        if est_mins >= 60:
            hrs, mins = divmod(est_mins, 60)
            time_str = f"~{hrs} sa {mins} dk" if is_tr else f"~{hrs}h {mins}m"
        else:
            time_str = t("reader.time_left", mins=est_mins)

        page_str = f"Sayfa {page + 1} / {total}" if is_tr else f"Page {page + 1} / {total}"
        parts = [p for p in (author, page_str, time_str) if p]
        self.lbl_meta.setTextFormat(Qt.PlainText)
        self.lbl_meta.setText("  •  ".join(parts))
        self.lbl_meta.setToolTip(self.lbl_meta.text())

        self.progress_bar.setValue(percent)
        self.lbl_percent.setText(f"%{percent}")

        self.cover_holder.setPixmap(self._build_spine_cover(cover_px))

        if cover_px and not cover_px.isNull():
            tiny = cover_px.scaled(22, 32, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._ambient_px = tiny.scaled(440, 200, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        else:
            self._ambient_px = QPixmap()

        self.update()

    def retranslate_ui(self):
        self.lbl_tag.setText(t("library.hero.tag"))
        self._sync_button_text()
        if self._last_meta and self._last_state is not None:
            self.set_book(self._last_meta, self._last_state, self._raw_cover_px, self._last_lib_name)

    def _emit_resume(self):
        if self._book_path:
            self.resume_clicked.emit(self._book_path)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._emit_resume()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 15.0, 15.0)
        painter.setClipPath(clip)

        # 1. Theme surface
        surface = QColor(palette_color("surface"))
        painter.fillRect(rect, surface)

        # 2. Tint sampled from the active cover.
        if not self._ambient_px.isNull():
            painter.save()
            painter.setOpacity(0.28 if self._hovered else 0.22)
            painter.drawPixmap(0, 0, self._ambient_px)
            painter.restore()

            fade = QLinearGradient(0, 0, 440, 0)
            fade.setColorAt(0.0, QColor(surface.red(), surface.green(), surface.blue(), 40))
            fade.setColorAt(0.65, QColor(surface.red(), surface.green(), surface.blue(), 225))
            fade.setColorAt(1.0, surface)
            painter.fillRect(QRectF(0, 0, 440, self.height()), fade)

        # 3. Subtle glow on the right
        glow = QRadialGradient(QPointF(self.width() - 90, self.height() * 0.5), 240)
        accent = QColor(palette_color("accent"))
        accent.setAlpha(33 if self._hovered else 20)
        glow.setColorAt(0.0, accent)
        accent.setAlpha(0)
        glow.setColorAt(1.0, accent)
        painter.fillRect(rect, glow)

        # 4. Soft shadow under the cover
        cg = self.cover_holder.geometry()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 115))
        painter.drawRoundedRect(QRectF(cg.x() - 1, cg.y() + 4, cg.width() + 3, cg.height() + 4), 10.0, 10.0)

        # 5. Card outline
        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        border_col = QColor(palette_color("accent" if self._hovered else "border"))
        painter.setPen(QPen(border_col, 1.0))
        painter.drawRoundedRect(rect, 15.0, 15.0)
        painter.end()


class LibraryView(LibraryActions, QWidget):
    SORT_MODES = ("recent", "added", "title", "author", "pages", "progress", "size")
    book_selected = Signal(str)
    open_archive_requested = Signal()
    open_stats_requested = Signal()
    open_settings_requested = Signal()
    open_help_requested = Signal()

    def __init__(self, settings, pdf_service, render_service, cache_service):
        super().__init__()
        self.settings = settings
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service

        self.thread_pool = QThreadPool.globalInstance()
        self.active_worker = None
        self._reusable = {}
        self._refresh_covers = set()
        self.all_books = []
        self.cards = []
        self.sections = []
        self.current_filter = "all"
        self._new_sort = False
        self._expiry = QTimer(self)
        self._expiry.setSingleShot(True)
        self._expiry.timeout.connect(self._expire_new_books)
        self.collection_items = {}
        self.selected_paths = set()
        self.selection_anchor = None
        self.list_mode = self.settings.get("library_view", "grid") == "list"
        self.setAcceptDrops(True)
        self.lib_nav_items = {}
        self.all_libs_item = None

        self._build_ui()
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Library sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("LibrarySidebar")
        sidebar.setFixedWidth(230)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_inner = QWidget()
        side_scroll.setWidget(side_inner)
        side_inner.setAutoFillBackground(False)
        side_scroll.viewport().setAutoFillBackground(False)
        side_layout.addWidget(side_scroll, 1)
        sb_layout = QVBoxLayout(side_inner)
        sb_layout.setContentsMargins(12, 16, 12, 8)
        sb_layout.setSpacing(6)

        lib_hdr_row = QHBoxLayout()
        lib_hdr_row.setContentsMargins(0, 0, 2, 0)

        self.libs_header = CollapsibleSectionHeader(t("sidebar.library_section"))
        self.libs_header.toggled.connect(self._on_libs_section_toggled)

        self.btn_add_lib = QPushButton(f" {t('sidebar.add')}")
        self.btn_add_lib.setIcon(load_svg_icon("plus", "#60A5FA", 13))
        self.btn_add_lib.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_add_lib.setToolTip(t("sidebar.add_tooltip"))
        set_style(self.btn_add_lib, """
            QPushButton {
                background-color: rgba(59, 130, 246, 0.14);
                color: #60A5FA;
                border: 1px solid rgba(59, 130, 246, 0.28);
                border-radius: 6px;
                padding: 3px 9px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(59, 130, 246, 0.26);
                color: #93C5FD;
            }
        """)
        self.btn_add_lib.clicked.connect(self.add_new_library)

        lib_hdr_row.addWidget(self.libs_header, 1)
        lib_hdr_row.addWidget(self.btn_add_lib)

        self.libs_body = QWidget()
        self.libs_body.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        set_style(self.libs_body, "background: transparent;")
        lb_layout = QVBoxLayout(self.libs_body)
        lb_layout.setContentsMargins(0, 2, 0, 0)
        lb_layout.setSpacing(4)

        self.lib_search_input = QLineEdit()
        self.lib_search_input.setAcceptDrops(False)
        self.lib_search_input.setPlaceholderText(t("sidebar.lib_search_placeholder"))
        self.lib_search_input.setClearButtonEnabled(True)
        self.lib_search_input.setObjectName("LibMiniSearch")
        self.lib_search_input.textChanged.connect(self._filter_sidebar_libraries)
        self.lib_search_input.hide()
        lb_layout.addWidget(self.lib_search_input)

        self.all_libs_slot = QVBoxLayout()
        self.all_libs_slot.setContentsMargins(0, 0, 0, 0)
        self.all_libs_slot.setSpacing(0)
        lb_layout.addLayout(self.all_libs_slot)

        self.libs_container = QVBoxLayout()
        self.libs_container.setContentsMargins(0, 0, 4, 0)
        self.libs_container.setSpacing(3)
        self.libs_container.setAlignment(Qt.AlignTop)
        lb_layout.addLayout(self.libs_container)

        divider2 = QFrame()
        divider2.setObjectName("SidebarDivider")
        divider2.setFixedHeight(1)

        # --- Collapsible collections ---
        self.collections_header = CollapsibleSectionHeader(t("sidebar.collections"))
        self.collections_body = QWidget()
        set_style(self.collections_body, "background: transparent;")
        col_body_layout = QVBoxLayout(self.collections_body)
        col_body_layout.setContentsMargins(0, 2, 0, 0)
        col_body_layout.setSpacing(3)
        self.collections_header.toggled.connect(self.collections_body.setVisible)

        self.nav_items_map = {}
        self.nav_key_to_i18n = {
            "all": "sidebar.all_books",
            "favorites": "sidebar.favorites",
            "reading": "sidebar.reading",
            "new": "sidebar.new",
            "unread": "sidebar.unread",
            "finished": "sidebar.finished",
        }
        nav_defs = [
            ("all", "library"),
            ("favorites", "star"),
            ("reading", "clock"),
            ("new", "plus"),
            ("unread", "book-open"),
            ("finished", "check-circle"),
        ]
        for key, icon_name in nav_defs:
            item = SidebarNavItem(key, t(self.nav_key_to_i18n[key]), icon_name)
            item.clicked.connect(self._set_filter)
            self.nav_items_map[key] = item
            col_body_layout.addWidget(item)

        self.nav_items_map["all"].set_active(True)

        # --- Active library card ---
        folder_card = self.folder_card = QFrame()
        folder_card.setObjectName("SidebarFolderCard")
        fc_layout = QVBoxLayout(folder_card)
        fc_layout.setContentsMargins(12, 11, 12, 11)
        fc_layout.setSpacing(9)

        folder_header = QHBoxLayout()
        folder_header.setSpacing(9)
        lbl_f_ico = QLabel()
        lbl_f_ico.setFixedSize(26, 26)
        lbl_f_ico.setAlignment(Qt.AlignCenter)
        set_style(lbl_f_ico,
            "background-color: rgba(59, 130, 246, 0.12); border-radius: 6px;"
        )
        set_icon_label(lbl_f_ico, load_svg_icon("folder", "#60A5FA", 14), 14)

        folder_meta_col = QVBoxLayout()
        folder_meta_col.setSpacing(1)
        self.lbl_folder_name = QLabel(t("sidebar.no_library"))
        self.lbl_folder_name.setWordWrap(True)
        self.lbl_folder_name.setTextFormat(Qt.PlainText)
        set_style(self.lbl_folder_name, "font-size: 12.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_book_count = QLabel(t("sidebar.books_indexed", count=0))
        set_style(self.lbl_book_count, "font-size: 11px; color: #64748B;")
        folder_meta_col.addWidget(self.lbl_folder_name)
        folder_meta_col.addWidget(self.lbl_book_count)

        folder_header.addWidget(lbl_f_ico, 0, Qt.AlignVCenter)
        folder_header.addLayout(folder_meta_col, 1)

        self.btn_scan = QPushButton(f" {t('sidebar.scan_library')}")
        self.btn_scan.setIcon(load_svg_icon("refresh", "#E4E6EB", 14))
        self.btn_scan.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_scan.setObjectName("GhostBtn")
        self.btn_scan.setToolTip(t("sidebar.scan_tooltip"))
        self.btn_scan.clicked.connect(self.manual_scan)
        self.btn_scan.setContextMenuPolicy(Qt.CustomContextMenu)
        self.btn_scan.customContextMenuRequested.connect(self._scan_options)

        fc_layout.addLayout(folder_header)
        fc_layout.addWidget(self.btn_scan)

        sb_layout.addLayout(lib_hdr_row)
        sb_layout.addWidget(self.libs_body)
        sb_layout.addSpacing(6)
        sb_layout.addWidget(divider2)
        sb_layout.addSpacing(6)
        sb_layout.addWidget(self.collections_header)
        sb_layout.addWidget(self.collections_body)
        sb_layout.addSpacing(6)
        collection_row = QHBoxLayout()
        self.manual_header = CollapsibleSectionHeader(t("collection.heading"))
        self.btn_new_collection = QPushButton()
        self.btn_new_collection.setIcon(load_svg_icon("plus", "#60A5FA"))
        self.btn_new_collection.setFixedSize(30, 28)
        self.btn_new_collection.setObjectName("IconToolBtn")
        self.btn_new_collection.setCursor(Qt.PointingHandCursor)
        self.btn_new_collection.clicked.connect(lambda: self._edit_collection())
        collection_row.addWidget(self.manual_header, 1)
        collection_row.addWidget(self.btn_new_collection)
        sb_layout.addLayout(collection_row)
        self.manual_body = QWidget()
        self.manual_layout = QVBoxLayout(self.manual_body)
        self.manual_layout.setContentsMargins(0, 0, 0, 0)
        self.manual_layout.setSpacing(3)
        self.manual_header.toggled.connect(self.manual_body.setVisible)
        sb_layout.addWidget(self.manual_body)
        sb_layout.addStretch()
        footer = QHBoxLayout()
        footer.setContentsMargins(12, 0, 12, 12)
        footer.addWidget(folder_card)
        side_layout.addLayout(footer)

        # --- Main content ---
        content = QWidget()
        content.setObjectName("LibraryContent")
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(34, 24, 34, 0)
        c_layout.setSpacing(14)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_view_title = QLabel(t("sidebar.all_books"))
        self.lbl_view_title.setObjectName("EditorialTitle")
        self.lbl_view_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_view_title.setTextFormat(Qt.PlainText)
        self.lbl_view_subtitle = QLabel("")
        self.lbl_view_subtitle.setObjectName("PageDescription")
        self.lbl_view_subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_view_subtitle.setWordWrap(True)
        title_col.addWidget(self.lbl_view_title)
        title_col.addWidget(self.lbl_view_subtitle)

        self.search_input = QLineEdit()
        self.search_input.setAcceptDrops(False)
        self.search_input.setPlaceholderText(t("library.search_placeholder"))
        self.search_input.setMinimumWidth(160)
        self.search_input.setMaximumWidth(300)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setObjectName("SearchInput")
        search_act = QAction(load_svg_icon("search", "#64748B", 14), "", self.search_input)
        self.search_input.addAction(search_act, QLineEdit.LeadingPosition)
        self.search_input.textChanged.connect(self._apply_filters)

        self.sort_combo = ModernComboBox()
        self.sort_combo.setMaximumWidth(220)
        for mode in self.SORT_MODES:
            self.sort_combo.addItem(t("library.sort." + mode), mode)
        self.sort_directions = dict(self.settings.get("sort_directions", {}))
        saved_sort = self.settings.get("sort_by", "recent")
        if saved_sort in ("newest", "oldest"):
            self.sort_directions.setdefault("added", saved_sort == "newest")
            saved_sort = "added"
        sort_idx = self.sort_combo.findData(saved_sort)
        if sort_idx >= 0:
            self.sort_combo.setCurrentIndex(sort_idx)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        self.btn_direction = QPushButton()
        self.btn_direction.setFixedSize(36, 34)
        self.btn_direction.setObjectName("IconToolBtn")
        self.btn_direction.setCursor(Qt.PointingHandCursor)
        self.btn_direction.clicked.connect(self._reverse_sort)
        self._sync_direction()

        self.group_combo = ModernComboBox()
        self.group_combo.setMaximumWidth(215)
        self.group_combo.currentIndexChanged.connect(self._on_grouping_changed)
        self.hide_completed = QCheckBox(t("library.hide_completed"))
        self.hide_completed.setChecked(self.settings.get("library_hide_completed", False))
        self.hide_completed.toggled.connect(self._on_hide_completed_changed)
        self.format_filter = SegmentedControl([("all", ""), ("pdf", ""), ("epub", "")])
        self.active_format = self.settings.get("library_format", "all")
        if self.active_format not in self.format_filter.buttons:
            self.active_format = "all"
        self.format_filter.set_value(self.active_format)
        self.format_filter.changed.connect(self._set_format)
        top_bar.addWidget(self.format_filter)
        view_options = QHBoxLayout()
        view_options.addWidget(self.sort_combo)
        view_options.addWidget(self.btn_direction)
        view_options.addWidget(self.group_combo)
        view_options.addWidget(self.hide_completed)
        view_options.addStretch()

        self._build_library_actions(c_layout, title_col)
        top_bar.addWidget(self.search_input, 1, Qt.AlignVCenter)
        top_bar.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("LibraryScroll")
        self.scroll.viewport().installEventFilter(self)

        scroll_inner = QWidget()
        set_style(scroll_inner, "background: transparent;")
        inner_layout = QVBoxLayout(scroll_inner)
        inner_layout.setContentsMargins(0, 0, 0, 32)
        inner_layout.setSpacing(24)

        # --- Continue reading card ---
        self.hero_card = SpotlightContinueCard()
        self.hero_card.resume_clicked.connect(self._on_book_clicked)
        self.hero_card.hide()

        self.buffering_view = BufferingView()
        self.buffering_view.hide()

        self.empty_state = QFrame()
        self.empty_state.setObjectName("EmptyState")
        es_layout = QVBoxLayout(self.empty_state)
        es_layout.setContentsMargins(40, 56, 40, 56)
        es_layout.setSpacing(12)
        es_layout.setAlignment(Qt.AlignCenter)

        lbl_es_logo = QLabel()
        lbl_es_logo.setAlignment(Qt.AlignCenter)
        es_px = load_brand_pixmap(56)
        if not es_px.isNull():
            lbl_es_logo.setPixmap(es_px)
            es_layout.addWidget(lbl_es_logo)
            es_layout.addSpacing(4)

        self.lbl_es_title = QLabel(t("library.empty.title"))
        self.lbl_es_title.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_es_title, "font-size: 18px; font-weight: 700; color: #F1F5F9;")
        self.lbl_es_desc = QLabel(t("library.empty.desc"))
        self.lbl_es_desc.setAlignment(Qt.AlignCenter)
        self.lbl_es_desc.setWordWrap(True)
        set_style(self.lbl_es_desc, "font-size: 13px; color: #64748B;")
        self.btn_es = QPushButton(f" {t('library.empty.btn')}")
        self.btn_es.setIcon(load_svg_icon("folder-plus", "#FFFFFF", 16))
        self.btn_es.setObjectName("PrimaryBtn")
        self.btn_es.setFixedWidth(185)
        self.btn_es.clicked.connect(self.add_new_library)

        es_layout.addWidget(self.lbl_es_title)
        es_layout.addWidget(self.lbl_es_desc)
        es_layout.addSpacing(8)
        es_layout.addWidget(self.btn_es, 0, Qt.AlignCenter)

        self.sections_container = QWidget()
        set_style(self.sections_container, "background: transparent;")
        self.sections_layout = QVBoxLayout(self.sections_container)
        self.sections_layout.setContentsMargins(0, 0, 0, 0)
        self.sections_layout.setSpacing(26)
        self.sections_layout.setAlignment(Qt.AlignTop)

        inner_layout.addWidget(self.hero_card)
        inner_layout.addWidget(self.buffering_view)
        inner_layout.addWidget(self.empty_state)
        self.no_matches = QLabel(t("library.no_matches"))
        self.no_matches.setObjectName("PageDescription")
        self.no_matches.setWordWrap(True)
        self.no_matches.setAlignment(Qt.AlignCenter)
        self.no_matches.hide()
        inner_layout.addWidget(self.no_matches)
        inner_layout.addWidget(self.sections_container)
        inner_layout.addStretch()

        self.scroll.setWidget(scroll_inner)
        c_layout.addLayout(top_bar)
        c_layout.addLayout(view_options)
        self.scan_notice = QFrame()
        self.scan_notice.setObjectName("BulkBar")
        notice_layout = QHBoxLayout(self.scan_notice)
        notice_layout.setContentsMargins(12, 5, 8, 5)
        self.scan_result = QLabel()
        self.scan_result.setWordWrap(True)
        notice_layout.addWidget(self.scan_result, 1)
        dismiss = QPushButton()
        dismiss.setObjectName("IconToolBtn")
        dismiss.setIcon(load_svg_icon("close"))
        dismiss.setFixedSize(30, 28)
        dismiss.clicked.connect(self.scan_notice.hide)
        notice_layout.addWidget(dismiss)
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self.scan_notice.hide)
        self.scan_notice.hide()
        c_layout.addWidget(self.scan_notice)
        c_layout.addWidget(self.bulk_bar)
        c_layout.addWidget(self.scroll)
        self.drop_hint = QLabel(t("library.drop"), self)
        self.drop_hint.setObjectName("LibraryDrop")
        self.drop_hint.setAlignment(Qt.AlignCenter)
        self.drop_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.drop_hint.hide()

        root.addWidget(sidebar)
        root.addWidget(content, 1)

    @staticmethod
    def _reading_status(state, total):
        page = state.get("page", 0)
        override = state.get("status_override")
        if override == "completed" or (total > 1 and page >= total - 1):
            return "finished"
        if override != "unread" and (page > 0 or override == "reading"):
            return "reading"
        return "unread"

    def _sync_grouping(self, can_group_by_library):
        preferred = self.settings.get("library_grouping")
        if preferred is None:
            preferred = "library" if self.settings.get("group_by_library", True) else "none"
        modes = ["none", "author", "format"]
        if can_group_by_library:
            modes.insert(1, "library")
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        for mode in modes:
            self.group_combo.addItem(t(f"library.group.{mode}"), mode)
        mode = preferred if preferred in modes else "none"
        self.group_combo.setCurrentIndex(self.group_combo.findData(mode))
        self.group_combo.setAccessibleName(t("library.group.label"))
        self.group_combo.setToolTip(t("library.group.label"))
        self.group_combo.blockSignals(False)
        return mode

    def _on_grouping_changed(self):
        self.settings.set("library_grouping", self.group_combo.currentData())
        self._load_active_library_catalog()

    def _on_hide_completed_changed(self, hide):
        self.settings.set("library_hide_completed", hide)
        self._apply_filters()

    def _on_libs_section_toggled(self, expanded: bool):
        self.libs_body.setVisible(expanded)

    def retranslate_ui(self):
        self._translate_library_actions()
        self._show_direction()
        self.drop_hint.setText(t("library.drop"))
        self.libs_header.set_title(t("sidebar.library_section"))
        self.btn_add_lib.setText(f" {t('sidebar.add')}")
        self.btn_add_lib.setToolTip(t("sidebar.add_tooltip"))
        self.lib_search_input.setPlaceholderText(t("sidebar.lib_search_placeholder"))
        self.collections_header.set_title(t("sidebar.collections"))

        for key, i18n_key in self.nav_key_to_i18n.items():
            self.nav_items_map[key].set_title(t(i18n_key))

        if self.all_libs_item is not None:
            self.all_libs_item.set_title(t("sidebar.all_libraries"))

        self.btn_scan.setToolTip(t("sidebar.scan_tooltip"))

        self.lbl_view_title.setText(t(self.nav_key_to_i18n.get(self.current_filter, "sidebar.all_books")))
        self.search_input.setPlaceholderText(t("library.search_placeholder"))
        for i, mode in enumerate(self.SORT_MODES):
            self.sort_combo.setItemText(i, t("library.sort." + mode))

        self.no_matches.setText(t("library.no_matches"))
        self.hero_card.retranslate_ui()
        self.lbl_es_title.setText(t("library.empty.title"))
        self.lbl_es_desc.setText(t("library.empty.desc"))
        self.btn_es.setText(f" {t('library.empty.btn')}")

        for card in self.cards:
            card.retranslate_ui()

        self._update_folder_card_labels()
        self._update_view_subtitle()
        self._update_hero_card()
        self._filter_sidebar_libraries(self.lib_search_input.text())
        self.hide_completed.setText(t("library.hide_completed"))
        self.reload_all_from_settings()

    def eventFilter(self, watched, event):
        if watched == self.scroll.viewport() and event.type() == QEvent.Resize:
            self._relayout_grids()
            self._update_title()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._relayout_grids)

    def reload_all_from_settings(self):
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    # --- Library sidebar management ---
    def _rebuild_collections(self):
        while self.manual_layout.count():
            widget = self.manual_layout.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.collection_items.clear()
        for collection in self.settings.get("collections"):
            key = collection["id"]
            item = CollectionItem(key, collection["name"])
            item.book_dropped.connect(self._drop_books_on_collection)
            item.set_count(len(collection["paths"]))
            item.set_active(key == self.current_filter)
            item.clicked.connect(self._set_filter)
            item.context_requested.connect(self._collection_options)
            self.collection_items[key] = item
            self.manual_layout.addWidget(item)
        if not self.collection_items:
            button = QPushButton(t("collection.new"))
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda: self._edit_collection())
            self.manual_layout.addWidget(button)

    def _rebuild_libraries_sidebar(self):
        self._rebuild_collections()
        while self.all_libs_slot.count():
            item = self.all_libs_slot.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.all_libs_item = None

        while self.libs_container.count():
            item = self.libs_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.lib_nav_items.clear()

        libs = self.settings.library_sources()
        active_id = self.settings.get_active_library_id()

        self.lib_search_input.setVisible(len(libs) >= 6)

        if len(libs) > 1:
            all_item = SidebarNavItem("all", t("sidebar.all_libraries"), "layers", allow_context=False)
            all_total = len(self.settings.get_books_for_library("all"))
            all_item.set_count(all_total)
            all_item.set_active(active_id == "all")
            all_item.clicked.connect(self._select_library)
            self.all_libs_slot.addWidget(all_item)
            self.all_libs_item = all_item

        for lib in libs:
            lid = lib["id"]
            item = SidebarNavItem(lid, lib["name"], "book-open" if lid == "files" else "folder",
                                  allow_context=lid != "files")
            item.set_count(len(lib.get("books", [])))
            item.set_active(active_id == lid)
            item.clicked.connect(self._select_library)
            item.context_requested.connect(self._on_library_context_menu)
            self.libs_container.addWidget(item)
            self.lib_nav_items[lid] = item

        if len(libs) < 6:
            self.lib_search_input.clear()
        self._filter_sidebar_libraries(self.lib_search_input.text())

    def _filter_sidebar_libraries(self, query_text: str):
        q = search_key(query_text.strip())
        for lid, item in self.lib_nav_items.items():
            lib = self.settings.get_library(lid)
            name = search_key(lib["name"] if lib else "")
            item.setVisible(not q or q in name)

    def _select_library(self, lib_id: str):
        self._end_selection()
        if self.settings.collection(self.current_filter):
            self.current_filter = "all"
        self.settings.set_active_library(lib_id)
        if self.all_libs_item is not None:
            self.all_libs_item.set_active(lib_id == "all")
        for k, item in self.lib_nav_items.items():
            item.set_active(k == lib_id)
        self._load_active_library_catalog()

    def _on_library_context_menu(self, lib_id: str, global_pos):
        lib = self.settings.get_library(lib_id)
        if not lib:
            return
        menu = QMenu(self)
        act_scan = menu.addAction(t("library.ctx.scan"))
        act_full = menu.addAction(t("library.full_scan"))
        act_rename = menu.addAction(t("library.ctx.rename"))
        sub_state = t("library.ctx.subfolders_on") if lib.get("include_subfolders") else t("library.ctx.subfolders_off")
        act_sub = menu.addAction(sub_state)
        menu.addSeparator()
        act_remove = menu.addAction(t("library.ctx.remove"))

        chosen = menu.exec(global_pos)
        if chosen in (act_scan, act_full):
            if self.settings.get_active_library_id() != lib_id:
                self._select_library(lib_id)
            self.scan_libraries([lib], full=chosen == act_full)
        elif chosen == act_rename:
            dlg = RenameLibraryDialog(lib["name"], self)
            if dlg.exec() and dlg.new_name:
                self.settings.rename_library(lib_id, dlg.new_name)
                self._rebuild_libraries_sidebar()
                self._update_folder_card_labels()
                self._load_active_library_catalog()
        elif chosen == act_sub:
            self.settings.update_library_subfolders(lib_id, not lib.get("include_subfolders", False))
            self._select_library(lib_id)
            self.scan_libraries([self.settings.get_library(lib_id)])
        elif chosen == act_remove:
            self.settings.remove_library(lib_id)
            self._rebuild_libraries_sidebar()
            self._load_active_library_catalog()

    def add_new_library(self, checked=False, *, folder=None):
        folder = folder or QFileDialog.getExistingDirectory(self, t("library.select_folder_dialog"))
        if not folder:
            return
        dlg = AddLibraryDialog(folder, self)
        if dlg.exec():
            to_add = dlg.get_libraries_to_add()
            if not to_add:
                return
            self.current_filter = "all"
            self._end_selection()
            added_libs = self.settings.add_libraries_batch(to_add, active_lib_id="all")
            self._rebuild_libraries_sidebar()
            self.scan_libraries(added_libs)

    def _scan_options(self, pos):
        menu = QMenu(self)
        quick = menu.addAction(t("library.ctx.scan"))
        full = menu.addAction(t("library.full_scan"))
        choice = menu.exec(self.btn_scan.mapToGlobal(pos))
        if choice in (quick, full):
            self.manual_scan(full=choice == full)

    def manual_scan(self, *, full=False):
        active_id = self.settings.get_active_library_id()
        if active_id == "files" or not self.settings.get_libraries():
            self._choose_files()
            return
        libs = self.settings.get_libraries()
        if active_id == "all":
            self.scan_libraries(libs, full=full)
        else:
            lib = self.settings.get_library(active_id)
            if lib:
                self.scan_libraries([lib], full=full)

    def _clear_sections(self):
        for card in self.cards:
            card.deleteLater()
        self.cards.clear()
        self.all_books.clear()
        self.sections.clear()

        while self.sections_layout.count():
            item = self.sections_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def scan_libraries(self, target_libs: list, *, collection_id=None, full=False):
        if not target_libs or self.active_worker:
            return

        self._end_selection()
        self.scan_notice.hide()
        self._scan_results = {}
        self._import_summary = None
        self._import_target = collection_id or self.current_filter
        self.view_switch.setEnabled(False)
        self.btn_add_file.setEnabled(False)
        self.btn_add_lib.setEnabled(False)
        self.btn_select.setEnabled(False)
        self.btn_new_collection.setEnabled(False)
        self.libs_body.setEnabled(False)
        self.group_combo.setEnabled(False)
        self.manual_body.setEnabled(False)

        if len(target_libs) == 1:
            self.lbl_folder_name.setText(target_libs[0]["name"])
            self.lbl_folder_name.setToolTip(target_libs[0].get("folder_path", t("library.files")))
        else:
            self.lbl_folder_name.setText(t("sidebar.all_libraries"))
            self.lbl_folder_name.setToolTip(t("sidebar.folders_linked", count=len(target_libs)))

        self.lbl_book_count.setText(t("sidebar.scanning"))
        self.btn_scan.setEnabled(False)

        if not self.all_books:
            self.empty_state.hide()
            self.no_matches.hide()
            self.buffering_view.start()

        worker = MultiLibraryScanWorker(
            target_libs,
            self.pdf_service,
            self.render_service,
            self.cache_service,
            full=full, known_books=self.settings.get_books_for_library("all"),
        )
        worker.signals.library_started.connect(self.buffering_view.set_library_context)
        worker.signals.progress.connect(self.buffering_view.update_progress)
        worker.signals.library_finished.connect(self._on_single_lib_scanned)
        worker.signals.finished.connect(self._on_all_libs_scanned)
        self.active_worker = worker
        self.thread_pool.start(worker)

    def _on_single_lib_scanned(self, lib_id: str, books_meta: list):
        if lib_id == "files":
            if books_meta:
                target = self.settings.collection(self._import_target)
                added = self.settings.add_file_books(books_meta, target["id"] if target else None)
                if added is not None:
                    self._import_summary = (added, len(books_meta) - added)
                    self.current_filter = target["id"] if target else "all"
                    self.search_input.clear()
                    self.format_filter.set_value("all")
                    self.active_format = "all"

            return
        self._scan_results[lib_id] = books_meta

    def _on_all_libs_scanned(self, skipped=0):
        worker = self.active_worker
        self.active_worker = None
        # Ignore stale results for entries removed or relinked while the worker ran.
        for lib in worker.libraries:
            lid = lib["id"]
            if lid not in self._scan_results:
                continue
            live = self.settings.get_library(lid)
            if not live or live["books"] != lib["books"]:
                self._scan_results.pop(lid)
                skipped += 1
        changed = self.settings.commit_scan(self._scan_results)
        save_failed = bool(self._scan_results) and not changed
        self._scan_results.clear()
        self.buffering_view.stop()
        self.btn_scan.setEnabled(True)
        self.btn_new_collection.setEnabled(True)
        self.libs_body.setEnabled(True)
        self.group_combo.setEnabled(True)
        self.manual_body.setEnabled(True)
        self.view_switch.setEnabled(True)
        self.btn_add_file.setEnabled(True)
        self.btn_add_lib.setEnabled(True)
        if (changed or worker.refreshed or self._import_summary is not None
                or self._catalog_scope != self.settings.get_active_library_id()):
            self._rebuild_libraries_sidebar()
            self._load_active_library_catalog(reuse=True, refreshed=worker.refreshed)
        else:
            self._update_folder_card_labels()
            self.empty_state.setVisible(not self.all_books)
            self.btn_select.setEnabled(bool(self._visible_paths()))
        if self._import_summary is not None:
            added, existing = self._import_summary
            self.lbl_view_subtitle.setText(t("library.added", added=added, existing=existing, skipped=skipped))
        elif worker.libraries[0]["id"] == "files":
            self.lbl_view_subtitle.setText(t("library.skipped", count=skipped))
        else:
            counts = dict(worker.counts, skipped=skipped)
            summary = [t("library.scan_result")]
            summary.extend(t("library.scan." + key, count=value) for key, value in counts.items() if value)
            self.scan_result.setText(t("library.scan_failed") if save_failed else "  ·  ".join(summary))
            self.scan_notice.show()
            self.notice_timer.start(12000)

    def _update_folder_card_labels(self):
        active_id = self.settings.get_active_library_id()
        libs = self.settings.library_sources()
        count = len(self.all_books)
        self.lbl_book_count.setText(t("sidebar.books_indexed", count=count))

        self.folder_card.setVisible(bool(self.settings.get_libraries()))
        self.btn_scan.setVisible(active_id != "files")
        if active_id == "files" or not self.settings.get_libraries():
            self.lbl_folder_name.setText(t("library.files") if libs else t("sidebar.no_library"))
            self.lbl_folder_name.setToolTip(t("library.drop"))
        elif active_id == "all":
            self.lbl_folder_name.setText(t("sidebar.all_libraries") if libs else t("sidebar.no_library"))
            self.lbl_folder_name.setToolTip(t("sidebar.folders_linked", count=len(self.settings.get_libraries())))
            self.btn_scan.setText(t("sidebar.scan_all_short"))
            self.btn_scan.setToolTip(t("sidebar.scan_all_libraries"))
        else:
            lib = self.settings.get_library(active_id)
            if lib:
                sub_txt = t("sidebar.subfolders_included") if lib.get("include_subfolders") else ""
                self.lbl_folder_name.setText(lib["name"])
                self.lbl_folder_name.setToolTip(lib["folder_path"] + sub_txt)
            self.btn_scan.setText(t("sidebar.scan_library"))
            self.btn_scan.setToolTip(t("sidebar.scan_tooltip"))

    def _update_view_subtitle(self):
        active_id = self.settings.get_active_library_id()
        libs = self.settings.library_sources()
        if not libs:
            self.lbl_view_subtitle.setText("")
            return

        scope_name = (
            t("sidebar.all_libraries")
            if active_id == "all"
            else (self.settings.get_library(active_id) or {}).get("name", "")
        )
        visible_unique = len({c.file_path for sec in self.sections for c in sec["visible_cards"]})
        book_word = "kitap" if Translator.get_language() == "tr" else "books"
        self.lbl_view_subtitle.setText(f"{scope_name}  •  {visible_unique} {book_word}")

    def _create_card_widget(self, meta: dict, parent_widget: QWidget) -> BookCard:
        file_path = meta["file_path"]
        pixmap = self.cache_service.load_cover_pixmap(file_path)
        state = self.settings.get_book_state(file_path)
        is_fav = self.settings.is_favorite(file_path)

        card = BookCard(meta, pixmap, state, is_fav, list_mode=self.list_mode,
                        new_days=self.settings.get("new_book_days", 14))
        card.selection_requested.connect(self._select_path)
        card.collections_requested.connect(self._card_collections)
        card.setParent(parent_widget)
        card.hide()
        card.clicked.connect(self._on_book_clicked)
        card.edit_metadata_requested.connect(self._on_card_edit_metadata)
        card.favorite_toggled.connect(self._on_favorite_toggled)
        card.mark_completed_requested.connect(self._on_mark_book_completed)
        card.reset_progress_requested.connect(self._on_reset_book_progress)
        card.reveal_requested.connect(self._on_reveal_book_in_folder)
        card.remove_requested.connect(self._on_remove_book_requested)
        self.cards.append(card)
        return card

    def _build_section_block(self, books_meta: list, header_title: str = "", folder_path: str = ""):
        key = (header_title, folder_path)
        section = self._reusable.pop(key, None)
        if section:
            old = {card.file_path: card for card in section["all_cards"]}
            cards = []
            host = section["grid"].parentWidget()
            for book in books_meta:
                path = book["file_path"]
                card = old.pop(path, None)
                if card and (card.meta != book or path in self._refresh_covers):
                    card.hide()
                    card.deleteLater()
                    card = None
                if card:
                    self.cards.append(card)
                else:
                    card = self._create_card_widget(book, host)
                cards.append(card)
            for card in old.values():
                card.hide()
                card.deleteLater()
            section["all_cards"] = cards
            self.sections_layout.addWidget(section["block"])
            self.sections.append(section)
            return

        block = QWidget()
        set_style(block, "background: transparent;")
        b_layout = QVBoxLayout(block)
        b_layout.setContentsMargins(0, 0, 0, 0)
        b_layout.setSpacing(14)

        header = None
        if header_title:
            header = LibrarySectionHeader(header_title, folder_path)
            b_layout.addWidget(header)

        grid_host = QWidget()
        set_style(grid_host, "background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(7 if self.list_mode else 20)
        grid.setAlignment(Qt.AlignTop if self.list_mode else Qt.AlignTop | Qt.AlignLeft)
        b_layout.addWidget(grid_host)

        sec_cards = [self._create_card_widget(meta, grid_host) for meta in books_meta]

        self.sections_layout.addWidget(block)
        self.sections.append({
            "key": key,
            "block": block,
            "header": header,
            "grid": grid,
            "all_cards": sec_cards,
            "visible_cards": list(sec_cards),
        })

    def _load_active_library_catalog(self, *, reuse=False, refreshed=()):
        if reuse:
            self._refresh_covers = refreshed
            self._reusable = {section["key"]: section for section in self.sections}
            for section in self.sections:
                self.sections_layout.removeWidget(section["block"])
            self.cards = []
            self.sections = []
        else:
            self._clear_sections()
        self._sync_active_filter()

        active_id = self.settings.get_active_library_id()
        libs = self.settings.library_sources()
        self._catalog_scope = active_id
        self.all_books = self.settings.get_books_for_library(active_id)

        mode = self._sync_grouping(active_id == "all" and len(libs) > 1)
        if mode == "library":
            # A loose file may later be discovered in a linked folder.
            remaining = {b["file_path"] for b in self.all_books}
            for lib in libs:
                lib_books = [b for b in lib.get("books", []) if b["file_path"] in remaining]
                remaining.difference_update(b["file_path"] for b in lib_books)
                if lib_books:
                    self._build_section_block(
                        lib_books,
                        header_title=lib["name"],
                        folder_path=lib.get("folder_path", "")
                    )
        elif mode == "format":
            for fmt in ("pdf", "epub"):
                books = [b for b in self.all_books if book_format(b["file_path"]) == fmt]
                if books:
                    self._build_section_block(books, header_title=fmt.upper())
        elif mode == "author":
            groups = {}
            for book in self.all_books:
                _, author = BookCard._resolve_title_author(book)
                key = search_key(author.strip())
                _, books = groups.setdefault(key, (author.strip(), []))
                books.append(book)
            for name, books in sorted(groups.values(), key=lambda group: (not group[0], sort_key(group[0]))):
                self._build_section_block(books, header_title=name or t("library.group.unknown_author"))
        elif self.all_books:
            self._build_section_block(self.all_books)

        for section in self._reusable.values():
            section["block"].hide()
            section["block"].deleteLater()
        self._reusable.clear()
        self._refresh_covers = set()
        count = len(self.all_books)
        self._update_folder_card_labels()
        self.sections_container.show()
        self.empty_state.setVisible(count == 0)
        self._update_sidebar_counts()
        self._update_hero_card()
        self._apply_filters()

    def _on_favorite_toggled(self, file_path):
        is_fav = self.settings.toggle_favorite(file_path)
        for card in self.cards:
            if card.file_path == file_path:
                card.set_favorite(is_fav)
        self._update_sidebar_counts()
        if self.current_filter == "favorites":
            self._apply_filters()

    def _expire_new_books(self):
        for card in self.cards:
            if card.lbl_badge.text() == t("card.new") and not card.is_recently_added:
                card.update_state(card.book_state)
        self._update_sidebar_counts()
        if self.current_filter == "new":
            self._apply_filters()

    def _update_sidebar_counts(self):
        now = time.time()
        days = self.settings.get("new_book_days", 14)
        expiries = [b["added_at"] + days * 86400 for b in self.all_books if BookCard.in_new_window(b, days, now)]
        self._expiry.stop()
        if expiries:
            self._expiry.start(max(1000, min(86400000, int((min(expiries) - now) * 1000) + 1)))
        self.nav_items_map["new"].set_count(len(expiries))
        total_all = len(self.all_books)
        favorites = 0
        reading = 0
        unread = 0
        finished = 0

        for meta in self.all_books:
            path = meta["file_path"]
            if self.settings.is_favorite(path):
                favorites += 1

            st = self.settings.get_book_state(path)
            total = max(1, meta.get("total_pages", 1))
            status = self._reading_status(st, total)
            if status == "finished":
                finished += 1
            elif status == "reading":
                reading += 1
            else:
                unread += 1

        self.nav_items_map["all"].set_count(total_all)
        self.nav_items_map["favorites"].set_count(favorites)
        self.nav_items_map["reading"].set_count(reading)
        self.nav_items_map["unread"].set_count(unread)
        self.nav_items_map["finished"].set_count(finished)

    def refresh_states(self):
        for card in self.cards:
            card.update_state(self.settings.get_book_state(card.file_path))
            card.set_favorite(self.settings.is_favorite(card.file_path))
        self._update_sidebar_counts()
        self._update_hero_card()
        self._apply_filters()

    def _on_book_clicked(self, file_path):
        self.book_selected.emit(file_path)

    def _on_mark_book_completed(self, file_path: str):
        total = 1
        for meta in self.all_books:
            if meta.get("file_path") == file_path:
                total = max(1, meta.get("total_pages", 1))
                break
        self.settings.mark_book_completed(file_path, total)
        self.refresh_states()

    def _on_reset_book_progress(self, file_path: str):
        self.settings.reset_book_progress(file_path)
        self.refresh_states()

    def _on_reveal_book_in_folder(self, file_path: str):
        if not os.path.exists(file_path):
            QMessageBox.warning(
                self,
                t("library.missing.title"),
                t("library.missing.body", name=os.path.basename(file_path))
            )
            return

        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(file_path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", file_path])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(file_path)))

    def _on_remove_book_requested(self, file_path: str):
        book_title = os.path.basename(file_path)
        for card in self.cards:
            if card.file_path == file_path:
                book_title = card.display_title
                break

        dlg = RemoveBookDialog(book_title, self)
        if not dlg.exec():
            return

        delete_disk = dlg.delete_from_disk
        self.settings.remove_book(file_path)

        if delete_disk and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError as exc:
                QMessageBox.warning(
                    self,
                    t("dialog.remove_book.delete_error_title"),
                    t("dialog.remove_book.delete_error_body", error=str(exc))
                )

        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    def _update_hero_card(self):
        recent_paths = self.settings.get("recent_books", [])
        folder_paths = {b["file_path"]: b for b in self.all_books}

        target_meta = None
        for path in recent_paths:
            if path in folder_paths and self.active_format in ("all", book_format(path)):
                st = self.settings.get_book_state(path)
                if self._reading_status(st, max(1, folder_paths[path]["total_pages"])) == "reading":
                    target_meta = folder_paths[path]
                    break

        if (not target_meta or self.current_filter != "all" or self.buffering_view.isVisible()
                or self.btn_select.isChecked() or self.list_mode):
            self.hero_card.hide()
            return

        path = target_meta["file_path"]
        st = self.settings.get_book_state(path)
        px = self.cache_service.load_cover_pixmap(path)

        lib_name = ""
        if self.settings.get_active_library_id() == "all":
            for lib in self.settings.get_libraries():
                if any(b.get("file_path") == path for b in lib.get("books", [])):
                    lib_name = lib.get("name", "")
                    break

        self.hero_card.set_book(target_meta, st, px, lib_name)
        self.hero_card.show()

    def _set_format(self, key):
        self.active_format = key
        self.settings.set("library_format", key)
        self._update_hero_card()
        self._apply_filters()

    def _set_filter(self, key):
        self._end_selection()
        self.current_filter = key
        if self.settings.collection(key) and self.settings.get_active_library_id() != "all":
            self.settings.set_active_library("all")
            self.reload_all_from_settings()
            return
        self._sync_active_filter()
        self._update_hero_card()
        self._apply_filters()

    def _sync_direction(self):
        mode = self.sort_combo.currentData()
        default_desc = mode in ("recent", "added", "progress", "size")
        self.descending = self.sort_directions.get(mode, default_desc)
        self._show_direction()

    def _show_direction(self):
        self.btn_direction.setIcon(load_svg_icon("sort-down" if self.descending else "sort-up"))
        label = t("library.sort.desc" if self.descending else "library.sort.asc")
        self.btn_direction.setToolTip(label)
        self.btn_direction.setAccessibleName(label)

    def _reverse_sort(self):
        self.descending = not self.descending
        self.sort_directions[self.sort_combo.currentData()] = self.descending
        self.settings.set("sort_directions", dict(self.sort_directions))
        self._show_direction()
        self._apply_filters()

    def _on_sort_changed(self):
        if self.current_filter != "new":
            self.settings.set("sort_by", self.sort_combo.currentData())
        self._sync_direction()
        self._apply_filters()

    def _sort_cards(self, cards, mode):
        def value(card):
            meta, state = card.meta, card.book_state
            if mode == "author":
                return sort_key(card.display_author) if card.display_author.strip() else None
            if mode == "title":
                return sort_key(card.display_title)
            if mode == "pages":
                return meta.get("total_pages") or None
            if mode == "size":
                return meta.get("file_size")
            if mode == "added":
                return meta.get("added_at") or None
            if mode == "progress":
                total = max(1, meta["total_pages"])
                status = self._reading_status(state, total)
                if status == "finished":
                    return 1
                return (state.get("page", 0) + 1) / total if status == "reading" else 0
            return state.get("last_opened") or None

        known, unknown = [], []
        for card in cards:
            key = value(card)
            if key is None:
                unknown.append(card)
            else:
                known.append((key, card))
        if mode == "author":
            known.sort(key=lambda pair: sort_key(pair[1].display_title))
            unknown.sort(key=lambda card: sort_key(card.display_title))
        known.sort(key=lambda pair: pair[0], reverse=self.descending)
        return [card for _, card in known] + unknown

    def _apply_filters(self):
        query = search_key(self.search_input.text().strip())
        sort_by = self.sort_combo.currentData()
        now = time.time()
        matches = {"pdf": set(), "epub": set()}
        collection = self.settings.collection(self.current_filter)
        members = set(collection["paths"]) if collection else None

        for sec in self.sections:
            filtered = []
            for card in sec["all_cards"]:
                meta = card.meta
                st = card.book_state
                total = max(1, meta["total_pages"])
                status = self._reading_status(st, total)

                if members is not None and card.file_path not in members:
                    card.hide()
                    continue
                if self.current_filter == "new" and not BookCard.in_new_window(meta, card.new_days, now):
                    card.hide()
                    continue
                if status == "finished" and self.hide_completed.isChecked() and self.current_filter != "finished":
                    card.hide()
                    continue
                if self.current_filter == "favorites" and not self.settings.is_favorite(card.file_path):
                    card.hide()
                    continue
                if self.current_filter in ("reading", "unread", "finished") and self.current_filter != status:
                    card.hide()
                    continue

                haystack = search_key(
                    f"{card.display_title} {card.display_author} "
                    f"{meta.get('title', '')} {meta.get('author', '')}"
                )
                if query and query not in haystack:
                    card.hide()
                    continue

                fmt = book_format(card.file_path)
                matches[fmt].add(card.file_path)
                if self.active_format not in ("all", fmt):
                    card.hide()
                    continue
                filtered.append(card)

            filtered = self._sort_cards(filtered, sort_by)
            sec["visible_cards"] = filtered
            if sec["header"] is not None:
                sec["header"].set_count(len(filtered))
            sec["block"].setVisible(len(filtered) > 0)

        count = sum(len(paths) for paths in matches.values())
        if query:
            self.hero_card.hide()
        elif self.hero_card.isHidden():
            self._update_hero_card()
        self.format_filter.set_labels({
            "all": f"{t('library.format.all')} ({count})",
            **{fmt: f"{fmt.upper()} ({len(paths)})" for fmt, paths in matches.items()},
        })
        self._update_view_subtitle()
        self._relayout_grids()
        self.no_matches.setText(t("collection.empty" if collection and not members else "library.no_matches"))
        self.no_matches.setVisible(bool(self.all_books) and not any(s["visible_cards"] for s in self.sections))
        self._sync_selection()

    def _relayout_grids(self):
        vp_w = self.scroll.viewport().width()
        if vp_w <= 100:
            vp_w = max(800, self.width() - 336)

        for sec in self.sections:
            grid = sec["grid"]
            spacing = grid.horizontalSpacing()
            if spacing < 0:
                spacing = 20
            cell_w = BookCard.CARD_W + spacing
            cols = 1 if self.list_mode else max(1, (vp_w + spacing) // cell_w)

            visible = sec["visible_cards"]
            start = 0
            if sec.get("cols") == cols:
                for before, after in zip(sec.get("placed", ()), visible):
                    if before is not after:
                        break
                    start += 1
            while grid.count() > start:
                grid.takeAt(grid.count() - 1)
            sec["cols"] = cols
            sec["placed"] = visible
            for idx in range(start, len(visible)):
                card = visible[idx]
                row, col = divmod(idx, cols)
                grid.addWidget(card, row, col)
                card.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout_grids()
        self._update_title()

    def _on_card_edit_metadata(self, file_path: str):
        meta = next((b for b in self.all_books if b.get("file_path") == file_path), None)
        if not meta:
            return
        st = self.settings.get_book_state(file_path)
        res_title, res_author = BookCard._resolve_title_author(meta)
        total = max(1, int(meta.get("total_pages") or st.get("total_pages") or 1))
        page_0b = int(st.get("page", 0))
        override = st.get("status_override", "")

        if override == "completed" or (page_0b >= total - 1 and total > 1):
            status = "completed"
            cur_page = total
        elif override == "unread" or page_0b <= 0:
            status = "unread"
            cur_page = 0
        else:
            status = "reading"
            cur_page = min(total, page_0b + 1)

        book_data = {
            "book_type": "digital",
            "file_path": file_path,
            "title": (st.get("title") or res_title or os.path.basename(file_path)).strip(),
            "author": (st.get("author") or res_author or "").strip(),
            "publisher": (st.get("publisher") or meta.get("publisher") or "").strip(),
            "status": status,
            "current_page": cur_page,
            "total_pages": total,
            "reading_list": (st.get("reading_list") or "").strip(),
            "finished_date": (st.get("finished_date") or "").strip(),
        }

        dlg = ArchiveBookDialog(self.settings, mode="edit_digital", book_data=book_data, parent=self)
        if dlg.exec():
            self.reload_all_from_settings()
