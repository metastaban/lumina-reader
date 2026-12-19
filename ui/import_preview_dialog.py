import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QFrame, QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QCheckBox, QPlainTextEdit, QWidget
)
from PySide6.QtGui import QCursor, QColor
from PySide6.QtCore import Qt
from ui.theme import ink, set_style, set_icon_label
from config.i18n import t
from config.archive_io import (
    IMPORT_FIELDS, MAPPING_FIELDS,
    guess_column_mapping,
    build_existing_book_index,
    transform_raw_rows,
    validate_preview_row,
    clean_cell_text,
    parse_positive_int,
    normalize_imported_date_str,
    preview_changes,
)
from ui.components import load_svg_icon, ModernComboBox


def _smart_title_case_tr(text: str) -> str:
    """Title-case uniformly cased text using Turkish letter rules."""
    cleaned = clean_cell_text(text)
    if not cleaned:
        return ""
    if not (cleaned.isupper() or cleaned.islower()):
        return cleaned

    lower_map = str.maketrans("İI", "iı")
    upper_map = str.maketrans("iı", "İI")
    words = cleaned.translate(lower_map).lower().split(" ")
    out = []
    for w in words:
        if not w:
            continue
        first = w[0].translate(upper_map).upper()
        out.append(first + w[1:])
    return " ".join(out)


class ImportPreviewDialog(QDialog):
    """Preview, map, and edit spreadsheet rows before importing."""

    COL_INCLUDE = 0
    COL_STATE = 1
    COL_TITLE = 2
    COL_AUTHOR = 3
    COL_PUBLISHER = 4
    COL_STATUS = 5
    COL_CUR_PAGE = 6
    COL_TOT_PAGE = 7
    COL_LIST = 8
    COL_DATE = 9

    def __init__(self, settings, file_path: str, raw_headers: list[str], raw_rows: list[list[str]], parent=None):
        super().__init__(parent)
        self.settings = settings
        self.file_path = file_path
        self.raw_headers = raw_headers
        self.raw_rows = raw_rows
        self.existing_index = build_existing_book_index(settings)

        self.mapping = guess_column_mapping(raw_headers)
        self.preview_rows: list[dict] = []
        self._updating_table = False
        self._mapping_combos: dict[str, ModernComboBox] = {}

        self.setWindowTitle(t("import.preview.window_title"))
        self.setMinimumSize(640, 520)
        self.resize(
            min(1150, parent.width() - 24) if parent else 900,
            min(720, parent.height() - 24) if parent else 660,
        )
        self.setObjectName("StyledDialog")

        self._build_ui()
        self._rebuild_rows_from_mapping()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        # 1. Header
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(12)

        ico_box = QLabel()
        ico_box.setFixedSize(36, 36)
        ico_box.setAlignment(Qt.AlignCenter)
        set_style(ico_box,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.28); border-radius: 9px;"
        )
        set_icon_label(ico_box, load_svg_icon("sliders", "#60A5FA", 18), 18)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        lbl_title = QLabel(t("import.preview.window_title"))
        set_style(lbl_title, "font-size: 18px; font-weight: 700; color: #F8FAFC;")
        lbl_sub = QLabel(t("import.preview.subtitle", file=os.path.basename(self.file_path)))
        set_style(lbl_sub, "font-size: 12.5px; color: #94A3B8;")
        title_col.addWidget(lbl_title)
        title_col.addWidget(lbl_sub)

        hdr_row.addWidget(ico_box)
        hdr_row.addLayout(title_col)
        hdr_row.addStretch()
        root.addLayout(hdr_row)

        # 2. Column mapping
        map_card = QFrame()
        map_card.setObjectName("SettingsCard")
        mc_lay = QVBoxLayout(map_card)
        mc_lay.setContentsMargins(16, 12, 16, 14)
        mc_lay.setSpacing(10)

        lbl_map_sec = QLabel(t("import.preview.mapping_section"))
        lbl_map_sec.setObjectName("SettingsSectionTitle")
        mc_lay.addWidget(lbl_map_sec)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        field_labels = {
            "format": t("archive.export.col.type"),
            "title": t("archive.dialog.field.title"),
            "author": t("archive.col.author"),
            "publisher": t("archive.col.publisher"),
            "status": t("archive.col.status"),
            "current_page": t("archive.export.col.current_page"),
            "total_pages": t("archive.col.total_pages"),
            "reading_list": t("archive.col.reading_list"),
            "finished_date": t("archive.col.finished_date"),
        }

        for idx, field in enumerate(MAPPING_FIELDS):
            r = idx // 4
            c = idx % 4
            cell_box = QVBoxLayout()
            cell_box.setSpacing(4)

            lbl = QLabel(field_labels[field])
            set_style(lbl, "font-size: 11.5px; font-weight: 600; color: #CBD5E1;")

            cmb = ModernComboBox()
            cmb.addItem(t("import.preview.unmapped"), -1)
            for h_idx, h_name in enumerate(self.raw_headers):
                cmb.addItem(f"{h_name}", h_idx)

            mapped_idx = self.mapping.get(field, -1)
            combo_pos = cmb.findData(mapped_idx)
            cmb.setCurrentIndex(max(0, combo_pos))
            cmb.currentIndexChanged.connect(self._on_mapping_combo_changed)

            self._mapping_combos[field] = cmb
            cell_box.addWidget(lbl)
            cell_box.addWidget(cmb)
            grid.addLayout(cell_box, r, c)

        mc_lay.addLayout(grid)
        root.addWidget(map_card)

        # 3. Bulk-edit tools
        tools_row = QHBoxLayout()
        tools_row.setSpacing(8)

        btn_sel_valid = QPushButton(t("import.preview.toolbar.select_all"))
        btn_sel_valid.setObjectName("GhostBtn")
        btn_sel_valid.setCursor(QCursor(Qt.PointingHandCursor))
        btn_sel_valid.clicked.connect(self._action_select_all_valid)

        btn_desel = QPushButton(t("import.preview.toolbar.deselect_all"))
        btn_desel.setObjectName("GhostBtn")
        btn_desel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_desel.clicked.connect(self._action_deselect_all)

        btn_clean = QPushButton(f" {t('import.preview.toolbar.clean_text')}")
        btn_clean.setIcon(load_svg_icon("edit", "#60A5FA", 13))
        btn_clean.setObjectName("GhostBtn")
        btn_clean.setCursor(QCursor(Qt.PointingHandCursor))
        btn_clean.clicked.connect(self._action_clean_and_trim_text)

        tools_row.addWidget(btn_sel_valid)
        tools_row.addWidget(btn_desel)
        tools_row.addWidget(btn_clean)
        tools_row.addStretch()
        root.addLayout(tools_row)
        batch_row = QHBoxLayout()
        batch_row.setSpacing(8)

        # Set status in bulk
        self.cmb_bulk_status = ModernComboBox()
        self.cmb_bulk_status.setMaximumWidth(180)
        self.cmb_bulk_status.addItem(t("archive.status.unread"), "unread")
        self.cmb_bulk_status.addItem(t("archive.status.reading"), "reading")
        self.cmb_bulk_status.addItem(t("archive.status.completed"), "completed")

        btn_apply_status = QPushButton(t("import.preview.toolbar.apply_status"))
        btn_apply_status.setObjectName("GhostBtn")
        btn_apply_status.setCursor(QCursor(Qt.PointingHandCursor))
        btn_apply_status.clicked.connect(self._action_bulk_apply_status)

        # Assign a reading list in bulk
        self.inp_bulk_list = QLineEdit()
        self.inp_bulk_list.setObjectName("SearchInput")
        self.inp_bulk_list.setPlaceholderText(t("import.preview.toolbar.assign_list_ph"))
        self.inp_bulk_list.setMaximumWidth(230)
        rlists = self.settings.get_reading_lists()
        if rlists:
            self.inp_bulk_list.setText(rlists[0])

        btn_apply_list = QPushButton(t("import.preview.toolbar.apply_list"))
        btn_apply_list.setObjectName("GhostBtn")
        btn_apply_list.setCursor(QCursor(Qt.PointingHandCursor))
        btn_apply_list.clicked.connect(self._action_bulk_apply_list)

        batch_row.addWidget(self.cmb_bulk_status)
        batch_row.addWidget(btn_apply_status)
        batch_row.addSpacing(6)
        batch_row.addWidget(self.inp_bulk_list, 1)
        batch_row.addWidget(btn_apply_list)
        batch_row.addStretch()
        root.addLayout(batch_row)

        # 4. Editable live preview
        table_card = QFrame()
        table_card.setObjectName("SettingsCard")
        tc_lay = QVBoxLayout(table_card)
        tc_lay.setContentsMargins(1, 1, 1, 1)

        self.table = QTableWidget(0, 10)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed | QAbstractItemView.SelectedClicked
        )
        self.table.verticalHeader().setVisible(True)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setShowGrid(False)
        set_style(self.table, """
            QTableWidget {
                background-color: #0E1017;
                color: #E4E6EB;
                border: none;
                border-radius: 11px;
                font-size: 12.5px;
            }
            QTableWidget::item {
                padding: 5px 10px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.04);
            }
            QTableWidget::item:selected {
                background-color: rgba(59, 130, 246, 0.14);
                color: #F8FAFC;
            }
            QHeaderView::section {
                background-color: #131620;
                color: #94A3B8;
                font-size: 11px;
                font-weight: 700;
                padding: 9px 8px;
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            }
        """)

        self.table.setHorizontalHeaderLabels([
            t("import.preview.col.include"),
            t("import.preview.col.action"),
            t("archive.col.title"),
            t("archive.col.author"),
            t("archive.col.publisher"),
            t("archive.col.status"),
            t("archive.export.col.current_page"),
            t("archive.col.total_pages"),
            t("archive.col.reading_list"),
            t("archive.col.finished_date"),
        ])

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(self.COL_INCLUDE, QHeaderView.Fixed)
        hdr.setSectionResizeMode(self.COL_STATE, QHeaderView.Fixed)
        hdr.setSectionResizeMode(self.COL_TITLE, QHeaderView.Stretch)
        hdr.setSectionResizeMode(self.COL_AUTHOR, QHeaderView.Interactive)
        hdr.setSectionResizeMode(self.COL_PUBLISHER, QHeaderView.Interactive)
        hdr.setSectionResizeMode(self.COL_STATUS, QHeaderView.Fixed)
        hdr.setSectionResizeMode(self.COL_CUR_PAGE, QHeaderView.Fixed)
        hdr.setSectionResizeMode(self.COL_TOT_PAGE, QHeaderView.Fixed)
        hdr.setSectionResizeMode(self.COL_LIST, QHeaderView.Interactive)
        hdr.setSectionResizeMode(self.COL_DATE, QHeaderView.Fixed)

        self.table.setColumnWidth(self.COL_INCLUDE, 58)
        self.table.setColumnWidth(self.COL_STATE, 132)
        self.table.setColumnWidth(self.COL_AUTHOR, 155)
        self.table.setColumnWidth(self.COL_PUBLISHER, 140)
        self.table.setColumnWidth(self.COL_STATUS, 134)
        self.table.setColumnWidth(self.COL_CUR_PAGE, 98)
        self.table.setColumnWidth(self.COL_TOT_PAGE, 98)
        self.table.setColumnWidth(self.COL_LIST, 155)
        self.table.setColumnWidth(self.COL_DATE, 112)

        self.table.itemChanged.connect(self._on_table_item_edited)
        tc_lay.addWidget(self.table, 1)
        root.addWidget(table_card, 1)
        self.change_details = QPlainTextEdit()
        self.change_details.setReadOnly(True)
        self.change_details.setMaximumHeight(88)
        self.change_details.setAccessibleName(t("import.preview.changes_title"))
        self.table.currentCellChanged.connect(self._show_changes)
        root.addWidget(self.change_details)

        # 5. Summary and confirmation actions
        self.write_pdf = QCheckBox(t("archive.pdf.import"))
        self.write_pdf.setToolTip(t("archive.pdf.tip"))
        root.addWidget(self.write_pdf)
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setWordWrap(True)
        set_style(self.lbl_summary,
            "background-color: #12141C; color: #CBD5E1; "
            "border: 1px solid rgba(255, 255, 255, 0.07); "
            "border-radius: 8px; padding: 7px 14px; font-size: 12px; font-weight: 600;"
        )

        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        self.btn_commit = QPushButton("")
        self.btn_commit.setIcon(load_svg_icon("check-circle", "#FFFFFF", 15))
        self.btn_commit.setObjectName("PrimaryBtn")
        self.btn_commit.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_commit.clicked.connect(self.accept)

        footer.addWidget(self.lbl_summary)
        footer.addStretch()
        footer.addWidget(btn_cancel)
        footer.addWidget(self.btn_commit)
        root.addLayout(footer)

    # =========================================================================
    # Column mapping and table refresh
    # =========================================================================
    def _on_mapping_combo_changed(self):
        for field, cmb in self._mapping_combos.items():
            self.mapping[field] = int(cmb.currentData())
        self._rebuild_rows_from_mapping()

    def _rebuild_rows_from_mapping(self):
        self.preview_rows = transform_raw_rows(
            self.raw_rows, self.mapping, self.existing_index, self.settings
        )
        self._render_full_table()

    def _make_checkbox_cell(self, row_idx: int, checked: bool) -> QWidget:
        w = QWidget()
        set_style(w, "background: transparent;")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setAlignment(Qt.AlignCenter)
        chk = QCheckBox()
        chk.setChecked(checked)
        chk.setCursor(QCursor(Qt.PointingHandCursor))
        chk.toggled.connect(lambda state, r=row_idx: self._on_row_include_toggled(r, state))
        lay.addWidget(chk)
        return w

    def _make_state_badge_cell(self, row_data: dict) -> QWidget:
        w = QWidget()
        set_style(w, "background: transparent;")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(6, 0, 6, 0)

        st = row_data.get("action_state", "new")
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignCenter)

        if st == "new":
            lbl.setText(t("import.preview.state.new"))
            set_style(lbl,
                "background-color: rgba(16, 185, 129, 0.14); color: #34D399; "
                "border: 1px solid rgba(16, 185, 129, 0.28); border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
        elif st == "update_dig":
            lbl.setText(t("import.preview.state.update_dig", fmt=row_data["target_record"]["format"].upper()))
            set_style(lbl,
                "background-color: rgba(59, 130, 246, 0.15); color: #60A5FA; "
                "border: 1px solid rgba(59, 130, 246, 0.30); border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
        elif st == "update_phy":
            lbl.setText(t("import.preview.state.update_phy"))
            set_style(lbl,
                "background-color: rgba(245, 158, 11, 0.15); color: #FBBF24; "
                "border: 1px solid rgba(245, 158, 11, 0.30); border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
        else:
            lbl.setText(f"⚠ {t('import.preview.state.error')}")
            lbl.setToolTip(row_data.get("error_msg", ""))
            set_style(lbl,
                "background-color: rgba(239, 68, 68, 0.16); color: #F87171; "
                "border: 1px solid rgba(239, 68, 68, 0.35); border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 700;"
            )

        lay.addWidget(lbl)
        return w

    @staticmethod
    def _target_label(target):
        kind = target["kind"]
        type_label = target["format"].upper() if kind == "digital" else t("archive.badge.physical")
        identity = target["ref"] if kind == "digital" else " · ".join(
            part for part in (target.get("publisher", ""), target["ref"][-10:]) if part
        )
        return f'{target["title"]} · {target["author"] or "—"} ({type_label}) · {identity}'

    def _make_target_cell(self, row_idx, row):
        candidates = row["target_candidates"]
        if len(candidates) < 2:
            return self._make_state_badge_cell(row)
        combo = ModernComboBox()
        combo.addItem(t("import.preview.choose_target"), None)
        for candidate in candidates:
            combo.addItem(self._target_label(candidate), (candidate["kind"], candidate["ref"]))
        if row.get("format") not in ("pdf", "epub"):
            combo.addItem(t("import.preview.target_new"), "new")
        combo.setAccessibleName(t("import.preview.choose_target"))
        combo.setCurrentIndex(max(0, combo.findData(row.get("target_choice"))))
        combo.currentIndexChanged.connect(
            lambda _index: self._choose_target(row_idx, combo.currentData())
        )
        return combo

    def _choose_target(self, row_idx, choice):
        if self._updating_table:
            return
        row = self.preview_rows[row_idx]
        row["target_choice"] = choice
        validate_preview_row(row, self.existing_index, self.settings)
        row["include"] = row["action_state"] != "error"
        self._refresh_row_visuals(row_idx)
        self.table.setCurrentCell(row_idx, self.COL_TITLE)

    def _show_changes(self, row_index, *_):
        if not 0 <= row_index < len(self.preview_rows):
            self.change_details.setPlainText(t("import.preview.select_row"))
            return
        row = self.preview_rows[row_index]
        if row["action_state"] == "error":
            detail = row["error_msg"]
        elif not row.get("target_record"):
            detail = t("import.preview.target_new")
        else:
            lines = [t("import.preview.target_record", target=self._target_label(row["target_record"]))]
            changes = preview_changes(row, self.settings)
            for field, old, new in changes:
                label = self.table.horizontalHeaderItem(self.COL_TITLE + IMPORT_FIELDS.index(field)).text()
                if field == "status":
                    old, new = t(f"archive.status.{old}"), t(f"archive.status.{new}")
                lines.append(f'{label}: {old if old != "" else "—"} → {new if new != "" else "—"}')
            if not changes:
                lines.append(t("import.preview.no_changes"))
            detail = "\n".join(lines)
        self.change_details.setPlainText(detail)

    def _make_status_combo_cell(self, row_idx: int, status_val: str) -> ModernComboBox:
        cmb = ModernComboBox()
        cmb.addItem(t("archive.status.unread"), "unread")
        cmb.addItem(t("archive.status.reading"), "reading")
        cmb.addItem(t("archive.status.completed"), "completed")
        idx = cmb.findData(status_val)
        cmb.setCurrentIndex(max(0, idx))
        cmb.currentIndexChanged.connect(lambda _i, r=row_idx, c=cmb: self._on_row_status_changed(r, c))
        return cmb

    def _render_full_table(self):
        current_row = self.table.currentRow()
        self._updating_table = True
        self.table.clearContents()
        self.table.setRowCount(len(self.preview_rows))

        for r_idx, r in enumerate(self.preview_rows):
            self._populate_single_row(r_idx, r)

        self._updating_table = False
        self._refresh_summary_bar()
        if self.preview_rows:
            self.table.setCurrentCell(min(max(current_row, 0), len(self.preview_rows) - 1), self.COL_TITLE)
        self._show_changes(self.table.currentRow())

    def _populate_single_row(self, r_idx: int, r: dict):
        # 0: Checkbox
        it_chk = QTableWidgetItem("")
        it_chk.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r_idx, self.COL_INCLUDE, it_chk)
        self.table.setCellWidget(r_idx, self.COL_INCLUDE, self._make_checkbox_cell(r_idx, r["include"]))

        # 1: Action badge
        it_st = QTableWidgetItem("")
        it_st.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r_idx, self.COL_STATE, it_st)
        self.table.setCellWidget(r_idx, self.COL_STATE, self._make_target_cell(r_idx, r))

        # 2: Title
        it_title = QTableWidgetItem(r["title"])
        if not r["title"]:
            it_title.setBackground(QColor(239, 68, 68, 36))
            it_title.setToolTip(t("import.preview.err.no_title"))
        self.table.setItem(r_idx, self.COL_TITLE, it_title)

        # 3: Yazar
        self.table.setItem(r_idx, self.COL_AUTHOR, QTableWidgetItem(r["author"]))

        # 4: Publisher
        self.table.setItem(r_idx, self.COL_PUBLISHER, QTableWidgetItem(r["publisher"]))

        # 5: Reading status control
        it_status = QTableWidgetItem("")
        it_status.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(r_idx, self.COL_STATUS, it_status)
        self.table.setCellWidget(r_idx, self.COL_STATUS, self._make_status_combo_cell(r_idx, r["status"]))

        # 6: Current page
        it_cur = QTableWidgetItem(str(r["current_page"]))
        it_cur.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(r_idx, self.COL_CUR_PAGE, it_cur)

        # 7: Page count is fixed for changes to an existing digital book.
        it_tot = QTableWidgetItem(str(r["total_pages"]))
        it_tot.setTextAlignment(Qt.AlignCenter)
        if r.get("target_type") == "digital":
            it_tot.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            it_tot.setForeground(ink("#64748B"))
        self.table.setItem(r_idx, self.COL_TOT_PAGE, it_tot)

        # 8: Reading list
        self.table.setItem(r_idx, self.COL_LIST, QTableWidgetItem(r["reading_list"]))

        # 9: Bitirme Tarihi
        it_date = QTableWidgetItem(r["finished_date"])
        it_date.setTextAlignment(Qt.AlignCenter)
        if r["action_state"] == "error" and r["title"] and r["error_msg"] != t("import.preview.err.choose_target"):
            it_date.setBackground(QColor(239, 68, 68, 40))
            it_date.setToolTip(r.get("error_msg", ""))
        self.table.setItem(r_idx, self.COL_DATE, it_date)

    def _refresh_row_visuals(self, r_idx: int):
        """Refresh one row's status, page counts, and validation feedback."""
        self._updating_table = True
        r = self.preview_rows[r_idx]
        self._populate_single_row(r_idx, r)
        self._updating_table = False
        self._refresh_summary_bar()
        self._show_changes(self.table.currentRow())

    # =========================================================================
    # Cell edits and batch transformations
    # =========================================================================
    def _on_row_include_toggled(self, row_idx: int, checked: bool):
        if 0 <= row_idx < len(self.preview_rows):
            self.preview_rows[row_idx]["include"] = bool(checked)
            self._refresh_summary_bar()

    def _on_row_status_changed(self, row_idx: int, combo: ModernComboBox):
        if self._updating_table or not (0 <= row_idx < len(self.preview_rows)):
            return
        r = self.preview_rows[row_idx]
        new_st = combo.currentData()
        r["status"] = new_st
        if new_st == "completed":
            r["current_page"] = r["total_pages"]
            if not r["finished_date"]:
                r["finished_date"] = self.settings.today_display_str()
        elif new_st == "unread":
            r["current_page"] = 0
            r["finished_date"] = ""
        else:
            if r["current_page"] <= 0 or r["current_page"] >= r["total_pages"]:
                r["current_page"] = 1

        validate_preview_row(r, self.existing_index, self.settings)
        self._refresh_row_visuals(row_idx)

    def _on_table_item_edited(self, item: QTableWidgetItem):
        if self._updating_table:
            return
        r_idx = item.row()
        c_idx = item.column()
        if not (0 <= r_idx < len(self.preview_rows)):
            return

        r = self.preview_rows[r_idx]
        val = item.text().strip()
        was_err = (r["action_state"] == "error")

        if c_idx == self.COL_TITLE:
            r["title"] = clean_cell_text(val)
            r.pop("target_choice", None)
        elif c_idx == self.COL_AUTHOR:
            r["author"] = clean_cell_text(val)
            r.pop("target_choice", None)
        elif c_idx == self.COL_PUBLISHER:
            r["publisher"] = clean_cell_text(val)
        elif c_idx == self.COL_CUR_PAGE:
            cur = parse_positive_int(val, default=0)
            r["current_page"] = cur
            if cur <= 0:
                r["status"] = "unread"
            elif cur >= r["total_pages"] and r["total_pages"] > 1:
                r["status"] = "completed"
                if not r["finished_date"]:
                    r["finished_date"] = self.settings.today_display_str()
            else:
                r["status"] = "reading"
        elif c_idx == self.COL_TOT_PAGE:
            r["entered_total_pages"] = max(1, parse_positive_int(val, default=r["total_pages"]))
        elif c_idx == self.COL_LIST:
            r["reading_list"] = clean_cell_text(val)
        elif c_idx == self.COL_DATE:
            r["finished_date"] = normalize_imported_date_str(val)

        validate_preview_row(r, self.existing_index, self.settings)
        # Select a previously invalid row once it becomes valid.
        if was_err and r["action_state"] != "error":
            r["include"] = True
        elif r["action_state"] == "error":
            r["include"] = False

        self._refresh_row_visuals(r_idx)

    def _action_select_all_valid(self):
        for r in self.preview_rows:
            r["include"] = (r["action_state"] != "error")
        self._render_full_table()

    def _action_deselect_all(self):
        for r in self.preview_rows:
            r["include"] = False
        self._render_full_table()

    def _action_clean_and_trim_text(self):
        for r in self.preview_rows:
            r["title"] = _smart_title_case_tr(r["title"])
            r["author"] = _smart_title_case_tr(r["author"])
            r["publisher"] = _smart_title_case_tr(r["publisher"])
            r["reading_list"] = clean_cell_text(r["reading_list"])
            r.pop("target_choice", None)
            validate_preview_row(r, self.existing_index, self.settings)
        self._render_full_table()

    def _action_bulk_apply_status(self):
        target_status = self.cmb_bulk_status.currentData()
        for r in self.preview_rows:
            if not r["include"]:
                continue
            r["status"] = target_status
            if target_status == "completed":
                r["current_page"] = r["total_pages"]
                if not r["finished_date"]:
                    r["finished_date"] = self.settings.today_display_str()
            elif target_status == "unread":
                r["current_page"] = 0
                r["finished_date"] = ""
            else:
                if r["current_page"] <= 0 or r["current_page"] >= r["total_pages"]:
                    r["current_page"] = 1
            validate_preview_row(r, self.existing_index, self.settings)
        self._render_full_table()

    def _action_bulk_apply_list(self):
        list_name = clean_cell_text(self.inp_bulk_list.text())
        for r in self.preview_rows:
            if r["include"]:
                r["reading_list"] = list_name
        self._render_full_table()

    def _refresh_summary_bar(self):
        valid_selected = [
            r for r in self.preview_rows
            if r.get("include") and r.get("action_state") != "error"
        ]
        new_cnt = sum(1 for r in self.preview_rows if r["action_state"] == "new")
        upd_cnt = sum(1 for r in self.preview_rows if r["action_state"] in ("update_phy", "update_dig"))
        err_cnt = sum(1 for r in self.preview_rows if r["action_state"] == "error")

        self.lbl_summary.setText(
            t(
                "import.preview.summary",
                selected=len(valid_selected),
                new_cnt=new_cnt,
                upd_cnt=upd_cnt,
                err_cnt=err_cnt,
            )
        )
        self.btn_commit.setText(f" {t('import.preview.commit_btn', count=len(valid_selected))}")
        self.btn_commit.setEnabled(len(valid_selected) > 0)
        has_pdf = any((r.get("target_record") or {}).get("format") == "pdf" for r in valid_selected)
        self.write_pdf.setVisible(has_pdf)
        if not has_pdf:
            self.write_pdf.setChecked(False)

    def get_approved_rows(self) -> list[dict]:
        return list(self.preview_rows)
