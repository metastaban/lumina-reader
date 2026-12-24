import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import fitz
from PySide6.QtWidgets import QApplication, QDialog

from config.archive_io import build_existing_book_index, commit_import_rows, transform_raw_rows
from config.i18n import Translator
from config.settings import SettingsManager
from main import LuminaApp
from services.cache_service import CacheService
from services.document_service import DocumentService
from services.pdf_metadata import PdfMetadataError
from services.render_service import RenderService
from test_epub import make_epub
from ui.archive_view import ArchiveBookDialog
from workers.document_worker import MultiLibraryScanWorker


class IncrementalLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["library", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for key, value in (("config.settings.SETTINGS_FILE", self.root / "data.json"),
                           ("services.cache_service.CACHE_DIR", self.root / "covers")):
            p = patch(key, str(value))
            p.start()
            self.addCleanup(p.stop)
        self.settings = SettingsManager()
        self.service = DocumentService()
        self.render = RenderService()
        self.cache = CacheService()
        self.lib_id = self.settings.add_library("Test", folder.name, False)["id"]
        self.pdf = self.make_pdf("book", "First", "Zeynep")

    def make_pdf(self, name, title, author):
        path = self.root / (name + ".pdf")
        with fitz.open() as doc:
            doc.new_page().insert_text((25, 45), "Original page")
            doc.new_page()
            doc.set_metadata({"title": title, "author": author, "subject": "Keep", "producer": "Original"})
            doc.save(path)
        return str(path)

    def scan(self, full=False):
        worker = MultiLibraryScanWorker(self.settings.get_libraries(), self.service, self.render,
                                        self.cache, full=full)
        worker.signals.library_finished.connect(self.settings.update_library_books)
        worker.run()
        return worker.counts

    def books(self):
        return {book["file_path"]: book for book in self.settings.get_books_for_library("all")}

    def edit(self, path, title="Çığ & Işık", author="Ayşe Öztürk", publisher="Örnek Yayınları", **kwargs):
        return self.settings.update_digital_book_archive_meta(
            path, title, author, publisher, "unread", 0, 2, "", "", **kwargs
        )

    def test_scan_skips_unchanged_repairs_covers_and_detects_size_changes(self):
        epub = make_epub(self.root / "sample.epub")
        self.assertEqual(self.scan()["added"], 2)
        original = self.books()[self.pdf].copy()
        self.settings = SettingsManager()
        with patch.object(self.service, "extract_metadata", wraps=self.service.extract_metadata) as read, \
                patch.object(self.render, "render_cover_image", wraps=self.render.render_cover_image) as cover:
            self.assertEqual(self.scan()["unchanged"], 2)
            read.assert_not_called()
            cover.assert_not_called()
            Path(self.cache._cover_cache_path(epub)).unlink()
            self.assertEqual(self.scan()["covers"], 1)
            read.assert_not_called()
            cover.assert_called_once_with(epub)
            new = self.make_pdf("new", "Second", "Alice")
            self.assertEqual(self.scan()["added"], 1)
            read.assert_called_once_with(new)
            stamp = os.stat(self.pdf)
            with open(self.pdf, "ab") as f:
                f.write(b"\n% new content\n")
            os.utime(self.pdf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(self.scan()["updated"], 1)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(self.books()[self.pdf]["added_at"], original["added_at"])
            read.reset_mock()
            cover.reset_mock()
            self.scan(full=True)
            self.assertEqual((read.call_count, cover.call_count), (3, 3))

    def test_legacy_missing_relink_and_failed_replacement(self):
        old = self.service.extract_metadata(self.pdf)
        self.settings.get_library(self.lib_id)["books"] = [old]
        self.settings.save()
        self.scan()
        self.assertEqual(self.books()[self.pdf]["added_at"], 0)
        self.settings.add_page_note(self.pdf, 0, "Keep")
        moved = self.root / "renamed.pdf"
        Path(self.pdf).rename(moved)
        self.assertEqual(self.scan()["missing"], 1)
        self.assertTrue(self.books()[self.pdf]["missing"])
        self.assertEqual(self.settings.relink_book(self.pdf, str(moved), 2), "ok")
        moved.write_bytes(b"corrupt")
        self.assertEqual(self.scan()["skipped"], 1)
        self.assertEqual(self.books()[str(moved)]["added_at"], 0)
        self.assertEqual(self.settings.get_book_annotations(str(moved))["page_notes"][0]["text"], "Keep")

    def test_pdf_info_xmp_and_progress_are_separate_and_rollback_is_safe(self):
        self.scan()
        added = self.books()[self.pdf]["added_at"]
        self.edit(self.pdf)
        with fitz.open(self.pdf) as doc:
            self.assertEqual(doc.metadata["title"], "Çığ & Işık")
            self.assertEqual(doc.metadata["author"], "Ayşe Öztürk")
            self.assertEqual(doc.metadata["subject"], "Keep")
            self.assertEqual(doc.metadata["producer"], "Original")
            self.assertIn("Original page", doc[0].get_text())
            self.assertIn("dc:publisher", doc.get_xml_metadata())
        self.assertEqual(self.service.extract_metadata(self.pdf)["publisher"], "Örnek Yayınları")
        before = Path(self.pdf).read_bytes()
        self.edit(self.pdf)
        self.assertEqual(Path(self.pdf).read_bytes(), before)
        with patch.object(self.settings, "save", return_value=False):
            with self.assertRaises(OSError):
                self.edit(self.pdf, title="Rollback")
        self.assertEqual(Path(self.pdf).read_bytes(), before)
        self.assertEqual(self.books()[self.pdf]["title"], "Çığ & Işık")
        self.edit(self.pdf, title="App only", write_pdf=False)
        self.scan(full=True)
        self.assertEqual(self.books()[self.pdf]["title"], "App only")
        self.assertEqual(self.books()[self.pdf]["added_at"], added)
        self.assertEqual(Path(self.pdf).read_bytes(), before)
        self.edit(self.pdf, title="App only")
        with fitz.open(self.pdf) as doc:
            self.assertEqual(doc.metadata["title"], "App only")

    def test_pdf_write_failure_and_epub_do_not_damage_originals(self):
        epub = make_epub(self.root / "other.epub")
        self.scan()
        original = Path(self.pdf).read_bytes()
        with patch("services.pdf_metadata.os.replace", side_effect=PermissionError):
            with self.assertRaises(PdfMetadataError):
                self.edit(self.pdf)
        self.assertEqual(self.books()[self.pdf]["title"], "First")
        self.assertEqual(Path(self.pdf).read_bytes(), original)
        original = Path(epub).read_bytes()
        self.edit(epub)
        self.assertEqual(Path(epub).read_bytes(), original)
        self.assertEqual(self.books()[epub]["title"], "Çığ & Işık")

    def test_import_writes_only_approved_pdf_metadata_and_rolls_back_batch(self):
        second = self.make_pdf("second", "Second", "Selin")
        self.scan()
        def preview(publisher):
            return transform_raw_rows([["First", "Zeynep", publisher], ["Second", "Selin", publisher]],
                                      {"title": 0, "author": 1, "publisher": 2},
                                      build_existing_book_index(self.settings), self.settings)
        commit_import_rows(self.settings, preview("Only app"))
        self.assertEqual(self.service.extract_metadata(self.pdf)["publisher"], "")
        original = Path(self.pdf).read_bytes()
        rows = preview("Books")
        Path(second).rename(self.root / "offline.pdf")
        with self.assertRaises(PdfMetadataError):
            commit_import_rows(self.settings, rows, write_pdf=True)
        self.assertEqual(Path(self.pdf).read_bytes(), original)
        self.assertEqual(self.books()[self.pdf]["publisher"], "Only app")
        rows[1]["include"] = False
        commit_import_rows(self.settings, rows, write_pdf=True)
        self.assertEqual(self.service.extract_metadata(self.pdf)["publisher"], "Books")

    def window(self):
        window = LuminaApp()
        self.addCleanup(window.library_view.thread_pool.waitForDone)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        return window

    def test_new_and_unread_are_independent_and_author_sort_is_localized(self):
        self.scan()
        second = self.make_pdf("second", "Second", "Çetin")
        third = self.make_pdf("third", "Third", "Ali")
        self.scan()
        for path, age in ((self.pdf, 25), (second, 9), (third, 1)):
            self.books()[path]["added_at"] = time.time() - age * 86400
        self.settings.update_book_progress(second, 1, 2)
        w = self.window()
        v = w.library_view
        Translator.set_language("tr")
        v.sort_combo.setCurrentIndex(v.sort_combo.findData("author"))
        self.assertEqual(v._visible_paths(), [third, second, self.pdf])
        v._set_filter("new")
        self.assertEqual(v._visible_paths(), [third, second])
        self.assertEqual([c.file_path for c in v.cards if c.is_recently_added], [third])
        v._set_filter("unread")
        self.assertEqual(v._visible_paths(), [third, self.pdf])
        self.assertEqual(v.sort_combo.currentData(), "author")
        v._set_filter("new")
        w.settings_view.new_days.buttons["7"].click()
        self.assertEqual(v._visible_paths(), [third])
        self.assertEqual(SettingsManager().get("new_book_days"), 7)
        v._set_filter("all")
        v.sort_combo.setCurrentIndex(v.sort_combo.findData("added"))
        self.assertEqual(v._visible_paths(), [third, second, self.pdf])
        v.btn_direction.click()
        self.assertEqual(v._visible_paths(), [self.pdf, second, third])

    def test_background_scan_reuses_cards_and_dialog_writes_pdf(self):
        self.scan()
        w = self.window()
        v = w.library_view
        first = v.cards[0]
        self.make_pdf("extra", "Extra", "Aylin")
        for _ in range(2):
            v.manual_scan()
            self.assertTrue(first.isVisible())
            self.assertTrue(v.thread_pool.waitForDone(5000))
            self.app.processEvents()
            self.assertIn(first, v.cards)
            self.assertEqual(len(v.cards), 2)
        w._open_archive()
        data = next(r for r in w.archive_view._all_rows if r["file_path"] == self.pdf)
        dialog = ArchiveBookDialog(w.settings, "edit_digital", data, w)
        self.assertTrue(dialog.write_pdf.isChecked())
        dialog.inp_title.setText("Edited")
        dialog._validate_and_accept()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        with fitz.open(self.pdf) as doc:
            self.assertEqual(doc.metadata["title"], "Edited")
