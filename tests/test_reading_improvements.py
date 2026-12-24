import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import fitz
from PySide6.QtCore import Qt, QPoint, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from config.i18n import Translator
from config.settings import SettingsManager
from main import LuminaApp
from services.book_links import page_links
from services.reading_session import ReadingSession
from services.reading_stats import ReadingReport, period_bounds, previous_bounds
from test_epub import make_epub


class MetricsTests(unittest.TestCase):
    def test_activity_and_streaks_filter_sources_and_periods(self):
        today = date(2026, 3, 3)
        books = [{"ref": "x.pdf", "author": "Z", "status": "completed", "finished": today}]
        logs = [
            {"date": "2026-03-01", "source": "manual", "pages": 300},
            {"date": "2026-03-01", "pages": 50, "seconds": 30},
            {"date": "2026-03-02", "source": "reading", "book_ref": "x.pdf", "seconds": 130, "pages": 4},
            {"date": "2026-03-03", "source": "listening", "book_ref": "x.pdf", "seconds": 90},
            {"date": "2025-11-01", "source": "reading", "pages": 22},
            {"date": "bad-date", "pages": 30},
        ]
        report = ReadingReport(books, logs, today)
        period = period_bounds("month", today)
        total, active, streak, best, authors = report.summarize(*period)
        self.assertEqual((active, streak, best), (2, 2, 2))
        self.assertEqual((total.seconds, total.audio, total.pages, total.finished), (130, 90, 4, 1))
        self.assertEqual((total.manual, total.legacy, total.legacy_seconds), (300, 50, 30))
        self.assertEqual(authors["Z"], 130)
        self.assertEqual(report.summarize(today, today)[0].seconds, 0)
        for length, unit in ((10, "day"), (55, "week"), (300, "month"), (900, "year")):
            start = today - timedelta(days=length)
            kind, buckets = report.series(start, today, "pages")
            self.assertEqual(kind, unit)
            self.assertEqual(sum(b[-1] for b in buckets), report.summarize(start, today)[0].pages)
        self.assertEqual(previous_bounds("week", *period_bounds("week", today)),
                         (date(2026, 2, 23), date(2026, 2, 24)))
        self.assertEqual(previous_bounds("month", date(2024, 3, 1), date(2024, 3, 31)),
                         (date(2024, 2, 1), date(2024, 2, 29)))

    def test_listening_and_reading_never_overlap(self):
        session = ReadingSession()
        session.resume(0)
        session.show_pages([2], 0)
        session.set_listening(True, 6)
        session.show_pages([3], 8)
        session.pause(22)
        session.resume(31)
        session.set_listening(False, 35)
        self.assertEqual(session.take_listening(35), 20)
        self.assertEqual(session.take_activity(35), (1, 6))
        self.assertEqual(session.take_activity(41), (1, 6))

    def test_old_logs_are_retained_and_manual_is_separate(self):
        with tempfile.TemporaryDirectory() as root, patch("config.settings.SETTINGS_FILE", str(Path(root)/"s.json")):
            s = SettingsManager()
            s.data["reading_logs"] = [{"book_ref":str(i), "date":"2025-01-01"} for i in range(5000)]
            s.mark_book_completed("a.pdf", 200, autosave=False)
            s.log_reading_activity("a.pdf", "digital", 2, 61, autosave=False)
            self.assertEqual(len(s.data["reading_logs"]), 5002)
            report = ReadingReport([], s.get("reading_logs"), date.today())
            self.assertEqual(report.days[date.today()].pages, 2)
            self.assertEqual(report.days[date.today()].manual, 199)


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["reading-tests", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for key, value in (("config.settings.SETTINGS_FILE", self.root / "data.json"),
                           ("services.cache_service.CACHE_DIR", self.root / "covers")):
            p = patch(key, str(value))
            p.start()
            self.addCleanup(p.stop)
        self.window = LuminaApp()
        self.addCleanup(QThreadPool.globalInstance().waitForDone)
        self.addCleanup(self.window.close)
        self.window.resize(1100, 770)
        self.window.show()
        self.app.processEvents()

    def test_sort_modes_missing_last_and_dropdown_content_fits(self):
        w = self.window
        s, view = w.settings, w.library_view
        s.add_file_books([{"title": title, "file_path": title + ".pdf", "author": author,
                           "total_pages": pages, "file_size": pages * 100}
                          for title, author, pages in (("A", "Z", 5), ("B", "Ali", 15), ("C", "", 9))])
        view.reload_all_from_settings()
        view.sort_combo.setCurrentIndex(view.sort_combo.findData("pages"))
        self.assertEqual(view._visible_paths(), ["A.pdf", "C.pdf", "B.pdf"])
        view.btn_direction.click()
        self.assertEqual(view._visible_paths(), ["B.pdf", "C.pdf", "A.pdf"])
        view.view_switch.buttons["list"].click()
        view.sort_combo.setCurrentIndex(view.sort_combo.findData("author"))
        self.assertEqual(view._visible_paths(), ["B.pdf", "A.pdf", "C.pdf"])
        view.btn_direction.click()
        self.assertEqual(view._visible_paths(), ["A.pdf", "B.pdf", "C.pdf"])
        self.assertTrue(SettingsManager().get("sort_directions")["pages"])
        for lang in ("en", "tr"):
            Translator.set_language(lang)
            view.retranslate_ui()
            combo = view.sort_combo
            combo._last_closed_ts = 0
            combo.click()
            QTest.qWait(50)
            for i in range(combo.count()):
                button = combo._popup.items_layout.itemAt(i).widget()
                label = button.layout().itemAt(0).widget()
                self.assertGreaterEqual(label.width(), label.fontMetrics().horizontalAdvance(label.text()))
                self.assertGreaterEqual(label.height(), label.fontMetrics().height())
            combo._popup.hide()

    def test_epub_spacer_and_footnote_and_reference_spread(self):
        original = make_epub(self.root / "source.epub")
        path = str(self.root / "spacers.epub")
        with ZipFile(original) as src, ZipFile(path, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                if name.endswith("a.xhtml"):
                    data = data.replace(b"<body>", b'<body><p>Example <a href="#ayrac3">[3]</a></p>'
                        b'<hr class="transition" style="height:1.5em; border:none; background:none"/>')
                    data = data.replace(b"</body>", b'<p><a id="ayrac3"/><a href="#intro">[3]</a> Note text</p></body>')
                out.writestr(name, data)
        service = self.window.pdf_service
        service.open_document(path)
        self.assertFalse(any(d["rect"].width > 200 and d["rect"].height > 5
                             for d in service.doc[0].get_drawings()))
        links = service.get_page_links(0, service.get_page_words(0))
        self.assertTrue(links)
        self.assertIn("Note text", service.link_preview(links[0]))
        self.assertEqual(service.epub.visible_reference_pages([0, 1]), [0, 1])

    def test_cross_chapter_noteref_with_symbol_and_plain_destination(self):
        original = make_epub(self.root / "source.epub")
        path = str(self.root / "notes.epub")
        with ZipFile(original) as src, ZipFile(path, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                if name.endswith("/a.xhtml"):
                    data = data.replace(b"<body>", b'<body><p>Word<a epub:type="noteref" href="b.xhtml#xyz">*</a>'
                                        b' <a href="b.xhtml#section">Next section</a></p>')
                if name.endswith("/b.xhtml"):
                    data = data.replace(b"<body>", b'<body><p id="xyz">Explanation.</p><p id="section">Main text.</p>')
                out.writestr(name, data)
        service = self.window.pdf_service
        service.open_document(path)
        links = service.get_page_links(0, service.get_page_words(0))
        previews = {link["uri"].split("#")[-1]: service.link_preview(link) for link in links}
        self.assertEqual(previews, {"xyz": "Explanation.", "section": ""})

    def test_epub_converted_footnote_popup_without_rendered_number(self):
        original = make_epub(self.root / "source.epub")
        path = str(self.root / "converted.epub")
        with ZipFile(original) as src, ZipFile(path, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                if name == "OPS/a.xhtml":
                    data = data.replace(b"<body>", b'<body><p>Word<a class="si-noteref epub-type_noteref" '
                                        b'href="#f1" id="backlink-1">1</a></p>')
                    data = data.replace(b"</body>", b'<div class="si-footnotes epub-type_footnotes">'
                                        b'<div class="si-footnote html5_aside epub-type_footnote" id="f1">'
                                        b'<a class="si-backref" href="#backlink-1">1</a>. First note.</div>'
                                        b'<div class="si-footnote" id="f2">2. Second note.</div></div></body>')
                out.writestr(name, data)
        self.window._open_reader(path)
        self.settle()
        view = self.window.reader_view
        sheet = view.lbl_left_page
        link = sheet.links[0]
        link["marker"] = ""
        x0, y0, x1, y1 = link["rect"]
        position = QPoint(round((x0 + x1) * sheet.zoom / 2), round((y0 + y1) * sheet.zoom / 2))
        QTest.mouseClick(sheet, Qt.LeftButton, pos=position)
        self.assertTrue(view.footnote.isVisible())
        self.assertEqual(view.footnote.body.toPlainText(), "1. First note.")
        self.assertEqual(view.current_page, 0)
        backlink = dict(link, uri="OPS/a.xhtml#backlink-1", marker="1")
        self.assertEqual(self.window.pdf_service.link_preview(backlink), "")

    def test_epub_structural_notes_and_navigation(self):
        original = make_epub(self.root / "source.epub")
        path = str(self.root / "structural.epub")
        source = b"""
            <p>Word<a id="footnote1"></a><sup><a href="#random">1</a></sup> here.</p>
            <p>Other<a id="x" href="#y"><sup>2</sup></a> words.</p>
            <p>Text<a href="b.xhtml#z"><sup>*</sup></a></p>
            <p>Text<a href="b.xhtml#entry">[3]</a></p>
            <p>Word<a href="#other" id="return">4</a></p>
            <p>See page <a href="#page">12</a>.</p>
            <p id="page">Ordinary prose.</p>
            <nav><a href="#part">1</a></nav>
            <p>See <a href="#part">1</a> or <a href="#ordinary">the next section</a>.</p>
            <h2 id="part">1. A chapter</h2><p id="ordinary">Body text.</p>
            <p><a id="random"/><a href="#footnote1">1</a></p>
            <p>Separate <i>explanation</i>.</p>
            <p><a id="y" href="#x"><sup>2</sup></a> Second note.</p>
            <p id="other"><a href="#return">4</a>Fourth note.</p>"""
        target = b"""
            <div><a name="z"/><p>Another&nbsp;explanation.</p><p>Unrelated.</p></div>
            <ol><li id="entry">List note.</li><li>Unrelated.</li></ol>"""
        with ZipFile(original) as src, ZipFile(path, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                if name in ("OPS/a.xhtml", "OPS/b.xhtml"):
                    body = source if name == "OPS/a.xhtml" else target
                    data = data.replace(b"<body>", b"<body>" + body)
                out.writestr(name, data)
        service = self.window.pdf_service
        service.open_document(path)
        links = service.get_page_links(0, [])
        previews = {link["uri"].split("#")[-1]: service.link_preview(link) for link in links}
        self.assertEqual(previews, {
            "random": "Separate explanation.", "y": "2 Second note.",
            "z": "Another explanation.", "entry": "List note.",
            "part": "", "ordinary": "", "footnote1": "", "x": "",
            "other": "4Fourth note.", "return": "", "page": "",
        })

    def test_unlinked_pdf_only_accepts_an_unambiguous_footer(self):
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 125), "Quote [3] and another [4] in the main text")
            page.insert_text((60, 742), "[3] Footer note")
            found = page_links(doc, 0, page.get_text("words"))
            self.assertEqual([item["note"] for item in found], ["[3] Footer note"])
            page.insert_text((60, 782), "[3] Another possible match")
            self.assertEqual(page_links(doc, 0, page.get_text("words")), [])

    def test_real_pdf_link_preview_destination_and_return(self):
        path = str(self.root / "linked.pdf")
        with fitz.open() as doc:
            doc.new_page()
            doc.new_page()
            doc[0].insert_text((50, 70), "[3]")
            doc[1].insert_text((50, 600), "[3] Explanatory note.")
            doc[0].insert_link({"kind":fitz.LINK_GOTO, "from":fitz.Rect(49, 55, 68, 74),
                                "page":1, "to":fitz.Point(50, 600)})
            doc[0].insert_link({"kind":fitz.LINK_URI, "from":fitz.Rect(110, 55, 168, 74),
                                "uri":"https://example.com"})
            doc.save(path)
        self.window._open_reader(path)
        self.settle()
        view = self.window.reader_view
        sheet = view.lbl_left_page
        self.assertEqual(len(sheet.links), 1)
        location = QPoint(round(56*sheet.zoom), round(66*sheet.zoom))
        QTest.mouseClick(sheet, Qt.LeftButton, pos=location)
        self.assertTrue(view.footnote.isVisible())
        self.assertIn("Explanatory", view.footnote.body.toPlainText())
        self.assertEqual(view.current_page, 0)
        view.footnote.go.click()
        self.settle()
        self.assertEqual(view.current_page, 1)
        view.return_to_previous_location()
        self.settle()
        self.assertEqual(view.current_page, 0)
        self.assertFalse(sheet.destination_mark.isVisible())

    def settle(self):
        for _ in range(3):
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            QTest.qWait(35)

    def test_stats_periods_and_interactive_charts(self):
        w = self.window
        w.settings.log_reading_activity("x.pdf", "digital", 4, 800)
        w._open_stats()
        view = w.stats_view
        for key in view.PERIODS:
            view.period.buttons[key].click()
            self.app.processEvents()
            # The scroll viewport can defer off-screen paint events.
            self.assertFalse(view.calendar.grab().isNull())
            self.assertTrue(view.calendar.cells)
            self.assertEqual(len(view.calendar.cells), (view.calendar.end - view.calendar.start).days + 1)
            self.assertEqual(view.kpi_cards[1].lbl_value.text(), "4")
            for measure in ("pages", "finished", "seconds"):
                view.metrics.buttons[measure].click()
                self.assertEqual(view.chart.measure, measure)
                self.assertFalse(view.chart.grab().isNull())
        self.assertEqual(view.calendar._at(view.calendar.cells[-1][0].center()), date.today())
