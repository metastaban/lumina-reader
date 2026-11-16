import os
import sys
import ctypes
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QPixmap
from PySide6.QtCore import Qt

from config.settings import SettingsManager, LOGO_PATH, APP_ICON_PATH
from services.cache_service import CacheService
from services.pdf_service import PdfService
from services.render_service import RenderService
from ui.library import LibraryView
from ui.reader import ReaderView
from ui.settings_view import SettingsView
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


GLOBAL_QSS = """
QMainWindow, QWidget {
    background-color: #0D0E12;
    color: #E4E6EB;
    font-family: 'Segoe UI', 'Inter', -apple-system, sans-serif;
}

QLabel {
    background-color: transparent;
}

QDialog#StyledDialog {
    background-color: #161922;
    border: 1px solid rgba(255, 255, 255, 0.1);
}

/* --- MODERN KÜTÜPHANE SIDEBAR --- */
QFrame#LibrarySidebar {
    background-color: #111319;
    border-right: 1px solid rgba(255, 255, 255, 0.06);
}
QFrame#SidebarDivider {
    background-color: rgba(255, 255, 255, 0.06);
}
QLabel#SidebarSectionLabel {
    color: #52525B;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 1.0px;
    padding: 4px 6px 4px 6px;
}
QFrame#SidebarNavItem {
    background-color: transparent;
    border-radius: 9px;
    border: 1px solid transparent;
}
QFrame#SidebarNavItem:hover {
    background-color: rgba(255, 255, 255, 0.04);
}
QFrame#SidebarNavItem[active="true"] {
    background-color: rgba(37, 99, 235, 0.16);
    border: 1px solid rgba(59, 130, 246, 0.28);
}
QLabel#NavItemBadge {
    background-color: rgba(255, 255, 255, 0.06);
    color: #A1A1AA;
    font-size: 11px;
    font-weight: 600;
    border-radius: 10px;
    padding: 2px 8px;
    min-width: 18px;
}
QFrame#SidebarNavItem[active="true"] QLabel#NavItemBadge {
    background-color: rgba(59, 130, 246, 0.25);
    color: #93C5FD;
}
QFrame#SidebarFolderCard {
    background-color: #161922;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 12px;
}
QPushButton#SettingsNavBtn {
    background-color: rgba(255, 255, 255, 0.03);
    color: #A1A1AA;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 9px;
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#SettingsNavBtn:hover {
    background-color: rgba(255, 255, 255, 0.07);
    color: #F4F4F5;
}

/* --- AYARLAR SAYFASI --- */
QFrame#SettingsCard {
    background-color: #13151D;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 14px;
}
QLabel#SettingsSectionTitle {
    color: #60A5FA;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.6px;
}

/* --- BUTONLAR & GİRDİLER --- */
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #3B82F6;
}
QPushButton#GhostBtn {
    background-color: rgba(255, 255, 255, 0.04);
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#GhostBtn:hover {
    background-color: rgba(255, 255, 255, 0.09);
}
QPushButton#GhostBtn:disabled {
    color: #52525B;
}
QPushButton#IconToolBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 8px;
}
QPushButton#IconToolBtn:hover {
    background-color: rgba(255, 255, 255, 0.07);
}
QPushButton#IconToolBtn:checked {
    background-color: rgba(59, 130, 246, 0.2);
    border: 1px solid rgba(59, 130, 246, 0.45);
}
QPushButton#CardFavBtn {
    background-color: rgba(13, 14, 18, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 13px;
    padding: 0px;
}
QPushButton#CardFavBtn:hover {
    background-color: rgba(24, 27, 36, 0.96);
    border: 1px solid rgba(251, 191, 36, 0.65);
}

/* --- YÜZEN SEÇİM ÇUBUĞU & TAM EKRAN GÖSTERGELERİ --- */
QFrame#SelectionToolbar {
    background-color: #181B24;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 11px;
}
QPushButton#FullscreenExitBtn {
    background-color: rgba(17, 19, 25, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 0px;
}
QPushButton#FullscreenExitBtn:hover {
    background-color: rgba(37, 99, 235, 0.88);
    border: 1px solid rgba(96, 165, 250, 0.65);
}
QLabel#FullscreenStatusPill {
    background-color: rgba(17, 19, 25, 0.78);
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 600;
}

QLineEdit#SearchInput, QComboBox#SortCombo {
    background-color: #161820;
    color: #F4F4F5;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12.5px;
}
QLineEdit#SearchInput:focus, QComboBox#SortCombo:focus {
    border: 1px solid #3B82F6;
}
QLineEdit#PageJumpInput {
    background-color: #181B23;
    color: #F4F4F5;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 6px;
    padding: 4px 6px;
    font-size: 12.5px;
    font-weight: 600;
}
QLineEdit#PageJumpInput:focus {
    border: 1px solid #3B82F6;
    background-color: #1E222D;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}

/* --- VİTRİN, BUFFERING & KİTAP KARTLARI --- */
QFrame#HeroContinueCard {
    background-color: #151821;
    border: 1px solid rgba(59, 130, 246, 0.25);
    border-radius: 14px;
}
QFrame#BufferingCard {
    background-color: #12141C;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 14px;
}
QFrame#EmptyState {
    background-color: #13151C;
    border: 1px dashed rgba(255, 255, 255, 0.1);
    border-radius: 14px;
}
QFrame#BookCard {
    background-color: #14161E;
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-radius: 12px;
}
QFrame#BookCard:hover {
    background-color: #1A1D28;
    border: 1px solid rgba(59, 130, 246, 0.55);
}
QFrame#CoverContainer {
    background-color: #0E1015;
    border-radius: 7px;
}
QLabel#CardTitle {
    color: #F4F4F5;
    font-size: 12.5px;
    font-weight: 600;
}
QProgressBar#CardProgress {
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    border-radius: 2px;
}
QProgressBar#CardProgress::chunk {
    background-color: #3B82F6;
    border-radius: 2px;
}

/* --- MODERN OKUYUCU TOP-BAR & SEKMELİ ÇEKMECE --- */
QFrame#ReaderTopBar {
    background-color: #111319;
    border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
QFrame#TopBarSeparator {
    background-color: rgba(255, 255, 255, 0.09);
}
QLabel#ReaderProgressPill {
    background-color: rgba(59, 130, 246, 0.14);
    color: #60A5FA;
    border: 1px solid rgba(59, 130, 246, 0.25);
    border-radius: 10px;
    font-size: 11.5px;
    font-weight: 600;
    padding: 2px 10px;
}
QFrame#TopBarToolCluster {
    background-color: #181B23;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
}
QPushButton#ClusterBtn {
    background-color: transparent;
    color: #E4E6EB;
    border: none;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#ClusterBtn:hover {
    background-color: rgba(255, 255, 255, 0.07);
}
QPushButton#ClusterBtn:checked {
    background-color: rgba(37, 99, 235, 0.25);
    color: #93C5FD;
    font-weight: 600;
}

QFrame#ReaderBottomBar {
    background-color: #111319;
    border-top: 1px solid rgba(255, 255, 255, 0.06);
}
QFrame#TocDrawer {
    background-color: #111319;
    border-right: 1px solid rgba(255, 255, 255, 0.06);
}
QTabWidget#DrawerTabs::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background: transparent;
    color: #71717A;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected {
    color: #60A5FA;
    border-bottom: 2px solid #3B82F6;
}
QTreeWidget#TocTree, QListWidget#DrawerList {
    background: transparent;
    border: none;
    color: #D4D4D8;
    font-size: 12.5px;
}
QTreeWidget#TocTree::item, QListWidget#DrawerList::item {
    padding: 7px 6px;
    border-radius: 6px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.04);
}
QTreeWidget#TocTree::item:hover, QListWidget#DrawerList::item:hover {
    background-color: rgba(255, 255, 255, 0.06);
}
QTreeWidget#TocTree::item:selected, QListWidget#DrawerList::item:selected {
    background-color: rgba(59, 130, 246, 0.2);
    color: #60A5FA;
}

QFrame#AppearancePopover {
    background-color: #181B24;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 14px;
}
QLabel#PopoverSectionTitle {
    color: #71717A;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QFrame#SegmentedControl {
    background-color: #101218;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.06);
}
QPushButton#SegmentBtn {
    background-color: transparent;
    color: #A1A1AA;
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SegmentBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
}

QSlider#PageSlider::groove:horizontal {
    height: 4px;
    background: rgba(255, 255, 255, 0.1);
    border-radius: 2px;
}
QSlider#PageSlider::sub-page:horizontal {
    background: #3B82F6;
    border-radius: 2px;
}
QSlider#PageSlider::handle:horizontal {
    background: #FFFFFF;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QMenu {
    background-color: #181B24;
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 8px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 16px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: rgba(59, 130, 246, 0.25);
    color: #93C5FD;
}

QMessageBox {
    background-color: #181B24;
}
QMessageBox QLabel {
    color: #E4E6EB;
    font-size: 13px;
}
QMessageBox QPushButton {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 6px 18px;
    font-weight: 600;
}

QScrollArea#LibraryScroll {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
}
QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.14);
    border-radius: 3px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.28);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* --- TTS MİNİ OYNATICI --- */
QFrame#TtsPlayerBar {
    background-color: #151822;
    border-top: 1px solid rgba(59, 130, 246, 0.25);
}
QPushButton#TtsPlayBtn {
    background-color: #2563EB;
    border: none;
    border-radius: 17px;
    padding: 0px;
}
QPushButton#TtsPlayBtn:hover {
    background-color: #3B82F6;
}

QScrollArea#LibraryListScroll {
    background: transparent;
    border: none;
}
QLineEdit#LibMiniSearch {
    background-color: #161922;
    color: #E4E6EB;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 7px;
    padding: 4px 9px;
    font-size: 11.5px;
}
QLineEdit#LibMiniSearch:focus {
    border: 1px solid #3B82F6;
}
"""


class LuminaApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lumina Reader")
        self.resize(1380, 900)
        self.setStyleSheet(GLOBAL_QSS)
        self.tts_service = TtsService()

        self.settings = SettingsManager()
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
        self.settings_view = SettingsView(self.settings, self.cache_service)

        self.stack.addWidget(self.library_view)
        self.stack.addWidget(self.reader_view)
        self.stack.addWidget(self.settings_view)

        self.library_view.book_selected.connect(self._open_reader)
        self.library_view.open_settings_requested.connect(self._open_settings)
        self.reader_view.back_to_library.connect(self._open_library)
        self.reader_view.toggle_fullscreen.connect(self._toggle_fullscreen)
        self.settings_view.back_to_library.connect(self._open_library)
        self.settings_view.language_changed.connect(self._on_language_changed)
        self.settings_view.libraries_modified.connect(self.library_view.reload_all_from_settings)

        self._bind_shortcuts()

    def _bind_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key_F11), self, self._toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self._exit_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Right), self, self.reader_view.next_page)
        QShortcut(QKeySequence(Qt.Key_Left), self, self.reader_view.prev_page)
        QShortcut(QKeySequence(Qt.Key_Space), self, self.reader_view.next_page)
        QShortcut(QKeySequence(Qt.Key_PageDown), self, self.reader_view.next_page)
        QShortcut(QKeySequence(Qt.Key_PageUp), self, self.reader_view.prev_page)
        QShortcut(QKeySequence("Ctrl+C"), self, self.reader_view.copy_selected_text)
        QShortcut(QKeySequence("Ctrl+D"), self, self.reader_view.toggle_current_bookmark)
        QShortcut(QKeySequence("Ctrl+="), self, lambda: self.reader_view.step_zoom(0.05))
        QShortcut(QKeySequence("Ctrl++"), self, lambda: self.reader_view.step_zoom(0.05))
        QShortcut(QKeySequence("Ctrl+-"), self, lambda: self.reader_view.step_zoom(-0.05))
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)
        QShortcut(QKeySequence("Ctrl+R"), self, self.reader_view.toggle_tts)

    def _on_language_changed(self, lang_code: str):
        self.library_view.retranslate_ui()
        self.reader_view.retranslate_ui()
        self.settings_view.retranslate_ui()

    def _focus_search(self):
        if self.stack.currentWidget() == self.library_view:
            self.library_view.search_input.setFocus()

    def _open_settings(self):
        self.settings_view.refresh_values()
        self.stack.setCurrentWidget(self.settings_view)

    def _open_reader(self, file_path):
        self.reader_view.open_book(file_path)
        self.stack.setCurrentWidget(self.reader_view)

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