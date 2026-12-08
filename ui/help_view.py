from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea
)
from PySide6.QtGui import QCursor
from PySide6.QtCore import Qt, Signal
from ui.theme import set_style, set_icon_label
from config.i18n import t
from ui.components import load_svg_icon, load_brand_pixmap


class HelpView(QWidget):
    """Getting-started guide and keyboard shortcuts."""
    back_to_library = Signal()

    def __init__(self):
        super().__init__()
        self._translatable_labels = []
        self._shortcut_rows = []
        self._build_ui()

    @staticmethod
    def _make_divider() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        set_style(line, "background-color: rgba(255, 255, 255, 0.05);")
        return line

    def _track_label(self, label: QLabel, i18n_key: str) -> QLabel:
        self._translatable_labels.append((label, i18n_key))
        return label

    def _build_guide_card(self, icon_name: str, title_key: str, items: list) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(14)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)

        ico_box = QLabel()
        ico_box.setFixedSize(28, 28)
        ico_box.setAlignment(Qt.AlignCenter)
        set_style(ico_box,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.25); "
            "border-radius: 7px;"
        )
        set_icon_label(ico_box, load_svg_icon(icon_name, "#60A5FA", 15), 15)

        lbl_sec = QLabel(t(title_key))
        lbl_sec.setObjectName("SettingsSectionTitle")
        self._track_label(lbl_sec, title_key)

        hdr_row.addWidget(ico_box)
        hdr_row.addWidget(lbl_sec)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        for idx, (item_t_key, item_d_key) in enumerate(items):
            if idx > 0:
                layout.addWidget(self._make_divider())

            item_col = QVBoxLayout()
            item_col.setSpacing(4)

            lbl_t = QLabel(t(item_t_key))
            set_style(lbl_t, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
            self._track_label(lbl_t, item_t_key)

            lbl_d = QLabel(t(item_d_key))
            lbl_d.setWordWrap(True)
            set_style(lbl_d, "font-size: 12.5px; color: #94A3B8; line-height: 1.45;")
            self._track_label(lbl_d, item_d_key)

            item_col.addWidget(lbl_t)
            item_col.addWidget(lbl_d)
            layout.addLayout(item_col)

        return card

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Toolbar
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("LibraryScroll")

        outer = QWidget()
        set_style(outer, "background: transparent;")
        outer_layout = QHBoxLayout(outer)
        outer_layout.setContentsMargins(32, 28, 32, 44)

        center_col = QWidget()
        center_col.setMaximumWidth(820)
        col_layout = QVBoxLayout(center_col)
        col_layout.setContentsMargins(0, 0, 0, 0)
        col_layout.setSpacing(20)

        # Welcome header
        hero_banner = QFrame()
        hero_banner.setObjectName("HeroContinueCard")
        hb_layout = QHBoxLayout(hero_banner)
        hb_layout.setContentsMargins(24, 20, 24, 20)
        hb_layout.setSpacing(18)

        logo_wrap = QFrame()
        logo_wrap.setFixedSize(52, 52)
        set_style(logo_wrap,
            "background-color: #141824; "
            "border: 1px solid rgba(59, 130, 246, 0.30); "
            "border-radius: 13px;"
        )
        lw_layout = QVBoxLayout(logo_wrap)
        lw_layout.setContentsMargins(0, 0, 0, 0)
        lbl_logo = QLabel()
        lbl_logo.setAlignment(Qt.AlignCenter)
        brand_px = load_brand_pixmap(34)
        if not brand_px.isNull():
            lbl_logo.setPixmap(brand_px)
        else:
            set_icon_label(lbl_logo, load_svg_icon("info", "#60A5FA", 24), 24)
        lw_layout.addWidget(lbl_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.lbl_title = QLabel(t("help.title"))
        self.lbl_title.setObjectName("EditorialTitle")
        self._track_label(self.lbl_title, "help.title")

        self.lbl_subtitle = QLabel(t("help.subtitle"))
        self.lbl_subtitle.setWordWrap(True)
        self.lbl_subtitle.setObjectName("PageDescription")
        self._track_label(self.lbl_subtitle, "help.subtitle")

        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_subtitle)

        hb_layout.addWidget(logo_wrap, 0, Qt.AlignVCenter)
        hb_layout.addLayout(title_col, 1)
        col_layout.addWidget(hero_banner)

        # Section 1: Library
        col_layout.addWidget(self._build_guide_card(
            "folder-plus",
            "help.sec.library.title",
            [
                ("help.sec.library.item1.t", "help.sec.library.item1.d"),
                ("help.sec.library.item2.t", "help.sec.library.item2.d"),
                ("help.sec.library.item3.t", "help.sec.library.item3.d"),
            ]
        ))

        # Section 2: Reader and navigation
        col_layout.addWidget(self._build_guide_card(
            "book-open",
            "help.sec.reader.title",
            [
                ("help.sec.reader.item1.t", "help.sec.reader.item1.d"),
                ("help.sec.reader.item2.t", "help.sec.reader.item2.d"),
                ("help.sec.reader.item3.t", "help.sec.reader.item3.d"),
            ]
        ))

        # Section 3: Highlights, notes, and bookmarks
        col_layout.addWidget(self._build_guide_card(
            "edit",
            "help.sec.notes.title",
            [
                ("help.sec.notes.item1.t", "help.sec.notes.item1.d"),
                ("help.sec.notes.item2.t", "help.sec.notes.item2.d"),
            ]
        ))

        # Section 4: Read aloud
        col_layout.addWidget(self._build_guide_card(
            "headphones",
            "help.sec.tts.title",
            [
                ("help.sec.tts.item1.t", "help.sec.tts.item1.d"),
                ("help.sec.tts.item2.t", "help.sec.tts.item2.d"),
            ]
        ))

        # Section 5: Keyboard shortcuts
        sc_card = QFrame()
        sc_card.setObjectName("SettingsCard")
        sc_layout = QVBoxLayout(sc_card)
        sc_layout.setContentsMargins(22, 18, 22, 20)
        sc_layout.setSpacing(8)

        sc_hdr = QHBoxLayout()
        sc_hdr.setSpacing(10)
        sc_ico = QLabel()
        sc_ico.setFixedSize(28, 28)
        sc_ico.setAlignment(Qt.AlignCenter)
        set_style(sc_ico,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.25); "
            "border-radius: 7px;"
        )
        set_icon_label(sc_ico, load_svg_icon("sliders", "#60A5FA", 15), 15)

        lbl_sc_title = QLabel(t("help.sec.shortcuts.title"))
        lbl_sc_title.setObjectName("SettingsSectionTitle")
        self._track_label(lbl_sc_title, "help.sec.shortcuts.title")

        sc_hdr.addWidget(sc_ico)
        sc_hdr.addWidget(lbl_sc_title)
        sc_hdr.addStretch()
        sc_layout.addLayout(sc_hdr)
        sc_layout.addSpacing(4)

        shortcut_defs = [
            ("settings.sc.nav", "← / → / Space"),
            ("reader.previous_location", "Alt + ←"),
            ("settings.sc.tts", "Ctrl + R"),
            ("settings.sc.fs", "F11 / Esc"),
            ("settings.sc.bm", "Ctrl + D"),
            ("settings.sc.copy", "Ctrl + C"),
            ("settings.sc.zoom", "Ctrl + / -"),
            ("settings.sc.search", "Ctrl + F"),
            ("settings.sc.help", "F1"),
        ]
        for idx, (key, combo_str) in enumerate(shortcut_defs):
            if idx > 0:
                sc_layout.addWidget(self._make_divider())
            row = QHBoxLayout()
            row.setContentsMargins(0, 3, 0, 3)
            lbl_action = QLabel(t(key))
            set_style(lbl_action, "font-size: 13px; color: #E2E8F0;")
            lbl_key = QLabel(combo_str)
            set_style(lbl_key, """
                background-color: #090A0F;
                color: #93C5FD;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-bottom: 2px solid rgba(255, 255, 255, 0.18);
                border-radius: 6px;
                padding: 4px 10px;
                font-family: 'Consolas', 'Segoe UI', monospace;
                font-size: 11.5px;
                font-weight: 600;
            """)
            row.addWidget(lbl_action)
            row.addStretch()
            row.addWidget(lbl_key)
            sc_layout.addLayout(row)
            self._shortcut_rows.append((lbl_action, key))

        col_layout.addWidget(sc_card)
        col_layout.addStretch()

        outer_layout.addStretch()
        outer_layout.addWidget(center_col, 1)
        outer_layout.addStretch()

        scroll.setWidget(outer)
        root.addWidget(scroll, 1)

    def retranslate_ui(self):
        for lbl, key in self._translatable_labels:
            lbl.setText(t(key))
        for lbl_action, key in self._shortcut_rows:
            lbl_action.setText(t(key))
