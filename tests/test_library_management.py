import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import fitz
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from config.settings import SettingsManager
from main import LuminaApp
from services.document_service import DocumentService
from test_epub import make_epub


class LibraryManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["library-tests", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, value in (
            ("config.settings.SETTINGS_FILE", str(self.root / "settings.json")),
            ("services.cache_service.CACHE_DIR", folder.name),
        ):
            patcher = patch(name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.paths = []
        for title in ("Alpha", "Beta", "Gamma"):
            path = str(self.root / (title + ".pdf"))
            with fitz.open() as doc:
                for _ in range(4):
                    doc.new_page()
                doc.save(path)
            self.paths.append(path)
        self.epub = make_epub(self.root / "Novel.EPUB")
        self.settings = SettingsManager()
        self.books = [DocumentService.extract_metadata(p) for p in self.paths]

    def window(self):
        w = LuminaApp()
        self.addCleanup(w.library_view.thread_pool.waitForDone)
        self.addCleanup(w.close)
        w.resize(950, 700)
        w.show()
        self.app.processEvents()
        return w

    def wait_for_import(self, view):
        self.assertTrue(view.thread_pool.waitForDone(5000))
        self.app.processEvents()
        self.assertIsNone(view.active_worker)

    def drop(self, view, paths, position=None):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
        for cls in (QDragEnterEvent, QDropEvent):
            event = cls(position or QPoint(450, 335), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(view, event)
            self.assertTrue(event.isAccepted())
        self.wait_for_import(view)

    def test_individual_import_drop_duplicates_and_archive(self):
        w = self.window()
        view = w.library_view
        with patch("ui.library_actions.QFileDialog.getOpenFileNames",
                   return_value=([self.paths[0]], "")):
            w.destinations[0][2].setFocus()
            QTest.keyClick(w.destinations[0][2], Qt.Key_O, Qt.ControlModifier)
        self.wait_for_import(view)
        self.assertEqual([c.file_path for c in view.cards], [self.paths[0]])
        self.assertEqual(w.settings.get_libraries(), [])
        key = w.settings.save_collection("Mix")
        view.reload_all_from_settings()
        self.app.processEvents()
        target = view.collection_items[key]
        position = target.mapTo(view, target.rect().center())
        bad = self.root / "invalid.epub"
        bad.write_bytes(b"damaged")
        self.drop(view, [self.paths[0], self.epub, self.epub, bad, self.root / "ignore.txt"], position)
        self.assertEqual(view.current_filter, key)
        self.assertEqual(view._import_summary, (1, 1))
        self.assertEqual(set(view._visible_paths()), {self.paths[0], self.epub})
        self.assertEqual(set(SettingsManager().collection(key)["paths"]), set(view._visible_paths()))
        self.assertTrue(w.cache_service.has_cover(self.epub))
        w._open_archive()
        self.assertEqual({b["file_path"] for b in w.archive_view._all_rows}, {self.paths[0], self.epub})
        w._open_stats()
        self.assertEqual([s[1] for s in w.stats_view.donut_format._slices], [1, 1, 0])

    def test_collections_across_sources_relink_and_duplicates(self):
        s = self.settings
        lib = s.add_library("Folder", str(self.root), False)
        s.update_library_books(lib["id"], self.books[:1])
        self.assertEqual(s.add_file_books(self.books), 2)
        a = s.save_collection(" Travel ", paths=self.paths[:2])
        b = s.save_collection("Other", paths=self.paths[1:])
        with self.assertRaises(ValueError):
            s.save_collection("travel")
        s.save_collection("Renamed", collection_id=a)
        s.apply_book_action("add", self.paths, a)
        self.assertEqual(s.collection(a)["paths"], self.paths)
        old = self.paths[1]
        new = str(self.root / "Moved.pdf")
        s.add_page_note(old, 0, "Keep")
        Path(old).rename(new)
        self.assertEqual(s.relink_book(old, new, 4), "ok")
        self.assertEqual(s.get_book_annotations(new)["page_notes"][0]["text"], "Keep")
        for key in (a, b):
            self.assertIn(new, s.collection(key)["paths"])
            self.assertNotIn(old, s.collection(key)["paths"])
        s.delete_collection(a)
        s.apply_book_action("detach", [new], b)
        self.assertEqual(SettingsManager().collection(b)["paths"], [self.paths[2]])
        self.assertTrue(Path(new).exists())
        self.assertEqual(len(s.get_books_for_library("all")), 3)
        s.remove_book(self.paths[2])
        self.assertEqual(s.collection(b)["paths"], [])

    def test_folders_do_not_duplicate_or_lose_loose_files_on_rescan(self):
        s = self.settings
        s.add_file_books(self.books[:1])
        key = s.save_collection("Shelf", paths=self.paths[:1])
        lib = s.add_library("Folder", str(self.root), False)
        s.update_library_books(lib["id"], self.books)
        s.set_active_library("all")
        w = self.window()
        view = w.library_view
        self.assertEqual(len(view.cards), 3)
        view.manual_scan()
        self.wait_for_import(view)
        self.assertEqual(len(view.cards), 4)
        self.assertEqual(len(w.settings.get_books_for_library("files")), 1)
        w.settings.remove_library(lib["id"])
        view.reload_all_from_settings()
        self.assertEqual(w.settings.collection(key)["paths"], self.paths[:1])
        self.assertEqual(view._visible_paths(), self.paths[:1])

    def test_selection_range_views_filters_shortcuts_and_collection_drop(self):
        s = self.settings
        s.add_file_books(self.books + [DocumentService.extract_metadata(self.epub)])
        key = s.save_collection("My books")
        w = self.window()
        view = w.library_view
        view._set_filter("all")
        QTest.mouseClick(view.cards[0], Qt.LeftButton, Qt.ControlModifier)
        QTest.mouseClick(view.cards[2], Qt.LeftButton, Qt.ShiftModifier)
        self.assertEqual(view.selected_paths, set(self.paths))
        self.assertIs(w.stack.currentWidget(), view)
        view.view_switch.buttons["list"].click()
        self.app.processEvents()
        self.assertEqual(SettingsManager().get("library_view"), "list")
        self.assertTrue(all(card.list_mode for card in view.cards))
        self.assertEqual(view.selected_paths, set(self.paths))
        view.search_input.setText("Beta")
        self.assertEqual(view.selected_paths, {self.paths[1]})
        view.search_input.clear()
        self.assertEqual(view.selected_paths, {self.paths[1]})
        view.setFocus()
        QTest.keyClick(view, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(len(view.selected_paths), 4)
        view.format_filter.buttons["pdf"].click()
        self.assertEqual(view.selected_paths, set(self.paths))
        item = view.collection_items[key]
        event = Mock()
        event.source.return_value = view.cards[0]
        item.dragEnterEvent(event)
        event.acceptProposedAction.assert_called_once()
        item.dropEvent(event)
        self.assertEqual(set(w.settings.collection(key)["paths"]), set(self.paths))
        self.assertFalse(view.btn_select.isChecked())
        view._set_filter(key)
        view.btn_select.click()
        view.btn_all.click()
        QTest.keyClick(view, Qt.Key_Escape)
        self.assertFalse(view.selected_paths)
        self.assertFalse(view.bulk_bar.isVisible())
        with patch.object(w.reader_view, "open_book", return_value=False) as opened:
            QTest.mouseClick(view.cards[0], Qt.LeftButton)
            opened.assert_called_once_with(self.paths[0])

    def test_batch_save_failure_rolls_back_and_removal_never_deletes_files(self):
        s = self.settings
        s.add_file_books(self.books)
        key = s.save_collection("Shelf", paths=self.paths)
        s.add_page_note(self.paths[0], 0, "Keep")
        original = s.data
        with patch.object(s, "save", return_value=False) as save:
            self.assertFalse(s.apply_book_action("remove", self.paths))
            save.assert_called_once()
        self.assertIs(s.data, original)
        self.assertEqual(s.collection(key)["paths"], self.paths)
        with patch.object(s, "save", wraps=s.save) as save:
            self.assertTrue(s.apply_book_action("finish", self.paths * 2))
            save.assert_called_once()
        self.assertEqual(sum(log["pages"] for log in s.get("reading_logs")), 9)
        for action in ("favorite", "favorite", "reset"):
            s.apply_book_action(action, self.paths)
        self.assertEqual(s.get("favorites"), self.paths)
        self.assertTrue(all(s.get_book_state(p)["page"] == 0 for p in self.paths))
        self.assertEqual(s.get_book_annotations(self.paths[0])["page_notes"][0]["text"], "Keep")
        s.apply_book_action("unfavorite", self.paths)
        self.assertFalse(s.get("favorites"))
        view = self.window().library_view
        with patch.object(view, "_confirm", return_value=False):
            view._apply_action("remove", self.paths)
        self.assertEqual(len(view.cards), 3)
        with patch.object(view, "_confirm", return_value=True):
            view._apply_action("remove", self.paths)
        self.assertFalse(view.cards)
        self.assertEqual(SettingsManager().collection(key)["paths"], [])
        self.assertTrue(all(Path(p).is_file() for p in self.paths))
