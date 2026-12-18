import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import fitz
from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from config.archive_io import (
    build_existing_book_index, commit_import_rows, export_archive_rows, guess_column_mapping,
    read_raw_spreadsheet, transform_raw_rows,
)
from config.settings import SettingsManager
from main import LuminaApp
from services.document_service import DocumentService, DocumentOpenError
from services.epub_service import open_epub
from services.render_service import RenderService
from services.tts_service import TtsService
from workers.document_worker import MultiLibraryScanWorker


def make_epub(path, version=3):
    """Two spine items, a declared cover outside the spine, and a navigable TOC."""
    with ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", """<container version="1.0"
            xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>
            <rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/>
            </rootfiles></container>""")
        cover = 'properties="cover-image"' if version == 3 else ""
        nav = '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>' if version == 3 else ""
        z.writestr("OPS/book.opf", f"""<package version="{version}.0" unique-identifier="id"
            xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
            <dc:identifier id="id">lumina:test</dc:identifier><dc:title>İki Bölüm</dc:title>
            <dc:creator>Test Author</dc:creator><dc:language>tr</dc:language>
            <meta name="cover" content="art"/></metadata><manifest>
            <item id="art" href="cover.png" media-type="image/png" {cover}/>
            <item id="toc" href="toc.ncx" media-type="application/x-dtbncx+xml"/>{nav}
            <item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>
            <item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>
            </manifest><spine toc="toc"><itemref idref="a"/><itemref idref="b"/></spine></package>""")
        z.writestr("OPS/toc.ncx", """<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
            <navMap><navPoint id="ch" playOrder="1"><navLabel><text>Second</text></navLabel>
            <content src="b.xhtml"/></navPoint></navMap></ncx>""")
        html = '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Test</title></head><body>{}</body></html>'
        z.writestr("OPS/nav.xhtml", html.format('<nav epub:type="toc"><ol><li><a href="b.xhtml">Second</a></li></ol></nav>'))
        for name in ("a", "b"):
            z.writestr(f"OPS/{name}.xhtml", html.format("".join(
                f"<p>{name}{i} İstanbul kitap okuma deneme</p>" for i in range(150)
            )))
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 90), False)
        pix.clear_with(128)
        z.writestr("OPS/cover.png", pix.tobytes("png"))
    return str(path)


class EpubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["epub-tests", "-platform", "offscreen"])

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
        self.epub = make_epub(self.root / "Book.EPUB")
        self.pdf = str(self.root / "Book.pdf")
        with fitz.open() as doc:
            doc.new_page()
            doc.set_metadata({"title": "İki Bölüm", "author": "Test Author"})
            doc.save(self.pdf)

    def window(self):
        window = LuminaApp()
        self.addCleanup(QThreadPool.globalInstance().waitForDone)
        self.addCleanup(window.close)
        settings = window.settings
        lib = settings.add_library("Test", str(self.root), True)
        settings.update_library_books(lib["id"], [
            window.pdf_service.extract_metadata(p) for p in (self.pdf, self.epub)
        ])
        window.library_view.reload_all_from_settings()
        return window

    def test_epub2_and_3_metadata_cover_search_toc_render_and_speech_text(self):
        service = DocumentService()
        self.addCleanup(service.close_document)
        for book in (self.epub, make_epub(self.root / "second.epub", 2)):
            with self.subTest(book=book):
                meta = service.extract_metadata(book)
                self.assertEqual((meta["format"], meta["title"], meta["author"]),
                                 ("epub", "İki Bölüm", "Test Author"))
                cover = RenderService.render_cover_image(book, 90)
                self.assertEqual((cover.width(), cover.height()), (60, 90))
                self.assertEqual(service.open_document(book), meta["total_pages"])
                self.assertFalse(RenderService.render_page_image(service, 0, 1, 0xffffff, 0).isNull())
                chapter = service.get_toc()[0][2] - 1
                self.assertEqual(service.search_text("b0")[0]["page"], chapter)
                text, words = TtsService.prepare_words_for_tts(service.get_page_words(chapter))
                self.assertIn("İstanbul", text)
                self.assertTrue(words)

    def test_protected_and_invalid_books_leave_active_document_untouched(self):
        service = DocumentService()
        self.addCleanup(service.close_document)
        service.open_document(self.pdf)
        with ZipFile(self.epub, "a") as z:
            z.writestr("META-INF/encryption.xml", '<encryption><EncryptionMethod Algorithm="aes"/></encryption>')
        broken = self.root / "broken.epub"
        broken.write_bytes(b"not an epub")
        for path, code in ((self.epub, "protected"), (str(broken), "invalid")):
            with self.assertRaisesRegex(DocumentOpenError, code):
                service.open_document(path)
            self.assertEqual(service.current_path, self.pdf)

    def test_scan_and_format_filters_combine_with_collections_and_search(self):
        window = self.window()
        settings = window.settings
        lib = settings.get_libraries()[0]
        sub = self.root / "nested"
        sub.mkdir()
        extra = make_epub(sub / "Other.epub", 2)
        (sub / "bad.epub").write_bytes(b"broken")
        worker = MultiLibraryScanWorker([lib], window.pdf_service, window.render_service, window.cache_service)
        worker.signals.library_finished.connect(settings.update_library_books)
        skipped = []
        worker.signals.finished.connect(skipped.append)
        worker.run()
        self.assertEqual(skipped, [1])
        self.assertEqual({b["file_path"] for b in lib["books"]}, {self.pdf, self.epub, extra})
        self.assertTrue(window.cache_service.has_cover(extra))
        settings.toggle_favorite(self.epub)
        settings.toggle_favorite(self.pdf)
        view = window.library_view
        view.reload_all_from_settings()
        view.group_combo.setCurrentIndex(view.group_combo.findData("format"))
        self.assertEqual([len(s["all_cards"]) for s in view.sections], [1, 2])
        view.format_filter.buttons["epub"].click()
        view._set_filter("favorites")
        view.search_input.setText("Test Author")
        self.assertEqual([c.file_path for s in view.sections for c in s["visible_cards"]], [self.epub])
        self.assertEqual(view.format_filter.buttons["pdf"].text(), "PDF (1)")
        self.assertEqual(SettingsManager().get("library_format"), "epub")
        self.assertEqual(settings.relink_book(self.epub, self.pdf, 1), "format")

    def test_reflow_reopen_and_reset_preserve_location_and_annotations(self):
        window = self.window()
        window.show()
        self.app.processEvents()
        reader = window.reader_view
        settings = window.settings
        with patch.object(reader.thread_pool, "start"):
            window._open_reader(self.epub)
            self.app.processEvents()
            reader._reflow_epub()
            reader.jump_to_page(3)
            page = reader.current_page
            total = window.pdf_service.page_count
            state = settings.get_book_state(self.epub)
            reader.toggle_current_bookmark()
            settings.add_page_note(self.epub, page, "note", anchor=reader._annotation_anchor(page))
            sheet = reader.lbl_left_page
            sheet.words = reader._get_words_cached(page)
            sheet._build_selection_from_range(3, len(sheet.words) - 2)
            reader._active_selection = (sheet, page, sheet.selected_rects, sheet.selected_text)
            reader._highlight_active_selection("#FACC15")
            settings.set("epub_font_size", 19)
            reader.step_zoom(0.05)
            self.assertGreater(window.pdf_service.page_count, total)
            self.assertEqual(reader.popover.lbl_zoom_val.text(), "20 pt")
            self.assertEqual(settings.get_book_state(self.epub), state)
            ann = settings.get_book_annotations(self.epub)
            self.assertEqual(ann["bookmarks"], [reader.current_page])
            self.assertEqual(ann["page_notes"][0]["page"], reader.current_page)
            highlight = ann["highlights"][0]
            fragments = window.pdf_service.epub.fragments[highlight["id"]]
            self.assertGreater(len(fragments), 1)
            self.assertEqual(sum(map(len, fragments.values())), len(sheet.words) - 4)
            reader._on_layout_changed(True)
            self.assertEqual(settings.get_book_state(self.epub), state)
            reader.close_book()
            window._open_reader(self.epub)
            self.assertEqual(reader._epub_anchor, state["epub_anchor"])
            self.assertEqual(reader.current_page, reader._spread_start(ann["bookmarks"][0]))
            reader.close_book()
            settings.reset_book_progress(self.epub)
            window._open_reader(self.epub)
            self.assertEqual(reader.current_page, 0)
            QTest.keyClick(reader.canvas, Qt.Key_F1)
            self.assertIsNone(window.pdf_service.doc)
            window._open_reader(self.pdf)
            self.assertFalse(reader.popover.epub)
            self.assertIsNone(window.pdf_service.epub)

    def test_each_margin_changes_the_epub_text_area_but_not_reference_pages(self):
        original_css = fitz.mupdf.fz_user_css()
        initial = DocumentService.extract_metadata(self.epub)["total_pages"]

        def first_page(**margins):
            with open_epub(self.epub, (250, 400, 12), margins) as doc:
                return doc[0].get_text("words")

        normal = first_page()
        self.assertAlmostEqual(first_page(left=8)[0][0], 8)
        self.assertAlmostEqual(first_page(top=45)[0][1] - first_page(top=15)[0][1], 30, places=3)
        self.assertLess(len(first_page(bottom=72)), len(first_page(bottom=4)))
        self.assertLess(len(first_page(right=72)), len(first_page(right=4)))
        self.assertEqual(first_page(), normal)
        self.assertEqual(fitz.mupdf.fz_user_css(), original_css)
        self.assertEqual(DocumentService.extract_metadata(self.epub)["total_pages"], initial)

    def test_margins_reflow_persist_and_reset_without_moving_bookmarks(self):
        window = self.window()
        window.show()
        reader = window.reader_view
        popup = reader.popover
        service = window.pdf_service
        with patch.object(reader.thread_pool, "start"):
            window._open_reader(self.epub)
            self.app.processEvents()
            reader._reflow_epub()
            reader.jump_to_page(3)
            reader.toggle_current_bookmark()
            before = window.settings.get_book_state(self.epub)
            reader._open_appearance_popover()
            margins = {"left": 8, "right": 60, "top": 40, "bottom": 62}
            for edge, value in margins.items():
                popup.margin_inputs[edge].setValue(value)
            QTest.qWait(300)
            self.assertEqual(service.epub.margins, margins)
            self.assertEqual(window.settings.get_book_state(self.epub), before)
            self.assertTrue(window.settings.is_bookmarked(self.epub, reader.current_page))
            self.assertEqual(SettingsManager().get("epub_margins"), margins)
            self.assertAlmostEqual(service.get_page_words(0)[0][0], 8)
            reader.close_book()
            window._open_reader(self.epub)
            self.assertEqual(service.epub.margins, margins)
            self.assertEqual(reader._epub_anchor, before["epub_anchor"])
            reader._open_appearance_popover()
            popup.margin_reset.click()
            QTest.qWait(300)
            self.assertEqual(service.epub.margins, {})
            self.assertTrue(all(spin.value() == -1 for spin in popup.margin_inputs.values()))
            self.assertEqual(SettingsManager().get("epub_margins"), {})

    def test_popup_switches_formats_cleanly_and_color_swatches_match_settings(self):
        window = self.window()
        window.show()
        reader = window.reader_view
        popup = reader.popover
        window.settings_view._apply_colors(0xE4E6EB, 0x090A0F)
        window.settings.set("dual_page", True)
        with patch.object(reader.thread_pool, "start"):
            for path in (self.pdf, self.epub, self.pdf, self.epub):
                window._open_reader(path)
                reader._open_appearance_popover()
                self.app.processEvents()
                epub = path == self.epub
                self.assertEqual(popup.margin_box.isVisible(), epub)
                self.assertEqual(popup.btn_fit_page.isVisible(), not epub)
                self.assertEqual(popup.btn_fit_width.isVisible(), not epub)
                self.assertTrue(popup.chk_cover_single.isVisible())
                self.assertIsNone(popup.graphicsEffect())
                self.assertEqual(popup.tabs.buttons["type"].isVisible(), epub)
                self.assertTrue(popup.lbl_zoom.isVisible())
                self.assertFalse(popup.lbl_themes.isVisible())
                popup.tabs.buttons["theme"].click()
                self.app.processEvents()
                self.assertTrue(popup.lbl_themes.isVisible())
                self.assertFalse(popup.lbl_zoom.isVisible())
                self.assertFalse(popup.layout_box.isVisible())
                self.assertTrue(popup.btn_fg_color.isVisible())
                corner = popup.btn_fg_color.mapTo(popup.content, popup.btn_fg_color.rect().bottomRight())
                self.assertTrue(popup.content.rect().contains(corner))
                for view in (popup, window.settings_view):
                    for button, color in ((view.btn_bg_color, "#090a0f"), (view.btn_fg_color, "#e4e6eb")):
                        icon = button.icon().pixmap(button.iconSize()).toImage()
                        self.assertFalse(icon.isNull())
                        self.assertEqual(icon.pixelColor(icon.rect().center()).name(), color)
                        self.assertNotIn("border-left", button.styleSheet())
                reader.close_book()
                self.assertFalse(popup.isVisible())

    def test_typography_changes_rendered_text_without_leaking_into_other_books(self):
        def sample(**options):
            with open_epub(self.epub, (230, 450, 12), typography=options) as doc:
                page = doc[0]
                font = page.get_text("dict")["blocks"][0]["lines"][0]["spans"][0]["font"]
                return font, page.get_text("words")

        original_font, original = sample()
        for name in ("Literata", "Inter"):
            self.assertIn(name, sample(family=name)[0])
        self.assertNotEqual(sample(family="monospace")[0], original_font)
        self.assertAlmostEqual(sample(indent=1.5)[1][0][0] - original[0][0], 18, places=2)
        self.assertGreater(sample(align="right")[1][0][0], original[0][0])
        self.assertGreater(sample(align="justify")[1][3][2], original[3][2])
        self.assertGreater(sample(line=1.75)[1][4][1], original[4][1])
        self.assertGreater(sample(gap=2)[1][5][1], sample(gap=0)[1][5][1])
        self.assertEqual(sample(), (original_font, original))

    def test_book_specific_profiles_and_format_controls_survive_reopening(self):
        window = self.window()
        window.show()
        reader, settings = window.reader_view, window.settings
        popup = reader.popover
        settings.set("fit_mode", "manual")
        settings.set("zoom", 1.25)
        original_color = settings.get("bg_color")
        with patch.object(reader.thread_pool, "start"):
            window._open_reader(self.epub)
            self.app.processEvents()
            reader._reflow_epub()
            reader.jump_to_page(3)
            reader.toggle_current_bookmark()
            anchor = reader._epub_anchor
            reader._open_appearance_popover()
            popup.scope.click()
            popup.slider.setValue(16)
            popup.width_control.buttons["narrow"].click()
            popup.tabs.buttons["type"].click()
            options = {"family": "Inter", "line": 1.5, "indent": 1, "align": "justify", "gap": 0}
            for key, value in options.items():
                combo = popup.type_inputs[key]
                combo.setCurrentIndex(combo.findData(value))
            QTest.qWait(300)
            self.assertEqual(window.pdf_service.epub.typography, options)
            self.assertEqual(window.pdf_service.epub.size[0], round(560 / 1.35))
            self.assertEqual(reader._epub_anchor, anchor)
            self.assertTrue(settings.is_bookmarked(self.epub, reader.current_page))
            popup.tabs.buttons["theme"].click()
            button, preset = popup.preset_buttons[3]
            button.click()
            self.assertEqual(reader.appearance.get("bg_color"), preset["bg"])
            popup.swap_colors.click()
            self.assertEqual(reader.appearance.get("bg_color"), preset["fg"])
            self.assertEqual(reader.appearance.get("text_color"), preset["bg"])
            self.assertEqual(settings.get("bg_color"), original_color)
            reader.close_book()
            window._open_reader(self.pdf)
            reader._open_appearance_popover()
            self.assertFalse(popup.scope.isChecked())
            self.assertEqual(popup.slider.value(), 125)
            popup.scope.click()
            popup.quick_zoom[150].click()
            self.assertEqual(reader.appearance.get("zoom"), 1.5)
            self.assertEqual(settings.get("zoom"), 1.25)
            popup.btn_fit_page.click()
            self.assertEqual(reader.appearance.get("fit_mode"), "fit_page")
            reader.close_book()
            saved = SettingsManager()
            self.assertEqual(saved.get_book_state(self.pdf)["reading_appearance"]["fit_mode"], "fit_page")
            self.assertEqual(saved.get_book_state(self.epub)["reading_appearance"]["epub_typography"], options)
            second = make_epub(self.root / "second.epub")
            window._open_reader(second)
            self.assertEqual(window.pdf_service.epub.typography, {})
            self.assertEqual(reader.appearance.get("epub_font_size"), 12)
            reader.close_book()
            window._open_reader(self.epub)
            self.assertEqual(reader.appearance.get("epub_font_size"), 16)
            self.assertEqual(window.pdf_service.epub.typography, options)
            self.assertEqual(reader._epub_anchor, anchor)
            reader._open_appearance_popover()
            popup.scope.click()
            self.assertEqual(window.pdf_service.epub.typography, {})
            self.assertEqual(reader.appearance.get("bg_color"), original_color)
            self.assertNotIn("reading_appearance", SettingsManager().get_book_state(self.epub))

    def test_archive_format_roundtrip_and_statistics(self):
        window = self.window()
        settings = window.settings
        settings.mark_book_completed(self.epub, window.pdf_service.extract_metadata(self.epub)["total_pages"])
        settings.log_reading_activity(self.epub, "digital", pages_read=0, seconds=3600)
        window._open_archive()
        archive = window.archive_view
        archive.seg_type.buttons["epub"].click()
        self.assertEqual([row["file_path"] for row in archive._filtered_rows], [self.epub])
        for ext in ("csv", "xlsx"):
            path = str(self.root / ("archive." + ext))
            export_archive_rows(path, archive._all_rows)
            headers, rows = read_raw_spreadsheet(path)
            preview = transform_raw_rows(rows, guess_column_mapping(headers),
                                         build_existing_book_index(settings), settings)
            self.assertEqual({r["format"]: r["target_ref"] for r in preview},
                             {"epub": self.epub, "pdf": self.pdf})
            self.assertEqual(commit_import_rows(settings, preview)["updated"], 2)
        window._open_stats()
        self.assertEqual([s[1] for s in window.stats_view.donut_format._slices], [1, 1, 0])
        self.assertIn("EPUB · 1", window.stats_view.format_details.text())
