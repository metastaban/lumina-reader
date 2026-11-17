import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog,
    QScrollArea, QGridLayout, QFrame, QLineEdit, QComboBox, QProgressBar,
    QMessageBox, QMenu, QGraphicsDropShadowEffect
)
from PySide6.QtGui import QCursor, QPixmap, QPainter, QPainterPath, QColor, QAction
from PySide6.QtCore import Qt, Signal, QThreadPool, QEvent, QTimer, QRectF
from ui.book_card import BookCard
from ui.components import (
    load_svg_icon, BufferingView, load_brand_pixmap,
    AddLibraryDialog, RenameLibraryDialog
)
from workers.pdf_worker import MultiLibraryScanWorker
from config.i18n import t, Translator


class CollapsibleSectionHeader(QFrame):
    """Tıklandığında ilgili yan menü bölümünü daraltıp genişleten başlık."""
    toggled = Signal(bool)

    def __init__(self, title: str):
        super().__init__()
        self._base_title = title
        self._expanded = True
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(24)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 4, 0)
        layout.setSpacing(4)

        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("SidebarSectionLabel")
        self.lbl_title.setStyleSheet("padding: 0px;")
        layout.addWidget(self.lbl_title)
        layout.addStretch()
        self._sync_text()

    def set_title(self, title: str):
        self._base_title = title
        self._sync_text()

    def _sync_text(self):
        arrow = "▾" if self._expanded else "▸"
        self.lbl_title.setText(f"{arrow}  {self._base_title}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._expanded = not self._expanded
            self._sync_text()
            self.toggled.emit(self._expanded)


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
        self.setCursor(QCursor(Qt.PointingHandCursor))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(9)

        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(16, 16)
        self.lbl_icon.setAlignment(Qt.AlignCenter)

        self.lbl_text = QLabel(title)
        self.lbl_text.setObjectName("NavItemText")
        self.lbl_text.setToolTip(title)

        self.lbl_badge = QLabel("0")
        self.lbl_badge.setObjectName("NavItemBadge")
        self.lbl_badge.setAlignment(Qt.AlignCenter)

        layout.addWidget(self.lbl_icon)
        layout.addWidget(self.lbl_text, 1)
        layout.addWidget(self.lbl_badge)
        self._refresh_visuals()

    def set_title(self, title: str):
        self.lbl_text.setText(title)
        self.lbl_text.setToolTip(title)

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
        self.lbl_icon.setPixmap(load_svg_icon(self.icon_name, color, 15).pixmap(15, 15))
        self.lbl_text.setStyleSheet(
            f"font-size: 12.5px; font-weight: {'600' if self._active else '500'}; "
            f"color: {'#F8FAFC' if self._active else '#94A3B8'};"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)

    def contextMenuEvent(self, event):
        if self.allow_context:
            self.context_requested.emit(self.key, event.globalPos())


class LibrarySectionHeader(QFrame):
    """'Tüm Kütüphaneler' görünümünde her kütüphane grubunun üzerinde yer alan modern bölüm başlığı."""

    def __init__(self, library_name: str, folder_path: str = "", parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self.setFixedHeight(34)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 4, 4, 4)
        layout.setSpacing(10)

        icon_box = QLabel()
        icon_box.setFixedSize(24, 24)
        icon_box.setAlignment(Qt.AlignCenter)
        icon_box.setStyleSheet(
            "background-color: rgba(59, 130, 246, 0.12); "
            "border: 1px solid rgba(59, 130, 246, 0.24); "
            "border-radius: 6px;"
        )
        icon_box.setPixmap(load_svg_icon("folder", "#60A5FA", 13).pixmap(13, 13))

        self.lbl_name = QLabel(library_name)
        self.lbl_name.setStyleSheet("font-size: 15px; font-weight: 700; color: #F1F5F9; letter-spacing: -0.2px;")
        if folder_path:
            self.lbl_name.setToolTip(folder_path)

        self.lbl_count = QLabel("0")
        self.lbl_count.setAlignment(Qt.AlignCenter)
        self.lbl_count.setStyleSheet(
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
        line.setStyleSheet("background-color: rgba(255, 255, 255, 0.06);")

        layout.addWidget(icon_box)
        layout.addWidget(self.lbl_name)
        layout.addWidget(self.lbl_count)
        layout.addWidget(line, 1)

    def set_count(self, visible_count: int):
        self.lbl_count.setText(str(visible_count))


class LibraryView(QWidget):
    book_selected = Signal(str)
    open_settings_requested = Signal()

    def __init__(self, settings, pdf_service, render_service, cache_service):
        super().__init__()
        self.settings = settings
        self.pdf_service = pdf_service
        self.render_service = render_service
        self.cache_service = cache_service

        self.thread_pool = QThreadPool.globalInstance()
        self.active_worker = None
        self.all_books = []
        self.cards = []
        self.sections = []
        self.current_filter = "all"
        self.lib_nav_items = {}
        self.all_libs_item = None

        self._build_ui()
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- MODERN SOL NAVİGASYON PANELİ ---
        sidebar = QFrame()
        sidebar.setObjectName("LibrarySidebar")
        sidebar.setFixedWidth(268)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 14)
        sb_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(11)

        logo_badge = QFrame()
        logo_badge.setFixedSize(40, 40)
        logo_badge.setStyleSheet(
            "background-color: #141824; "
            "border: 1px solid rgba(59, 130, 246, 0.25); "
            "border-radius: 10px;"
        )
        lb_ico_layout = QVBoxLayout(logo_badge)
        lb_ico_layout.setContentsMargins(0, 0, 0, 0)
        lbl_brand_logo = QLabel()
        lbl_brand_logo.setAlignment(Qt.AlignCenter)
        brand_px = load_brand_pixmap(28)
        if not brand_px.isNull():
            lbl_brand_logo.setPixmap(brand_px)
        else:
            lbl_brand_logo.setPixmap(load_svg_icon("book-open", "#3B82F6", 20).pixmap(20, 20))
        lb_ico_layout.addWidget(lbl_brand_logo)

        brand_text_col = QVBoxLayout()
        brand_text_col.setSpacing(1)
        brand_title = QLabel("Lumina")
        brand_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #F8FAFC; letter-spacing: -0.3px;")
        self.lbl_brand_sub = QLabel(t("app.subtitle"))
        self.lbl_brand_sub.setStyleSheet("font-size: 11px; color: #64748B;")
        brand_text_col.addWidget(brand_title)
        brand_text_col.addWidget(self.lbl_brand_sub)

        brand_row.addWidget(logo_badge)
        brand_row.addLayout(brand_text_col)
        brand_row.addStretch()

        divider1 = QFrame()
        divider1.setObjectName("SidebarDivider")
        divider1.setFixedHeight(1)

        # --- KÜTÜPHANELERİM BÖLÜMÜ (DARALTILABİLİR + KAYDIRILABİLİR) ---
        lib_hdr_row = QHBoxLayout()
        lib_hdr_row.setContentsMargins(0, 0, 2, 0)

        self.libs_header = CollapsibleSectionHeader(t("sidebar.my_libraries"))
        self.libs_header.toggled.connect(self._on_libs_section_toggled)

        self.btn_add_lib = QPushButton(f" {t('sidebar.add')}")
        self.btn_add_lib.setIcon(load_svg_icon("plus", "#60A5FA", 13))
        self.btn_add_lib.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_add_lib.setToolTip(t("sidebar.add_tooltip"))
        self.btn_add_lib.setStyleSheet("""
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
        self.libs_body.setStyleSheet("background: transparent;")
        lb_layout = QVBoxLayout(self.libs_body)
        lb_layout.setContentsMargins(0, 2, 0, 0)
        lb_layout.setSpacing(4)

        self.lib_search_input = QLineEdit()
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

        self.libs_scroll = QScrollArea()
        self.libs_scroll.setWidgetResizable(True)
        self.libs_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.libs_scroll.setObjectName("LibraryListScroll")
        self.libs_scroll.setMinimumHeight(40)
        self.libs_scroll.setMaximumHeight(245)

        libs_scroll_inner = QWidget()
        libs_scroll_inner.setStyleSheet("background: transparent;")
        self.libs_container = QVBoxLayout(libs_scroll_inner)
        self.libs_container.setContentsMargins(0, 0, 4, 0)
        self.libs_container.setSpacing(3)
        self.libs_container.setAlignment(Qt.AlignTop)
        self.libs_scroll.setWidget(libs_scroll_inner)

        lb_layout.addWidget(self.libs_scroll)

        divider2 = QFrame()
        divider2.setObjectName("SidebarDivider")
        divider2.setFixedHeight(1)

        # --- KOLEKSİYONLAR BÖLÜMÜ (DARALTILABİLİR) ---
        self.collections_header = CollapsibleSectionHeader(t("sidebar.collections"))
        self.collections_body = QWidget()
        self.collections_body.setStyleSheet("background: transparent;")
        col_body_layout = QVBoxLayout(self.collections_body)
        col_body_layout.setContentsMargins(0, 2, 0, 0)
        col_body_layout.setSpacing(3)
        self.collections_header.toggled.connect(self.collections_body.setVisible)

        self.nav_items_map = {}
        self.nav_key_to_i18n = {
            "all": "sidebar.all_books",
            "favorites": "sidebar.favorites",
            "reading": "sidebar.reading",
            "unread": "sidebar.unread",
            "finished": "sidebar.finished",
        }
        nav_defs = [
            ("all", "library"),
            ("favorites", "star"),
            ("reading", "clock"),
            ("unread", "book-open"),
            ("finished", "check-circle"),
        ]
        for key, icon_name in nav_defs:
            item = SidebarNavItem(key, t(self.nav_key_to_i18n[key]), icon_name)
            item.clicked.connect(self._set_filter)
            self.nav_items_map[key] = item
            col_body_layout.addWidget(item)

        self.nav_items_map["all"].set_active(True)

        # --- ALT AKTİF KÜTÜPHANE KARTI ---
        folder_card = QFrame()
        folder_card.setObjectName("SidebarFolderCard")
        fc_layout = QVBoxLayout(folder_card)
        fc_layout.setContentsMargins(12, 11, 12, 11)
        fc_layout.setSpacing(9)

        folder_header = QHBoxLayout()
        folder_header.setSpacing(9)
        lbl_f_ico = QLabel()
        lbl_f_ico.setFixedSize(26, 26)
        lbl_f_ico.setAlignment(Qt.AlignCenter)
        lbl_f_ico.setStyleSheet(
            "background-color: rgba(59, 130, 246, 0.12); border-radius: 6px;"
        )
        lbl_f_ico.setPixmap(load_svg_icon("folder", "#60A5FA", 14).pixmap(14, 14))

        folder_meta_col = QVBoxLayout()
        folder_meta_col.setSpacing(1)
        self.lbl_folder_name = QLabel(t("sidebar.no_library"))
        self.lbl_folder_name.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_book_count = QLabel(t("sidebar.books_indexed", count=0))
        self.lbl_book_count.setStyleSheet("font-size: 11px; color: #64748B;")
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

        fc_layout.addLayout(folder_header)
        fc_layout.addWidget(self.btn_scan)

        self.btn_settings = QPushButton(f"  {t('sidebar.settings')}")
        self.btn_settings.setIcon(load_svg_icon("settings", "#94A3B8", 16))
        self.btn_settings.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_settings.setObjectName("SettingsNavBtn")
        self.btn_settings.clicked.connect(self.open_settings_requested.emit)

        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(8)
        sb_layout.addWidget(divider1)
        sb_layout.addSpacing(6)
        sb_layout.addLayout(lib_hdr_row)
        sb_layout.addWidget(self.libs_body)
        sb_layout.addSpacing(6)
        sb_layout.addWidget(divider2)
        sb_layout.addSpacing(6)
        sb_layout.addWidget(self.collections_header)
        sb_layout.addWidget(self.collections_body)
        sb_layout.addStretch()
        sb_layout.addWidget(folder_card)
        sb_layout.addSpacing(4)
        sb_layout.addWidget(self.btn_settings)

        # --- SAĞ ANA İÇERİK ALANI ---
        content = QWidget()
        content.setObjectName("LibraryContent")
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(34, 24, 34, 0)
        c_layout.setSpacing(20)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_view_title = QLabel(t("sidebar.all_books"))
        self.lbl_view_title.setStyleSheet("font-size: 24px; font-weight: 700; color: #F8FAFC; letter-spacing: -0.4px;")
        self.lbl_view_subtitle = QLabel("")
        self.lbl_view_subtitle.setStyleSheet("font-size: 12.5px; color: #64748B; font-weight: 500;")
        title_col.addWidget(self.lbl_view_title)
        title_col.addWidget(self.lbl_view_subtitle)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(t("library.search_placeholder"))
        self.search_input.setFixedWidth(260)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setObjectName("SearchInput")
        search_act = QAction(load_svg_icon("search", "#64748B", 14), "", self.search_input)
        self.search_input.addAction(search_act, QLineEdit.LeadingPosition)
        self.search_input.textChanged.connect(self._apply_filters)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem(t("library.sort.recent"), "recent")
        self.sort_combo.addItem(t("library.sort.title"), "title")
        self.sort_combo.addItem(t("library.sort.progress"), "progress")
        self.sort_combo.setObjectName("SortCombo")
        saved_sort = self.settings.get("sort_by", "recent")
        sort_idx = self.sort_combo.findData(saved_sort)
        if sort_idx >= 0:
            self.sort_combo.setCurrentIndex(sort_idx)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)

        # Kütüphanelere Göre Gruplama Anahtarı ("Tüm Kütüphaneler" görünümünde aktif olur)
        self.btn_group_libs = QPushButton()
        self.btn_group_libs.setCheckable(True)
        self.btn_group_libs.setChecked(self.settings.get("group_by_library", True))
        self.btn_group_libs.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_group_libs.toggled.connect(self._on_group_libs_toggled)
        self.btn_group_libs.hide()
        self._sync_group_btn_ui()

        top_bar.addLayout(title_col)
        top_bar.addStretch()
        top_bar.addWidget(self.search_input, 0, Qt.AlignVCenter)
        top_bar.addWidget(self.sort_combo, 0, Qt.AlignVCenter)
        top_bar.addWidget(self.btn_group_libs, 0, Qt.AlignVCenter)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("LibraryScroll")
        self.scroll.viewport().installEventFilter(self)

        scroll_inner = QWidget()
        scroll_inner.setStyleSheet("background: transparent;")
        inner_layout = QVBoxLayout(scroll_inner)
        inner_layout.setContentsMargins(0, 0, 0, 32)
        inner_layout.setSpacing(24)

        # --- SPOTLIGHT "OKUMAYA DEVAM ET" VİTRİN KARTI ---
        self.hero_card = QFrame()
        self.hero_card.setObjectName("HeroContinueCard")
        self.hero_card.hide()
        hero_layout = QHBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(22, 18, 26, 18)
        hero_layout.setSpacing(22)

        self.lbl_hero_cover = QLabel()
        self.lbl_hero_cover.setFixedSize(78, 112)
        self.lbl_hero_cover.setAlignment(Qt.AlignCenter)
        self.lbl_hero_cover.setStyleSheet("background-color: transparent;")
        hero_cover_shadow = QGraphicsDropShadowEffect(self)
        hero_cover_shadow.setBlurRadius(18)
        hero_cover_shadow.setOffset(0, 5)
        hero_cover_shadow.setColor(QColor(0, 0, 0, 170))
        self.lbl_hero_cover.setGraphicsEffect(hero_cover_shadow)

        hero_info = QVBoxLayout()
        hero_info.setSpacing(6)

        tag_row = QHBoxLayout()
        tag_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_hero_tag = QLabel(t("library.hero.tag"))
        self.lbl_hero_tag.setStyleSheet(
            "background-color: rgba(59, 130, 246, 0.16); "
            "color: #60A5FA; "
            "border: 1px solid rgba(59, 130, 246, 0.28); "
            "border-radius: 5px; "
            "padding: 2px 8px; "
            "font-size: 10.5px; "
            "font-weight: 700; "
            "letter-spacing: 0.7px;"
        )
        tag_row.addWidget(self.lbl_hero_tag)
        tag_row.addStretch()

        self.lbl_hero_title = QLabel("")
        self.lbl_hero_title.setStyleSheet("color: #F8FAFC; font-size: 17.5px; font-weight: 700; letter-spacing: -0.2px;")

        self.lbl_hero_sub = QLabel("")
        self.lbl_hero_sub.setStyleSheet("color: #94A3B8; font-size: 12.5px;")

        self.hero_progress = QProgressBar()
        self.hero_progress.setFixedHeight(5)
        self.hero_progress.setFixedWidth(300)
        self.hero_progress.setTextVisible(False)
        self.hero_progress.setObjectName("CardProgress")

        hero_info.addLayout(tag_row)
        hero_info.addWidget(self.lbl_hero_title)
        hero_info.addWidget(self.lbl_hero_sub)
        hero_info.addSpacing(4)
        hero_info.addWidget(self.hero_progress)

        self.btn_hero_resume = QPushButton(t("library.hero.resume"))
        self.btn_hero_resume.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_hero_resume.setObjectName("PrimaryBtn")
        self.btn_hero_resume.setFixedHeight(40)
        self.btn_hero_resume.clicked.connect(self._open_hero_book)
        self._hero_book_path = ""

        hero_layout.addWidget(self.lbl_hero_cover)
        hero_layout.addLayout(hero_info)
        hero_layout.addStretch()
        hero_layout.addWidget(self.btn_hero_resume)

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
        self.lbl_es_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #F1F5F9;")
        self.lbl_es_desc = QLabel(t("library.empty.desc"))
        self.lbl_es_desc.setAlignment(Qt.AlignCenter)
        self.lbl_es_desc.setStyleSheet("font-size: 13px; color: #64748B;")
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
        self.sections_container.setStyleSheet("background: transparent;")
        self.sections_layout = QVBoxLayout(self.sections_container)
        self.sections_layout.setContentsMargins(0, 0, 0, 0)
        self.sections_layout.setSpacing(26)
        self.sections_layout.setAlignment(Qt.AlignTop)

        inner_layout.addWidget(self.hero_card)
        inner_layout.addWidget(self.buffering_view)
        inner_layout.addWidget(self.empty_state)
        inner_layout.addWidget(self.sections_container)
        inner_layout.addStretch()

        self.scroll.setWidget(scroll_inner)
        c_layout.addLayout(top_bar)
        c_layout.addWidget(self.scroll)

        root.addWidget(sidebar)
        root.addWidget(content, 1)

    def _sync_group_btn_ui(self):
        checked = self.btn_group_libs.isChecked()
        is_tr = (Translator.get_language() == "tr")
        label = "Grupla" if is_tr else "Group"
        tip = "Kitapları kütüphanelere göre grupla" if is_tr else "Group books by library"
        self.btn_group_libs.setText(f" {label}")
        self.btn_group_libs.setToolTip(tip)
        self.btn_group_libs.setIcon(load_svg_icon("layers", "#60A5FA" if checked else "#94A3B8", 14))
        self.btn_group_libs.setStyleSheet("""
            QPushButton {
                background-color: #12141C;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-top: 1px solid rgba(255, 255, 255, 0.09);
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 12.5px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #161922;
                color: #E4E6EB;
            }
            QPushButton:checked {
                background-color: rgba(59, 130, 246, 0.14);
                color: #93C5FD;
                border: 1px solid rgba(59, 130, 246, 0.32);
                font-weight: 600;
            }
        """)

    def _on_group_libs_toggled(self, checked: bool):
        self.settings.set("group_by_library", checked)
        self._sync_group_btn_ui()
        self._load_active_library_catalog()

    def _on_libs_section_toggled(self, expanded: bool):
        self.libs_body.setVisible(expanded)

    def retranslate_ui(self):
        self.lbl_brand_sub.setText(t("app.subtitle"))
        self.libs_header.set_title(t("sidebar.my_libraries"))
        self.btn_add_lib.setText(f" {t('sidebar.add')}")
        self.btn_add_lib.setToolTip(t("sidebar.add_tooltip"))
        self.lib_search_input.setPlaceholderText(t("sidebar.lib_search_placeholder"))
        self.collections_header.set_title(t("sidebar.collections"))

        for key, i18n_key in self.nav_key_to_i18n.items():
            self.nav_items_map[key].set_title(t(i18n_key))

        if self.all_libs_item is not None:
            self.all_libs_item.set_title(t("sidebar.all_libraries"))

        self.btn_scan.setToolTip(t("sidebar.scan_tooltip"))
        self.btn_settings.setText(f"  {t('sidebar.settings')}")

        self.lbl_view_title.setText(t(self.nav_key_to_i18n.get(self.current_filter, "sidebar.all_books")))
        self.search_input.setPlaceholderText(t("library.search_placeholder"))
        self.sort_combo.setItemText(0, t("library.sort.recent"))
        self.sort_combo.setItemText(1, t("library.sort.title"))
        self.sort_combo.setItemText(2, t("library.sort.progress"))
        self._sync_group_btn_ui()

        self.lbl_hero_tag.setText(t("library.hero.tag"))
        self.btn_hero_resume.setText(t("library.hero.resume"))
        self.lbl_es_title.setText(t("library.empty.title"))
        self.lbl_es_desc.setText(t("library.empty.desc"))
        self.btn_es.setText(f" {t('library.empty.btn')}")

        for card in self.cards:
            card.retranslate_ui()

        self._update_folder_card_labels()
        self._update_view_subtitle()
        self._update_hero_card()

    def eventFilter(self, watched, event):
        if watched == self.scroll.viewport() and event.type() == QEvent.Resize:
            self._relayout_grids()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._relayout_grids)

    def reload_all_from_settings(self):
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    # --- ÇOKLU KÜTÜPHANE SIDEBAR YÖNETİMİ ---
    def _rebuild_libraries_sidebar(self):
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

        libs = self.settings.get_libraries()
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
            item = SidebarNavItem(lid, lib["name"], "folder", allow_context=True)
            item.set_count(len(lib.get("books", [])))
            item.set_active(active_id == lid)
            item.clicked.connect(self._select_library)
            item.context_requested.connect(self._on_library_context_menu)
            self.libs_container.addWidget(item)
            self.lib_nav_items[lid] = item

        self.libs_scroll.setVisible(len(libs) > 0)
        if libs:
            ideal_h = min(245, max(38, len(libs) * 38))
            self.libs_scroll.setFixedHeight(ideal_h)

        self._filter_sidebar_libraries(self.lib_search_input.text())

    def _filter_sidebar_libraries(self, query_text: str):
        q = query_text.strip().lower()
        for lid, item in self.lib_nav_items.items():
            lib = self.settings.get_library(lid)
            name = (lib["name"] if lib else "").lower()
            item.setVisible(not q or q in name)

    def _select_library(self, lib_id: str):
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
        act_rename = menu.addAction(t("library.ctx.rename"))
        sub_state = t("library.ctx.subfolders_on") if lib.get("include_subfolders") else t("library.ctx.subfolders_off")
        act_sub = menu.addAction(sub_state)
        menu.addSeparator()
        act_remove = menu.addAction(t("library.ctx.remove"))

        chosen = menu.exec(global_pos)
        if chosen == act_scan:
            self._select_library(lib_id)
            self.scan_libraries([lib])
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

    def add_new_library(self):
        folder = QFileDialog.getExistingDirectory(self, t("library.select_folder_dialog"))
        if not folder:
            return
        dlg = AddLibraryDialog(folder, self)
        if dlg.exec():
            to_add = dlg.get_libraries_to_add()
            if not to_add:
                return
            added_libs = self.settings.add_libraries_batch(to_add, active_lib_id="all")
            self._rebuild_libraries_sidebar()
            self.scan_libraries(added_libs)

    def manual_scan(self):
        active_id = self.settings.get_active_library_id()
        libs = self.settings.get_libraries()
        if not libs:
            self.add_new_library()
            return
        if active_id == "all":
            self.scan_libraries(libs)
        else:
            lib = self.settings.get_library(active_id)
            if lib:
                self.scan_libraries([lib])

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

    def scan_libraries(self, target_libs: list):
        if not target_libs:
            return

        if self.active_worker:
            self.active_worker.cancel()

        self._clear_sections()

        if len(target_libs) == 1:
            self.lbl_folder_name.setText(target_libs[0]["name"])
            self.lbl_folder_name.setToolTip(target_libs[0]["folder_path"])
        else:
            self.lbl_folder_name.setText(t("sidebar.all_libraries"))
            self.lbl_folder_name.setToolTip(t("sidebar.folders_linked", count=len(target_libs)))

        self.lbl_book_count.setText(t("sidebar.scanning"))
        self.btn_scan.setEnabled(False)

        self.hero_card.hide()
        self.empty_state.hide()
        self.sections_container.hide()
        self.buffering_view.start()

        worker = MultiLibraryScanWorker(
            target_libs,
            self.pdf_service,
            self.render_service,
            self.cache_service
        )
        worker.signals.library_started.connect(self.buffering_view.set_library_context)
        worker.signals.progress.connect(self.buffering_view.update_progress)
        worker.signals.library_finished.connect(self._on_single_lib_scanned)
        worker.signals.finished.connect(self._on_all_libs_scanned)
        self.active_worker = worker
        self.thread_pool.start(worker)

    def _on_single_lib_scanned(self, lib_id: str, books_meta: list):
        self.settings.update_library_books(lib_id, books_meta)
        if lib_id in self.lib_nav_items:
            self.lib_nav_items[lib_id].set_count(len(books_meta))
        if self.all_libs_item is not None:
            self.all_libs_item.set_count(len(self.settings.get_books_for_library("all")))

    def _on_all_libs_scanned(self, *_):
        self.buffering_view.stop()
        self.btn_scan.setEnabled(True)
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    def _update_folder_card_labels(self):
        active_id = self.settings.get_active_library_id()
        libs = self.settings.get_libraries()
        count = len(self.all_books)
        self.lbl_book_count.setText(t("sidebar.books_indexed", count=count))

        if active_id == "all":
            self.lbl_folder_name.setText(t("sidebar.all_libraries") if libs else t("sidebar.no_library"))
            self.lbl_folder_name.setToolTip(t("sidebar.folders_linked", count=len(libs)))
            self.btn_scan.setText(f" {t('sidebar.scan_all_libraries')}")
        else:
            lib = self.settings.get_library(active_id)
            if lib:
                sub_txt = t("sidebar.subfolders_included") if lib.get("include_subfolders") else ""
                self.lbl_folder_name.setText(lib["name"])
                self.lbl_folder_name.setToolTip(lib["folder_path"] + sub_txt)
            self.btn_scan.setText(f" {t('sidebar.scan_library')}")

    def _update_view_subtitle(self):
        active_id = self.settings.get_active_library_id()
        libs = self.settings.get_libraries()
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

        card = BookCard(meta, pixmap, state, is_fav)
        card.setParent(parent_widget)
        card.hide()
        card.clicked.connect(self._on_book_clicked)
        card.favorite_toggled.connect(self._on_favorite_toggled)
        self.cards.append(card)
        return card

    def _build_section_block(self, books_meta: list, header_title: str = "", folder_path: str = ""):
        block = QWidget()
        block.setStyleSheet("background: transparent;")
        b_layout = QVBoxLayout(block)
        b_layout.setContentsMargins(0, 0, 0, 0)
        b_layout.setSpacing(14)

        header = None
        if header_title:
            header = LibrarySectionHeader(header_title, folder_path)
            b_layout.addWidget(header)

        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(20)
        grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        b_layout.addWidget(grid_host)

        sec_cards = [self._create_card_widget(meta, grid_host) for meta in books_meta]

        self.sections_layout.addWidget(block)
        self.sections.append({
            "block": block,
            "header": header,
            "grid": grid,
            "all_cards": sec_cards,
            "visible_cards": list(sec_cards),
        })

    def _load_active_library_catalog(self):
        self._clear_sections()

        active_id = self.settings.get_active_library_id()
        libs = self.settings.get_libraries()
        self.all_books = self.settings.get_books_for_library(active_id)

        is_multi_all = (active_id == "all" and len(libs) > 1)
        group_enabled = self.settings.get("group_by_library", True)

        self.btn_group_libs.setVisible(is_multi_all)
        self.btn_group_libs.blockSignals(True)
        self.btn_group_libs.setChecked(group_enabled)
        self.btn_group_libs.blockSignals(False)
        self._sync_group_btn_ui()

        if is_multi_all and group_enabled:
            for lib in libs:
                lib_books = lib.get("books", [])
                if lib_books:
                    self._build_section_block(
                        lib_books,
                        header_title=lib["name"],
                        folder_path=lib.get("folder_path", "")
                    )
        else:
            if self.all_books:
                self._build_section_block(self.all_books)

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

    def _update_sidebar_counts(self):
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
            page = st.get("page", 0)
            if page >= total - 1 and total > 1:
                finished += 1
            elif page > 0:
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
        if not os.path.exists(file_path):
            file_name = os.path.basename(file_path)
            QMessageBox.warning(
                self,
                t("library.missing.title"),
                t("library.missing.body", name=file_name)
            )
            self._remove_missing_book(file_path)
            return

        self.book_selected.emit(file_path)

    def _remove_missing_book(self, file_path):
        self.settings.remove_book(file_path)
        self._rebuild_libraries_sidebar()
        self._load_active_library_catalog()

    @staticmethod
    def _build_rounded_cover(src: QPixmap, width: int, height: int, radius: float = 7.0) -> QPixmap:
        if src is None or src.isNull():
            return QPixmap()
        dpr = 2.0
        tw, th = int(width * dpr), int(height * dpr)
        scaled = src.scaled(tw, th, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        cx = max(0, (scaled.width() - tw) // 2)
        cy = max(0, int((scaled.height() - th) * 0.25))
        cropped = scaled.copy(cx, cy, tw, th)

        out = QPixmap(tw, th)
        out.fill(Qt.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, tw, th), radius * dpr, radius * dpr)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, cropped)
        painter.end()
        out.setDevicePixelRatio(dpr)
        return out

    def _update_hero_card(self):
        recent_paths = self.settings.get("recent_books", [])
        folder_paths = {b["file_path"]: b for b in self.all_books}

        target_meta = None
        for path in recent_paths:
            if path in folder_paths:
                st = self.settings.get_book_state(path)
                if 0 < st.get("page", 0) < max(1, folder_paths[path]["total_pages"] - 1):
                    target_meta = folder_paths[path]
                    break

        if not target_meta or self.current_filter != "all" or self.buffering_view.isVisible():
            self.hero_card.hide()
            return

        path = target_meta["file_path"]
        st = self.settings.get_book_state(path)
        total = max(1, target_meta["total_pages"])
        page = st.get("page", 0)
        percent = int(((page + 1) / total) * 100)

        title, author = BookCard._resolve_title_author(target_meta)
        prog_txt = t("library.hero.progress", page=page + 1, total=total, percent=percent)
        sub_txt = f"{author}  •  {prog_txt}" if author else prog_txt

        self._hero_book_path = path
        self.lbl_hero_title.setText(title)
        self.lbl_hero_sub.setText(sub_txt)
        self.hero_progress.setValue(percent)

        px = self.cache_service.load_cover_pixmap(path)
        rounded_px = self._build_rounded_cover(px, 78, 112, radius=7.0)
        if not rounded_px.isNull():
            self.lbl_hero_cover.setPixmap(rounded_px)
        else:
            self.lbl_hero_cover.clear()

        self.hero_card.show()

    def _open_hero_book(self):
        if self._hero_book_path:
            self._on_book_clicked(self._hero_book_path)

    def _set_filter(self, key):
        self.current_filter = key
        self.lbl_view_title.setText(t(self.nav_key_to_i18n.get(key, "sidebar.all_books")))
        for k, item in self.nav_items_map.items():
            item.set_active(k == key)
        self._update_hero_card()
        self._apply_filters()

    def _on_sort_changed(self):
        self.settings.set("sort_by", self.sort_combo.currentData())
        self._apply_filters()

    def _apply_filters(self):
        query = self.search_input.text().strip().lower()
        sort_by = self.sort_combo.currentData()

        for sec in self.sections:
            filtered = []
            for card in sec["all_cards"]:
                meta = card.meta
                st = card.book_state
                total = max(1, meta["total_pages"])
                page = st.get("page", 0)

                if self.current_filter == "favorites" and not self.settings.is_favorite(card.file_path):
                    card.hide()
                    continue
                if self.current_filter == "reading" and not (0 < page < total - 1):
                    card.hide()
                    continue
                if self.current_filter == "unread" and page > 0:
                    card.hide()
                    continue
                if self.current_filter == "finished" and not (page >= total - 1 and total > 1):
                    card.hide()
                    continue

                haystack = (
                    f"{card.display_title} {card.display_author} "
                    f"{meta.get('title', '')} {meta.get('author', '')}"
                ).lower()
                if query and query not in haystack:
                    card.hide()
                    continue

                filtered.append(card)

            if sort_by == "title":
                filtered.sort(key=lambda c: c.display_title.lower())
            elif sort_by == "progress":
                filtered.sort(
                    key=lambda c: c.book_state.get("page", 0) / max(1, c.meta["total_pages"]),
                    reverse=True
                )
            else:
                filtered.sort(key=lambda c: c.book_state.get("last_opened", 0), reverse=True)

            sec["visible_cards"] = filtered
            if sec["header"] is not None:
                sec["header"].set_count(len(filtered))
            sec["block"].setVisible(len(filtered) > 0)

        self._update_view_subtitle()
        self._relayout_grids()

    def _relayout_grids(self):
        vp_w = self.scroll.viewport().width()
        if vp_w <= 100:
            vp_w = max(800, self.width() - 336)

        for sec in self.sections:
            grid = sec["grid"]
            while grid.count():
                grid.takeAt(0)

            spacing = grid.horizontalSpacing()
            if spacing < 0:
                spacing = 20
            cell_w = BookCard.CARD_W + spacing
            cols = max(1, (vp_w + spacing) // cell_w)

            for idx, card in enumerate(sec["visible_cards"]):
                row, col = divmod(idx, cols)
                grid.addWidget(card, row, col)
                card.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout_grids()