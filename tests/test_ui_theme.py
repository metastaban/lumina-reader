import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QColor, QFont, QFontMetrics, QPalette
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from config.i18n import Translator, t
from config.settings import SettingsManager
from main import LuminaApp
from ui.theme import COLORS, font_family


class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["theme-tests", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, value in (
            ("config.settings.SETTINGS_FILE", str(Path(folder.name, "settings.json"))),
            ("services.cache_service.CACHE_DIR", folder.name),
        ):
            patcher = patch(name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = LuminaApp()
        self.addCleanup(self.window.close)

    def test_theme_changes_apply_live_and_leave_pdf_colors_untouched(self):
        view = self.window.settings_view
        settings = self.window.settings
        view._apply_colors(0x222222, 0xF4ECD8)
        original_preview = view.preset_buttons[0][1]
        for mode in ("day", "night", "system"):
            with self.subTest(mode=mode):
                view.appearance_combo.setCurrentIndex(view.appearance_combo.findData(mode))
                effective = mode
                if mode == "system":
                    effective = "night" if self.app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "day"
                self.assertEqual(self.app.palette().color(QPalette.Window), QColor(COLORS[effective]["canvas"]))
                self.assertEqual(SettingsManager().get("appearance"), mode)
                self.assertEqual((settings.get("text_color"), settings.get("bg_color")), (0x222222, 0xF4ECD8))
                self.assertIn(f"#{original_preview['fg']:06x}", view.preset_buttons[0][0].styleSheet())

    def test_bundled_fonts_support_turkish_and_navigation_retranslates(self):
        self.assertEqual((font_family(), font_family(True)), ("Inter", "Literata"))
        for family in (font_family(), font_family(True)):
            metrics = QFontMetrics(QFont(family))
            self.assertTrue(all(metrics.inFontUcs4(ord(character)) for character in "İıŞşĞğÇçÜüÖö"))
        Translator.set_language("tr")
        self.window._on_language_changed("tr")
        self.window._open_archive()
        self.assertTrue(self.window.destinations[1][2].isChecked())
        self.assertEqual(self.window.destinations[1][2].accessibleName(), "Arşiv")
        self.assertEqual(t("appearance.day"), "Gündüz")

    def test_archive_column_visibility_and_reader_overflow(self):
        archive = self.window.archive_view
        self.assertTrue(archive.table.isColumnHidden(2))
        archive._set_column_visible(2, True)
        self.assertFalse(archive.table.isColumnHidden(2))
        self.assertNotIn(2, SettingsManager().get("archive_hidden_columns"))
        reader = self.window.reader_view
        self.window.stack.setCurrentWidget(reader)
        self.window.show()
        self.window.resize(820, 640)
        self.app.processEvents()
        self.assertLess(reader.width(), 860)
        self.assertTrue(reader.btn_more.isVisible())
        self.assertTrue(reader.btn_search.isVisible())
        self.assertFalse(reader.btn_dual.isVisible())
        self.assertFalse(self.window.navigation.isVisible())

    def test_author_grouping_and_hide_completed_work_together(self):
        settings = self.window.settings
        library = self.window.library_view
        lib = settings.add_library("Library", str(self.root), False)
        books = [
            {"file_path": "completed.pdf", "title": "One", "author": "Author", "total_pages": 1},
            {"file_path": "unread.pdf", "title": "Two", "author": "Author", "total_pages": 5},
            {"file_path": "unknown.pdf", "title": "Three", "author": "", "total_pages": 9},
        ]
        for book in books:
            book["file_path"] = str(self.root / book["file_path"])
        settings.update_library_books(lib["id"], books)
        settings.mark_book_completed(books[0]["file_path"], 1)
        library.reload_all_from_settings()
        library.group_combo.setCurrentIndex(library.group_combo.findData("author"))
        self.assertEqual([len(section["all_cards"]) for section in library.sections], [2, 1])
        library.hide_completed.setChecked(True)
        self.assertEqual([len(section["visible_cards"]) for section in library.sections], [1, 1])
        library._set_filter("finished")
        self.assertEqual([len(section["visible_cards"]) for section in library.sections], [1, 0])
        self.assertEqual(SettingsManager().get("library_grouping"), "author")
        self.assertTrue(SettingsManager().get("library_hide_completed"))
