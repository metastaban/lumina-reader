import os
import sys
import subprocess
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QDialog, QCheckBox, QSpinBox, QMessageBox, QMenu, QProgressBar, QCalendarWidget, QFileDialog
)
from PySide6.QtGui import QCursor, QAction, QColor, QDesktopServices, QFontMetrics
from PySide6.QtCore import Qt, Signal, QDate, QPoint, QUrl
from ui.theme import ink, set_style, set_icon_label
from config.i18n import t
from config.text_search import search_key, sort_key
from config.archive_io import (
    export_archive_rows,
    read_raw_spreadsheet,
    commit_import_rows,
)
from ui.components import load_svg_icon, ModernComboBox, SegmentedControl, RemoveBookDialog
from config.formats import book_format
from services.pdf_metadata import PdfMetadataError
from ui.book_card import BookCard
from ui.import_preview_dialog import ImportPreviewDialog


class _NumericSortItem(QTableWidgetItem):
    """Table item with a numeric or custom sorting key."""

    def __init__(self, text: str = "", sort_key=0):
        super().__init__(text)
        self._sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, _NumericSortItem):
            try:
                return self._sort_key < other._sort_key
            except TypeError:
                return str(self._sort_key) < str(other._sort_key)
        return super().__lt__(other)


class _DateCalendarPopup(QFrame):
    """Date picker that prevents selecting a future completion date."""
    date_picked = Signal(QDate)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        set_style(self, """
            QFrame {
                background-color: #141722;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 10px;
            }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        self.cal = QCalendarWidget()
        self.cal.setGridVisible(False)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.cal.setMinimumDate(QDate(1900, 1, 1))
        self.cal.setMaximumDate(QDate.currentDate())
        set_style(self.cal, """
            QCalendarWidget QWidget {
                background-color: #141722;
                color: #E4E6EB;
            }
            QCalendarWidget QWidget#qt_calendar_navigationbar {
                background-color: #0E1017;
                border-radius: 6px;
                padding: 4px;
            }
            QCalendarWidget QToolButton {
                color: #F8FAFC;
                font-weight: 600;
                font-size: 12px;
                background: transparent;
                border-radius: 5px;
                padding: 4px 8px;
            }
            QCalendarWidget QToolButton:hover {
                background-color: rgba(59, 130, 246, 0.22);
            }
            QCalendarWidget QAbstractItemView:enabled {
                background-color: #141722;
                color: #E4E6EB;
                selection-background-color: #2563EB;
                selection-color: #FFFFFF;
                outline: 0;
            }
            QCalendarWidget QAbstractItemView:disabled {
                color: #3F3F46;
            }
        """)
        self.cal.clicked.connect(self._on_date_clicked)
        lay.addWidget(self.cal)

    def set_initial_date(self, qdate: QDate):
        today = QDate.currentDate()
        self.cal.setMaximumDate(today)
        if qdate.isValid() and qdate <= today:
            self.cal.setSelectedDate(qdate)
        else:
            self.cal.setSelectedDate(today)

    def _on_date_clicked(self, qdate: QDate):
        if qdate.isValid() and qdate <= QDate.currentDate():
            self.date_picked.emit(qdate)
            self.hide()


class ArchiveBookDialog(QDialog):
    """Edit a physical book or the archive information of a digital book."""

    def __init__(self, settings, mode: str = "add_physical", book_data: dict = None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.mode = mode  # "add_physical" | "edit_physical" | "edit_digital"
        self.book_data = book_data or {}
        self._validated_payload = {}

        if mode == "add_physical":
            win_title = t("archive.dialog.add_title")
        elif mode == "edit_physical":
            win_title = t("archive.dialog.edit_physical_title")
        else:
            win_title = t("archive.dialog.edit_digital_title")

        self.setWindowTitle(win_title)
        self.setFixedWidth(500)
        self.setObjectName("StyledDialog")

        self._cal_popup = _DateCalendarPopup(self)
        self._cal_popup.date_picked.connect(self._on_calendar_date_picked)

        self._build_ui(win_title)
        self._populate_initial()

    def _build_ui(self, win_title: str):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(13)

        # Header row
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        lbl_ico = QLabel()
        lbl_ico.setFixedSize(32, 32)
        lbl_ico.setAlignment(Qt.AlignCenter)
        set_style(lbl_ico,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.25); border-radius: 8px;"
        )
        ico_name = "book-open" if self.mode != "edit_digital" else "edit"
        set_icon_label(lbl_ico, load_svg_icon(ico_name, "#60A5FA", 16), 16)

        lbl_hdr = QLabel(win_title)
        set_style(lbl_hdr, "font-size: 16.5px; font-weight: 700; color: #FAFAFA;")
        hdr_row.addWidget(lbl_ico)
        hdr_row.addWidget(lbl_hdr)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        label_css = "font-size: 12px; font-weight: 600; color: #D4D4D8;"
        spin_css = """
            QSpinBox {
                background-color: #12141C;
                color: #F4F4F5;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 12.5px;
                font-weight: 600;
            }
            QSpinBox:focus {
                border: 1px solid #3B82F6;
            }
            QSpinBox:disabled {
                color: #52525B;
                background-color: #0D0F15;
            }
        """

        # 1. Title
        lbl_title = QLabel(t("archive.dialog.field.title"))
        set_style(lbl_title, label_css)
        self.inp_title = QLineEdit()
        self.inp_title.setObjectName("SearchInput")
        self.inp_title.setPlaceholderText(t("archive.dialog.field.title_ph"))
        layout.addWidget(lbl_title)
        layout.addWidget(self.inp_title)

        # 2. Author and publisher
        row_ap = QHBoxLayout()
        row_ap.setSpacing(12)

        col_author = QVBoxLayout()
        col_author.setSpacing(5)
        lbl_author = QLabel(t("archive.dialog.field.author"))
        set_style(lbl_author, label_css)
        self.inp_author = QLineEdit()
        self.inp_author.setObjectName("SearchInput")
        self.inp_author.setPlaceholderText(t("archive.dialog.field.author_ph"))
        col_author.addWidget(lbl_author)
        col_author.addWidget(self.inp_author)

        col_pub = QVBoxLayout()
        col_pub.setSpacing(5)
        lbl_pub = QLabel(t("archive.dialog.field.publisher"))
        set_style(lbl_pub, label_css)
        self.inp_publisher = QLineEdit()
        self.inp_publisher.setObjectName("SearchInput")
        self.inp_publisher.setPlaceholderText(t("archive.dialog.field.publisher_ph"))
        col_pub.addWidget(lbl_pub)
        col_pub.addWidget(self.inp_publisher)

        row_ap.addLayout(col_author, 1)
        row_ap.addLayout(col_pub, 1)
        layout.addLayout(row_ap)

        # 3. Reading status control
        lbl_status = QLabel(t("archive.dialog.field.status"))
        set_style(lbl_status, label_css)
        self.seg_status = SegmentedControl([
            ("unread", t("archive.status.unread")),
            ("reading", t("archive.status.reading")),
            ("completed", t("archive.status.completed")),
        ])
        self.seg_status.set_value("unread")
        self.seg_status.changed.connect(self._on_status_changed)
        layout.addWidget(lbl_status)
        layout.addWidget(self.seg_status)

        # 4. Current and total pages
        row_pages = QHBoxLayout()
        row_pages.setSpacing(12)

        col_cur = QVBoxLayout()
        col_cur.setSpacing(5)
        lbl_cur = QLabel(t("archive.dialog.field.current_page"))
        set_style(lbl_cur, label_css)
        self.spn_current = QSpinBox()
        self.spn_current.setRange(0, 50000)
        set_style(self.spn_current, spin_css)
        self.spn_current.valueChanged.connect(self._on_current_page_edited)
        col_cur.addWidget(lbl_cur)
        col_cur.addWidget(self.spn_current)

        col_tot = QVBoxLayout()
        col_tot.setSpacing(5)
        lbl_tot = QLabel(t("archive.dialog.field.total_pages"))
        set_style(lbl_tot, label_css)
        self.spn_total = QSpinBox()
        self.spn_total.setRange(1, 50000)
        self.spn_total.setValue(300)
        set_style(self.spn_total, spin_css)
        if self.mode == "edit_digital":
            self.spn_total.setEnabled(False)
        self.spn_total.valueChanged.connect(self._on_total_pages_edited)
        col_tot.addWidget(lbl_tot)
        col_tot.addWidget(self.spn_total)

        row_pages.addLayout(col_cur, 1)
        row_pages.addLayout(col_tot, 1)
        layout.addLayout(row_pages)

        # 5. Choose or create a reading list.
        lbl_rlist = QLabel(t("archive.dialog.field.reading_list"))
        set_style(lbl_rlist, label_css)
        layout.addWidget(lbl_rlist)

        row_rlist = QHBoxLayout()
        row_rlist.setSpacing(8)
        self.inp_reading_list = QLineEdit()
        self.inp_reading_list.setObjectName("SearchInput")
        self.inp_reading_list.setPlaceholderText(t("archive.dialog.field.reading_list_ph"))

        self.cmb_presets = ModernComboBox()
        self.cmb_presets.setFixedWidth(165)
        rlists = self.settings.get_reading_lists()
        self.cmb_presets.addItem("—", "")
        for rl in rlists:
            self.cmb_presets.addItem(rl, rl)
        self.cmb_presets.currentIndexChanged.connect(self._on_preset_list_picked)

        row_rlist.addWidget(self.inp_reading_list, 1)
        row_rlist.addWidget(self.cmb_presets)
        layout.addLayout(row_rlist)

        # 6. Completion date: text, calendar, or today
        lbl_fdate = QLabel(t("archive.dialog.field.finished_date"))
        set_style(lbl_fdate, label_css)
        layout.addWidget(lbl_fdate)

        row_date = QHBoxLayout()
        row_date.setSpacing(8)
        self.inp_finished_date = QLineEdit()
        self.inp_finished_date.setObjectName("SearchInput")
        self.inp_finished_date.setMaxLength(10)
        self.inp_finished_date.setPlaceholderText(t("archive.dialog.field.finished_date_ph"))
        self.inp_finished_date.textChanged.connect(lambda _: self.lbl_err.hide())

        self.btn_calendar = QPushButton()
        self.btn_calendar.setIcon(load_svg_icon("clock", "#60A5FA", 15))
        self.btn_calendar.setObjectName("GhostBtn")
        self.btn_calendar.setFixedSize(36, 34)
        self.btn_calendar.setToolTip(t("archive.dialog.calendar_tip"))
        self.btn_calendar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_calendar.clicked.connect(self._open_calendar_popup)

        btn_today = QPushButton(t("archive.dialog.today_btn"))
        btn_today.setObjectName("GhostBtn")
        btn_today.setCursor(QCursor(Qt.PointingHandCursor))
        btn_today.clicked.connect(self._set_today_date)

        row_date.addWidget(self.inp_finished_date, 1)
        row_date.addWidget(self.btn_calendar)
        row_date.addWidget(btn_today)
        layout.addLayout(row_date)

        self.write_pdf = QCheckBox(t("archive.pdf.write"), self)
        is_pdf = self.mode == "edit_digital" and book_format(self.book_data.get("file_path")) == "pdf"
        self.write_pdf.setVisible(is_pdf)
        self.write_pdf.setChecked(is_pdf)
        self.write_pdf.setToolTip(t("archive.pdf.tip"))
        layout.addWidget(self.write_pdf)

        self.lbl_err = QLabel("")
        self.lbl_err.setWordWrap(True)
        set_style(self.lbl_err, "color: #F87171; font-size: 12px; font-weight: 500;")
        self.lbl_err.hide()
        layout.addWidget(self.lbl_err)

        # Footer actions
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(t("dialog.save"))
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(QCursor(Qt.PointingHandCursor))
        btn_save.clicked.connect(self._validate_and_accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addSpacing(4)
        layout.addLayout(btn_row)

    def _set_today_date(self):
        self.inp_finished_date.setText(self.settings.today_display_str())
        self.lbl_err.hide()

    def _open_calendar_popup(self):
        parsed = self.settings.parse_display_date(self.inp_finished_date.text())
        if parsed is not None:
            q_init = QDate(parsed.year, parsed.month, parsed.day)
        else:
            q_init = QDate.currentDate()
        self._cal_popup.set_initial_date(q_init)
        self._cal_popup.adjustSize()

        global_pos = self.btn_calendar.mapToGlobal(QPoint(0, self.btn_calendar.height() + 4))
        self._cal_popup.move(
            max(12, global_pos.x() - self._cal_popup.width() + self.btn_calendar.width()),
            global_pos.y()
        )
        self._cal_popup.show()
        self._cal_popup.raise_()

    def _on_calendar_date_picked(self, qdate: QDate):
        self.inp_finished_date.setText(qdate.toString("dd.MM.yyyy"))
        self.lbl_err.hide()

    def _populate_initial(self):
        rlists = self.settings.get_reading_lists()
        default_rl = rlists[0] if (self.mode == "add_physical" and rlists) else ""

        if not self.book_data:
            self.inp_reading_list.setText(default_rl)
            idx = self.cmb_presets.findData(default_rl)
            if idx >= 0:
                self.cmb_presets.blockSignals(True)
                self.cmb_presets.setCurrentIndex(idx)
                self.cmb_presets.blockSignals(False)
            self.inp_title.setFocus()
            return

        self.inp_title.setText(self.book_data.get("title", ""))
        self.inp_author.setText(self.book_data.get("author", ""))
        self.inp_publisher.setText(self.book_data.get("publisher", ""))

        tot = max(1, int(self.book_data.get("total_pages", 300)))
        cur = max(0, min(tot, int(self.book_data.get("current_page", 0))))
        st = self.book_data.get("status", "unread")

        self.spn_total.blockSignals(True)
        self.spn_current.blockSignals(True)
        self.spn_total.setValue(tot)
        self.spn_current.setMaximum(tot)
        self.spn_current.setValue(cur)
        self.spn_total.blockSignals(False)
        self.spn_current.blockSignals(False)

        self.seg_status.set_value(st)
        rl_val = self.book_data.get("reading_list", "")
        self.inp_reading_list.setText(rl_val)
        idx = self.cmb_presets.findData(rl_val)
        if idx >= 0:
            self.cmb_presets.blockSignals(True)
            self.cmb_presets.setCurrentIndex(idx)
            self.cmb_presets.blockSignals(False)

        self.inp_finished_date.setText(self.book_data.get("finished_date", ""))

    def _on_preset_list_picked(self):
        val = self.cmb_presets.currentData()
        if val:
            self.inp_reading_list.setText(val)

    def _on_status_changed(self, status_key: str):
        tot = self.spn_total.value()
        self.spn_current.blockSignals(True)
        if status_key == "unread":
            self.spn_current.setValue(0)
        elif status_key == "completed":
            self.spn_current.setValue(tot)
            if not self.inp_finished_date.text().strip():
                self.inp_finished_date.setText(self.settings.today_display_str())
        elif status_key == "reading":
            if self.spn_current.value() == 0 or self.spn_current.value() >= tot:
                self.spn_current.setValue(min(1, tot))
        self.spn_current.blockSignals(False)

    def _on_total_pages_edited(self, new_tot: int):
        self.spn_current.setMaximum(max(1, new_tot))
        if self.seg_status.buttons["completed"].isChecked():
            self.spn_current.blockSignals(True)
            self.spn_current.setValue(new_tot)
            self.spn_current.blockSignals(False)

    def _on_current_page_edited(self, cur_val: int):
        tot = self.spn_total.value()
        if cur_val <= 0:
            self.seg_status.set_value("unread")
        elif cur_val >= tot and tot > 1:
            self.seg_status.set_value("completed")
            if not self.inp_finished_date.text().strip():
                self.inp_finished_date.setText(self.settings.today_display_str())
        else:
            self.seg_status.set_value("reading")

    def _current_status_value(self) -> str:
        for k, btn in self.seg_status.buttons.items():
            if btn.isChecked():
                return k
        return "unread"

    def _show_error(self, msg: str, focus_widget=None):
        self.lbl_err.setText(msg)
        self.lbl_err.show()
        self.adjustSize()
        if focus_widget is not None:
            focus_widget.setFocus()

    def _validate_and_accept(self):
        if not self.inp_title.text().strip():
            self._show_error(t("archive.dialog.err_title_required"), self.inp_title)
            return

        is_ok, err_code, norm_date = self.settings.validate_finished_date(
            self.inp_finished_date.text()
        )
        if not is_ok:
            err_key = (
                "archive.dialog.err_date_future"
                if err_code == "future"
                else "archive.dialog.err_date_invalid"
            )
            self._show_error(t(err_key), self.inp_finished_date)
            return

        self._validated_payload = {
            "title": self.inp_title.text().strip(),
            "author": self.inp_author.text().strip(),
            "publisher": self.inp_publisher.text().strip(),
            "status": self._current_status_value(),
            "current_page": int(self.spn_current.value()),
            "total_pages": int(self.spn_total.value()),
            "reading_list": self.inp_reading_list.text().strip(),
            "finished_date": norm_date,
        }
        if self.mode == "edit_digital":
            payload = dict(self._validated_payload)
            payload["current_page_1based"] = payload.pop("current_page")
            payload["total_pages"] = self.book_data["total_pages"]
            try:
                self.settings.update_digital_book_archive_meta(
                    file_path=self.book_data["file_path"], write_pdf=self.write_pdf.isChecked(), **payload
                )
            except PdfMetadataError as exc:
                self._show_error(t("archive.pdf." + exc.reason))
                return
            except OSError:
                self._show_error(t("archive.pdf.catalog_error"))
                return
        self.accept()

    def get_payload(self) -> dict:
        if self._validated_payload:
            return dict(self._validated_payload)
        return {
            "title": self.inp_title.text().strip(),
            "author": self.inp_author.text().strip(),
            "publisher": self.inp_publisher.text().strip(),
            "status": self._current_status_value(),
            "current_page": int(self.spn_current.value()),
            "total_pages": int(self.spn_total.value()),
            "reading_list": self.inp_reading_list.text().strip(),
            "finished_date": self.inp_finished_date.text().strip(),
        }


class ArchiveView(QWidget):
    """Unified table for digital and physical books."""
    back_to_library = Signal()
    open_stats_requested = Signal()
    open_book_requested = Signal(str)
    archive_modified = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._all_rows = []
        self._filtered_rows = []
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Primary navigation
        self.btn_import = QPushButton(f" {t('archive.btn.import')}")
        self.btn_import.setIcon(load_svg_icon("folder-plus", "#60A5FA", 14))
        self.btn_import.setObjectName("GhostBtn")
        self.btn_import.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_import.clicked.connect(self._on_import_clicked)

        self.btn_export = QPushButton(f" {t('archive.btn.export')}")
        self.btn_export.setIcon(load_svg_icon("external-link", "#E4E6EB", 14))
        self.btn_export.setObjectName("GhostBtn")
        self.btn_export.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_export.clicked.connect(self._on_export_clicked)

        self.btn_add_physical = QPushButton(f" {t('archive.add_physical')}")
        self.btn_add_physical.setIcon(load_svg_icon("plus", "#FFFFFF", 15))
        self.btn_add_physical.setObjectName("PrimaryBtn")
        self.btn_add_physical.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_add_physical.clicked.connect(self._on_add_physical_clicked)


        # Main content
        body = QWidget()
        set_style(body, "background: transparent;")
        b_layout = QVBoxLayout(body)
        b_layout.setContentsMargins(32, 24, 32, 28)
        b_layout.setSpacing(18)

        # Heading and summary count
        hdr_row = QHBoxLayout()
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(3)

        self.lbl_title = QLabel(t("archive.title"))
        self.lbl_title.setObjectName("EditorialTitle")
        self.lbl_subtitle = QLabel(t("archive.subtitle"))
        self.lbl_subtitle.setObjectName("PageDescription")
        self.lbl_subtitle.setWordWrap(True)

        hdr_col.addWidget(self.lbl_title)
        hdr_col.addWidget(self.lbl_subtitle)

        self.lbl_summary = QLabel("")
        set_style(self.lbl_summary,
            "background-color: #12141C; color: #94A3B8; "
            "border: 1px solid rgba(255, 255, 255, 0.06); "
            "border-radius: 8px; padding: 6px 12px; font-size: 12px; font-weight: 600;"
        )

        hdr_row.addLayout(hdr_col)
        hdr_row.addStretch()
        for action in (self.btn_import, self.btn_export, self.btn_add_physical):
            hdr_row.addWidget(action, 0, Qt.AlignVCenter)
        b_layout.addLayout(hdr_row)

        # Filter bar
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("SearchInput")
        self.search_input.setPlaceholderText(t("archive.search_placeholder"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(165)
        search_act = QAction(load_svg_icon("search", "#64748B", 14), "", self.search_input)
        self.search_input.addAction(search_act, QLineEdit.LeadingPosition)
        self.search_input.textChanged.connect(self._apply_filters)

        self.seg_type = SegmentedControl([
            ("all", t("archive.filter.type_all")),
            ("pdf", "PDF"), ("epub", "EPUB"),
            ("physical", t("archive.filter.type_physical")),
        ])
        self.seg_type.set_value("all")
        self.seg_type.changed.connect(lambda _: self._apply_filters())

        self.cmb_status = ModernComboBox()
        self.cmb_status.setMinimumWidth(124)
        self._populate_status_combo()
        self.cmb_status.currentIndexChanged.connect(self._apply_filters)

        self.cmb_list = ModernComboBox()
        self.cmb_list.setMinimumWidth(134)
        self._populate_reading_list_combo()
        self.cmb_list.currentIndexChanged.connect(self._apply_filters)

        filter_row.addWidget(self.search_input, 1)
        filter_row.addWidget(self.cmb_status)
        filter_row.addWidget(self.cmb_list)
        self.btn_clear_filters = QPushButton(t("archive.clear_filters"))
        self.btn_clear_filters.clicked.connect(self._clear_filters)
        filter_row.addWidget(self.btn_clear_filters)
        b_layout.addLayout(filter_row)
        summary_row = QHBoxLayout()
        summary_row.addWidget(self.seg_type)
        summary_row.addStretch()
        summary_row.addWidget(self.lbl_summary)
        self.btn_columns = QPushButton(t("archive.columns"))
        self.btn_columns.setIcon(load_svg_icon("columns"))
        self.columns_menu = QMenu(self.btn_columns)
        self.columns_menu.aboutToShow.connect(self._build_columns_menu)
        self.btn_columns.setMenu(self.columns_menu)
        summary_row.addWidget(self.btn_columns)
        b_layout.addLayout(summary_row)

        # Table container
        table_card = QFrame()
        table_card.setObjectName("SettingsCard")
        tc_layout = QVBoxLayout(table_card)
        tc_layout.setContentsMargins(1, 1, 1, 1)
        tc_layout.setSpacing(0)

        self.table = QTableWidget(0, 8)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.StrongFocus)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSortingEnabled(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        set_style(self.table, """
            QTableWidget {
                background-color: #0E1017;
                color: #E4E6EB;
                border: none;
                border-radius: 11px;
                font-size: 12.5px;
            }
            QTableWidget::item {
                padding: 6px 12px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.04);
            }
            QTableWidget::item:selected {
                background-color: rgba(59, 130, 246, 0.14);
                color: #F8FAFC;
            }
            QHeaderView::section {
                background-color: #131620;
                color: #94A3B8;
                font-size: 11.5px;
                font-weight: 700;
                letter-spacing: 0.4px;
                padding: 10px 12px;
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            }
            QHeaderView::section:hover {
                color: #E2E8F0;
                background-color: #171B27;
            }
        """)

        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)            # Title
        header.setSectionResizeMode(1, QHeaderView.Interactive)        # Author
        header.setSectionResizeMode(2, QHeaderView.Interactive)        # Publisher
        header.setSectionResizeMode(3, QHeaderView.Fixed)              # Status
        header.setSectionResizeMode(4, QHeaderView.Fixed)              # Progress
        header.setSectionResizeMode(5, QHeaderView.Fixed)              # Total pages
        header.setSectionResizeMode(6, QHeaderView.Interactive)        # Reading list
        header.setSectionResizeMode(7, QHeaderView.Fixed)              # Completion date

        self.table.setColumnWidth(1, 150)
        self.table.setColumnWidth(2, 160)
        self.table.setColumnWidth(3, 132)
        self.table.setColumnWidth(4, 130)
        self.table.setColumnWidth(5, 112)
        self.table.setColumnWidth(6, 175)
        self.table.setColumnWidth(7, 122)
        for column in self.settings.get("archive_hidden_columns", [2, 5, 6]):
            if isinstance(column, int) and column in (1, 2, 4, 5, 6, 7):
                self.table.hideColumn(column)

        self._update_column_headers()

        self.lbl_empty = QLabel(t("archive.empty"))
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        set_style(self.lbl_empty, "color: #64748B; font-size: 13px; padding: 48px 24px;")
        self.lbl_empty.hide()

        tc_layout.addWidget(self.table, 1)
        tc_layout.addWidget(self.lbl_empty)
        b_layout.addWidget(table_card, 1)

        root.addWidget(body, 1)

    def _populate_status_combo(self):
        prev = self.cmb_status.currentData()
        self.cmb_status.blockSignals(True)
        self.cmb_status.clear()
        self.cmb_status.addItem(t("archive.filter.status_all"), "all")
        self.cmb_status.addItem(t("archive.status.reading"), "reading")
        self.cmb_status.addItem(t("archive.status.unread"), "unread")
        self.cmb_status.addItem(t("archive.status.completed"), "completed")
        idx = self.cmb_status.findData(prev if prev else "all")
        self.cmb_status.setCurrentIndex(max(0, idx))
        self.cmb_status.blockSignals(False)

    def _populate_reading_list_combo(self):
        prev = self.cmb_list.currentData()
        self.cmb_list.blockSignals(True)
        self.cmb_list.clear()
        self.cmb_list.addItem(t("archive.filter.list_all"), "all")
        for rl in self.settings.get_reading_lists():
            self.cmb_list.addItem(rl, rl)
        idx = self.cmb_list.findData(prev if prev else "all")
        self.cmb_list.setCurrentIndex(max(0, idx))
        self.cmb_list.blockSignals(False)

    def _update_column_headers(self):
        self.table.setHorizontalHeaderLabels([
            t("archive.col.title"),
            t("archive.col.author"),
            t("archive.col.publisher"),
            t("archive.col.status"),
            t("archive.col.progress"),
            t("archive.col.total_pages"),
            t("archive.col.reading_list"),
            t("archive.col.finished_date"),
        ])
        header = self.table.horizontalHeader()
        for column in (3, 4, 5, 7):
            item = self.table.horizontalHeaderItem(column)
            width = QFontMetrics(header.font()).horizontalAdvance(item.text()) + 42
            if column == 3:
                status_width = max(QFontMetrics(self.table.font()).horizontalAdvance(t(f"archive.status.{status}"))
                                   for status in ("completed", "reading", "unread"))
                width = max(width, status_width + 35, 130)
            header.resizeSection(column, max(self.table.columnWidth(column), width))

    # =========================================================================
    # Collect data and populate the table.
    # =========================================================================
    def refresh_data(self):
        self._populate_reading_list_combo()
        rows = []

        # 1. All digital books
        digital_books = self.settings.get_books_for_library("all")
        for meta in digital_books:
            fp = meta.get("file_path", "")
            if not fp:
                continue
            st = self.settings.get_book_state(fp)
            res_title, res_author = BookCard._resolve_title_author(meta)
            title = (st.get("title") or res_title or os.path.basename(fp)).strip()
            author = (st.get("author") or res_author or "").strip()
            publisher = (st.get("publisher") or meta.get("publisher") or "").strip()
            total = max(1, int(meta.get("total_pages") or st.get("total_pages") or 1))
            page_0b = int(st.get("page", 0))
            override = st.get("status_override", "")

            if override == "completed" or (page_0b >= total - 1 and total > 1):
                status = "completed"
                cur_page = total
                percent = 100
            elif override == "unread" or (page_0b <= 0 and override != "reading"):
                status = "unread"
                cur_page = 0
                percent = 0
            else:
                status = "reading"
                cur_page = min(total, page_0b + 1)
                percent = max(1, min(99, int((cur_page / total) * 100)))

            rows.append({
                "book_type": "digital",
                "format": book_format(fp),
                "id": fp,
                "file_path": fp,
                "title": title,
                "author": author,
                "publisher": publisher,
                "status": status,
                "current_page": cur_page,
                "total_pages": total,
                "percent": percent,
                "reading_list": (st.get("reading_list") or "").strip(),
                "finished_date": (st.get("finished_date") or "").strip(),
                "sort_ts": float(st.get("last_opened", 0)),
            })

        # 2. Manually added physical books
        for pb in self.settings.get_physical_books():
            bid = pb.get("id", "")
            total = max(1, int(pb.get("total_pages", 1)))
            cur = max(0, min(total, int(pb.get("current_page", 0))))
            status = pb.get("status", "unread")
            if status == "completed":
                cur = total
                percent = 100
            elif status == "unread" or cur <= 0:
                status = "unread"
                cur = 0
                percent = 0
            else:
                percent = max(1, min(99, int((cur / total) * 100)))

            rows.append({
                "book_type": "physical",
                "id": bid,
                "file_path": "",
                "title": (pb.get("title") or "").strip(),
                "author": (pb.get("author") or "").strip(),
                "publisher": (pb.get("publisher") or "").strip(),
                "status": status,
                "current_page": cur,
                "total_pages": total,
                "percent": percent,
                "reading_list": (pb.get("reading_list") or "").strip(),
                "finished_date": (pb.get("finished_date") or "").strip(),
                "sort_ts": float(pb.get("updated_at") or pb.get("created_at") or 0),
            })

        rows.sort(key=lambda r: (-r["sort_ts"], sort_key(r["title"])))
        self._all_rows = rows
        self._apply_filters()

    def _clear_filters(self):
        self.search_input.clear()
        self.seg_type.set_value("all")
        self.cmb_status.setCurrentIndex(0)
        self.cmb_list.setCurrentIndex(0)
        self._apply_filters()

    def _build_columns_menu(self):
        self.columns_menu.clear()
        for column in (1, 2, 4, 5, 6, 7):
            action = self.columns_menu.addAction(self.table.horizontalHeaderItem(column).text())
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(column))
            action.toggled.connect(lambda visible, index=column: self._set_column_visible(index, visible))

    def _set_column_visible(self, column, visible):
        self.table.setColumnHidden(column, not visible)
        if visible:
            self._update_column_headers()
        self.settings.set("archive_hidden_columns", [
            index for index in range(self.table.columnCount()) if self.table.isColumnHidden(index)
        ])

    def _selected_type_filter(self) -> str:
        for k, btn in self.seg_type.buttons.items():
            if btn.isChecked():
                return k
        return "all"

    def _apply_filters(self):
        q = search_key(self.search_input.text().strip())
        t_filter = self._selected_type_filter()
        s_filter = self.cmb_status.currentData() or "all"
        l_filter = self.cmb_list.currentData() or "all"

        filtered = []
        for r in self._all_rows:
            if t_filter != "all" and r.get("format", r["book_type"]) != t_filter:
                continue
            if s_filter != "all" and r["status"] != s_filter:
                continue
            if l_filter != "all" and r["reading_list"] != l_filter:
                continue
            if q:
                haystack = search_key(
                    f"{r['title']} {r['author']} {r['publisher']} {r['reading_list']}"
                )
                if q not in haystack:
                    continue
            filtered.append(r)

        self._filtered_rows = filtered
        dig_count = sum(1 for r in self._all_rows if r["book_type"] == "digital")
        phy_count = sum(1 for r in self._all_rows if r["book_type"] == "physical")
        self.lbl_summary.setText(
            t("archive.summary_counts", shown=len(filtered), digital=dig_count, physical=phy_count)
        )
        self._populate_table(filtered)

    def _make_title_cell_widget(self, row_data: dict) -> QWidget:
        w = QWidget()
        set_style(w, "background: transparent;")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(9)

        fmt = row_data.get("format", "physical")
        badge = QLabel(fmt.upper() if fmt != "physical" else t("archive.badge.physical"))
        badge.setAlignment(Qt.AlignCenter)
        if fmt != "physical":
            color = "#047857" if fmt == "epub" else "#B42332"
            set_style(badge,
                f"background-color: {color}; color: white; border-radius: 5px; "
                "padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )
        else:
            set_style(badge,
                "background-color: rgba(245, 158, 11, 0.15); color: #FBBF24; "
                "border: 1px solid rgba(245, 158, 11, 0.32); border-radius: 5px; "
                "padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )

        lbl_t = QLabel(row_data["title"])
        set_style(lbl_t, "color: #F4F4F5; font-size: 13px; font-weight: 600;")
        lbl_t.setToolTip(row_data["title"])

        lay.addWidget(badge, 0, Qt.AlignVCenter)
        lay.addWidget(lbl_t, 1, Qt.AlignVCenter)
        return w

    def _make_status_cell_widget(self, status: str) -> QWidget:
        w = QWidget()
        set_style(w, "background: transparent;")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(5, 0, 5, 0)

        pill = QLabel()
        pill.setAlignment(Qt.AlignCenter)
        pill.setText(t(f"archive.status.{status}"))
        pill.setToolTip(pill.text())
        if status == "completed":
            set_style(pill,
                "background-color: rgba(16, 185, 129, 0.14); color: #34D399; "
                "border: 1px solid rgba(16, 185, 129, 0.28); border-radius: 6px; "
                "padding: 3px 9px; font-size: 11px; font-weight: 600;"
            )
        elif status == "reading":
            set_style(pill,
                "background-color: rgba(59, 130, 246, 0.15); color: #60A5FA; "
                "border: 1px solid rgba(59, 130, 246, 0.30); border-radius: 6px; "
                "padding: 3px 9px; font-size: 11px; font-weight: 600;"
            )
        else:
            set_style(pill,
                "background-color: rgba(255, 255, 255, 0.04); color: #94A3B8; "
                "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; "
                "padding: 3px 9px; font-size: 11px; font-weight: 500;"
            )

        lay.addWidget(pill, 0, Qt.AlignLeft | Qt.AlignVCenter)
        lay.addStretch()
        return w

    def _make_progress_cell_widget(self, cur: int, pct: int) -> QWidget:
        w = QWidget()
        set_style(w, "background: transparent;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 7, 12, 7)
        lay.setSpacing(4)

        lbl = QLabel(t("archive.progress_fmt", current=cur, percent=pct))
        set_style(lbl, "color: #CBD5E1; font-size: 11.5px; font-weight: 600;")

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(pct)
        bar.setTextVisible(False)
        bar.setFixedHeight(4)
        chunk_col = "#34D399" if pct >= 100 else "#3B82F6"
        set_style(bar, f"""
            QProgressBar {{
                background-color: rgba(255, 255, 255, 0.07);
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {chunk_col};
                border-radius: 2px;
            }}
        """)

        lay.addWidget(lbl)
        lay.addWidget(bar)
        return w

    @staticmethod
    def _parse_date_sort_key(date_str: str) -> tuple:
        cleaned = (date_str or "").strip()
        parts = cleaned.replace("/", ".").replace("-", ".").split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
            if d > 1900:
                return (1, d, m, y)
            return (1, y, m, d)
        return (0, 0, 0, 0)

    def _populate_table(self, rows: list):
        self.table.setSortingEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(rows))

        has_rows = len(rows) > 0
        self.table.setVisible(has_rows)
        self.lbl_empty.setVisible(not has_rows)

        status_order = {"reading": 2, "completed": 3, "unread": 1}

        for r_idx, r in enumerate(rows):
            # 0: Title and format badge
            it_title = _NumericSortItem("", sort_key(r["title"]))
            it_title.setData(Qt.UserRole, r)
            self.table.setItem(r_idx, 0, it_title)
            self.table.setCellWidget(r_idx, 0, self._make_title_cell_widget(r))

            # 1: Yazar
            author_txt = r["author"] or "—"
            it_author = _NumericSortItem(author_txt, (not r["author"], sort_key(r["author"])))
            it_author.setForeground(ink("#CBD5E1" if r["author"] else "#52525B"))
            self.table.setItem(r_idx, 1, it_author)

            # 2: Publisher
            pub_txt = r["publisher"] or "—"
            it_pub = _NumericSortItem(pub_txt, (not r["publisher"], sort_key(r["publisher"])))
            it_pub.setForeground(ink("#CBD5E1" if r["publisher"] else "#52525B"))
            self.table.setItem(r_idx, 2, it_pub)

            # 3: Status
            it_status = _NumericSortItem("", status_order.get(r["status"], 0))
            self.table.setItem(r_idx, 3, it_status)
            self.table.setCellWidget(r_idx, 3, self._make_status_cell_widget(r["status"]))

            # 4: Progress
            it_prog = _NumericSortItem("", (r["percent"], r["current_page"]))
            self.table.setItem(r_idx, 4, it_prog)
            self.table.setCellWidget(r_idx, 4, self._make_progress_cell_widget(r["current_page"], r["percent"]))

            # 5: Total pages
            it_total = _NumericSortItem(str(r["total_pages"]), r["total_pages"])
            it_total.setTextAlignment(Qt.AlignCenter)
            it_total.setForeground(ink("#E2E8F0"))
            self.table.setItem(r_idx, 5, it_total)

            # 6: Reading list
            rl_txt = r["reading_list"] or "—"
            it_rl = _NumericSortItem(rl_txt, (not r["reading_list"], sort_key(r["reading_list"])))
            it_rl.setForeground(ink("#93C5FD" if r["reading_list"] else "#52525B"))
            self.table.setItem(r_idx, 6, it_rl)

            # 7: Bitirme Tarihi
            fd_txt = r["finished_date"] or "—"
            it_fd = _NumericSortItem(fd_txt, self._parse_date_sort_key(r["finished_date"]))
            it_fd.setTextAlignment(Qt.AlignCenter)
            it_fd.setForeground(ink("#34D399" if r["finished_date"] else "#52525B"))
            self.table.setItem(r_idx, 7, it_fd)

        self.table.setSortingEnabled(True)

    # =========================================================================
    # Add, edit, and context-menu actions
    # =========================================================================
    def _row_data_at(self, row_idx: int):
        item = self.table.item(row_idx, 0)
        return item.data(Qt.UserRole) if item is not None else None

    def _on_add_physical_clicked(self):
        dlg = ArchiveBookDialog(self.settings, mode="add_physical", parent=self)
        if dlg.exec():
            p = dlg.get_payload()
            self.settings.add_physical_book(
                title=p["title"],
                author=p["author"],
                publisher=p["publisher"],
                status=p["status"],
                current_page=p["current_page"],
                total_pages=p["total_pages"],
                reading_list=p["reading_list"],
                finished_date=p["finished_date"],
            )
            self.refresh_data()
            self.archive_modified.emit()

    def _on_export_clicked(self):
        if not self._all_rows:
            QMessageBox.information(self, t("archive.title"), t("archive.empty"))
            return
        scope = QMessageBox(self)
        scope.setWindowTitle(t("archive.export.scope_title"))
        scope.setText(t("archive.export.scope_prompt"))
        visible = scope.addButton(
            t("archive.export.scope_visible", count=len(self._filtered_rows)), QMessageBox.ActionRole
        )
        all_rows = scope.addButton(
            t("archive.export.scope_all", count=len(self._all_rows)), QMessageBox.ActionRole
        )
        scope.addButton(QMessageBox.Cancel)
        visible.setEnabled(bool(self._filtered_rows))
        scope.exec()
        chosen = scope.clickedButton()
        if chosen == visible:
            rows_to_export = self._filtered_rows
        elif chosen == all_rows:
            rows_to_export = self._all_rows
        else:
            return

        default_path = os.path.join(
            os.path.expanduser("~"),
            "Documents",
            t("archive.export.default_name"),
        )
        out_path, selected_filter = QFileDialog.getSaveFileName(
            self,
            t("archive.export.dialog_title"),
            default_path,
            t("archive.export.filter"),
        )
        if not out_path:
            return

        ext = os.path.splitext(out_path)[1].lower()
        if ext not in (".xlsx", ".csv"):
            out_path += ".csv" if ".csv" in (selected_filter or "").lower() else ".xlsx"

        try:
            export_archive_rows(out_path, rows_to_export)
            QMessageBox.information(
                self,
                t("archive.export.success_title"),
                t("archive.export.success_body", count=len(rows_to_export), path=out_path),
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                t("archive.export.error_title"),
                t("archive.export.error_body", error=str(exc)),
            )

    def _on_import_clicked(self):
        in_path, _ = QFileDialog.getOpenFileName(
            self,
            t("archive.import.file_dialog_title"),
            os.path.expanduser("~"),
            t("archive.import.file_filter"),
        )
        if not in_path:
            return

        try:
            raw_headers, raw_rows = read_raw_spreadsheet(in_path)
        except Exception as exc:
            QMessageBox.warning(
                self,
                t("archive.import.read_error_title"),
                t("archive.import.read_error_body", error=str(exc)),
            )
            return

        if not raw_headers or not raw_rows:
            QMessageBox.information(
                self,
                t("import.preview.window_title"),
                t("archive.import.empty_file"),
            )
            return

        dlg = ImportPreviewDialog(
            self.settings,
            file_path=in_path,
            raw_headers=raw_headers,
            raw_rows=raw_rows,
            parent=self,
        )
        if not dlg.exec():
            return

        try:
            result = commit_import_rows(self.settings, dlg.get_approved_rows(), write_pdf=dlg.write_pdf.isChecked())
        except PdfMetadataError as exc:
            QMessageBox.warning(self, t("archive.import.save_error_title"),
                                t("archive.pdf.import_error", name=os.path.basename(exc.path)))
            return
        except OSError:
            QMessageBox.warning(
                self, t("archive.import.save_error_title"), t("archive.import.save_error_body")
            )
            return
        self.refresh_data()
        self.archive_modified.emit()

        QMessageBox.information(
            self,
            t("import.preview.done_title"),
            t(
                "import.preview.done_body",
                added=result["added"],
                updated=result["updated"],
                skipped=result["skipped"],
            ),
        )

    def _edit_row_book(self, row_data: dict):
        if not row_data:
            return

        if row_data["book_type"] == "physical":
            dlg = ArchiveBookDialog(self.settings, mode="edit_physical", book_data=row_data, parent=self)
            if dlg.exec():
                p = dlg.get_payload()
                self.settings.update_physical_book(
                    book_id=row_data["id"],
                    title=p["title"],
                    author=p["author"],
                    publisher=p["publisher"],
                    status=p["status"],
                    current_page=p["current_page"],
                    total_pages=p["total_pages"],
                    reading_list=p["reading_list"],
                    finished_date=p["finished_date"],
                )
                self.refresh_data()
                self.archive_modified.emit()
        else:
            dlg = ArchiveBookDialog(self.settings, mode="edit_digital", book_data=row_data, parent=self)
            if dlg.exec():
                self.refresh_data()
                self.archive_modified.emit()

    def _on_row_double_clicked(self, row_idx: int, _col_idx: int):
        row_data = self._row_data_at(row_idx)
        if row_data:
            self._edit_row_book(row_data)

    def _reveal_file_in_folder(self, file_path: str):
        if not os.path.exists(file_path):
            QMessageBox.warning(
                self,
                t("library.missing.title"),
                t("library.missing.body", name=os.path.basename(file_path))
            )
            return

        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(file_path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", file_path])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(file_path)))

    def _on_table_context_menu(self, pos):
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        row_data = self._row_data_at(idx.row())
        if not row_data:
            return

        menu = QMenu(self)
        is_digital = (row_data["book_type"] == "digital")
        fp = row_data["file_path"]

        act_open = None
        act_fav = None
        if is_digital:
            act_open = menu.addAction(
                load_svg_icon("book-open", "#60A5FA", 14),
                t("card.ctx.open")
            )

        act_edit = menu.addAction(
            load_svg_icon("edit", "#E4E6EB", 14),
            t("archive.ctx.edit")
        )

        if is_digital:
            is_fav = self.settings.is_favorite(fp)
            fav_text = t("card.fav_remove") if is_fav else t("card.fav_add")
            fav_icon = "star" if is_fav else "star-filled"
            act_fav = menu.addAction(
                load_svg_icon(fav_icon, "#FBBF24", 14),
                fav_text
            )

        menu.addSeparator()

        act_complete = menu.addAction(
            load_svg_icon("check-circle", "#34D399", 14),
            t("card.ctx.mark_finished")
        )
        act_complete.setEnabled(row_data["status"] != "completed")

        act_reset = menu.addAction(
            load_svg_icon("rotate-ccw", "#94A3B8", 14),
            t("card.ctx.reset_progress")
        )
        act_reset.setEnabled(row_data["current_page"] > 0)

        menu.addSeparator()

        act_reveal = None
        if is_digital:
            act_reveal = menu.addAction(
                load_svg_icon("external-link", "#E4E6EB", 14),
                t("card.ctx.reveal")
            )

        act_delete = menu.addAction(
            load_svg_icon("trash", "#F87171", 14),
            t("card.ctx.remove") if is_digital else t("archive.ctx.delete_physical")
        )

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if not chosen:
            return

        if chosen == act_open and is_digital:
            self.open_book_requested.emit(fp)
        elif chosen == act_edit:
            self._edit_row_book(row_data)
        elif chosen == act_fav and is_digital:
            self.settings.toggle_favorite(fp)
            self.archive_modified.emit()
        elif chosen == act_complete:
            if is_digital:
                self.settings.mark_book_completed(fp, row_data["total_pages"])
            else:
                self.settings.update_physical_book(
                    book_id=row_data["id"],
                    title=row_data["title"],
                    author=row_data["author"],
                    publisher=row_data["publisher"],
                    status="completed",
                    current_page=row_data["total_pages"],
                    total_pages=row_data["total_pages"],
                    reading_list=row_data["reading_list"],
                    finished_date=row_data["finished_date"] or self.settings.today_display_str(),
                )
            self.refresh_data()
            self.archive_modified.emit()
        elif chosen == act_reset:
            if is_digital:
                self.settings.reset_book_progress(fp)
            else:
                self.settings.update_physical_book(
                    book_id=row_data["id"],
                    title=row_data["title"],
                    author=row_data["author"],
                    publisher=row_data["publisher"],
                    status="unread",
                    current_page=0,
                    total_pages=row_data["total_pages"],
                    reading_list=row_data["reading_list"],
                    finished_date="",
                )
            self.refresh_data()
            self.archive_modified.emit()
        elif chosen == act_reveal and is_digital:
            self._reveal_file_in_folder(fp)
        elif chosen == act_delete:
            if is_digital:
                dlg = RemoveBookDialog(row_data["title"], self)
                if not dlg.exec():
                    return
                delete_disk = dlg.delete_from_disk
                self.settings.remove_book(fp)
                if delete_disk and os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except OSError as exc:
                        QMessageBox.warning(
                            self,
                            t("dialog.remove_book.delete_error_title"),
                            t("dialog.remove_book.delete_error_body", error=str(exc))
                        )
            else:
                ans = QMessageBox.question(
                    self,
                    t("archive.confirm_delete.title"),
                    t("archive.confirm_delete.body", title=row_data["title"]),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if ans != QMessageBox.Yes:
                    return
                self.settings.remove_physical_book(row_data["id"])
            self.refresh_data()
            self.archive_modified.emit()

    def retranslate_ui(self):
        self.btn_clear_filters.setText(t("archive.clear_filters"))
        self.btn_columns.setText(t("archive.columns"))
        self.btn_import.setText(f" {t('archive.btn.import')}")
        self.btn_export.setText(f" {t('archive.btn.export')}")
        self.btn_add_physical.setText(f" {t('archive.add_physical')}")
        self.lbl_title.setText(t("archive.title"))
        self.lbl_subtitle.setText(t("archive.subtitle"))
        self.search_input.setPlaceholderText(t("archive.search_placeholder"))
        self.seg_type.set_labels({
            "all": t("archive.filter.type_all"),
            "pdf": "PDF", "epub": "EPUB",
            "physical": t("archive.filter.type_physical"),
        })
        self._populate_status_combo()
        self._populate_reading_list_combo()
        self._update_column_headers()
        self.lbl_empty.setText(t("archive.empty"))
        self.refresh_data()
