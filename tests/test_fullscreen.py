import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz
from PySide6.QtCore import QPoint, Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from main import LuminaApp


class FullscreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["fullscreen-tests", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        for name, value in (
            ("config.settings.SETTINGS_FILE", str(path / "settings.json")),
            ("services.cache_service.CACHE_DIR", folder.name),
        ):
            patcher = patch(name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.path = str(path / "reading.pdf")
        with fitz.open() as doc:
            for _ in range(10):
                doc.new_page(width=550, height=1100)
            doc.save(self.path)
        self.window = LuminaApp()
        self.addCleanup(QThreadPool.globalInstance().waitForDone)
        self.addCleanup(self.window.close)
        self.reader = self.window.reader_view
        self.window.resize(910, 625)
        self.window.show()
        self.window._open_reader(self.path)
        self.settle()

    def settle(self):
        # Deliver queued window-state/resize events, renders and scroll restoration.
        for _ in range(3):
            self.app.processEvents()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            QTest.qWait(15)

    def test_escape_f11_and_exit_button_restore_the_previous_window(self):
        window, view = self.window, self.reader
        original = window.geometry()
        for maximized, exit_key in ((True, Qt.Key_Escape), (True, Qt.Key_F11),
                                    (False, Qt.Key_Escape), (True, None), (False, None)):
            with self.subTest(maximized=maximized, exit=exit_key):
                if maximized:
                    window.showMaximized()
                else:
                    window.showNormal()
                self.settle()
                QTest.keyClick(view.canvas, Qt.Key_F11)
                self.settle()
                self.assertTrue(window.isFullScreen())
                self.assertTrue(view.is_fullscreen)
                self.assertTrue(view.fs_bar.isVisible())
                self.assertFalse(view.top_bar.isVisible())
                self.assertFalse(view.bottom_bar_wrap.isVisible())
                if exit_key:
                    QTest.keyClick(view.canvas, exit_key)
                else:
                    view.fs_bar.exit.click()
                self.settle()
                self.assertFalse(window.isFullScreen())
                self.assertEqual(window.isMaximized(), maximized)
                if not maximized:
                    self.assertEqual(window.geometry(), original)
                self.assertFalse(view.fs_bar.isVisible())
                self.assertFalse(view._fs_hud_timer.isActive())
                self.assertTrue(view.top_bar.isVisible())
                self.assertTrue(view.bottom_bar_wrap.isVisible())

    def test_pdf_scroll_anchor_survives_cached_and_uncached_transitions(self):
        view = self.reader
        self.window.showMaximized()
        self.settle()
        scroll = view.canvas.verticalScrollBar()
        scroll.setValue(scroll.maximum() // 3)
        anchor = scroll.value() / view.lbl_left_page.zoom
        self.assertGreater(anchor, 0)
        for _ in range(4):
            self.window._toggle_fullscreen()
            self.settle()
            self.assertAlmostEqual(scroll.value() / view.lbl_left_page.zoom, anchor, delta=2)

    def test_controls_hide_reveal_seek_and_keep_search_escape_priority(self):
        view = self.reader
        bar = view.fs_bar
        self.window._toggle_fullscreen()
        self.settle()
        middle = view.canvas_wrapper.rect().center()
        QTest.mouseMove(view.canvas_wrapper, middle)
        self.app.processEvents()
        view._hide_fullscreen_hud()
        self.assertFalse(bar.isVisible())
        view._handle_canvas_mouse_move(middle)
        self.assertFalse(bar.isVisible())
        view._handle_canvas_mouse_move(QPoint(middle.x(), view.canvas_wrapper.height() - 2))
        self.assertTrue(bar.isVisible())
        self.assertFalse(bar.previous.isEnabled())
        bar.next.click()
        self.assertEqual(view.current_page, 1)
        bar.bookmark.click()
        self.assertTrue(view.settings.is_bookmarked(self.path, 1))
        slider = bar.slider
        QTest.mousePress(slider, Qt.LeftButton, pos=QPoint(slider.width() - 2, 8))
        view._hide_fullscreen_hud()
        self.assertTrue(bar.isVisible())
        self.assertEqual(view.current_page, 1)
        QTest.mouseRelease(slider, Qt.LeftButton, pos=QPoint(slider.width() - 2, 8))
        self.assertEqual(view.current_page, 9)
        self.assertFalse(bar.next.isEnabled())
        self.assertEqual(bar.percent.text(), "100%")
        bar.search.click()
        QTest.keyClick(view.search_overlay.search_input, Qt.Key_Escape)
        self.assertFalse(view.search_overlay.isVisible())
        self.assertTrue(self.window.isFullScreen())
        QTest.keyClick(view.canvas, Qt.Key_F10)
        self.assertTrue(bar.page.hasFocus())
        QTest.keyClick(bar.page, Qt.Key_F10)
        self.assertFalse(bar.isVisible())
        self.assertTrue(view.canvas.hasFocus())

    def test_spreads_drawer_and_library_return(self):
        view = self.reader
        self.window.showMaximized()
        self.settle()
        view._on_layout_changed(True)
        self.window._toggle_fullscreen()
        self.settle()
        bar = view.fs_bar
        bar.next.click()
        self.assertEqual(bar.page.text(), "2–3 / 10")
        bar.slider.setValue(2)
        self.assertEqual(view.current_page, 1)
        self.assertEqual(bar.slider.value(), 1)
        bar.contents.click()
        self.settle()
        self.assertTrue(view.toc_drawer.isVisible())
        self.assertTrue(view.canvas_wrapper.rect().contains(bar.geometry()))
        self.assertTrue(bar.exit.isVisible())
        bar.contents.click()
        self.settle()
        bar.appearance.click()
        self.assertTrue(view.popover.isVisible())
        view.popover.hide()
        view.close_book()
        self.settle()
        self.assertTrue(self.window.isMaximized())
        self.assertFalse(view.is_fullscreen)
        self.assertIs(self.window.stack.currentWidget(), self.window.library_view)
