import os
import sys
import ctypes
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QPixmap
from PySide6.QtCore import Qt, QTimer

from config.i18n import t
from config.settings import SettingsManager, LOGO_PATH, APP_ICON_PATH
from services.cache_service import CacheService
from config.formats import book_format
from services.document_service import DocumentOpenError, DocumentService
from services.render_service import RenderService
from ui.library import LibraryView
from ui.reader import ReaderView
from ui.archive_view import ArchiveView
from ui.stats_view import StatsView
from ui.settings_view import SettingsView
from ui.help_view import HelpView
from ui.components import load_svg_icon
from ui.theme import apply_theme, load_fonts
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


class LuminaApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lumina Reader")
        self.resize(1380, 900)
        self._maximized_before_fullscreen = False
        self.tts_service = TtsService()

        self.settings = SettingsManager(report_error=self._report_settings_error)
        load_fonts()
        self._refresh_theme()
        self.cache_service = CacheService()
        self.pdf_service = DocumentService()
        self.render_service = RenderService()

        self.stack = QStackedWidget()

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
        self._build_shell()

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
        self.settings_view.appearance_changed.connect(self._refresh_theme)
        self.settings_view.libraries_modified.connect(self.library_view.reload_all_from_settings)
        self.help_view.back_to_library.connect(self._open_library)

        self._bind_shortcuts()

    def _build_shell(self):
        shell = QWidget()
        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.navigation = QFrame()
        self.navigation.setObjectName("AppNavigation")
        bar = QHBoxLayout(self.navigation)
        bar.setContentsMargins(22, 8, 18, 8)
        bar.setSpacing(7)
        brand_icon = QLabel()
        brand_icon.setPixmap(build_app_icon().pixmap(28, 28))
        bar.addWidget(brand_icon)
        wordmark = QLabel("Lumina Reader")
        wordmark.setObjectName("AppWordmark")
        bar.addWidget(wordmark)
        bar.addSpacing(13)
        self.destinations = []
        for view, key, icon, callback in (
            (self.library_view, "nav.library", "library", self._open_library),
            (self.archive_view, "nav.archive", "archive", self._open_archive),
            (self.stats_view, "nav.stats", "bar-chart", self._open_stats),
            (self.settings_view, "settings.title", "sliders", self._open_settings),
            (self.help_view, "nav.help", "info", self._open_help),
        ):
            button = QPushButton()
            button.setObjectName("NavDestination")
            button.setCheckable(True)
            button.setIcon(load_svg_icon(icon))
            button.clicked.connect(callback)
            bar.addWidget(button)
            self.destinations.append((view, key, button))
        bar.addStretch()
        layout.addWidget(self.navigation)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(shell)
        self.stack.currentChanged.connect(self._sync_navigation)
        self._translate_navigation()
        self._sync_navigation()
        QApplication.instance().styleHints().colorSchemeChanged.connect(self._system_scheme_changed)

    def _translate_navigation(self):
        for _, key, button in self.destinations:
            button.setText(f" {t(key)}")
            button.setAccessibleName(t(key))

    def _sync_navigation(self):
        current = self.stack.currentWidget()
        self.navigation.setVisible(current is not self.reader_view)
        for view, _, button in self.destinations:
            button.setChecked(current is view)

    def _refresh_theme(self):
        apply_theme(self.settings.get("appearance", "system"))

    def _system_scheme_changed(self):
        if self.settings.get("appearance", "system") == "system":
            self._refresh_theme()

    @staticmethod
    def _register_shortcut(key, parent, slot, context=Qt.WindowShortcut):
        sc = QShortcut(QKeySequence(key), parent)
        sc.setContext(context)
        sc.activated.connect(slot)
        return sc

    def _bind_shortcuts(self):
        # Window-wide shortcuts
        self._register_shortcut(Qt.Key_F1, self, self._open_help)
        self._register_shortcut(Qt.Key_F11, self, self._toggle_fullscreen)
        self._register_shortcut(Qt.Key_Escape, self, self._handle_escape)
        self._register_shortcut("Ctrl+F", self, self._focus_search)

        # Canvas shortcuts must not override text entry in search boxes.
        canvas = self.reader_view.canvas
        self._register_shortcut(Qt.Key_Right, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_Left, canvas, self.reader_view.prev_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_Space, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_PageDown, canvas, self.reader_view.next_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut(Qt.Key_PageUp, canvas, self.reader_view.prev_page, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+C", canvas, self.reader_view.copy_selected_text, Qt.WidgetWithChildrenShortcut)

        # Reader-wide shortcuts
        self._register_shortcut(Qt.Key_F10, self.reader_view, self.reader_view.toggle_fullscreen_controls,
                                Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+D", self.reader_view, self.reader_view.toggle_current_bookmark, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+=", self.reader_view, lambda: self.reader_view.step_zoom(0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl++", self.reader_view, lambda: self.reader_view.step_zoom(0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+-", self.reader_view, lambda: self.reader_view.step_zoom(-0.05), Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Ctrl+R", self.reader_view, self.reader_view.toggle_tts, Qt.WidgetWithChildrenShortcut)
        self._register_shortcut("Alt+Left", self.reader_view, self.reader_view.return_to_previous_location, Qt.WidgetWithChildrenShortcut)

    def _on_language_changed(self, lang_code: str):
        self._translate_navigation()
        self.library_view.retranslate_ui()
        self.reader_view.retranslate_ui()
        self.archive_view.retranslate_ui()
        self.stats_view.retranslate_ui()
        self.settings_view.retranslate_ui()
        self.help_view.retranslate_ui()

    def _open_help(self):
        if self.stack.currentWidget() is self.reader_view:
            self.reader_view.release_book()
        self._exit_fullscreen()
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
        if self.stack.currentWidget() == self.library_view and self.library_view.btn_select.isChecked():
            self.library_view.btn_select.setChecked(False)
            return
        if self.stack.currentWidget() == self.reader_view:
            if self.reader_view.footnote.isVisible():
                self.reader_view.footnote.hide()
                return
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
            file_path = self._locate_missing_book(file_path)
            if not file_path:
                return
        if self.reader_view.open_book(file_path):
            self.stack.setCurrentWidget(self.reader_view)
            self.reader_view.canvas.setFocus()

    def _locate_missing_book(self, old_path):
        new_path, _ = QFileDialog.getOpenFileName(
            self, t("library.relink.title", name=os.path.basename(old_path)),
            os.path.dirname(old_path), t("library.relink.epub_filter" if book_format(old_path) == "epub" else "library.relink.filter"),
        )
        if not new_path:
            return ""
        probe = DocumentService()
        try:
            total = probe.open_document(new_path)
        except DocumentOpenError as exc:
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
            self.reader_view.remember_fullscreen_scroll()
            self._maximized_before_fullscreen = self.isMaximized()
            self.showFullScreen()
            self.reader_view.set_fullscreen_mode(True)

    def _exit_fullscreen(self):
        if self.isFullScreen():
            self.reader_view.remember_fullscreen_scroll()
            if self._maximized_before_fullscreen:
                self.showMaximized()
            else:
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
