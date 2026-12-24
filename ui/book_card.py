import re
import time
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QMenu, QWidget, QCheckBox, QSizePolicy, QProgressBar, QApplication
)
from PySide6.QtGui import (
    QColor, QCursor, QPixmap, QPainter, QPainterPath, QDrag,
    QLinearGradient, QPen, QFont, QFontMetrics
)
from PySide6.QtCore import Qt, Signal, QRectF, QMimeData
from ui.components import load_svg_icon
from ui.theme import font_family, set_style
from config.formats import book_format
from config.i18n import t


class CoverArtwork(QWidget):
    """Render 2:3 cover artwork with a book spine and optional progress indicator."""

    COVER_W = 172
    COVER_H = 248
    RADIUS = 9.0

    def __init__(self, cover_pixmap: QPixmap, title: str, parent=None, *, fmt='pdf'):
        super().__init__(parent)
        self.setFixedSize(self.COVER_W, self.COVER_H)
        self._title = title
        self._format = fmt
        self._progress = 0
        self._hovered = False
        self._prepared_pixmap = self._prepare_cover(cover_pixmap)

    def _prepare_cover(self, src: QPixmap) -> QPixmap:
        if src is None or src.isNull():
            return QPixmap()

        dpr = 2.0
        target_w = int(self.COVER_W * dpr)
        target_h = int(self.COVER_H * dpr)

        scaled = src.scaled(
            target_w,
            target_h,
            Qt.KeepAspectRatioByExpanding,
            Qt.SmoothTransformation
        )

        # Center horizontally and bias the crop upward by 25% to preserve cover titles.
        crop_x = max(0, (scaled.width() - target_w) // 2)
        crop_y = max(0, int((scaled.height() - target_h) * 0.25))
        cropped = scaled.copy(crop_x, crop_y, target_w, target_h)
        cropped.setDevicePixelRatio(dpr)
        return cropped

    def set_progress(self, percent: int):
        self._progress = max(0, min(100, int(percent)))
        self.update()

    def set_hovered(self, hovered: bool):
        if self._hovered != hovered:
            self._hovered = hovered
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        rect = QRectF(0, 0, self.COVER_W, self.COVER_H)
        clip_path = QPainterPath()
        clip_path.addRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.setClipPath(clip_path)

        # 1. Cover art or typographic placeholder
        if not self._prepared_pixmap.isNull():
            painter.drawPixmap(0, 0, self._prepared_pixmap)
        else:
            grad = QLinearGradient(0, 0, self.COVER_W, self.COVER_H)
            grad.setColorAt(0.0, QColor("#181D2C"))
            grad.setColorAt(1.0, QColor("#0F121B"))
            painter.fillRect(rect, grad)

            painter.fillRect(QRectF(0, 0, 5, self.COVER_H), QColor(59, 130, 246, 110))

            painter.setPen(QColor("#CBD5E1"))
            font = QFont(font_family(), 10, QFont.DemiBold)
            painter.setFont(font)
            painter.drawText(
                QRectF(18, 46, self.COVER_W - 34, self.COVER_H - 86),
                Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                self._title
            )

        badge = QRectF(10, 10, 46 if self._format == "epub" else 37, 20)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#047857" if self._format == "epub" else "#B42332"))
        painter.drawRoundedRect(badge, 5, 5)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont(font_family(), 8, QFont.Bold))
        painter.drawText(badge, Qt.AlignCenter, self._format.upper())

        # 2. Spine shading
        spine_grad = QLinearGradient(0, 0, 12, 0)
        spine_grad.setColorAt(0.0, QColor(0, 0, 0, 95))
        spine_grad.setColorAt(0.35, QColor(255, 255, 255, 26))
        spine_grad.setColorAt(0.65, QColor(0, 0, 0, 38))
        spine_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(0, 0, 12, self.COVER_H), spine_grad)

        # 3. Progress indicator at the cover's bottom edge
        if self._progress > 0:
            bottom_fade = QLinearGradient(0, self.COVER_H - 20, 0, self.COVER_H)
            bottom_fade.setColorAt(0.0, QColor(0, 0, 0, 0))
            bottom_fade.setColorAt(1.0, QColor(0, 0, 0, 185))
            painter.fillRect(QRectF(0, self.COVER_H - 20, self.COVER_W, 20), bottom_fade)

            bar_h = 3.5
            y_bar = self.COVER_H - bar_h
            painter.fillRect(QRectF(0, y_bar, self.COVER_W, bar_h), QColor(255, 255, 255, 42))

            fill_w = self.COVER_W * (self._progress / 100.0)
            if self._progress == 100:
                painter.fillRect(QRectF(0, y_bar, fill_w, bar_h), QColor("#34D399"))
            else:
                bar_grad = QLinearGradient(0, y_bar, fill_w, y_bar)
                bar_grad.setColorAt(0.0, QColor("#2563EB"))
                bar_grad.setColorAt(1.0, QColor("#60A5FA"))
                painter.fillRect(QRectF(0, y_bar, fill_w, bar_h), bar_grad)

        # 4. Emphasize the border on hover without tinting the cover.
        painter.setClipping(False)
        border_rect = QRectF(0.5, 0.5, self.COVER_W - 1.0, self.COVER_H - 1.0)
        rim_color = QColor(255, 255, 255, 62) if self._hovered else QColor(255, 255, 255, 22)
        painter.setPen(QPen(rim_color, 1.0))
        painter.drawRoundedRect(border_rect, self.RADIUS, self.RADIUS)
        painter.end()


class BookCard(QFrame):
    clicked = Signal(str)
    selection_requested = Signal(str, object)
    collections_requested = Signal(str, object)
    edit_metadata_requested = Signal(str)
    favorite_toggled = Signal(str)
    mark_completed_requested = Signal(str)
    reset_progress_requested = Signal(str)
    reveal_requested = Signal(str)
    remove_requested = Signal(str)

    DRAG_TYPE = "application/x-lumina-book"
    CARD_W = 196
    CARD_H = 380
    INNER_W = 172

    def __init__(self, meta: dict, cover_pixmap: QPixmap, book_state: dict, is_favorite: bool = False, *, list_mode=False, new_days=14):
        super().__init__()
        self.list_mode = list_mode
        self.selecting = False
        self._drag_start = None
        self.meta = meta
        self.file_path = meta["file_path"]
        self.book_state = book_state
        self.is_favorite = is_favorite
        self._hovered = False

        self.display_title, self.display_author = self._resolve_title_author(meta)
        self.new_days = new_days

        self.setObjectName("BookCard")
        if self.list_mode:
            self.setFixedHeight(78)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.setFixedSize(self.CARD_W, self.CARD_H)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setContextMenuPolicy(Qt.DefaultContextMenu)
        self.setAccessibleName(self.display_title)
        self.setFocusPolicy(Qt.StrongFocus)
        self.btn_fav = QPushButton(self)
        self.btn_fav.setFixedSize(28, 28)
        self.btn_fav.setCursor(Qt.PointingHandCursor)
        self.btn_fav.setContextMenuPolicy(Qt.NoContextMenu)
        self.btn_fav.clicked.connect(lambda: self.favorite_toggled.emit(self.file_path))
        self.check = QCheckBox(self)
        self.check.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.check.setFocusPolicy(Qt.NoFocus)
        self.check.setFixedSize(28, 28)
        self.check.setObjectName("BookSelection")
        self.check.hide()
        if self.list_mode:
            self._build_row(cover_pixmap)
        else:
            self._build_ui(cover_pixmap)
            self.btn_fav.move(self.CARD_W - 48, 20)
            self.check.move(self.CARD_W - 48, 20)
            self.check.raise_()
            self.btn_fav.raise_()
        self.update_state(book_state)
        self.set_favorite(is_favorite)

    @staticmethod
    def in_new_window(meta, days, now):
        added = meta.get("added_at") or 0
        return added > 0 and 0 <= now - added < days * 86400

    @property
    def is_recently_added(self):
        """The badge, unlike the date filter, disappears once the book is opened."""
        return (self.in_new_window(self.meta, self.new_days, time.time())
                and not self.book_state.get("ever_opened")
                and not self.book_state.get("last_opened")
                and not self.book_state.get("page"))

    @staticmethod
    def _resolve_title_author(meta: dict) -> tuple[str, str]:
        title = (meta.get("title") or "").strip()
        author = (meta.get("author") or "").strip()

        if not author and title and not meta.get("edited"):
            parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
            if len(parts) == 2:
                cand_author, cand_title = parts[0].strip(), parts[1].strip()
                if len(cand_author) >= 2 and len(cand_title) >= 2 and not cand_author.isdigit():
                    author = cand_author
                    title = cand_title

        return title, author

    @staticmethod
    def _elide_two_lines(text: str, font: QFont, max_width: int) -> str:
        """Fit the title into two lines without splitting a word, adding an ellipsis if needed."""
        cleaned = re.sub(r"\s+", " ", (text or "")).strip()
        if not cleaned:
            return ""

        fm = QFontMetrics(font)
        if fm.horizontalAdvance(cleaned) <= max_width:
            return cleaned

        words = cleaned.split(" ")
        line1 = ""
        idx = 0

        while idx < len(words):
            cand = f"{line1} {words[idx]}".strip()
            if fm.horizontalAdvance(cand) <= max_width:
                line1 = cand
                idx += 1
            else:
                break

        if not line1:
            return fm.elidedText(words[0], Qt.ElideRight, max_width)

        if idx >= len(words):
            return line1

        remaining = " ".join(words[idx:])
        line2 = fm.elidedText(remaining, Qt.ElideRight, max_width)
        return f"{line1}\n{line2}"

    def _build_ui(self, cover_pixmap: QPixmap):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(0)

        # 1. Book cover
        self.cover_art = CoverArtwork(cover_pixmap, self.display_title, fmt=book_format(self.file_path))
        self.cover_art.setContextMenuPolicy(Qt.NoContextMenu)

        # 2. Title with room for two lines
        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("CardTitle")
        self.lbl_title.setTextFormat(Qt.PlainText)
        self.lbl_title.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.lbl_title.setContextMenuPolicy(Qt.NoContextMenu)
        title_font = QFont(font_family(True), 9, QFont.DemiBold)
        title_font.setPixelSize(12)
        self.lbl_title.setFont(title_font)
        self.lbl_title.setFixedHeight(2 * QFontMetrics(title_font).lineSpacing() + 3)
        self.lbl_title.setText(self._elide_two_lines(self.display_title, title_font, self.INNER_W))

        tooltip_text = f"{self.display_title}\n{self.display_author}" if self.display_author else self.display_title
        self.lbl_title.setToolTip(tooltip_text)

        # 3. Author
        self.lbl_author = QLabel()
        self.lbl_author.setTextFormat(Qt.PlainText)
        self.lbl_author.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.lbl_author.setContextMenuPolicy(Qt.NoContextMenu)
        set_style(self.lbl_author, "color: #8E929F; font-size: 11px; font-weight: 400;")
        self.lbl_author.ensurePolished()
        author_fm = QFontMetrics(self.lbl_author.font())
        self.lbl_author.setFixedHeight(author_fm.lineSpacing() * 2 + 3)
        self.lbl_author.setText(self._elide_two_lines(self.display_author, self.lbl_author.font(), self.INNER_W))
        if self.display_author:
            self.lbl_author.setToolTip(self.display_author)

        # 4. Status and page count
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(4)

        self.lbl_badge = QLabel()
        self.lbl_badge.setContextMenuPolicy(Qt.NoContextMenu)
        self.lbl_pages = QLabel()
        self.lbl_pages.setContextMenuPolicy(Qt.NoContextMenu)
        set_style(self.lbl_pages, "color: #64748B; font-size: 11px; font-weight: 500;")

        footer.addWidget(self.lbl_badge)
        footer.addStretch()
        footer.addWidget(self.lbl_pages)

        layout.addWidget(self.cover_art)
        layout.addSpacing(10)
        layout.addWidget(self.lbl_title)
        layout.addSpacing(2)
        layout.addWidget(self.lbl_author)
        layout.addStretch()
        layout.addLayout(footer)

    def _build_row(self, pixmap):
        row = QHBoxLayout(self)
        row.setContentsMargins(13, 8, 13, 8)
        row.setSpacing(12)
        cover = QLabel()
        cover.setFixedSize(40, 58)
        cover.setAlignment(Qt.AlignCenter)
        if pixmap and not pixmap.isNull():
            cover.setPixmap(pixmap.scaled(cover.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            cover.setPixmap(load_svg_icon("book-open", "#64748B").pixmap(23, 23))
        row.addWidget(cover)
        details = QVBoxLayout()
        details.setSpacing(3)
        details.setAlignment(Qt.AlignVCenter)
        self.lbl_title = QLabel()
        self.lbl_author = QLabel()
        for label, value in ((self.lbl_title, self.display_title), (self.lbl_author, self.display_author)):
            label.setTextFormat(Qt.PlainText)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setToolTip(value)
            details.addWidget(label)
        set_style(self.lbl_title, "font-size: 14px; font-weight: 600;")
        set_style(self.lbl_author, "font-size: 12px; color: #94A3B8;")
        row.addLayout(details, 1)
        fmt = book_format(self.file_path)
        badge = QLabel(fmt.upper())
        badge.setAlignment(Qt.AlignCenter)
        color = "#047857" if fmt == "epub" else "#B42332"
        set_style(badge, f"background: {color}; color: white; font-weight: 700; font-size: 10px; border-radius: 5px;")
        badge.setFixedSize(45, 21)
        row.addWidget(badge)
        self.lbl_pages = QLabel()
        self.lbl_pages.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_pages, "color: #64748B; font-size: 12px;")
        row.addWidget(self.lbl_pages)
        progress = QVBoxLayout()
        progress.setAlignment(Qt.AlignVCenter)
        self.lbl_badge = QLabel()
        self.lbl_badge.setAlignment(Qt.AlignCenter)
        self.lbl_badge.setFixedWidth(112)
        self.progress = QProgressBar()
        self.progress.setFixedSize(112, 5)
        self.progress.setTextVisible(False)
        progress.addWidget(self.lbl_badge)
        progress.addWidget(self.progress)
        row.addLayout(progress)
        row.addWidget(self.btn_fav)
        row.addWidget(self.check)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.list_mode:
            for label, value in ((self.lbl_title, self.display_title), (self.lbl_author, self.display_author)):
                label.setText(label.fontMetrics().elidedText(value, Qt.ElideRight, label.width()))

    def set_selection(self, selecting, selected):
        if self.selecting == selecting and self.check.isChecked() == selected:
            return
        self.selecting = selecting
        self.check.setChecked(selected)
        self.check.setVisible(selecting)
        self.btn_fav.setVisible(not selecting and (self.list_mode or self._hovered or self.is_favorite))
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _sync_fav_visibility_and_style(self):
        if self.selecting:
            self.btn_fav.hide()
            return
        if self.list_mode:
            self.btn_fav.setIcon(load_svg_icon("star-filled" if self.is_favorite else "star",
                                              "#FBBF24" if self.is_favorite else "#94A3B8", 16))
            self.btn_fav.setToolTip(t("card.fav_remove" if self.is_favorite else "card.fav_add"))
            self.btn_fav.setObjectName("IconToolBtn")
            self.btn_fav.show()
            return
        if self.is_favorite:
            self.btn_fav.setIcon(load_svg_icon("star-filled", "#FBBF24", 14))
            self.btn_fav.setToolTip(t("card.fav_remove"))
            set_style(self.btn_fav, """
                QPushButton {
                    background-color: rgba(12, 14, 20, 0.84);
                    border: 1px solid rgba(251, 191, 36, 0.45);
                    border-radius: 14px;
                }
                QPushButton:hover {
                    background-color: rgba(24, 27, 38, 0.96);
                    border: 1px solid #FBBF24;
                }
            """)
            self.btn_fav.show()
        else:
            self.btn_fav.setIcon(load_svg_icon("star", "#E4E6EB", 14))
            self.btn_fav.setToolTip(t("card.fav_add"))
            set_style(self.btn_fav, """
                QPushButton {
                    background-color: rgba(12, 14, 20, 0.78);
                    border: 1px solid rgba(255, 255, 255, 0.16);
                    border-radius: 14px;
                }
                QPushButton:hover {
                    background-color: rgba(24, 27, 38, 0.96);
                    border: 1px solid rgba(251, 191, 36, 0.65);
                }
            """)
            self.btn_fav.setVisible(self._hovered)

    def set_favorite(self, is_favorite: bool):
        self.is_favorite = is_favorite
        self._sync_fav_visibility_and_style()

    def update_state(self, book_state: dict):
        self.book_state = book_state
        total = max(1, self.meta.get("total_pages", 1))
        page = book_state.get("page", 0)
        percent = int(((page + 1) / total) * 100) if page > 0 else 0
        if book_state.get("status_override") == "completed" or (page >= total - 1 and total > 1):
            percent = 100
        elif book_state.get("status_override") == "reading" and not page:
            percent = 1

        if self.list_mode:
            self.progress.setValue(percent)
        else:
            self.cover_art.set_progress(percent)
        self.lbl_pages.setText(t("card.pages_short", total=total))

        if self.meta.get("missing"):
            self.lbl_badge.setText(t("card.missing"))
            set_style(self.lbl_badge, "color: #F87171; font-size: 11px; font-weight: 600;")
        elif percent == 100:
            self.lbl_badge.setText(t("card.completed"))
            set_style(self.lbl_badge, """
                background-color: rgba(16, 185, 129, 0.14);
                color: #34D399;
                border: 1px solid rgba(16, 185, 129, 0.25);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 600;
                font-size: 10.5px;
            """)
        elif percent > 0:
            self.lbl_badge.setText(t("card.progress", percent=percent, page=page + 1))
            set_style(self.lbl_badge, """
                background-color: rgba(59, 130, 246, 0.14);
                color: #60A5FA;
                border: 1px solid rgba(59, 130, 246, 0.25);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 600;
                font-size: 10.5px;
            """)
        elif self.is_recently_added:
            self.lbl_badge.setText(t("card.new"))
            set_style(self.lbl_badge, """
                background-color: rgba(99, 102, 241, 0.16);
                color: #A5B4FC;
                border: 1px solid rgba(99, 102, 241, 0.30);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 600;
                font-size: 10.5px;
            """)
        else:
            self.lbl_badge.setText(t("archive.status.unread"))
            set_style(self.lbl_badge, """
                background-color: rgba(255, 255, 255, 0.04);
                color: #71717A;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 500;
                font-size: 10.5px;
            """)

    def retranslate_ui(self):
        self.set_favorite(self.is_favorite)
        self.update_state(self.book_state)

    def enterEvent(self, event):
        self._hovered = True
        if not self.list_mode:
            self.cover_art.set_hovered(True)
        self._sync_fav_visibility_and_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        if not self.list_mode:
            self.cover_art.set_hovered(False)
        self._sync_fav_visibility_and_style()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.list_mode:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)

        cx, cy = 12.0, 12.0
        cw, ch = float(self.INNER_W), float(CoverArtwork.COVER_H)
        for spread, y_off, alpha in ((6.0, 8.0, 28), (4.0, 6.0, 42), (2.0, 4.0, 58), (0.5, 2.0, 75)):
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(
                QRectF(cx - spread, cy + y_off - spread * 0.5, cw + spread * 2.0, ch + spread * 1.5),
                CoverArtwork.RADIUS + spread * 0.5,
                CoverArtwork.RADIUS + spread * 0.5
            )
        painter.end()

    def _activate(self, modifiers):
        if self.selecting or modifiers & (Qt.ControlModifier | Qt.ShiftModifier):
            self.selection_requested.emit(self.file_path, modifiers)
        else:
            self.clicked.emit(self.file_path)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self._activate(event.modifiers())
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_start is not None and event.buttons() & Qt.LeftButton:
            if (event.position().toPoint() - self._drag_start).manhattanLength() >= QApplication.startDragDistance():
                self._drag_start = None
                drag = QDrag(self)
                data = QMimeData()
                data.setData(self.DRAG_TYPE, b"book")
                drag.setMimeData(data)
                drag.setPixmap(self.grab().scaledToHeight(64, Qt.SmoothTransformation))
                drag.exec(Qt.CopyAction)
                drag.deleteLater()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_start is not None:
            self._drag_start = None
            if self.rect().contains(event.position().toPoint()):
                self._activate(event.modifiers())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)

        total = max(1, self.meta.get("total_pages", 1))
        page = self.book_state.get("page", 0)
        is_completed = self.book_state.get("status_override") == "completed" or (page >= total - 1 and total > 1)

        act_open = menu.addAction(
            load_svg_icon("book-open", "#60A5FA", 14),
            t("card.ctx.open")
        )
        act_collections = menu.addAction(load_svg_icon("layers"), t("collection.manage"))
        act_select = menu.addAction(load_svg_icon("check-circle"), t("bulk.toggle"))
        act_edit = menu.addAction(
            load_svg_icon("edit", "#E4E6EB", 14),
            t("archive.ctx.edit")
        )
        fav_text = t("card.fav_remove") if self.is_favorite else t("card.fav_add")
        fav_icon = "star" if self.is_favorite else "star-filled"
        act_fav = menu.addAction(
            load_svg_icon(fav_icon, "#FBBF24", 14),
            fav_text
        )

        menu.addSeparator()

        act_complete = menu.addAction(
            load_svg_icon("check-circle", "#34D399", 14),
            t("card.ctx.mark_finished")
        )
        act_complete.setEnabled(not is_completed)

        act_reset = menu.addAction(
            load_svg_icon("rotate-ccw", "#94A3B8", 14),
            t("card.ctx.reset_progress")
        )
        act_reset.setEnabled(page > 0 or is_completed or self.book_state.get("status_override") == "reading")

        menu.addSeparator()

        act_reveal = menu.addAction(
            load_svg_icon("external-link", "#E4E6EB", 14),
            t("card.ctx.reveal")
        )
        act_remove = menu.addAction(
            load_svg_icon("trash", "#F87171", 14),
            t("card.ctx.remove")
        )

        chosen = menu.exec(event.globalPos())
        if not chosen:
            return

        if chosen == act_open:
            self.clicked.emit(self.file_path)
        elif chosen == act_collections:
            self.collections_requested.emit(self.file_path, event.globalPos())
        elif chosen == act_select:
            self.selection_requested.emit(self.file_path, Qt.NoModifier)
        elif chosen == act_edit:
            self.edit_metadata_requested.emit(self.file_path)
        elif chosen == act_fav:
            self.favorite_toggled.emit(self.file_path)
        elif chosen == act_complete:
            self.mark_completed_requested.emit(self.file_path)
        elif chosen == act_reset:
            self.reset_progress_requested.emit(self.file_path)
        elif chosen == act_reveal:
            self.reveal_requested.emit(self.file_path)
        elif chosen == act_remove:
            self.remove_requested.emit(self.file_path)
