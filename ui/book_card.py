import os
import re
import time
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QGraphicsDropShadowEffect, QPushButton, QMenu, QWidget
)
from PySide6.QtGui import (
    QColor, QCursor, QPixmap, QPainter, QPainterPath,
    QLinearGradient, QPen, QFont, QFontMetrics
)
from PySide6.QtCore import Qt, Signal, QRectF
from ui.components import load_svg_icon
from config.i18n import t, Translator


class CoverArtwork(QWidget):
    """Kapakları standart 2:3 oranında, gerçekçi kitap sırtı gölgesi ve entegre ilerleme çubuğuyla çizer."""

    COVER_W = 172
    COVER_H = 248
    RADIUS = 9.0

    def __init__(self, cover_pixmap: QPixmap, title: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.COVER_W, self.COVER_H)
        self._title = title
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

        # Yatayda merkezden, dikeyde üst kapak başlıklarını koruyacak şekilde %25 üst ağırlıklı kırpma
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

        # 1. Kapak Görseli veya Modern Tipografik Yedek Kapak
        if not self._prepared_pixmap.isNull():
            painter.drawPixmap(0, 0, self._prepared_pixmap)
        else:
            grad = QLinearGradient(0, 0, self.COVER_W, self.COVER_H)
            grad.setColorAt(0.0, QColor("#181D2C"))
            grad.setColorAt(1.0, QColor("#0F121B"))
            painter.fillRect(rect, grad)

            painter.fillRect(QRectF(0, 0, 5, self.COVER_H), QColor(59, 130, 246, 110))

            painter.setPen(QColor("#CBD5E1"))
            font = QFont("Segoe UI", 10, QFont.DemiBold)
            painter.setFont(font)
            painter.drawText(
                QRectF(18, 46, self.COVER_W - 34, self.COVER_H - 86),
                Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                self._title
            )

            painter.setPen(QColor("#64748B"))
            badge_font = QFont("Segoe UI", 8, QFont.Bold)
            painter.setFont(badge_font)
            painter.drawText(QRectF(18, self.COVER_H - 28, 60, 18), Qt.AlignLeft, "PDF")

        # 2. Fiziksel Kitap Sırtı (Spine) Gölge & Işık Katmanı
        spine_grad = QLinearGradient(0, 0, 12, 0)
        spine_grad.setColorAt(0.0, QColor(0, 0, 0, 95))
        spine_grad.setColorAt(0.35, QColor(255, 255, 255, 26))
        spine_grad.setColorAt(0.65, QColor(0, 0, 0, 38))
        spine_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(0, 0, 12, self.COVER_H), spine_grad)

        # 3. İlerleme Çubuğu (Kapağın Alt Kenarına Entegre)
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

        # 4. İnce Cam Kenarlık (Hover anında kapağı boyamadan hafifçe belirginleşir)
        painter.setClipping(False)
        border_rect = QRectF(0.5, 0.5, self.COVER_W - 1.0, self.COVER_H - 1.0)
        rim_color = QColor(255, 255, 255, 62) if self._hovered else QColor(255, 255, 255, 22)
        painter.setPen(QPen(rim_color, 1.0))
        painter.drawRoundedRect(border_rect, self.RADIUS, self.RADIUS)
        painter.end()


class BookCard(QFrame):
    clicked = Signal(str)
    favorite_toggled = Signal(str)

    CARD_W = 196
    CARD_H = 354
    INNER_W = 172
    NEW_BOOK_MAX_AGE_SECONDS = 14 * 24 * 3600  # Son 14 gün içinde eklenenler "Yeni" sayılır

    def __init__(self, meta: dict, cover_pixmap: QPixmap, book_state: dict, is_favorite: bool = False):
        super().__init__()
        self.meta = meta
        self.file_path = meta["file_path"]
        self.book_state = book_state
        self.is_favorite = is_favorite
        self._hovered = False

        self.display_title, self.display_author = self._resolve_title_author(meta)
        self._file_added_ts = self._detect_file_added_timestamp(self.file_path)

        self.setObjectName("BookCard")
        self.setFixedSize(self.CARD_W, self.CARD_H)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self._build_ui(cover_pixmap)
        self.update_state(book_state)
        self.set_favorite(is_favorite)

    @staticmethod
    def _detect_file_added_timestamp(file_path: str) -> float:
        try:
            return os.path.getctime(file_path)
        except OSError:
            try:
                return os.path.getmtime(file_path)
            except OSError:
                return 0.0

    @property
    def is_recently_added(self) -> bool:
        """Hiç açılmamış ve son 14 gün içinde kütüphaneye/diske eklenmiş kitapları belirler."""
        page = self.book_state.get("page", 0)
        last_opened = self.book_state.get("last_opened", 0)
        if page > 0 or last_opened > 0 or self._file_added_ts <= 0:
            return False
        return (time.time() - self._file_added_ts) <= self.NEW_BOOK_MAX_AGE_SECONDS

    @staticmethod
    def _resolve_title_author(meta: dict) -> tuple[str, str]:
        title = (meta.get("title") or "").strip()
        author = (meta.get("author") or "").strip()

        if not author and title:
            parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
            if len(parts) == 2:
                cand_author, cand_title = parts[0].strip(), parts[1].strip()
                if len(cand_author) >= 2 and len(cand_title) >= 2 and not cand_author.isdigit():
                    author = cand_author
                    title = cand_title

        return title, author

    @staticmethod
    def _elide_two_lines(text: str, font: QFont, max_width: int) -> str:
        """Metni harf ortasından kesmeden tam 2 satıra sığdırır ve taşarsa sonuna '...' ekler."""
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

        # 1. Standart Kapak Görseli
        self.cover_art = CoverArtwork(cover_pixmap, self.display_title)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(0, 0, 0, 155))
        self.cover_art.setGraphicsEffect(shadow)

        # 2. Kitap Adı (2 satır sabit yükseklik)
        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("CardTitle")
        self.lbl_title.setFixedHeight(36)
        self.lbl_title.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        title_font = QFont("Segoe UI Variable", 9, QFont.DemiBold)
        title_font.setPixelSize(12)
        self.lbl_title.setFont(title_font)
        self.lbl_title.setText(self._elide_two_lines(self.display_title, title_font, self.INNER_W))

        tooltip_text = f"{self.display_title}\n{self.display_author}" if self.display_author else self.display_title
        self.lbl_title.setToolTip(tooltip_text)

        # 3. Yazar Adı
        self.lbl_author = QLabel()
        self.lbl_author.setFixedHeight(17)
        self.lbl_author.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lbl_author.setStyleSheet("color: #8E929F; font-size: 11px; font-weight: 400;")
        author_fm = QFontMetrics(self.lbl_author.font())
        elided_author = author_fm.elidedText(self.display_author, Qt.ElideRight, self.INNER_W) if self.display_author else ""
        self.lbl_author.setText(elided_author)
        if self.display_author:
            self.lbl_author.setToolTip(self.display_author)

        # 4. Alt Bilgi Çubuğu (Akıllı Durum Rozeti & Sayfa Sayısı)
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(4)

        self.lbl_badge = QLabel()
        self.lbl_pages = QLabel()
        self.lbl_pages.setStyleSheet("color: #64748B; font-size: 11px; font-weight: 500;")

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

        # Sağ Üst Yüzen Cam Favori Yıldızı (Doğrudan BookCard üzerinde konumlanır)
        self.btn_fav = QPushButton(self)
        self.btn_fav.setFixedSize(28, 28)
        self.btn_fav.setGeometry(12 + self.INNER_W - 28 - 8, 12 + 8, 28, 28)
        self.btn_fav.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fav.clicked.connect(lambda: self.favorite_toggled.emit(self.file_path))
        self.btn_fav.raise_()

    def _sync_fav_visibility_and_style(self):
        if self.is_favorite:
            self.btn_fav.setIcon(load_svg_icon("star-filled", "#FBBF24", 14))
            self.btn_fav.setToolTip(t("card.fav_remove"))
            self.btn_fav.setStyleSheet("""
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
            self.btn_fav.setStyleSheet("""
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
        if page >= total - 1 and total > 1:
            percent = 100

        self.cover_art.set_progress(percent)
        self.lbl_pages.setText(t("card.pages_short", total=total))

        if percent == 100:
            self.lbl_badge.setText(t("card.completed"))
            self.lbl_badge.setStyleSheet("""
                background-color: rgba(16, 185, 129, 0.14);
                color: #34D399;
                border: 1px solid rgba(16, 185, 129, 0.25);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 600;
                font-size: 10.5px;
            """)
        elif page > 0:
            self.lbl_badge.setText(f"%{percent} • S.{page + 1}")
            self.lbl_badge.setStyleSheet("""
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
            self.lbl_badge.setStyleSheet("""
                background-color: rgba(99, 102, 241, 0.16);
                color: #A5B4FC;
                border: 1px solid rgba(99, 102, 241, 0.30);
                border-radius: 5px;
                padding: 1px 6px;
                font-weight: 600;
                font-size: 10.5px;
            """)
        else:
            unread_txt = "Okunmadı" if Translator.get_language() == "tr" else "Unread"
            self.lbl_badge.setText(unread_txt)
            self.lbl_badge.setStyleSheet("""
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
        self.cover_art.set_hovered(True)
        self._sync_fav_visibility_and_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.cover_art.set_hovered(False)
        self._sync_fav_visibility_and_style()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.file_path)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        action_text = t("card.fav_remove") if self.is_favorite else t("card.fav_add")
        action = menu.addAction(action_text)
        chosen = menu.exec(event.globalPos())
        if chosen == action:
            self.favorite_toggled.emit(self.file_path)