import os
import sys
import ctypes
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QStackedWidget
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QPixmap
from PySide6.QtCore import Qt, QTimer

from config.i18n import t
from config.settings import SettingsManager, LOGO_PATH, APP_ICON_PATH
from services.cache_service import CacheService
from services.pdf_service import PdfOpenError, PdfService
from services.render_service import RenderService
from ui.library import LibraryView
from ui.reader import ReaderView
from ui.archive_view import ArchiveView
from ui.stats_view import StatsView
from ui.settings_view import SettingsView
from ui.help_view import HelpView
from services.tts_service import TtsService

if sys.platform == "win32":
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("lumina.reader.desktop.1")


def build_app_icon() -> QIcon:
    if os.path.exists(APP_ICON_PATH):
        return QIcon(APP_ICON_PATH)
    icon = QIcon()
    if os.path.exists(LOGO_PATH):
        src = QPixmap(LOGO_PATH)
        for sz in (16, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(src.scaled(sz, sz, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return icon


# --- MODERN OBSIDIAN GLASS TASARIM SİSTEMİ ---
GLOBAL_QSS = """
QMainWindow, QWidget {
    background-color: #090A0F;
    color: #E4E6EB;
    font-family: 'Segoe UI Variable', 'Segoe UI', 'Inter', -apple-system, sans-serif;
}

QLabel {
    background-color: transparent;
}

/* --- DİYALOGLAR VE AÇILIR PENCERELER --- */
QDialog#StyledDialog {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}
QMessageBox {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.08);
}
QMessageBox QLabel {
    color: #F4F4F5;
    font-size: 13px;
}

/* --- SOL MENÜ (SIDEBAR) --- */
QFrame#LibrarySidebar {
    background-color: #0E1017;
    border-right: 1px solid rgba(255, 255, 255, 0.04);
}
QFrame#SidebarDivider {
    background-color: rgba(255, 255, 255, 0.04);
}
QLabel#SidebarSectionLabel {
    color: #52525B;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
    padding: 4px 6px;
}
QFrame#SidebarNavItem {
    background-color: transparent;
    border-radius: 8px;
    border: 1px solid transparent;
}
QFrame#SidebarNavItem:hover {
    background-color: rgba(255, 255, 255, 0.03);
}
QFrame#SidebarNavItem[active="true"] {
    background-color: rgba(59, 130, 246, 0.12);
    border: 1px solid rgba(59, 130, 246, 0.2);
}
QLabel#NavItemBadge {
    background-color: rgba(255, 255, 255, 0.05);
    color: #A1A1AA;
    font-size: 11px;
    font-weight: 600;
    border-radius: 10px;
    padding: 2px 8px;
    min-width: 18px;
}
QFrame#SidebarNavItem[active="true"] QLabel#NavItemBadge {
    background-color: rgba(59, 130, 246, 0.2);
    color: #93C5FD;
}
QFrame#SidebarFolderCard {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-top: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 10px;
}
QPushButton#SettingsNavBtn {
    background-color: rgba(255, 255, 255, 0.02);
    color: #A1A1AA;
    border: 1px solid rgba(255, 255, 255, 0.04);
    border-radius: 8px;
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#SettingsNavBtn:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #F4F4F5;
}

/* --- BUTONLAR --- */
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-top: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #3B82F6;
}
QPushButton#GhostBtn {
    background-color: rgba(255, 255, 255, 0.03);
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#GhostBtn:hover {
    background-color: rgba(255, 255, 255, 0.07);
}
QPushButton#GhostBtn:disabled {
    color: #52525B;
    background-color: transparent;
    border-color: rgba(255, 255, 255, 0.03);
}
QPushButton#IconToolBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 8px;
}
QPushButton#IconToolBtn:hover {
    background-color: rgba(255, 255, 255, 0.05);
}
QPushButton#IconToolBtn:checked {
    background-color: rgba(59, 130, 246, 0.15);
    border: 1px solid rgba(59, 130, 246, 0.3);
}

/* --- GİRDİLER (INPUT & MODERN DROPDOWN) --- */
QLineEdit#SearchInput, QLineEdit#LibMiniSearch {
    background-color: #12141C;
    color: #F4F4F5;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-top: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12.5px;
}
QLineEdit#SearchInput:focus, QLineEdit#LibMiniSearch:focus {
    border: 1px solid #3B82F6;
    background-color: #161922;
}

QComboBox, QComboBox#SortCombo, QComboBox#ModernCombo {
    background-color: #12141C;
    color: #F4F4F5;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-top: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 8px;
    padding: 7px 32px 7px 13px;
    font-size: 12.5px;
    font-weight: 500;
}
QComboBox:hover, QComboBox#SortCombo:hover, QComboBox#ModernCombo:hover {
    background-color: #171A24;
    border: 1px solid rgba(255, 255, 255, 0.14);
}
QComboBox:focus, QComboBox:on, QComboBox#ModernCombo:focus, QComboBox#ModernCombo:on {
    border: 1px solid rgba(59, 130, 246, 0.65);
    background-color: #161922;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: none;
    border: none;
    width: 0px;
    height: 0px;
}
QComboBox QAbstractItemView {
    background-color: #141722;
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    padding: 5px;
    outline: none;
    selection-background-color: transparent;
}
QComboBox QAbstractItemView::item {
    min-height: 30px;
    padding: 4px 12px;
    margin: 1px 0px;
    border-radius: 6px;
    color: #CBD5E1;
    font-size: 12.5px;
    font-weight: 500;
}
QComboBox QAbstractItemView::item:hover {
    background-color: rgba(255, 255, 255, 0.07);
    color: #F8FAFC;
}
QComboBox QAbstractItemView::item:selected {
    background-color: rgba(37, 99, 235, 0.22);
    color: #93C5FD;
    font-weight: 600;
}

/* --- KİTAP KARTLARI & VİTRİN --- */
QFrame#HeroContinueCard {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #131724, stop:1 #0E1017);
    border: 1px solid rgba(59, 130, 246, 0.2);
    border-top: 1px solid rgba(59, 130, 246, 0.4);
    border-radius: 14px;
}
QFrame#BufferingCard, QFrame#EmptyState {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.04);
    border-radius: 14px;
}
QFrame#EmptyState {
    border: 1px dashed rgba(255, 255, 255, 0.1);
}
QFrame#BookCard {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
}
QFrame#BookCard:hover {
    background-color: #141722;
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-top: 1px solid rgba(255, 255, 255, 0.09);
}
QProgressBar#CardProgress {
    background-color: rgba(255, 255, 255, 0.06);
    border: none;
    border-radius: 2px;
}
QProgressBar#CardProgress::chunk {
    background-color: #3B82F6;
    border-radius: 2px;
}

/* --- OKUYUCU EKRANI ÇUBUKLARI --- */
QFrame#ReaderTopBar, QFrame#ReaderBottomBar {
    background-color: #0B0D14;
}
QFrame#ReaderTopBar {
    border-bottom: 1px solid rgba(255, 255, 255, 0.04);
}
QFrame#ReaderBottomBar {
    border-top: 1px solid rgba(255, 255, 255, 0.04);
}
QFrame#TopBarSeparator {
    background-color: rgba(255, 255, 255, 0.06);
}
QFrame#TopBarToolCluster {
    background-color: #141722;
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-radius: 10px;
}
QPushButton#ClusterBtn {
    background-color: transparent;
    color: #E4E6EB;
    border: none;
    border-radius: 7px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#ClusterBtn:hover {
    background-color: rgba(255, 255, 255, 0.05);
}
QPushButton#ClusterBtn:checked {
    background-color: rgba(37, 99, 235, 0.15);
    color: #93C5FD;
    font-weight: 600;
}

/* --- YAN ÇEKMECE (TOC) VE SEKMELER --- */
QFrame#TocDrawer {
    background-color: #0E1017;
    border-right: 1px solid rgba(255, 255, 255, 0.04);
}
QTabWidget#DrawerTabs::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background: transparent;
    color: #71717A;
    padding: 10px 12px;
    font-size: 12px;
    font-weight: 600;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected {
    color: #E4E6EB;
    border-bottom: 2px solid #3B82F6;
}
QTreeWidget#TocTree, QListWidget#DrawerList {
    background: transparent;
    border: none;
    color: #D4D4D8;
    font-size: 13px;
}
QTreeWidget#TocTree::item, QListWidget#DrawerList::item {
    padding: 8px 10px;
    border-radius: 6px;
}
QTreeWidget#TocTree::item:hover, QListWidget#DrawerList::item:hover {
    background-color: rgba(255, 255, 255, 0.04);
}
QTreeWidget#TocTree::item:selected, QListWidget#DrawerList::item:selected {
    background-color: rgba(59, 130, 246, 0.12);
    color: #60A5FA;
}

/* --- YÜZEN MENÜLER (POPOVER & TOOLBAR) --- */
QFrame#AppearancePopover, QFrame#SelectionToolbar {
    background-color: rgba(18, 20, 28, 0.95);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-top: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 14px;
}
QLabel#PopoverSectionTitle {
    color: #71717A;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QFrame#SegmentedControl {
    background-color: #090A0F;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.04);
}
QPushButton#SegmentBtn {
    background-color: transparent;
    color: #A1A1AA;
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SegmentBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
}

/* --- MENÜLER VE TOOLTIP --- */
QMenu {
    background-color: #141722;
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 10px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 20px 7px 12px;
    border-radius: 6px;
    font-size: 12.5px;
}
QMenu::item:selected {
    background-color: rgba(59, 130, 246, 0.18);
    color: #93C5FD;
}
QMenu::separator {
    height: 1px;
    background-color: rgba(255, 255, 255, 0.06);
    margin: 4px 6px;
}
QToolTip {
    background-color: #1E222D;
    color: #F4F4F5;
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 11.5px;
}

/* --- SCROLLBAR --- */
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 2px 2px 0px;
}
QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.12);
    border-radius: 3px;
    min-height: 36px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.25);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 0px 2px 2px 2px;
}
QScrollBar::handle:horizontal {
    background: rgba(255, 255, 255, 0.12);
    border-radius: 3px;
    min-width: 36px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(255, 255, 255, 0.25);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* --- TTS MİNİ OYNATICI VE AYARLAR KARTI --- */
QFrame#TtsPlayerBar {
    background-color: #0E1017;
    border-top: 1px solid rgba(59, 130, 246, 0.15);
}
QPushButton#TtsPlayBtn {
    background-color: #2563EB;
    border: none;
    border-radius: 17px;
}
QPushButton#TtsPlayBtn:hover {
    background-color: #3B82F6;
}
QFrame#SettingsCard {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}
QLabel#SettingsSectionTitle {
    color: #60A5FA;
    font-size: 12.5px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
"""


class LuminaApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lumina Reader")
        self.resize(1380, 900)
        self.setStyleSheet(GLOBAL_QSS)
        self.tts_service = TtsService()

        self.settings = SettingsManager(report_error=self._report_settings_error)
        self.cache_service = CacheService()
        self.pdf_service = PdfService()
        self.render_service = RenderService()

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.library_view = LibraryView(
            self.settings, self.pdf_service, self.render_service, self.cache_service
        )
        self.reader_view = ReaderView(
            self.settings, self.pdf_service, self.render_service,
            self.cache_service, self.tts_service
        )
        self.archive_view = ArchiveView(self.settings)
        self.stats_view = StatsView(self.settings)
        self.settings_view = SettingsView(self.settings, self.cache_service)
        self.help_view = HelpView()

        self.stack.addWidget(self.library_view)
        self.stack.addWidget(self.reader_view)
        self.stack.addWidget(self.archive_view)
        self.stack.addWidget(self.stats_view)
        self.stack.addWidget(self.settings_view)
        self.stack.addWidget(self.help_view)

        self.library_view.book_selected.connect(self._open_reader)
        self.library_view.open_archive_requested.connect(self._open_archive)
        self.library_view.open_stats_requested.connect(self._open_stats)
        self.library_view.open_settings_requested.connect(self._open_settings)
        self.library_view.open_help_requested.connect(self._open_help)

        self.archive_view.back_to_library.connect(self._open_library)
        self.archive_view.open_stats_requested.connect(self._open_stats)
        self.archive_view.open_book_requested.connect(self._open_reader)
        self.archive_view.archive_modified.connect(self.library_view.reload_all_from_settings)

        self.stats_view.back_to_library.connect(self._open_library)
        self.stats_view.open_archive_requested.connect(self._open_archive)

        self.reader_view.back_to_library.connect(self._open_library)
        self.reader_view.toggle_fullscreen.connect(self._toggle_fullscreen)
        self.settings_view.back_to_library.connect(self._open_library)
        self.settings_view.language_changed.connect(self._on_language_changed)
        self.settings_view.libraries_modified.connect(self.library_view.reload_all_from_settings)
        self.help_view.back_to_library.connect(self._open_library)

        self._bind_shortcuts()

    @staticmethod
    def _register_shortcut(key, parent, slot, context=Qt.WindowShortcut):
        sc = QShortcut(QKeySequence(key), parent)
        sc.setContext(context)
        sc.activated.connect(slot)
        return sc

    def _bind_shortcuts(self):
        # Global pencere kısayolları
        self._register_shortcut(Qt.Key_F1, self, self._open_help)
        self._register_shortcut(Qt.Key_F11, self, self._toggle_fullscreen)
        self._register_shortcut(Qt.Key_Escape, self, self._handle_escape)
        self._register_shortcut("Ctrl+F", self, self._focus_search)

        # Yalnızca okuma tuvali odaktayken çalışan kısayollar (arama kutularıyla çakışmaz)
        canvas = self.reader_view.canvas
        self._register_shortcut(Qt.Key_Right, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_Left, canvas, self.reader_view.prev_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_Space, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_PageDown, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_PageUp, canvas, self.reader_view.prev_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+C", canvas, self.reader_view.copy_selected_text, Qt.WidgetWithChildrenShortcut)

        # Okuma görünümü genelinde aktif olan kısayollar
        self._register_shortcut("Ctrl+D", self.reader_view, self.reader_view.toggle_current_bookmark, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+=", self.reader_view, lambda: self.reader_view.step_zoom(0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl++", self.reader_view, lambda: self.reader_view.step_zoom(0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+-", self.reader_view, lambda: self.reader_view.step_zoom(-0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+R", self.reader_view, self.reader_view.toggle_tts, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Alt+Left", self.reader_view, self.reader_view.return_to_previous_location, Qt.WidgetWithChildrenShortcut)

    def _on_language_changed(self, lang_code: str):
        self.library_view.retranslate_ui()
        self.reader_view.retranslate_ui()
        self.archive_view.retranslate_ui()
        self.stats_view.retranslate_ui()
        self.settings_view.retranslate_ui()
        self.help_view.retranslate_ui()

    def _open_help(self):
        self.help_view.retranslate_ui()
        self.stack.setCurrentWidget(self.help_view)

    def _focus_search(self):
        current = self.stack.currentWidget()
        if current == self.library_view:
            self.library_view.search_input.setFocus()
            self.library_view.search_input.selectAll()
        elif current == self.archive_view:
            self.archive_view.search_input.setFocus()
            self.archive_view.search_input.selectAll()
        elif current == self.reader_view:
            self.reader_view.open_book_search()

    def _handle_escape(self):
        if self.stack.currentWidget() == self.reader_view:
            if self.reader_view.close_book_search_if_open():
                return
        self._exit_fullscreen()

    def _open_archive(self):
        self.archive_view.refresh_data()
        self.stack.setCurrentWidget(self.archive_view)

    def _open_stats(self):
        self.stats_view.refresh_stats()
        self.stack.setCurrentWidget(self.stats_view)

    def _open_settings(self):
        self.settings_view.refresh_values()
        self.stack.setCurrentWidget(self.settings_view)

    def _open_reader(self, file_path):
        if not os.path.isfile(file_path) and any(
            book.get("file_path") == file_path for book in self.settings.get_books_for_library("all")
        ):
            file_path = self._locate_missing_pdf(file_path)
            if not file_path:
                return
        if self.reader_view.open_book(file_path):
            self.stack.setCurrentWidget(self.reader_view)
            self.reader_view.canvas.setFocus()

    def _locate_missing_pdf(self, old_path):
        new_path, _ = QFileDialog.getOpenFileName(
            self, t("library.relink.title", name=os.path.basename(old_path)),
            os.path.dirname(old_path), t("library.relink.filter"),
        )
        if not new_path:
            return ""
        probe = PdfService()
        try:
            total = probe.open_document(new_path)
        except PdfOpenError as exc:
            QMessageBox.warning(
                self, t("reader.open_error.title"),
                t(f"reader.open_error.{exc}", filename=os.path.basename(new_path)),
            )
            return ""
        finally:
            probe.close_document()
        result = self.settings.relink_book(old_path, new_path, total)
        if result != "ok":
            if result != "save_error":
                QMessageBox.warning(self, t("library.relink.error"), t(f"library.relink.{result}"))
            return ""
        self.library_view.reload_all_from_settings()
        self.archive_view.refresh_data()
        return new_path

    def _report_settings_error(self, issue, detail):
        QTimer.singleShot(0, self, lambda: QMessageBox.warning(
            self, t("settings.storage.title"), t(f"settings.storage.{issue}", detail=detail)
        ))

    def closeEvent(self, event):
        self.reader_view.release_book()
        super().closeEvent(event)

    def _open_library(self):
        self._exit_fullscreen()
        self.stack.setCurrentWidget(self.library_view)
        self.library_view.refresh_states()

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self.showFullScreen()
            self.reader_view.set_fullscreen_mode(True)

    def _exit_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.reader_view.set_fullscreen_mode(False)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    app_icon = build_app_icon()
    app.setWindowIcon(app_icon)

    window = LuminaApp()
    window.setWindowIcon(app_icon)
    window.showMaximized()
    sys.exit(app.exec())
