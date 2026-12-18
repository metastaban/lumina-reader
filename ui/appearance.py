"""Format-aware reading preferences popup."""
from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from config.i18n import t
from config.settings import READING_PRESETS
from services.epub_service import (
    ALIGNMENTS, EPUB_EDGES, FONT_CHOICES, INDENTS, LINE_HEIGHTS, MARGIN_LIMIT, PARAGRAPH_GAPS,
)
from ui.components import ColorButton, ModernComboBox, SegmentedControl, load_svg_icon
from ui.theme import palette_color, set_style


class ReadingSwitch(QCheckBox):
    """Keep Qt's checkbox focus, keyboard and accessibility behavior."""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(palette_color("action" if self.isChecked() else "muted")))
        y = (self.height() - 16) // 2
        painter.drawRoundedRect(1, y, 29, 16, 8, 8)
        painter.setBrush(Qt.white)
        painter.drawEllipse(16 if self.isChecked() else 3, y + 2, 12, 12)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(palette_color("accent")), 1))
            painter.drawRoundedRect(0, y - 1, 31, 18, 9, 9)
        painter.end()


class AppearancePopover(QFrame):
    theme_changed = Signal(int, int)
    layout_changed = Signal(bool)
    cover_page_changed = Signal(bool)
    preserve_images_changed = Signal(bool)
    fit_mode_changed = Signal(str)
    zoom_step = Signal(float)
    margins_changed = Signal(dict)
    typography_changed = Signal(dict)
    width_changed = Signal(int)
    scale_changed = Signal(int)
    scope_changed = Signal(bool)

    WIDTHS = {"narrow": 560, "normal": 760, "wide": 980, "full": 0}
    TYPE_OPTIONS = {
        "family": FONT_CHOICES, "align": ALIGNMENTS, "line": LINE_HEIGHTS,
        "gap": PARAGRAPH_GAPS, "indent": INDENTS,
    }

    def __init__(self, settings, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.settings = settings
        self.epub = False
        self.setObjectName("AppearancePopover")
        # A shadow effect on the native popup can preserve the previous frame
        # on Windows when the PDF and EPUB controls have different heights.
        self.setFixedWidth(384)
        self.tab = "layout"
        self.setAutoFillBackground(True)
        self._anchor = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("AppearanceContent")
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)
        self._build_ui()

    @staticmethod
    def _section():
        label = QLabel()
        label.setObjectName("PopoverSectionTitle")
        return label

    @staticmethod
    def _column(widget):
        box = QVBoxLayout(widget)
        box.setSpacing(10)
        box.setContentsMargins(0, 0, 0, 0)
        return box

    @staticmethod
    def _icon_button(icon):
        button = QPushButton()
        button.setObjectName("IconToolBtn")
        button.setFixedSize(32, 30)
        button.setIcon(load_svg_icon(icon, "#CBD5E1", 15))
        button.setCursor(Qt.PointingHandCursor)
        return button

    def _build_ui(self):
        layout = self._column(self.content)
        layout.setContentsMargins(17, 12, 17, 14)
        layout.setSpacing(14)
        header = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("SettingsSectionTitle")
        self.badge = QLabel()
        self.badge.setObjectName("ReaderFormat")
        self.close_button = self._icon_button("close")
        self.close_button.clicked.connect(self.hide)
        header.addWidget(self.title)
        header.addWidget(self.badge)
        header.addStretch()
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.tabs = SegmentedControl([("layout", ""), ("type", ""), ("theme", "")])
        self.tabs.setObjectName("AppearanceTabs")
        self.tabs.changed.connect(self._select_tab)
        layout.addWidget(self.tabs)

        self.scale_box = QWidget()
        scale = self._column(self.scale_box)
        labels = QHBoxLayout()
        self.lbl_zoom = self._section()
        self.lbl_zoom_val = QLabel()
        self.lbl_zoom_val.setObjectName("ScaleValue")
        labels.addWidget(self.lbl_zoom)
        labels.addStretch()
        labels.addWidget(self.lbl_zoom_val)
        scale.addLayout(labels)
        row = QHBoxLayout()
        self.btn_minus = self._icon_button("minus")
        self.btn_plus = self._icon_button("plus")
        self.btn_minus.clicked.connect(lambda: self.zoom_step.emit(-0.05))
        self.btn_plus.clicked.connect(lambda: self.zoom_step.emit(0.05))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setObjectName("ReadingScale")
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setTracking(False)
        self.slider.sliderMoved.connect(self._show_scale)
        self.slider.valueChanged.connect(self.scale_changed.emit)
        row.addWidget(self.btn_minus)
        row.addWidget(self.slider, 1)
        row.addWidget(self.btn_plus)
        scale.addLayout(row)
        layout.addWidget(self.scale_box)

        self.layout_box = QWidget()
        page = self._column(self.layout_box)
        self.pdf_box = QWidget()
        pdf = self._column(self.pdf_box)
        quick = QHBoxLayout()
        self.quick_zoom = {}
        for value in (100, 125, 150, 200):
            btn = QPushButton(f"{value}%")
            btn.setObjectName("SegmentBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, n=value: self.scale_changed.emit(n))
            quick.addWidget(btn)
            self.quick_zoom[value] = btn
        pdf.addLayout(quick)
        self.fit = SegmentedControl([("fit_page", ""), ("fit_width", "")])
        self.btn_fit_page = self.fit.buttons["fit_page"]
        self.btn_fit_width = self.fit.buttons["fit_width"]
        self.btn_fit_page.setIcon(load_svg_icon("fit-page", "#CBD5E1", 16))
        self.btn_fit_width.setIcon(load_svg_icon("fit-width", "#CBD5E1", 16))
        self.fit.changed.connect(self.fit_mode_changed.emit)
        pdf.addWidget(self.fit)
        page.addWidget(self.pdf_box)

        self.lbl_layout = self._section()
        self.seg_layout = SegmentedControl([("single", ""), ("dual", "")])
        self.seg_layout.changed.connect(lambda key: self.layout_changed.emit(key == "dual"))
        self.chk_cover_single = ReadingSwitch()
        self.chk_cover_single.clicked.connect(lambda checked: self.cover_page_changed.emit(checked))
        page.addWidget(self.lbl_layout)
        page.addWidget(self.seg_layout)
        page.addWidget(self.chk_cover_single)

        self.width_label = self._section()
        self.width_control = SegmentedControl([(key, "") for key in self.WIDTHS])
        self.width_control.changed.connect(lambda key: self.width_changed.emit(self.WIDTHS[key]))
        page.addWidget(self.width_label)
        page.addWidget(self.width_control)
        self._build_margins()
        page.addWidget(self.margin_box)
        layout.addWidget(self.layout_box)

        self._build_typography()
        self._build_themes()
        layout.addWidget(self.type_box)
        layout.addWidget(self.theme_box)

        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        self.scope = ReadingSwitch()
        self.scope.clicked.connect(lambda checked: self.scope_changed.emit(checked))
        layout.addWidget(self.scope)
        for check in (self.scope, self.chk_cover_single, self.chk_preserve_images):
            check.setCursor(Qt.PointingHandCursor)
        self.retranslate_ui()

    def _build_margins(self):
        self.margin_box = QWidget()
        margins = QGridLayout(self.margin_box)
        margins.setContentsMargins(0, 0, 0, 0)
        margins.setHorizontalSpacing(8)
        margins.setVerticalSpacing(6)
        self.margin_title = QLabel()
        self.margin_title.setObjectName("PopoverSectionTitle")
        margins.addWidget(self.margin_title, 0, 0, 1, 3)
        self.margin_reset = QPushButton()
        self.margin_reset.setCursor(Qt.PointingHandCursor)
        set_style(self.margin_reset, "font-size: 11px; padding: 1px 7px; color: #93C5FD;")
        self.margin_reset.clicked.connect(self._reset_margins)
        margins.addWidget(self.margin_reset, 0, 3, Qt.AlignRight)
        self.margin_inputs = {}
        self.margin_labels = {}
        self.margin_buttons = {}
        for i, edge in enumerate(EPUB_EDGES):
            row, col = 1 + i // 2, (i % 2) * 2
            label = QLabel()
            spin = QSpinBox()
            spin.setRange(-1, MARGIN_LIMIT)
            spin.setSuffix(" pt")
            spin.setKeyboardTracking(False)
            spin.setAlignment(Qt.AlignCenter)
            spin.setButtonSymbols(QSpinBox.NoButtons)
            spin.setMinimumWidth(50)
            set_style(spin, "padding: 5px 1px; font-size: 12px;")
            label.setBuddy(spin)
            margins.addWidget(label, row, col)
            controls = QHBoxLayout()
            controls.setSpacing(2)
            for delta, icon in ((-1, "minus"), (1, "plus")):
                button = QPushButton()
                button.setFixedSize(26, 28)
                button.setCursor(Qt.PointingHandCursor)
                button.setIcon(load_svg_icon(icon, "#E4E6EB", 12))
                button.setAutoRepeat(True)
                button.setObjectName("IconToolBtn")
                self.margin_buttons[edge, delta] = button
                button.clicked.connect(lambda checked=False, s=spin, d=delta: self._step_margin(s, d))
                controls.addWidget(button)
                if delta < 0:
                    controls.addWidget(spin, 1)
            margins.addLayout(controls, row, col + 1)
            self.margin_inputs[edge] = spin
            self.margin_labels[edge] = label
            spin.valueChanged.connect(self._emit_margins)
        self._translate_margins()

    def _build_typography(self):
        self.type_box = QWidget()
        rows = QGridLayout(self.type_box)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(10)
        rows.setColumnStretch(1, 1)
        self.type_inputs = {}
        self.type_labels = {}
        for i, key in enumerate(self.TYPE_OPTIONS):
            label = QLabel()
            combo = ModernComboBox()
            combo.currentIndexChanged.connect(self._emit_typography)
            label.setBuddy(combo)
            rows.addWidget(label, i, 0)
            rows.addWidget(combo, i, 1)
            self.type_labels[key] = label
            self.type_inputs[key] = combo
        self.type_reset = QPushButton()
        self.type_reset.setCursor(Qt.PointingHandCursor)
        self.type_reset.clicked.connect(self._reset_typography)
        rows.addWidget(self.type_reset, len(self.TYPE_OPTIONS), 0, 1, 2)

    def _emit_typography(self):
        options = {key: combo.currentData() for key, combo in self.type_inputs.items()
                   if combo.currentData() is not None}
        self.typography_changed.emit(options)

    def _reset_typography(self):
        self.typography_changed.emit({})
        self.sync_state()

    def _build_themes(self):
        self.theme_box = QWidget()
        layout = self._column(self.theme_box)
        self.lbl_themes = self._section()
        layout.addWidget(self.lbl_themes)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.preset_buttons = []
        self._preset_state = None
        for idx, preset in enumerate(READING_PRESETS):
            btn = QPushButton()
            btn.setMinimumHeight(46)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda checked=False, fg=preset["fg"], bg=preset["bg"]: self.theme_changed.emit(fg, bg)
            )
            grid.addWidget(btn, idx // 2, idx % 2)
            self.preset_buttons.append((btn, preset))
        layout.addLayout(grid)
        self.lbl_custom = self._section()
        layout.addWidget(self.lbl_custom)
        colors = QHBoxLayout()
        self.btn_bg_color = ColorButton("")
        self.btn_fg_color = ColorButton("")
        self.btn_bg_color.clicked.connect(self._pick_bg)
        self.btn_fg_color.clicked.connect(self._pick_fg)
        self.swap_colors = self._icon_button("swap")
        self.swap_colors.clicked.connect(lambda: self.theme_changed.emit(
            self.settings.get("bg_color"), self.settings.get("text_color")
        ))
        colors.addWidget(self.btn_bg_color, 1)
        colors.addWidget(self.swap_colors)
        colors.addWidget(self.btn_fg_color, 1)
        layout.addLayout(colors)
        self.chk_preserve_images = ReadingSwitch()
        self.chk_preserve_images.clicked.connect(lambda checked: self.preserve_images_changed.emit(checked))
        layout.addWidget(self.chk_preserve_images)

    def _sync_preset_styles(self):
        cur_bg = self.settings.get("bg_color")
        cur_fg = self.settings.get("text_color")
        if self._preset_state == (cur_bg, cur_fg):
            return
        self._preset_state = (cur_bg, cur_fg)
        for btn, preset in self.preset_buttons:
            bg_hex = f"#{preset['bg']:06x}"
            fg_hex = f"#{preset['fg']:06x}"
            is_active = (cur_bg == preset["bg"] and cur_fg == preset["fg"])
            label_base = t("preset." + preset["key"])
            btn.setText(f"✓ {label_base}" if is_active else f"Aa  {label_base}")
            border_css = "2px solid #3B82F6" if is_active else "1px solid rgba(255, 255, 255, 0.14)"
            set_style(btn, f"""
                QPushButton {{
                    background-color: {bg_hex};
                    color: {fg_hex};
                    border: {border_css};
                    border-radius: 8px;
                    padding: 8px 6px;
                    font-weight: 600;
                    font-size: 12px;
                }}
                QPushButton:hover {{
                    border: 1.5px solid #60A5FA;
                }}
            """, literal_colors=(bg_hex, fg_hex))

    def _translate_margins(self):
        self.margin_title.setText(t("epub.margins"))
        self.margin_reset.setText(t("epub.reset"))
        for edge, spin in self.margin_inputs.items():
            label = t("epub.margin." + edge)
            self.margin_labels[edge].setText(label)
            spin.setAccessibleName(f"{self.margin_title.text()}: {label}")
            for delta, symbol in ((-1, "−"), (1, "+")):
                self.margin_buttons[edge, delta].setAccessibleName(f"{spin.accessibleName()} {symbol}")
            spin.setSpecialValueText(t("epub.auto"))

    def _step_margin(self, spin, delta):
        value = spin.value()
        if value == -1:
            value = min(MARGIN_LIMIT, 3 * self.settings.get("epub_font_size", 12))
        spin.setValue(value + delta)

    def _emit_margins(self):
        self.margins_changed.emit({edge: spin.value() for edge, spin in self.margin_inputs.items()
                                   if spin.value() >= 0})

    def _reset_margins(self):
        self.margins_changed.emit({})
        self.sync_state()

    def set_book(self, settings, epub):
        self.hide()
        self.settings = settings
        self.epub = epub
        self.tab = "layout"
        self.sync_state()

    def _select_tab(self, key):
        changed = self.tab != key
        self.tab = key
        self.tabs.set_value(key)
        self.scale_box.setVisible(key != "theme")
        self.layout_box.setVisible(key == "layout")
        self.type_box.setVisible(key == "type")
        self.theme_box.setVisible(key == "theme")
        if self.isVisible():
            self._place()
            if changed:
                self.scroll.verticalScrollBar().setValue(0)

    @staticmethod
    def _option_label(key, value):
        if key == "family":
            return value if value in ("Inter", "Literata") else t("epub.family." + value)
        if key == "align":
            return t("epub.align." + value)
        return f"{value:g} ×" if key == "line" else f"{value:g} em"

    def retranslate_ui(self):
        self._preset_state = None
        self.title.setText(t("appearance.reader"))
        self.close_button.setToolTip(t("appearance.close"))
        self.tabs.set_labels({key: t("appearance.tab." + key) for key in self.tabs.buttons})
        self.scope.setText(t("appearance.local"))
        self.scope.setToolTip(t("appearance.local_tip"))
        self._translate_margins()
        self.lbl_layout.setText(t("popover.layout"))
        self.seg_layout.set_labels({"single": t("popover.single"), "dual": t("popover.dual")})
        self.chk_cover_single.setText(t("popover.cover_single"))
        self.fit.set_labels({key: t("popover." + key) for key in self.fit.buttons})
        self.width_label.setText(t("epub.width"))
        self.width_control.set_labels({key: t("epub.width." + key) for key in self.WIDTHS})
        for key, options in self.TYPE_OPTIONS.items():
            label = t("epub.type." + key)
            self.type_labels[key].setText(label)
            combo = self.type_inputs[key]
            combo.setAccessibleName(label)
            with QSignalBlocker(combo):
                combo.clear()
                combo.addItem(t("epub.original"), None)
                for value in options:
                    combo.addItem(self._option_label(key, value), value)
        self.type_reset.setText(t("epub.type.reset"))
        self.lbl_themes.setText(t("popover.themes"))
        self.chk_preserve_images.setText(t("popover.preserve_images"))
        self.chk_preserve_images.setToolTip(t("popover.preserve_images_tip"))
        self.lbl_custom.setText(t("popover.custom_colors"))
        self.swap_colors.setToolTip(t("appearance.swap"))
        self.swap_colors.setAccessibleName(t("appearance.swap"))
        self.btn_bg_color.setText(t("popover.bg_color"))
        self.btn_fg_color.setText(t("popover.fg_color"))
        self.sync_state()

    def _show_scale(self, value):
        self.lbl_zoom_val.setText(f"{value} pt" if self.epub else f"{value}%")

    def sync_state(self):
        self.badge.setText("EPUB" if self.epub else "PDF")
        self.scope.setChecked(self.settings.local)
        self.tabs.buttons["type"].setVisible(self.epub)
        self.pdf_box.setVisible(not self.epub)
        for widget in (self.width_label, self.width_control, self.margin_box):
            widget.setVisible(self.epub)
        dual = self.settings.get("dual_page")
        self.seg_layout.set_value("dual" if dual else "single")
        self.chk_cover_single.setChecked(self.settings.get("dual_cover_page"))
        self.chk_cover_single.setVisible(dual)
        self.chk_preserve_images.setChecked(self.settings.get("preserve_images"))
        if self.epub:
            margins = self.settings.get("epub_margins")
            for edge, spin in self.margin_inputs.items():
                with QSignalBlocker(spin):
                    spin.setValue(margins.get(edge, -1))
            width = self.settings.get("epub_page_width")
            self.width_control.set_value(next((k for k, v in self.WIDTHS.items() if v == width), "normal"))
            options = self.settings.get("epub_typography")
            for key, combo in self.type_inputs.items():
                with QSignalBlocker(combo):
                    combo.setCurrentIndex(max(0, combo.findData(options.get(key))))
            scale = self.settings.get("epub_font_size")
        else:
            fit = self.settings.get("fit_mode")
            self.fit.set_value(fit)
            scale = round(self.settings.get("zoom") * 100)
            for value, button in self.quick_zoom.items():
                button.setChecked(fit == "manual" and value == scale)
        self.lbl_zoom.setText(t("epub.font" if self.epub else "appearance.zoom"))
        self.btn_minus.setToolTip(t("epub.smaller" if self.epub else "popover.zoom_out"))
        self.btn_plus.setToolTip(t("epub.larger" if self.epub else "popover.zoom_in"))
        self.slider.setAccessibleName(self.lbl_zoom.text())
        self.btn_minus.setAccessibleName(self.btn_minus.toolTip())
        self.btn_plus.setAccessibleName(self.btn_plus.toolTip())
        with QSignalBlocker(self.slider):
            self.slider.setRange(*((8, 28) if self.epub else (30, 400)))
            self.slider.setSingleStep(1 if self.epub else 5)
            self.slider.setPageStep(2 if self.epub else 25)
            self.slider.setValue(scale)
        self._show_scale(scale)
        self._sync_preset_styles()
        self.btn_bg_color.set_color(self.settings.get("bg_color"))
        self.btn_fg_color.set_color(self.settings.get("text_color"))
        self._select_tab(self.tab)

    def open_at(self, anchor, *, above=False):
        self._anchor = anchor
        self._above = above
        self.sync_state()
        self._place()
        self.scroll.verticalScrollBar().setValue(0)
        self.show()

    def _place(self):
        if self._anchor is None:
            return
        anchor = self._anchor
        screen = anchor.screen().availableGeometry().adjusted(6, 6, -6, -6)
        corner = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height() + 8))
        self.content.ensurePolished()
        layout = self.content.layout()
        layout.invalidate()
        layout.activate()
        height = min(layout.sizeHint().height() + 4, screen.height())
        x = max(screen.left(), min(corner.x(), screen.right() + 1) - self.width())
        top = anchor.mapToGlobal(QPoint(0, -height - 12)).y() if self._above else corner.y()
        y = max(screen.top(), min(top, screen.bottom() + 1 - height))
        self.setGeometry(x, y, self.width(), height)
        self.content.update()

    def _pick_bg(self):
        cur = QColor(f"#{self.settings.get('bg_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_bg"))
        if color.isValid():
            bg = int(color.name().lstrip("#"), 16)
            self.theme_changed.emit(self.settings.get("text_color"), bg)

    def _pick_fg(self):
        cur = QColor(f"#{self.settings.get('text_color'):06x}")
        color = QColorDialog.getColor(cur, self, t("popover.pick_fg"))
        if color.isValid():
            fg = int(color.name().lstrip("#"), 16)
            self.theme_changed.emit(fg, self.settings.get("bg_color"))
