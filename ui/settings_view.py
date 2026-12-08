import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QColorDialog, QGridLayout
)
from PySide6.QtGui import QColor, QCursor, QPainter, QPixmap
from PySide6.QtCore import Qt, Signal
from config.settings import READING_PRESETS, CACHE_DIR
from ui.theme import COLORS, set_style, set_icon_label
from config.i18n import SUPPORTED_LANGUAGES, detect_system_language, t
from ui.components import load_svg_icon, SegmentedControl, ModernComboBox


class SettingsView(QWidget):
    back_to_library = Signal()
    language_changed = Signal(str)
    appearance_changed = Signal()
    libraries_modified = Signal()

    def __init__(self, settings, cache_service):
        super().__init__()
        self.settings = settings
        self.cache_service = cache_service
        self._build_ui()

    @staticmethod
    def _make_divider() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        set_style(line, "background-color: rgba(255, 255, 255, 0.05);")
        return line

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Toolbar
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("LibraryScroll")

        outer = QWidget()
        set_style(outer, "background: transparent;")
        outer_layout = QHBoxLayout(outer)
        outer_layout.setContentsMargins(24, 28, 24, 44)

        center_col = QWidget()
        center_col.setMaximumWidth(800)
        col_layout = QVBoxLayout(center_col)
        col_layout.setContentsMargins(0, 0, 0, 0)
        col_layout.setSpacing(20)

        header_box = QVBoxLayout()
        header_box.setSpacing(4)
        self.lbl_page_title = QLabel(t("settings.title"))
        self.lbl_page_title.setObjectName("EditorialTitle")
        self.lbl_page_sub = QLabel(t("settings.subtitle"))
        self.lbl_page_sub.setObjectName("PageDescription")
        self.lbl_page_sub.setWordWrap(True)
        header_box.addWidget(self.lbl_page_title)
        header_box.addWidget(self.lbl_page_sub)

        col_layout.addLayout(header_box)
        col_layout.addSpacing(2)
        self._add_appearance_card(col_layout)

        # --- General and language settings ---
        self.card_general = QFrame()
        self.card_general.setObjectName("SettingsCard")
        g_layout = QVBoxLayout(self.card_general)
        g_layout.setContentsMargins(22, 18, 22, 20)
        g_layout.setSpacing(14)

        self.lbl_sec_general = QLabel(t("settings.section.general"))
        self.lbl_sec_general.setObjectName("SettingsSectionTitle")
        g_layout.addWidget(self.lbl_sec_general)

        lang_row = QHBoxLayout()
        lang_row.setSpacing(16)
        lang_info = QVBoxLayout()
        lang_info.setSpacing(3)
        self.lbl_lang_title = QLabel(t("settings.lang.label"))
        set_style(self.lbl_lang_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_lang_desc = QLabel()
        self.lbl_lang_desc.setWordWrap(True)
        set_style(self.lbl_lang_desc, "font-size: 12px; color: #94A3B8;")
        lang_info.addWidget(self.lbl_lang_title)
        lang_info.addWidget(self.lbl_lang_desc)

        self.lang_combo = ModernComboBox()
        self.lang_combo.setFixedWidth(180)
        for code, label in SUPPORTED_LANGUAGES.items():
            self.lang_combo.addItem(label, code)
        cur_idx = self.lang_combo.findData(self.settings.get("language", "en"))
        if cur_idx >= 0:
            self.lang_combo.setCurrentIndex(cur_idx)
        self.lang_combo.currentIndexChanged.connect(self._on_language_selected)

        lang_row.addLayout(lang_info, 1)
        lang_row.addWidget(self.lang_combo, 0, Qt.AlignVCenter)
        g_layout.addLayout(lang_row)
        col_layout.addWidget(self.card_general)

        # --- Reading defaults ---
        self.card_reading = QFrame()
        self.card_reading.setObjectName("SettingsCard")
        r_layout = QVBoxLayout(self.card_reading)
        r_layout.setContentsMargins(22, 18, 22, 20)
        r_layout.setSpacing(16)

        self.lbl_sec_reading = QLabel(t("settings.section.reading"))
        self.lbl_sec_reading.setObjectName("SettingsSectionTitle")
        r_layout.addWidget(self.lbl_sec_reading)

        fit_row = QHBoxLayout()
        fit_row.setSpacing(16)
        fit_info = QVBoxLayout()
        fit_info.setSpacing(3)
        self.lbl_fit_title = QLabel(t("settings.fit.label"))
        set_style(self.lbl_fit_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_fit_desc = QLabel(t("settings.fit.desc"))
        self.lbl_fit_desc.setWordWrap(True)
        set_style(self.lbl_fit_desc, "font-size: 12px; color: #94A3B8;")
        fit_info.addWidget(self.lbl_fit_title)
        fit_info.addWidget(self.lbl_fit_desc)

        self.seg_fit = SegmentedControl([
            ("fit_width", t("popover.fit_width")),
            ("fit_page", t("popover.fit_page")),
        ])
        cur_fit = self.settings.get("fit_mode", "fit_width")
        self.seg_fit.set_value(cur_fit if cur_fit in ("fit_width", "fit_page") else "fit_width")
        self.seg_fit.changed.connect(lambda m: self.settings.set("fit_mode", m))

        fit_row.addLayout(fit_info, 1)
        fit_row.addWidget(self.seg_fit, 0, Qt.AlignVCenter)
        r_layout.addLayout(fit_row)

        r_layout.addWidget(self._make_divider())

        lay_row = QHBoxLayout()
        lay_row.setSpacing(16)
        lay_info = QVBoxLayout()
        lay_info.setSpacing(3)
        self.lbl_lay_title = QLabel(t("settings.layout.label"))
        set_style(self.lbl_lay_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_lay_desc = QLabel(t("settings.layout.desc"))
        self.lbl_lay_desc.setWordWrap(True)
        set_style(self.lbl_lay_desc, "font-size: 12px; color: #94A3B8;")
        lay_info.addWidget(self.lbl_lay_title)
        lay_info.addWidget(self.lbl_lay_desc)

        self.seg_layout = SegmentedControl([
            ("single", t("popover.single")),
            ("dual", t("popover.dual")),
        ])
        self.seg_layout.set_value("dual" if self.settings.get("dual_page") else "single")
        self.seg_layout.changed.connect(lambda k: self.settings.set("dual_page", k == "dual"))

        lay_row.addLayout(lay_info, 1)
        lay_row.addWidget(self.seg_layout, 0, Qt.AlignVCenter)
        r_layout.addLayout(lay_row)

        r_layout.addWidget(self._make_divider())

        theme_hdr = QVBoxLayout()
        theme_hdr.setSpacing(3)
        self.lbl_theme_title = QLabel(t("settings.theme.label"))
        set_style(self.lbl_theme_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_theme_desc = QLabel(t("settings.theme.desc"))
        self.lbl_theme_desc.setWordWrap(True)
        set_style(self.lbl_theme_desc, "font-size: 12px; color: #94A3B8;")
        theme_hdr.addWidget(self.lbl_theme_title)
        theme_hdr.addWidget(self.lbl_theme_desc)
        r_layout.addLayout(theme_hdr)

        preset_grid = QGridLayout()
        preset_grid.setSpacing(10)
        self.preset_buttons = []
        for idx, preset in enumerate(READING_PRESETS):
            btn = QPushButton(f"Aa  {t('preset.' + preset['key'])}")
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.clicked.connect(
                lambda checked=False, fg=preset["fg"], bg=preset["bg"]: self._apply_colors(fg, bg)
            )
            preset_grid.addWidget(btn, idx // 3, idx % 3)
            self.preset_buttons.append((btn, preset))
        r_layout.addLayout(preset_grid)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(10)
        self.btn_bg_color = QPushButton(t("popover.bg_color"))
        self.btn_bg_color.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_bg_color.clicked.connect(self._pick_bg)

        self.btn_fg_color = QPushButton(t("popover.fg_color"))
        self.btn_fg_color.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fg_color.clicked.connect(self._pick_fg)

        custom_row.addWidget(self.btn_bg_color)
        custom_row.addWidget(self.btn_fg_color)
        custom_row.addStretch()
        r_layout.addLayout(custom_row)

        col_layout.addWidget(self.card_reading)

        # --- Library and storage settings ---
        self.card_storage = QFrame()
        self.card_storage.setObjectName("SettingsCard")
        s_layout = QVBoxLayout(self.card_storage)
        s_layout.setContentsMargins(22, 18, 22, 20)
        s_layout.setSpacing(14)

        self.lbl_sec_storage = QLabel(t("settings.section.storage"))
        self.lbl_sec_storage.setObjectName("SettingsSectionTitle")
        s_layout.addWidget(self.lbl_sec_storage)

        self.lbl_libs_title = QLabel(t("settings.libs.label"))
        set_style(self.lbl_libs_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        s_layout.addWidget(self.lbl_libs_title)

        self.libs_list_layout = QVBoxLayout()
        self.libs_list_layout.setSpacing(8)
        s_layout.addLayout(self.libs_list_layout)

        s_layout.addWidget(self._make_divider())

        cache_row = QHBoxLayout()
        cache_row.setSpacing(16)
        cache_info = QVBoxLayout()
        cache_info.setSpacing(3)
        self.lbl_cache_title = QLabel(t("settings.cache.label"))
        set_style(self.lbl_cache_title, "font-size: 13.5px; font-weight: 600; color: #F1F5F9;")
        self.lbl_cache_desc = QLabel()
        self.lbl_cache_desc.setWordWrap(True)
        set_style(self.lbl_cache_desc, "font-size: 12px; color: #94A3B8;")
        cache_info.addWidget(self.lbl_cache_title)
        cache_info.addWidget(self.lbl_cache_desc)

        self.btn_clear_cache = QPushButton(t("settings.cache.clear_btn"))
        self.btn_clear_cache.setObjectName("GhostBtn")
        self.btn_clear_cache.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_clear_cache.clicked.connect(self._clear_cover_cache)

        cache_row.addLayout(cache_info, 1)
        cache_row.addWidget(self.btn_clear_cache, 0, Qt.AlignVCenter)
        s_layout.addLayout(cache_row)

        col_layout.addWidget(self.card_storage)

        # --- KART 4: KLAVYE KISAYOLLARI ---
        self.card_shortcuts = QFrame()
        self.card_shortcuts.setObjectName("SettingsCard")
        sc_layout = QVBoxLayout(self.card_shortcuts)
        sc_layout.setContentsMargins(22, 18, 22, 20)
        sc_layout.setSpacing(8)

        self.lbl_sec_shortcuts = QLabel(t("settings.section.shortcuts"))
        self.lbl_sec_shortcuts.setObjectName("SettingsSectionTitle")
        sc_layout.addWidget(self.lbl_sec_shortcuts)
        sc_layout.addSpacing(2)

        self.shortcut_rows = []
        shortcut_defs = [
            ("settings.sc.nav", "← / → / Space"),
            ("reader.previous_location", "Alt + ←"),
            ("settings.sc.tts", "Ctrl + R"),
            ("settings.sc.fs", "F11 / Esc"),
            ("settings.sc.bm", "Ctrl + D"),
            ("settings.sc.copy", "Ctrl + C"),
            ("settings.sc.zoom", "Ctrl + / -"),
            ("settings.sc.search", "Ctrl + F"),
            ("settings.sc.help", "F1"),
        ]
        for idx, (key, combo_str) in enumerate(shortcut_defs):
            if idx > 0:
                sc_layout.addWidget(self._make_divider())
            row = QHBoxLayout()
            row.setContentsMargins(0, 3, 0, 3)
            lbl_action = QLabel(t(key))
            set_style(lbl_action, "font-size: 13px; color: #E2E8F0;")
            lbl_key = QLabel(combo_str)
            set_style(lbl_key, """
                background-color: #090A0F;
                color: #93C5FD;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-bottom: 2px solid rgba(255, 255, 255, 0.18);
                border-radius: 6px;
                padding: 4px 10px;
                font-family: 'Consolas', 'Segoe UI', monospace;
                font-size: 11.5px;
                font-weight: 600;
            """)
            row.addWidget(lbl_action)
            row.addStretch()
            row.addWidget(lbl_key)
            sc_layout.addLayout(row)
            self.shortcut_rows.append((lbl_action, key))

        col_layout.addWidget(self.card_shortcuts)
        col_layout.addStretch()

        outer_layout.addStretch()
        outer_layout.addWidget(center_col, 1)
        outer_layout.addStretch()

        scroll.setWidget(outer)
        root.addWidget(scroll, 1)

        self.refresh_values()

    def _add_appearance_card(self, layout):
        card = QFrame()
        card.setObjectName("SettingsCard")
        content = QVBoxLayout(card)
        content.setContentsMargins(22, 18, 22, 20)
        self.appearance_title = QLabel()
        self.appearance_title.setObjectName("SettingsSectionTitle")
        self.appearance_desc = QLabel()
        self.appearance_desc.setObjectName("PageDescription")
        self.appearance_desc.setWordWrap(True)
        content.addWidget(self.appearance_title)
        content.addWidget(self.appearance_desc)
        self.appearance_combo = ModernComboBox()
        for preference in ("system", "day", "night"):
            self.appearance_combo.addItem(t(f"appearance.{preference}"), preference)
        index = self.appearance_combo.findData(self.settings.get("appearance", "system"))
        self.appearance_combo.setCurrentIndex(max(0, index))
        self.appearance_combo.currentIndexChanged.connect(self._on_appearance_selected)
        self.appearance_swatch = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.appearance_combo, 1)
        row.addWidget(self.appearance_swatch)
        content.addLayout(row)
        layout.addWidget(card)
        self._translate_appearance()
        self._show_appearance_swatch()

    def _translate_appearance(self):
        self.appearance_title.setText(t("appearance.title"))
        self.appearance_desc.setText(t("appearance.description"))
        for index, key in enumerate(("system", "day", "night")):
            self.appearance_combo.setItemText(index, t(f"appearance.{key}"))

    def _show_appearance_swatch(self):
        mode = self.appearance_combo.currentData()
        tones = ("day", "night") if mode == "system" else (mode,)
        preview = QPixmap(112, 34)
        painter = QPainter(preview)
        width = 112 // len(tones)
        for index, name in enumerate(tones):
            colors = COLORS[name]
            x = index * width
            painter.fillRect(x, 0, width, 34, QColor(colors["canvas"]))
            painter.fillRect(x + 6, 6, width - 12, 22, QColor(colors["surface"]))
            painter.fillRect(x + 11, 12, width // 2 - 5, 3, QColor(colors["text"]))
            painter.fillRect(x + 11, 19, width // 2 + 2, 3, QColor(colors["accent"]))
        painter.end()
        self.appearance_swatch.setPixmap(preview)

    def _on_appearance_selected(self):
        self.settings.set("appearance", self.appearance_combo.currentData())
        self._show_appearance_swatch()
        self.appearance_changed.emit()

    def _on_language_selected(self):
        code = self.lang_combo.currentData()
        if code and code != self.settings.get("language"):
            self.settings.set("language", code)
            self.retranslate_ui()
            self.language_changed.emit(code)

    def _apply_colors(self, fg: int, bg: int):
        self.settings.set("text_color", fg, autosave=False)
        self.settings.set("bg_color", bg, autosave=True)
        self._sync_color_buttons()

    def _pick_bg(self):
        cur = QColor(f"#{self.settings.get('bg_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_bg"))
        if color.isValid():
            bg = int(color.name().lstrip("#"), 16)
            self._apply_colors(self.settings.get("text_color"), bg)

    def _pick_fg(self):
        cur = QColor(f"#{self.settings.get('text_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_fg"))
        if color.isValid():
            fg = int(color.name().lstrip("#"), 16)
            self._apply_colors(fg, self.settings.get("bg_color"))

    def _sync_preset_styles(self):
        cur_bg = self.settings.get("bg_color")
        cur_fg = self.settings.get("text_color")
        for btn, preset in self.preset_buttons:
            bg_hex = f"#{preset['bg']:06x}"
            fg_hex = f"#{preset['fg']:06x}"
            is_active = (cur_bg == preset["bg"] and cur_fg == preset["fg"])
            label_base = t("preset." + preset["key"])
            btn.setText(f"✓  {label_base}" if is_active else f"Aa  {label_base}")
            border_css = "2px solid #3B82F6" if is_active else "1px solid rgba(255, 255, 255, 0.14)"
            set_style(btn, f"""
                QPushButton {{
                    background-color: {bg_hex};
                    color: {fg_hex};
                    border: {border_css};
                    border-radius: 9px;
                    padding: 10px 12px;
                    font-weight: 600;
                    font-size: 12.5px;
                }}
                QPushButton:hover {{
                    border: 1.5px solid #60A5FA;
                }}
            """, literal_colors=(bg_hex, fg_hex))

    def _sync_color_buttons(self):
        self._sync_preset_styles()
        bg_hex = f"#{self.settings.get('bg_color'):06x}"
        fg_hex = f"#{self.settings.get('text_color'):06x}"
        swatch_qss = """
            QPushButton {{
                background-color: #090A0F;
                color: #E4E6EB;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-left: 16px solid {swatch};
                border-radius: 8px;
                padding: 7px 14px;
                font-size: 12.5px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.05);
                border-color: rgba(59, 130, 246, 0.45);
            }}
        """
        set_style(self.btn_bg_color, swatch_qss.format(swatch=bg_hex), literal_colors=(bg_hex,))
        set_style(self.btn_fg_color, swatch_qss.format(swatch=fg_hex), literal_colors=(fg_hex,))

    def _get_cache_size_str(self) -> str:
        from services.tts_service import TTS_CACHE_DIR
        total_bytes = 0
        for folder in (CACHE_DIR, TTS_CACHE_DIR):
            if os.path.isdir(folder):
                for fname in os.listdir(folder):
                    fp = os.path.join(folder, fname)
                    if os.path.isfile(fp):
                        try:
                            total_bytes += os.path.getsize(fp)
                        except OSError:
                            pass
        mb = total_bytes / (1024 * 1024)
        return f"{mb:.1f} MB"

    def _clear_cover_cache(self):
        from services.tts_service import TTS_CACHE_DIR
        for folder in (CACHE_DIR, TTS_CACHE_DIR):
            if os.path.isdir(folder):
                for fname in os.listdir(folder):
                    fp = os.path.join(folder, fname)
                    if os.path.isfile(fp):
                        try:
                            os.remove(fp)
                        except OSError:
                            pass
        self.lbl_cache_desc.setText(t("settings.cache.cleared"))

    def _rebuild_libraries_list(self):
        while self.libs_list_layout.count():
            item = self.libs_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        libs = self.settings.get_libraries()
        if not libs:
            lbl_empty = QLabel(t("settings.libs.empty"))
            set_style(lbl_empty, "font-size: 12px; color: #64748B; padding: 4px 0;")
            self.libs_list_layout.addWidget(lbl_empty)
            return

        for lib in libs:
            row_frame = QFrame()
            set_style(row_frame,
                "background-color: #090A0F; border: 1px solid rgba(255,255,255,0.06); border-radius: 10px;"
            )
            rl = QHBoxLayout(row_frame)
            rl.setContentsMargins(12, 10, 12, 10)
            rl.setSpacing(12)

            ico_lbl = QLabel()
            ico_lbl.setFixedSize(30, 30)
            ico_lbl.setAlignment(Qt.AlignCenter)
            set_style(ico_lbl,
                "background-color: rgba(59, 130, 246, 0.12); "
                "border: 1px solid rgba(59, 130, 246, 0.22); "
                "border-radius: 7px;"
            )
            set_icon_label(ico_lbl, load_svg_icon("folder", "#60A5FA", 15), 15)

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            sub_txt = t("settings.libs.sub_yes") if lib.get("include_subfolders") else t("settings.libs.sub_no")
            lbl_name = QLabel(f"{lib['name']}  •  {len(lib.get('books', []))} PDF  ({sub_txt})")
            set_style(lbl_name, "font-size: 13px; font-weight: 600; color: #F1F5F9;")
            lbl_path = QLabel(lib["folder_path"])
            set_style(lbl_path, "font-size: 11.5px; color: #64748B;")
            info_col.addWidget(lbl_name)
            info_col.addWidget(lbl_path)

            btn_del = QPushButton(t("settings.libs.remove"))
            btn_del.setObjectName("GhostBtn")
            btn_del.setCursor(QCursor(Qt.PointingHandCursor))
            btn_del.clicked.connect(lambda checked=False, lid=lib["id"]: self._remove_lib(lid))

            rl.addWidget(ico_lbl)
            rl.addLayout(info_col, 1)
            rl.addWidget(btn_del)
            self.libs_list_layout.addWidget(row_frame)

    def _remove_lib(self, lib_id: str):
        self.settings.remove_library(lib_id)
        self._rebuild_libraries_list()
        self.libraries_modified.emit()

    def refresh_values(self):
        cur_fit = self.settings.get("fit_mode", "fit_width")
        self.seg_fit.set_value(cur_fit if cur_fit in ("fit_width", "fit_page") else "fit_width")
        self.seg_layout.set_value("dual" if self.settings.get("dual_page") else "single")
        self._sync_color_buttons()
        self._rebuild_libraries_list()
        self.retranslate_ui()

    def retranslate_ui(self):
        self._translate_appearance()
        self.lbl_page_title.setText(t("settings.title"))
        self.lbl_page_sub.setText(t("settings.subtitle"))

        self.lbl_sec_general.setText(t("settings.section.general"))
        self.lbl_lang_title.setText(t("settings.lang.label"))
        sys_code = detect_system_language()
        sys_name = SUPPORTED_LANGUAGES.get(sys_code, "English")
        self.lbl_lang_desc.setText(t("settings.lang.desc", sys_lang=sys_name))

        self.lbl_sec_reading.setText(t("settings.section.reading"))
        self.lbl_fit_title.setText(t("settings.fit.label"))
        self.lbl_fit_desc.setText(t("settings.fit.desc"))
        self.seg_fit.set_labels({
            "fit_width": t("popover.fit_width"),
            "fit_page": t("popover.fit_page"),
        })

        self.lbl_lay_title.setText(t("settings.layout.label"))
        self.lbl_lay_desc.setText(t("settings.layout.desc"))
        self.seg_layout.set_labels({
            "single": t("popover.single"),
            "dual": t("popover.dual"),
        })

        self.lbl_theme_title.setText(t("settings.theme.label"))
        self.lbl_theme_desc.setText(t("settings.theme.desc"))
        self._sync_preset_styles()
        self.btn_bg_color.setText(t("popover.bg_color"))
        self.btn_fg_color.setText(t("popover.fg_color"))

        self.lbl_sec_storage.setText(t("settings.section.storage"))
        self.lbl_libs_title.setText(t("settings.libs.label"))
        self.lbl_cache_title.setText(t("settings.cache.label"))
        self.lbl_cache_desc.setText(t("settings.cache.desc", size=self._get_cache_size_str()))
        self.btn_clear_cache.setText(t("settings.cache.clear_btn"))
        self._rebuild_libraries_list()

        self.lbl_sec_shortcuts.setText(t("settings.section.shortcuts"))
        for lbl_action, key in self.shortcut_rows:
            lbl_action.setText(t(key))
