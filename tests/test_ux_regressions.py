import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import fitz
from PySide6.QtWidgets import QApplication

from config.archive_io import commit_import_rows
from config.i18n import Translator
from config.settings import SettingsManager
from config.text_search import search_key, sort_key
from main import LuminaApp
from ui.archive_view import ArchiveView
from ui.import_preview_dialog import ImportPreviewDialog


class UXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["ux-tests", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, path in (
            ("config.settings.SETTINGS_FILE", self.root / "settings.json"),
            ("services.cache_service.CACHE_DIR", self.root),
        ):
            patcher = patch(name, str(path))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_empty_filtered_export_never_falls_back_to_all(self):
        with patch("ui.archive_view.QMessageBox") as scope, patch(
            "ui.archive_view.QFileDialog.getSaveFileName",
            return_value=(str(self.root / "archive.csv"), "CSV (*.csv)"),
        ) as save_dialog, patch("ui.archive_view.export_archive_rows") as export:
            settings = SettingsManager()
            view = ArchiveView(settings)
            view._all_rows = [{"title": "A"}]
            view._filtered_rows = []
            dialog = scope.return_value
            visible, all_records, cancel = Mock(), object(), object()
            dialog.addButton.side_effect = [visible, all_records, cancel]
            dialog.clickedButton.return_value = cancel
            view._on_export_clicked()
            visible.setEnabled.assert_called_once_with(False)
            save_dialog.assert_not_called()
            export.assert_not_called()

            dialog.addButton.side_effect = [visible, all_records, cancel]
            dialog.clickedButton.return_value = all_records
            view._on_export_clicked()
            self.assertEqual(export.call_args.args[1], [{"title": "A"}])

            view._all_rows.append({"title": "B"})
            view._filtered_rows = [{"title": "B"}]
            dialog.addButton.side_effect = [visible, all_records, cancel]
            dialog.clickedButton.return_value = visible
            view._on_export_clicked()
            self.assertEqual(export.call_args.args[1], [{"title": "B"}])

    def test_ambiguous_import_shows_target_and_changes_and_respects_choice(self):
        settings = SettingsManager()
        Translator.set_language("en")
        first = settings.add_physical_book("Same", "First", "A", "unread", 0, 40, "", "")
        second = settings.add_physical_book("Same", "Second", "B", "unread", 0, 90, "", "")
        dialog = ImportPreviewDialog(settings, "import.csv", ["Title", "Publisher"], [["Same", "Updated"]])
        self.assertFalse(dialog.btn_commit.isEnabled())
        self.assertIn("More than one", dialog.change_details.toPlainText())
        chooser = dialog.table.cellWidget(0, dialog.COL_STATE)
        chooser.setCurrentIndex(chooser.findData(("physical", second["id"])))
        self.assertTrue(dialog.btn_commit.isEnabled())
        self.assertIn("Second", dialog.change_details.toPlainText())
        self.assertIn("B → Updated", dialog.change_details.toPlainText())
        self.assertEqual(commit_import_rows(settings, dialog.get_approved_rows())["updated"], 1)
        self.assertEqual(settings.get_physical_book(first["id"])["publisher"], "A")
        self.assertEqual(settings.get_physical_book(second["id"])["publisher"], "Updated")

    def test_relinked_pdf_keeps_user_data_and_library_membership_after_rescan(self):
        old = str(self.root / "old.pdf")
        new = str(self.root / "new.pdf")
        with fitz.open() as doc:
            for _ in range(4):
                doc.new_page()
            doc.save(new)
        window = LuminaApp()
        self.addCleanup(window.close)
        settings = window.settings
        lib = settings.add_library("Library", str(self.root), False)
        settings.update_library_books(lib["id"], [
            {"file_path": old, "title": "Book", "total_pages": 4},
            {"file_path": new, "title": "Rescanned copy", "total_pages": 4},
        ])
        settings.update_book_progress(old, 1, 4)
        settings.toggle_bookmark(old, 1)
        settings.add_page_note(old, 1, "Keep me")
        settings.toggle_favorite(old)
        settings.log_reading_activity(old, "digital", pages_read=1)
        with patch("main.QFileDialog.getOpenFileName", return_value=("", "")):
            window.library_view._on_book_clicked(old)
        self.assertTrue(settings.is_bookmarked(old, 1))
        with patch("main.QFileDialog.getOpenFileName", return_value=(new, "")):
            window.library_view._on_book_clicked(old)
        self.assertTrue(window.reader_view.thread_pool.waitForDone(5000))
        self.app.processEvents()
        self.assertTrue(window.reader_view.thread_pool.waitForDone(5000))
        self.assertEqual(window.reader_view.current_path, new)
        self.assertEqual(window.reader_view.current_page, 1)
        self.assertTrue(settings.is_favorite(new))
        self.assertTrue(settings.is_bookmarked(new, 1))
        self.assertEqual(settings.get_book_annotations(new)["page_notes"][0]["text"], "Keep me")
        self.assertEqual(settings.get("reading_logs")[0]["book_ref"], new)
        settings.update_library_books(lib["id"], [])
        self.assertEqual([book["file_path"] for book in settings.get_books_for_library(lib["id"])], [new])

        reader = window.reader_view
        reader.jump_to_page(3)
        self.assertTrue(reader.btn_previous_location.isEnabled())
        reader.return_to_previous_location()
        self.assertEqual(reader.current_page, 1)
        self.assertFalse(reader.btn_previous_location.isEnabled())
        self.assertTrue(reader.thread_pool.waitForDone(5000))
        self.app.processEvents()
        self.assertTrue(reader.thread_pool.waitForDone(5000))

        reader._search_matches = [
            {"page": 2, "rects": []}, {"page": 3, "rects": []},
        ]
        reader._go_to_search_match(0)
        reader._go_to_search_match(1)
        self.assertEqual(reader.current_page, 3)
        reader.return_to_previous_location()
        self.assertEqual(reader.current_page, 1)
        self.assertTrue(reader.thread_pool.waitForDone(5000))

    def test_turkish_search_and_sort_respect_dotted_and_dotless_i(self):
        Translator.set_language("tr")
        self.assertEqual(search_key("IŞIK"), search_key("ışık"))
        self.assertEqual(search_key("I\u0307PEK"), search_key("ipek"))
        self.assertNotEqual(search_key("I"), search_key("i"))
        self.assertEqual(sorted(["Dağ", "Can", "Çağ", "İpek", "Işık"], key=sort_key),
                         ["Can", "Çağ", "Dağ", "Işık", "İpek"])
