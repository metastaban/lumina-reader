import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

from config.archive_io import (
    build_existing_book_index,
    commit_import_rows,
    export_archive_rows,
    guess_column_mapping,
    read_raw_spreadsheet,
    transform_raw_rows,
)
from config.settings import SettingsManager
from main import LuminaApp
from services.pdf_service import PdfOpenError, PdfService
from services.reading_session import ReadingSession


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.primary = Path(temp.name, "settings.json")
        self.backup = Path(str(self.primary) + ".bak")
        settings_path = patch("config.settings.SETTINGS_FILE", str(self.primary))
        settings_path.start()
        self.addCleanup(settings_path.stop)
        self.primary.write_text('{"language":"tr","yearly_goal":24}', encoding="utf-8")
        self.issues = []
        self.settings = SettingsManager(report_error=lambda *issue: self.issues.append(issue))

    def test_failed_replacement_leaves_last_saved_data_intact(self):
        replace = os.replace

        def fail_primary(source, destination):
            if Path(destination) == self.primary:
                raise PermissionError("simulated sharing violation")
            replace(source, destination)

        self.settings.data["yearly_goal"] = 30
        with patch("config.settings.os.replace", side_effect=fail_primary), self.assertLogs(
            "config.settings", level="WARNING"
        ):
            self.assertFalse(self.settings.save())
            self.assertFalse(self.settings.save())

        self.assertEqual(json.loads(self.primary.read_text(encoding="utf-8"))["yearly_goal"], 24)
        self.assertEqual(list(self.primary.parent.glob("*.tmp")), [])
        self.assertEqual([issue for issue, _ in self.issues], ["save"])
        self.assertTrue(self.settings.save())
        self.assertEqual(json.loads(self.backup.read_text(encoding="utf-8"))["yearly_goal"], 24)

    def test_corrupt_primary_recovers_without_overwriting_backup(self):
        self.settings.set("yearly_goal", 30)
        self.primary.write_text("{broken", encoding="utf-8")
        backup_before = self.backup.read_bytes()
        recovered = SettingsManager(report_error=lambda *issue: self.issues.append(issue))
        self.assertEqual(recovered.get("yearly_goal"), 24)
        self.assertEqual(self.issues[0][0], "recovered")
        recovered.set("yearly_goal", 32)
        self.assertEqual(self.backup.read_bytes(), backup_before)
        self.assertEqual(SettingsManager().get("yearly_goal"), 32)

    def test_archive_round_trip_is_committed_once_and_rolls_back_on_failure(self):
        rows = [
            {"title": "İlk kitap", "author": "Yazar", "status": "reading", "current_page": 15,
             "total_pages": 90, "reading_list": "Yaz"},
            {"title": "İkinci kitap", "author": "Yazar", "status": "completed", "current_page": 20,
             "total_pages": 20, "finished_date": "03.12.2020"},
        ]
        for extension in ("csv", "xlsx"):
            with self.subTest(extension=extension):
                destination = str(self.primary.with_suffix("." + extension))
                export_archive_rows(destination, rows)
                headers, raw_rows = read_raw_spreadsheet(destination)
                preview = transform_raw_rows(
                    raw_rows, guess_column_mapping(headers),
                    build_existing_book_index(self.settings), self.settings,
                )
                old_data = self.settings.data
                old_bytes = self.primary.read_bytes()
                with patch.object(self.settings, "save", return_value=False) as save:
                    with self.assertRaises(OSError):
                        commit_import_rows(self.settings, preview)
                    save.assert_called_once_with(notify=False)
                self.assertIs(self.settings.data, old_data)
                self.assertEqual(self.primary.read_bytes(), old_bytes)

                with patch.object(self.settings, "save", wraps=self.settings.save) as save:
                    result = commit_import_rows(self.settings, preview)
                    save.assert_called_once_with(notify=False)
                self.assertEqual(result["added" if extension == "csv" else "updated"], 2)
                books = {book["title"]: book for book in SettingsManager().get_physical_books()}
                self.assertEqual(len(books), 2)
                self.assertEqual(books["İlk kitap"]["current_page"], 15)
                self.assertEqual(books["İkinci kitap"]["finished_date"], "03.12.2020")

    def test_archive_exception_on_second_row_discards_first_row(self):
        row = {
            "title": "Kitap", "author": "", "publisher": "", "include": True,
            "status": "reading", "current_page": 10, "total_pages": 50,
            "reading_list": "Liste", "finished_date": "",
        }
        invalid = dict(row, title="Başka kitap", total_pages="not an integer")
        original = self.primary.read_bytes()
        with self.assertRaises(ValueError):
            commit_import_rows(self.settings, [row, invalid])
        self.assertEqual(self.primary.read_bytes(), original)
        self.assertEqual(self.settings.get_physical_books(), [])
        self.assertNotIn("Liste", self.settings.get_reading_lists())


class PdfTests(unittest.TestCase):
    def test_invalid_missing_and_encrypted_pdf_keep_previous_document(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder, "good.pdf")
            locked = Path(folder, "locked.pdf")
            broken = Path(folder, "broken.pdf")
            with fitz.open() as doc:
                doc.new_page()
                doc.save(good)
                doc.save(locked, encryption=fitz.PDF_ENCRYPT_AES_256,
                         owner_pw="owner", user_pw="reader")
            broken.write_bytes(b"not a PDF")
            service = PdfService()
            try:
                self.assertEqual(service.open_document(str(good)), 1)
                for file, reason in ((broken, "invalid"), (locked, "password"),
                                     (Path(folder, "missing.pdf"), "unavailable")):
                    with self.subTest(reason=reason):
                        with self.assertRaisesRegex(PdfOpenError, reason):
                            service.open_document(str(file))
                        self.assertEqual(service.current_path, str(good))
                        self.assertEqual(service.page_count, 1)
            finally:
                service.close_document()


class ReadingSessionTests(unittest.TestCase):
    def test_jumps_background_and_idle_do_not_inflate_activity(self):
        session = ReadingSession()
        session.resume(0)
        session.show_pages((0,), 0)
        session.clear_pages_if_changed(100, 7)
        session.show_pages((100, 101), 12)
        session.pause(18)
        self.assertEqual(session.take_activity(85), (3, 13))
        session.resume(100)
        self.assertEqual(session.take_activity(250), (0, 120))
        session.record_input(260)
        self.assertEqual(session.take_activity(263), (0, 3))


class ReaderIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["lumina-tests", "-platform", "offscreen"])

    def test_cache_hit_supersedes_old_render_and_failed_open_preserves_view(self):
        with tempfile.TemporaryDirectory() as folder, patch.multiple(
            "config.settings", SETTINGS_FILE=str(Path(folder, "settings.json"))
        ), patch("services.cache_service.CACHE_DIR", folder):
            path = str(Path(folder, "test.pdf"))
            with fitz.open() as doc:
                doc.new_page()
                doc.save(path)
            window = LuminaApp()
            view = window.reader_view
            view.settings.set("zoom", 1.0, autosave=False)
            view.settings.set("fit_mode", "manual", autosave=False)
            with patch.object(view.thread_pool, "start") as start:
                window._open_reader(path)
                worker = start.call_args.args[0]
                fresh_key = (
                    path, 0, 1.0, 0x000000, 0xFFFFFF, view.devicePixelRatioF(), True,
                )
                image = QImage(10, 10, QImage.Format_RGB32)
                view.cache_service.put_page_pixmap(fresh_key, QPixmap.fromImage(image))
                view._on_theme_changed(0x000000, 0xFFFFFF)
                self.assertGreater(view.render_request_id, worker.request_id)
                with patch.object(view, "_apply_pixmaps") as apply:
                    worker.run()
                    apply.assert_not_called()
                with patch("ui.reader.QMessageBox.warning") as warning:
                    window._open_reader(str(Path(folder, "missing.pdf")))
                    warning.assert_called_once()
                self.assertIs(window.stack.currentWidget(), view)
                self.assertEqual(view.current_path, path)
            session = view._reading_session
            session.resume(100)
            with patch("ui.reader.time.monotonic", return_value=109):
                window.close()
            logs = SettingsManager().get("reading_logs")
            self.assertEqual([(entry["pages"], entry["seconds"]) for entry in logs], [(1, 9)])


if __name__ == "__main__":
    unittest.main()
